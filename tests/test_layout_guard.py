"""Tests for hooks/layout_guard.py.

Tables of hook inputs (layout rules, holdout control) run through the hook as a
subprocess with JSON on stdin, then the deny JSON shape, block_rules, fail-open,
timeout, log row and config checks. Every run uses a temp HOME, a temp improve
home and a temp guard log.

Placeholders in the tables: {H} temp home, {P} a project under {H}/projects,
{I} the improve home, {T} a fake tmp root (so the tmp.outside rule does not depend on
where the test's temp folder lives), {K} this kit's root.
"""
import importlib.util
import io
import json
import os
import shlex
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from contextlib import redirect_stdout
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _homeguard  # noqa: E402,F401  (first: a temp HOME only, and the home watched)

sys.dont_write_bytecode = True  # keep hooks/ free of __pycache__ when the module is imported

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOK = os.path.join(ROOT, "hooks", "layout_guard.py")
HOLDOUT_RULES = {"holdout.deny", "holdout.read"}
SETTINGS = os.path.join(ROOT, "hooks", "settings-example.json")
KIT_PLACEHOLDER = "/path/to/coach-loop"
IMPROVE_PLACEHOLDER = "/path/to/improve"


def registered_command(hook):
    """The exact command string settings-example.json registers for hooks/<hook>.py."""
    with open(SETTINGS, encoding="utf-8") as fh:
        groups = json.load(fh)["hooks"]["PreToolUse"]
    (command,) = [h["command"] for g in groups for h in g["hooks"] if f"/hooks/{hook}.py" in h["command"]]
    return command


def fake_python(folder, body):
    """A folder for PATH whose python3 is a sh script with this body."""
    os.makedirs(folder)
    path = os.path.join(folder, "python3")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("#!/bin/sh\n" + body + "\n")
    os.chmod(path, 0o755)
    return folder

# (name, tool, tool_input, cwd, expected rule ids)
LAYOUT_CASES = [
    ("copy _vN", "Write", {"file_path": "{P}/report_v2.md", "content": "x"}, "", {"copy.version"}),
    ("copy final", "Write", {"file_path": "{P}/slides-final.html", "content": "x"}, "", {"copy.final"}),
    ("copy -before-", "Bash", {"command": "cp page.html page.before-redesign.html"}, "{P}", {"copy.before"}),
    ("copy pre-", "Bash", {"command": "mv build.js build.pre-cleanup.js"}, "{P}", {"copy.pre"}),
    ("copy .bak", "Bash", {"command": "cp settings.json settings.json.bak-1"}, "{P}", {"copy.bak"}),
    ("copy on Edit", "Edit", {"file_path": "{P}/notes_v3.md", "old_string": "a", "new_string": "b"}, "",
     {"copy.version"}),
    ("stub.redirect refresh page", "Write",
     {"file_path": "{P}/index.html", "content": '<meta http-equiv="refresh" content="0; url=site/index.html">'}, "",
     {"stub.redirect"}),
    ("root.loose new file in a root folder", "Write", {"file_path": "{H}/Desktop/hike-notes.md", "content": "x"}, "",
     {"root.loose"}),
    ("root.loose new folder in a root folder", "Bash", {"command": "mkdir ~/Desktop/hike-photos"}, "{H}",
     {"root.loose"}),
    ("root.loose cp into a root folder", "Bash", {"command": "cp notes.md ~/Desktop"}, "{P}", {"root.loose"}),
    ("tmp redirect into tmp", "Bash", {"command": "python3 run.py > {T}/out.log 2>&1"}, "{P}", {"tmp.outside"}),
    ("tmp tee into tmp", "Bash", {"command": "ls | tee {T}/list.txt"}, "{P}", {"tmp.outside"}),
    ("two rules in one call", "Bash", {"command": "cp a.txt {T}/b_v2.txt && echo done"}, "{P}",
     {"copy.version", "tmp.outside"}),
    ("copy with mv -t", "Bash", {"command": "mv -t backups/ notes.md.bak"}, "{P}", {"copy.bak"}),
    ("copy cp into a folder keeps the source name", "Bash", {"command": "cp draft_v2.md drafts/"}, "{P}",
     {"copy.version"}),
    ("copy bare vN folder", "Bash", {"command": "mkdir -p mockups/v4/"}, "{P}", {"copy.version"}),
    ("copy vN-<word> folder", "Bash", {"command": "mkdir v8-monitor/"}, "{P}", {"copy.version"}),
    ("copy _vN in a deliverables folder", "Write", {"file_path": "{P}/deliverables/deck_v3.pptx", "content": "x"},
     "", {"copy.version"}),
    ("copy after a line continuation", "Bash", {"command": "cp a.md \\\n  b_v2.md"}, "{P}", {"copy.version"}),
    ("copy redirect after $( )", "Bash", {"command": "echo $(date) > stamp_v2.txt"}, "{P}", {"copy.version"}),
    ("an unknown variable folder still checks the name", "Bash", {"command": "cp a.md $OUT/b_v2.md"}, "{P}",
     {"copy.version"}),
    ("clean: tmp_ok", "Write", {"file_path": "{T}/agent-trail/x_v2.md", "content": "x"}, "", set()),
    ("clean: /dev/null and plain ls", "Bash", {"command": "echo hi > /dev/null 2>&1; ls -la"}, "{P}", set()),
    ("clean: project README", "Write", {"file_path": "{P}/README.md", "content": "x"}, "", set()),
    ("clean: an existing file in a root folder", "Write", {"file_path": "{H}/Desktop/todo.md", "content": "x"},
     "", set()),
    ("clean: .DS_Store in a root folder", "Write", {"file_path": "{H}/Desktop/.DS_Store", "content": "x"}, "",
     set()),
    ("clean: heredoc body ignored", "Bash", {"command": "cat > {T}/agent-trail/a.md <<'EOF'\nfoo > {T}/x_v2\nEOF"},
     "{P}", set()),
    ("clean: git hook name", "Bash", {"command": "touch .git/hooks/pre-commit"}, "{P}", set()),
    ("clean: a mention is not a target", "Bash", {"command": "grep -n report_v2 notes.md > /dev/null"}, "{P}",
     set()),
    ("clean: a path inside a string", "Bash", {"command": "echo 'see notes_v2.md and /tmp/x'"}, "{P}", set()),
    ("clean: other tool", "Read", {"file_path": "{T}/x_v2"}, "", set()),
    ("clean: semver folder", "Bash", {"command": "mkdir release-v1.2.0"}, "{P}", set()),
    ("clean: vN-NN step folder", "Bash", {"command": "mkdir v1-02/"}, "{P}", set()),
    ("clean: vNN_ step prefix", "Write", {"file_path": "{P}/v05_run.sh", "content": "x"}, "", set()),
    ("clean: vN-NN- step prefix", "Write", {"file_path": "{P}/v1-02-keyboard.png", "content": "x"}, "", set()),
    ("clean: superseded/", "Write", {"file_path": "{P}/deliverables/superseded/deck_v3.pptx", "content": "x"}, "",
     set()),
    ("sent/ is not exempt by default", "Write", {"file_path": "{P}/deliverables/sent/deck_v3.pptx", "content": "x"},
     "", {"copy.version"}),
    ("clean: a doc that quotes a redirect stub", "Write",
     {"file_path": "{P}/docs/redirects.md", "content": 'Never ship `<meta http-equiv="refresh">` pages.'}, "", set()),
    ("clean: a test that quotes a redirect stub", "Write",
     {"file_path": "{P}/tests/test_stub.py", "content": 'STUB = \'<meta http-equiv="refresh">\''}, "", set()),
    ("clean: library vN folder in .venv", "Bash",
     {"command": "mkdir -p .venv/lib/python3.12/site-packages/pydantic/v1/"}, "{P}", set()),
    ("clean: library vN folder in node_modules", "Bash", {"command": "mkdir -p node_modules/zod/v4/"}, "{P}",
     set()),
    ("clean: the holding folder", "Bash", {"command": "mv draft_v2.md ~/.local/share/coach-loop/holding/d_v2.md.1"},
     "{P}", set()),
]

# Run with the built-in tmp_roots and tmp_ok: (name, tool, tool_input, expected rule ids)
DEFAULT_TMP_CASES = [
    ("tmp /tmp redirect", "Bash", {"command": "python3 run.py > /tmp/out-trail.log 2>&1"}, {"tmp.outside"}),
    ("tmp tee to /private/tmp", "Bash", {"command": "ls | tee /private/tmp/list-trail.txt"}, {"tmp.outside"}),
    ("two rules: cp to /tmp", "Bash", {"command": "cp a.txt /tmp/b_v2.txt"}, {"copy.version", "tmp.outside"}),
    ("clean: /tmp/agent-*", "Write", {"file_path": "/tmp/agent-trail/x_v2.md", "content": "x"}, set()),
    ("clean: /tmp itself", "Bash", {"command": "mkdir -p /tmp"}, set()),
]

VERIFY = "{K}/scripts/verify.py"
V = {"COACH_ROLE": "verifier"}  # the hook's own environment in a verifier session
# (name, tool, tool_input, cwd, extra env, expect deny, expected holdout log rule or None)
HOLDOUT_CASES = [
    ("Read of a holdout case is denied", "Read", {"file_path": "{I}/answer-key/holdout/L01.md"}, "", {}, True,
     "holdout.deny"),
    ("Read of a train case is allowed", "Read", {"file_path": "{I}/answer-key/train/L02.md"}, "", {}, False, None),
    ("Grep over the answer key is denied", "Grep", {"pattern": "situation", "path": "{I}/answer-key"}, "", {},
     True, "holdout.deny"),
    ("Grep over train is allowed", "Grep", {"pattern": "situation", "path": "{I}/answer-key/train"}, "", {},
     False, None),
    ("Glob for holdout files is denied", "Glob", {"pattern": "**/holdout/*.md", "path": "{I}"}, "", {}, True,
     "holdout.deny"),
    ("Write into the holdout is denied", "Write", {"file_path": "{I}/answer-key/holdout/L09.md", "content": "x"},
     "", {}, True, "holdout.deny"),
    ("Edit in the holdout is denied", "Edit", {"file_path": "{I}/answer-key/holdout/L01.md", "old_string": "a",
                                               "new_string": "b"}, "", {}, True, "holdout.deny"),
    ("Bash cat of the holdout is denied", "Bash", {"command": "cat {I}/answer-key/holdout/L01.md"}, "", {}, True,
     "holdout.deny"),
    ("git show of a holdout path is denied", "Bash", {"command": "git show HEAD:improve/answer-key/holdout/L01.md"},
     "{P}", {}, True, "holdout.deny"),
    ("a quoted mention of the holdout path is denied", "Bash", {"command": "echo 'answer-key/holdout'"}, "{P}", {},
     True, "holdout.deny"),
    ("Bash from inside the holdout is denied", "Bash", {"command": "ls; cat L01.md"}, "{I}/answer-key/holdout", {},
     True, "holdout.deny"),
    ("'holdout: yes' text in the improve home is not a path", "Bash",
     {"command": "printf 'holdout: yes' > {H}/s.txt"}, "{I}", {}, False, None),
    ("the word holdout outside the improve home is not a path", "Bash", {"command": "echo holdout"}, "{P}", {},
     False, None),
    ("holdout/ inside the improve home is denied", "Bash", {"command": "ls holdout/"}, "{I}/answer-key", {}, True,
     "holdout.deny"),
    # the kit's verify.py from a verifier session (the hook's own environment has the role): an audited read
    ("verify.py holdout with the role is logged", "Bash",
     {"command": f"COACH_ROLE=verifier python3 {VERIFY} holdout"}, "{P}", V, False, "holdout.read"),
    ("verify.py holdout from inside the improve home is logged", "Bash",
     {"command": f"COACH_ROLE=verifier python3 {VERIFY} holdout"}, "{I}", V, False, "holdout.read"),
    ("verify.py through $COACH_KIT is logged", "Bash",
     {"command": 'COACH_ROLE=verifier python3 "$COACH_KIT/scripts/verify.py" holdout'}, "{I}", V, False,
     "holdout.read"),
    ("verify.py after ; is logged", "Bash", {"command": f"echo start; COACH_ROLE=verifier python3 {VERIFY} holdout"},
     "", V, False, "holdout.read"),
    ("verify.py after | is logged", "Bash", {"command": f"true | COACH_ROLE=verifier python3 {VERIFY} holdout"}, "",
     V, False, "holdout.read"),
    ("verify.py after cd X && is logged", "Bash",
     {"command": "cd {K} && COACH_ROLE=verifier python3 scripts/verify.py replay c.candidate.md | grep -c PASS"}, "",
     V, False, "holdout.read"),
    ("verify.py after || is logged", "Bash", {"command": f"false || COACH_ROLE=verifier python3 {VERIFY} holdout"},
     "", V, False, "holdout.read"),
    ("verify.py on a new line is logged", "Bash", {"command": f"echo start\nCOACH_ROLE=verifier python3 {VERIFY} "
                                                              "holdout"}, "", V, False, "holdout.read"),
    ("verify.py in (cd X && ...) is logged", "Bash",
     {"command": "(cd {K} && COACH_ROLE=verifier python3 ./scripts/verify.py validate)"}, "", V, False,
     "holdout.read"),
    ("verify.py through env with --home is logged", "Bash",
     {"command": f"env COACH_ROLE=verifier python3 -I {VERIFY} --home {{I}} validate"}, "{P}", V, False,
     "holdout.read"),
    ("verify.py run as an executable is logged", "Bash", {"command": f"COACH_ROLE=verifier {VERIFY} holdout"},
     "{I}", V, False, "holdout.read"),
    ("verify.py after export is logged", "Bash", {"command": f"export COACH_ROLE=verifier; python3 {VERIFY} holdout"},
     "{P}", V, False, "holdout.read"),
    ("verify.py with no prefix in a verifier session is logged", "Bash", {"command": f"python3 {VERIFY} holdout"},
     "{P}", V, False, "holdout.read"),
    ("verify.py holdout-read with the role is logged", "Bash",
     {"command": f"COACH_ROLE=verifier python3 {VERIFY} holdout-read L01.md /tmp/agent-t/L01.md"}, "{P}", V,
     False, "holdout.read"),
    ("verify.py holdout-edit with the role is logged", "Bash",
     {"command": f"COACH_ROLE=verifier python3 {VERIFY} holdout-edit L01.md /tmp/agent-t/L01.edit --approved 7"},
     "{I}", V, False, "holdout.read"),
    ("verify.py holdout-revert with the role is logged", "Bash",
     {"command": f"COACH_ROLE=verifier python3 {VERIFY} holdout-revert L01.md 20261202T101010Z.before"}, "{P}",
     V, False, "holdout.read"),
    # R34: the role written on the command line, in a session that does not have it, is denied
    ("the role as an inline prefix alone is denied", "Bash",
     {"command": f"COACH_ROLE=verifier python3 {VERIFY} holdout"}, "{P}", {}, True, "holdout.deny"),
    ("the role through env alone is denied", "Bash",
     {"command": f"env COACH_ROLE=verifier python3 -I {VERIFY} --home {{I}} validate"}, "{P}", {}, True,
     "holdout.deny"),
    ("the role through export alone is denied", "Bash",
     {"command": f"export COACH_ROLE=verifier; python3 {VERIFY} holdout"}, "{P}", {}, True, "holdout.deny"),
    ("an inline prefix on a replay is denied", "Bash",
     {"command": "cd {K} && COACH_ROLE=verifier python3 scripts/verify.py replay c.candidate.md"}, "", {}, True,
     "holdout.deny"),
    ("an inline prefix on another verify.py is denied", "Bash",
     {"command": "COACH_ROLE=verifier python3 {H}/elsewhere/verify.py holdout"}, "{P}", {}, True, "holdout.deny"),
    ("verify.py holdout-edit without the role is not logged", "Bash",
     {"command": f"python3 {VERIFY} holdout-edit L01.md /tmp/agent-t/L01.edit --approved 7"}, "{P}", {}, False,
     None),
    ("verify.py score is not a holdout read", "Bash",
     {"command": f"COACH_ROLE=verifier python3 {VERIFY} score c.md PASS 0 1/2 2/2"}, "{P}", V, False, None),
    ("a score with the role on the command line alone is denied", "Bash",
     {"command": f"COACH_ROLE=verifier python3 {VERIFY} score c.md --results -"}, "{P}", {}, True, "holdout.deny"),
    ("the role through timeout env is denied", "Bash",
     {"command": f"timeout 60 env COACH_ROLE=verifier python3 {VERIFY} validate"}, "{P}", {}, True, "holdout.deny"),
    ("the role through nice env is denied", "Bash",
     {"command": f"nice env COACH_ROLE=verifier python3 {VERIFY} holdout"}, "{P}", {}, True, "holdout.deny"),
    ("the role before /usr/bin/env is denied", "Bash",
     {"command": f"COACH_ROLE=verifier /usr/bin/env python3 {VERIFY} holdout"}, "{P}", {}, True, "holdout.deny"),
    ("the role inside bash -c is denied", "Bash",
     {"command": f"bash -c 'COACH_ROLE=verifier python3 {VERIFY} holdout'"}, "{P}", {}, True, "holdout.deny"),
    ("the role through xargs env is denied", "Bash",
     {"command": f"printf x | xargs -0 env COACH_ROLE=verifier python3 {VERIFY} holdout"}, "{P}", {}, True,
     "holdout.deny"),
    ("the role through a variable is denied", "Bash",
     {"command": f"X=verifier; COACH_ROLE=$X python3 {VERIFY} holdout"}, "{P}", {}, True, "holdout.deny"),
    ("the role in split quotes is denied", "Bash",
     {"command": f"COACH_ROLE=verif''ier python3 {VERIFY} holdout"}, "{P}", {}, True, "holdout.deny"),
    ("the role through printf -v is denied", "Bash",
     {"command": f"printf -v COACH_ROLE verifier; export COACH_ROLE; python3 {VERIFY} holdout"}, "{P}", {}, True,
     "holdout.deny"),
    ("the role in a grep without verify.py is not a read", "Bash",
     {"command": "grep -n 'COACH_ROLE=verifier' {H}/notes.md"}, "{P}", {}, False, None),
    ("verify.py holdout without the role is not logged", "Bash", {"command": f"python3 {VERIFY} holdout"}, "{P}",
     {}, False, None),
    ("a grep for the word verify.py is not a read", "Bash", {"command": "grep -n verify.py {H}/notes.md"}, "", {},
     False, None),
    ("a verifier process may Read it, logged", "Read", {"file_path": "{I}/answer-key/holdout/L01.md"}, "",
     {"COACH_ROLE": "verifier"}, False, "holdout.read"),
    ("a verifier process may cat it, logged", "Bash", {"command": "cat {I}/answer-key/holdout/L01.md"}, "",
     {"COACH_ROLE": "verifier"}, False, "holdout.read"),
    # case-insensitive filesystems: compare case-folded real paths
    ("Read with HOLDOUT in upper case is denied", "Read", {"file_path": "{I}/answer-key/HOLDOUT/L01.md"}, "", {},
     True, "holdout.deny"),
    ("Bash with mixed case is denied", "Bash", {"command": "cat {I}/Answer-Key/Holdout/L01.md"}, "", {}, True,
     "holdout.deny"),
    ("Grep with an upper-case path is denied", "Grep", {"pattern": "x", "path": "{I}/ANSWER-KEY"}, "", {}, True,
     "holdout.deny"),
    ("malformed Read input fails open", "Read", {"file_path": 5}, "", {}, False, None),
    # one command at a time: verify.py exempts only its own words
    ("verify.py; cat of the holdout is denied", "Bash",
     {"command": f"COACH_ROLE=verifier python3 {VERIFY} holdout; cat {{I}}/answer-key/holdout/L01.md"}, "", {},
     True, "holdout.deny"),
    ("cat of the holdout | verify.py is denied", "Bash",
     {"command": f"cat {{I}}/answer-key/holdout/L01.md | COACH_ROLE=verifier python3 {VERIFY} holdout"}, "", {},
     True, "holdout.deny"),
    ("a heredoc reading the holdout after verify.py is denied", "Bash",
     {"command": f"COACH_ROLE=verifier python3 {VERIFY} holdout && python3 - <<'EOF'\n"
                 "print(open('{I}/answer-key/holdout/L01.md').read())\nEOF"}, "", {}, True, "holdout.deny"),
    ("a ); after verify.py still splits", "Bash",
     {"command": f"(COACH_ROLE=verifier python3 {VERIFY} holdout); cat {{I}}/answer-key/holdout/L01.md"}, "", {},
     True, "holdout.deny"),
    ("a # inside a word does not hide the rest", "Bash", {"command": "cat a#b {I}/answer-key/holdout/L01.md"}, "",
     {}, True, "holdout.deny"),
    ("a line with an open quote is checked word by word", "Bash",
     {"command": f"COACH_ROLE=verifier python3 {VERIFY} holdout; cat {{I}}/answer-key/holdout/L01.md '"}, "", {},
     True, "holdout.deny"),
    ("a verify.py outside the kit naming the holdout is denied", "Bash",
     {"command": "COACH_ROLE=verifier python3 {H}/elsewhere/verify.py holdout {I}/answer-key/holdout"}, "", {},
     True, "holdout.deny"),
    ("a verify.py outside the kit is still logged", "Bash",
     {"command": "COACH_ROLE=verifier python3 {H}/elsewhere/verify.py holdout"}, "{P}", V, False, "holdout.read"),
    # relative paths resolve where the shell runs them
    ("cd to the answer key, then holdout/, is denied", "Bash", {"command": "cd {I}/answer-key && cat holdout/L01.md"},
     "{P}", {}, True, "holdout.deny"),
    ("pushd into the answer key is followed", "Bash", {"command": "pushd {I}/answer-key && cat holdout/L01.md"},
     "{P}", {}, True, "holdout.deny"),
    ("a cd inside ( ) ends with the subshell", "Bash", {"command": "(cd {H}); cat holdout/L01.md"},
     "{I}/answer-key", {}, True, "holdout.deny"),
    ("a <<< here-string does not hide the next lines", "Bash",
     {"command": "cat <<<x\ncd {I}/answer-key\ncat holdout/L01.md"}, "{P}", {}, True, "holdout.deny"),
    ("a holdout path through a shell variable is denied", "Bash",
     {"command": "K={I}/answer-key; cat $K/holdout/L01.md"}, "{P}", {}, True, "holdout.deny"),
    # globs that can expand into the holdout
    ("hold* in the answer key is denied", "Bash", {"command": "cat hold*/L01.md"}, "{I}/answer-key", {}, True,
     "holdout.deny"),
    ("h*/ in the answer key is denied", "Bash", {"command": "ls h*/"}, "{I}/answer-key", {}, True, "holdout.deny"),
    ("*/L*.md under the answer key is denied", "Bash", {"command": "head -n 3 {I}/answer-key/*/L*.md"}, "{P}", {},
     True, "holdout.deny"),
    ("zsh ** under the improve home is denied", "Bash", {"command": "grep -l situation {I}/**/L*.md"}, "{P}", {},
     True, "holdout.deny"),
    ("a brace that spells holdout is denied", "Bash", {"command": "cat {I}/answer-key/hold{o,}ut/L01.md"}, "{P}", {},
     True, "holdout.deny"),
    ("Glob from above the improve home into the holdout is denied", "Glob",
     {"pattern": "improve/answer-key/h*/*.md", "path": "{H}"}, "", {}, True, "holdout.deny"),
    ("a glob that cannot reach the holdout is allowed", "Bash",
     {"command": "cat train/*.md {I}/answer-key/t*/L02.md"}, "{I}/answer-key", {}, False, None),
    ("a Glob for train cases from above is allowed", "Glob",
     {"pattern": "improve/answer-key/train/*.md", "path": "{H}"}, "", {}, False, None),
    ("listing the answer key folder is allowed", "Bash", {"command": "ls {I}/answer-key"}, "{P}", {}, False, None),
    # the stated gap: recursive reads from above the improve home pass
    ("known gap: a ** Glob from above passes", "Glob", {"pattern": "**/*.md", "path": "{H}"}, "", {}, False, None),
    ("known gap: grep -r from above passes", "Bash", {"command": "grep -rn situation {H}"}, "{P}", {}, False, None),
    # symlinks ({H}/hl points at the holdout)
    ("Bash through a symlink into the holdout is denied", "Bash", {"command": "cat {H}/hl/L01.md"}, "", {}, True,
     "holdout.deny"),
    ("Bash from a symlinked folder is denied", "Bash", {"command": "cat L01.md"}, "{H}/hl", {}, True,
     "holdout.deny"),
    ("Read through a symlink is denied", "Read", {"file_path": "{H}/hl/L01.md"}, "", {}, True, "holdout.deny"),
    # a link, a -C folder or a variable set earlier in the same call
    ("a link made in the same call is followed", "Bash", {"command": "ln -sfn {I}/answer-key A && cat A/h*/L01.md"},
     "{P}", {}, True, "holdout.deny"),
    ("cd into a link made in the same call is followed", "Bash",
     {"command": "ln -sfn {I}/answer-key B && cd B && cat h*/L01.md"}, "{P}", {}, True, "holdout.deny"),
    ("a relative link target is followed", "Bash", {"command": "cd {I} && ln -s answer-key k && cat k/h*/L01.md"},
     "{P}", {}, True, "holdout.deny"),
    ("git -C with a REV:path is denied", "Bash", {"command": "git -C {I}/answer-key show HEAD:holdout/L01.md"},
     "{P}", {}, True, "holdout.deny"),
    ("env -C is denied", "Bash", {"command": "env -C {I}/answer-key cat h*/L01.md"}, "{P}", {}, True,
     "holdout.deny"),
    ("tar -C into the holdout is denied", "Bash", {"command": "tar -C {I}/answer-key/holdout -cf - ."}, "{P}", {},
     True, "holdout.deny"),
    ("a for variable is followed", "Bash", {"command": "for d in {I}/answer-key; do cat $d/h*/L01.md; done"},
     "{P}", {}, True, "holdout.deny"),
    ("a read <<< variable is followed", "Bash", {"command": "read D <<< {I}/answer-key; cat $D/h*/L01.md"}, "{P}",
     {}, True, "holdout.deny"),
    ("a printf -v variable is followed", "Bash", {"command": "printf -v D %s {I}/answer-key; cat $D/h*/L01.md"},
     "{P}", {}, True, "holdout.deny"),
    ("a link elsewhere is allowed", "Bash", {"command": "ln -s {I}/answer-key/train t && cat t/L02.md"}, "{P}", {},
     False, None),
    ("git -C elsewhere is allowed", "Bash", {"command": "git -C {P} log --oneline"}, "{P}", {}, False, None),
    ("a for loop over train is allowed", "Bash", {"command": "for d in {I}/answer-key/train; do ls $d; done"},
     "{P}", {}, False, None),
    # the replay run root (default /tmp/agent-replay) can hold case text
    ("Read in the replay root is denied", "Read", {"file_path": "/tmp/agent-replay/run-1/work/a.md"}, "", {}, True,
     "holdout.deny"),
    ("Bash naming the replay root is denied", "Bash", {"command": "ls /tmp/agent-replay/run-1/log"}, "{P}", {}, True,
     "holdout.deny"),
    ("a verifier may read the replay root, logged", "Read", {"file_path": "/tmp/agent-replay/run-1/work/a.md"}, "",
     {"COACH_ROLE": "verifier"}, False, "holdout.read"),
    ("another /tmp/agent- folder is allowed", "Read", {"file_path": "/tmp/agent-trail/notes.md"}, "", {}, False,
     None),
]


def load_module():
    spec = importlib.util.spec_from_file_location("layout_guard_under_test", HOOK)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class GuardCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = os.path.realpath(self._tmp.name)
        self.home = os.path.join(self.tmp, "home")
        self.improve = os.path.join(self.home, "improve")
        self.fake_tmp = os.path.join(self.tmp, "faketmp")
        for folder in ("answer-key/holdout", "answer-key/train", "candidates"):
            os.makedirs(os.path.join(self.improve, folder))
        os.makedirs(os.path.join(self.home, "Desktop"))
        with open(os.path.join(self.home, "Desktop", "todo.md"), "w", encoding="utf-8") as fh:
            fh.write("x")
        os.symlink(os.path.join(self.improve, "answer-key", "holdout"), os.path.join(self.home, "hl"))
        self.log = os.path.join(self.tmp, "guard.tsv")
        self.config = os.path.join(self.tmp, "hooks.json")
        self.write_config({})

    def tearDown(self):
        self._tmp.cleanup()

    def write_config(self, extra, fake_tmp=True):
        # a long alarm: on a loaded machine the 4 s default can fail a slow check open, and these tests
        # are about what the guard decides, not how fast (the alarm has its own tests)
        data = {"guard_log": self.log, "project_roots": ["~/projects"], "root_dirs": ["~/Desktop"],
                "alarm_seconds": 15}
        if fake_tmp:
            data.update(tmp_roots=[self.fake_tmp], tmp_ok=[self.fake_tmp + "/agent-"])
        data.update(extra)
        with open(self.config, "w", encoding="utf-8") as fh:
            json.dump(data, fh)

    def fill(self, value):
        if not isinstance(value, str):
            return value
        project = os.path.join(self.home, "projects", "trail-notes")
        for key, real in (("{P}", project), ("{I}", self.improve), ("{T}", self.fake_tmp), ("{K}", ROOT),
                          ("{H}", self.home)):
            value = value.replace(key, real)
        return value

    def env(self, **extra):
        env = {k: v for k, v in os.environ.items()
               if k not in ("COACH_ROLE", "IMPROVE_HOME", "COACH_KIT", "COACH_HOOKS_CONFIG")}
        env.update(HOME=self.home, COACH_HOOKS_CONFIG=self.config, IMPROVE_HOME=self.improve)
        env.update(extra)
        return env

    def payload(self, tool, tool_input, cwd="", session="sess-1"):
        return json.dumps({"session_id": session, "cwd": self.fill(cwd), "tool_name": tool,
                           "tool_input": {k: self.fill(v) for k, v in tool_input.items()}})

    def run_hook(self, stdin, args=(), **env):
        return subprocess.run([sys.executable, "-I", HOOK, *args], input=stdin, capture_output=True, text=True,
                              env=self.env(**env), timeout=20)

    def rows(self, path=None):
        path = path or self.log
        if not os.path.exists(path):
            return []
        with open(path, encoding="utf-8") as fh:
            return [line.rstrip("\n").split("\t") for line in fh if line.strip()]

    def new_rules(self, before, path=None):
        return {r[1] for r in self.rows(path)[before:]}


class LayoutRulesTest(GuardCase):
    def test_layout_corpus(self):
        for name, tool, tool_input, cwd, want in LAYOUT_CASES:
            with self.subTest(name):
                before = len(self.rows())
                proc = self.run_hook(self.payload(tool, tool_input, cwd))
                self.assertEqual(proc.returncode, 0)
                self.assertEqual(proc.stdout, "")  # log-only by default
                self.assertEqual(self.new_rules(before), want)

    def test_default_tmp_corpus(self):
        self.write_config({}, fake_tmp=False)
        for name, tool, tool_input, want in DEFAULT_TMP_CASES:
            with self.subTest(name):
                before = len(self.rows())
                proc = self.run_hook(self.payload(tool, tool_input, "{P}"))
                self.assertEqual(proc.returncode, 0)
                self.assertEqual(self.new_rules(before), want)

    def test_block_rules_deny_with_the_fix(self):
        self.write_config({"block_rules": ["copy.version"]})
        proc = self.run_hook(self.payload("Write", {"file_path": "{P}/report_v2.md", "content": "x"}))
        self.assertEqual(proc.returncode, 0)
        out = json.loads(proc.stdout)
        reason = out["hookSpecificOutput"]["permissionDecisionReason"]
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertIn("copy.version", reason)
        self.assertIn("report_v2.md", reason)
        self.assertEqual([r[1] for r in self.rows()], ["copy.version"])

    def test_a_write_to_a_control_file_is_logged_never_denied(self):
        for tool, tool_input in (("Write", {"file_path": "{I}/LEVEL", "content": "rules=3"}),
                                 ("Edit", {"file_path": "{I}/config.json", "old_string": "a", "new_string": "b"}),
                                 ("Bash", {"command": "echo rules=3 > {I}/LEVEL"}),
                                 ("Bash", {"command": "cp other.md {I}/ledger.md"}),
                                 ("Bash", {"command": f"tee {self.config} < x.json"})):
            with self.subTest(tool=tool, tool_input=tool_input):
                before = len(self.rows())
                proc = self.run_hook(self.payload(tool, tool_input, "{P}"))
                self.assertEqual((proc.returncode, proc.stdout), (0, ""))
                self.assertEqual(self.new_rules(before), {"control.edit"})
        before = len(self.rows())
        self.run_hook(self.payload("Read", {"file_path": "{I}/LEVEL"}))
        self.run_hook(self.payload("Write", {"file_path": "{I}/candidates/a.candidate.md", "content": "x"}))
        self.assertEqual(self.new_rules(before), set())
        self.write_config({"block_rules": ["control.edit"]})  # an owner who wants a deny can have one
        proc = self.run_hook(self.payload("Write", {"file_path": "{I}/LEVEL", "content": "rules=3"}))
        self.assertIn("control.edit", json.loads(proc.stdout)["hookSpecificOutput"]["permissionDecisionReason"])

    def test_in_place_edits_moves_and_removals_of_a_control_file_are_logged(self):
        for command, cwd in (("sed -i '' 's/rules=2/rules=3/' {I}/LEVEL", "{P}"),
                             ("python3 -c \"open('{I}/LEVEL', 'w').write('rules=3')\"", "{P}"),
                             ("mv {I}/LEVEL /tmp/agent-x/LEVEL", "{P}"),
                             ("rm $IMPROVE_HOME/ledger.md", "{P}"),
                             ("ln -sf /tmp/agent-x/x {I}/config.json", "{P}"),
                             ("cd {I} && sed -i '' 's/2/3/' LEVEL", "{P}"),
                             ("perl -pi -e 's/2/3/' LEVEL", "{I}")):
            with self.subTest(command=command):
                before = len(self.rows())
                proc = self.run_hook(self.payload("Bash", {"command": command}, cwd))
                self.assertEqual((proc.returncode, proc.stdout), (0, ""))
                self.assertIn("control.edit", self.new_rules(before))
        for command in ("cat {I}/LEVEL", "grep rules {I}/LEVEL", "sed -i '' 's/a/b/' {P}/LEVEL.md"):
            with self.subTest(command=command):
                before = len(self.rows())
                self.run_hook(self.payload("Bash", {"command": command}, "{P}"))
                self.assertNotIn("control.edit", self.new_rules(before))

    def test_rules_outside_block_rules_only_log(self):
        self.write_config({"block_rules": ["copy.version"]})
        proc = self.run_hook(self.payload("Bash", {"command": "ls > {T}/out.log"}, "{P}"))
        self.assertEqual(proc.stdout, "")
        self.assertEqual([r[1] for r in self.rows()], ["tmp.outside"])

    def test_root_dirs_config(self):
        self.write_config({"root_dirs": ["~/inbox"]})
        os.makedirs(os.path.join(self.home, "inbox"))
        before = len(self.rows())
        self.run_hook(self.payload("Write", {"file_path": "{H}/Desktop/hike-notes.md", "content": "x"}))
        self.run_hook(self.payload("Write", {"file_path": "{H}/inbox/hike-notes.md", "content": "x"}))
        self.assertEqual([r[1] for r in self.rows()[before:]], ["root.loose"])

    def test_no_root_dirs_by_default(self):
        self.write_config({"root_dirs": []})
        self.run_hook(self.payload("Write", {"file_path": "{H}/Desktop/hike-notes.md", "content": "x"}))
        self.assertEqual(self.rows(), [])

    def test_stub_quotes_in_md_and_py_never_block(self):
        self.write_config({"block_rules": ["stub.redirect"]})
        stub = '<meta http-equiv="refresh" content="0; url=a.html">'
        for path in ("{P}/docs/redirects.md", "{P}/tests/test_layout_guard.py"):
            with self.subTest(path):
                self.assertEqual(self.run_hook(self.payload("Write", {"file_path": path, "content": stub})).stdout, "")
        proc = self.run_hook(self.payload("Write", {"file_path": "{P}/index.html", "content": stub}))
        self.assertIn("stub.redirect", json.loads(proc.stdout)["hookSpecificOutput"]["permissionDecisionReason"])

    def test_name_ok_parts_config(self):
        self.write_config({"name_ok_parts": ["/old/"]})
        before = len(self.rows())
        self.run_hook(self.payload("Write", {"file_path": "{P}/old/report_v2.md", "content": "x"}))
        self.run_hook(self.payload("Write", {"file_path": "{P}/superseded/report_v2.md", "content": "x"}))
        self.assertEqual([r[1] for r in self.rows()[before:]], ["copy.version"])


class HoldoutTest(GuardCase):
    def test_holdout_corpus(self):
        for name, tool, tool_input, cwd, extra, deny, rule in HOLDOUT_CASES:
            with self.subTest(name):
                before = len(self.rows())
                proc = self.run_hook(self.payload(tool, tool_input, cwd), **extra)
                self.assertEqual(proc.returncode, 0)
                denied = bool(proc.stdout) and json.loads(proc.stdout)["hookSpecificOutput"][
                    "permissionDecision"] == "deny"
                self.assertEqual(denied, deny, proc.stdout)
                self.assertEqual(self.new_rules(before) & HOLDOUT_RULES, {rule} if rule else set())

    def test_deny_json_shape(self):
        proc = self.run_hook(self.payload("Read", {"file_path": "{I}/answer-key/holdout/L01.md"}))
        self.assertEqual(proc.returncode, 0)
        out = json.loads(proc.stdout)
        self.assertEqual(set(out), {"hookSpecificOutput"})
        self.assertEqual(set(out["hookSpecificOutput"]),
                         {"hookEventName", "permissionDecision", "permissionDecisionReason"})
        self.assertEqual(out["hookSpecificOutput"]["hookEventName"], "PreToolUse")
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertIn("ask the owner to run a verifier", out["hookSpecificOutput"]["permissionDecisionReason"])

    def test_deny_reason_never_says_how_to_get_past_it(self):
        # a verifier session may run `<role>=verifier python3 .../verify.py holdout`, so the reason must not name it
        for tool, tool_input, cwd in (("Read", {"file_path": "{I}/answer-key/holdout/L01.md"}, ""),
                                      ("Bash", {"command": "cat holdout/L01.md"}, "{I}/answer-key")):
            with self.subTest(tool):
                reason = json.loads(self.run_hook(self.payload(tool, tool_input, cwd)).stdout)[
                    "hookSpecificOutput"]["permissionDecisionReason"]
                for leak in ("verify.py", "=verifier", "COACH_ROLE", "COACH_KIT", "python3"):
                    self.assertNotIn(leak, reason)

    def test_holdout_read_row_carries_the_session(self):
        session = "0b5e7c1a-2f44-4c1b-9d7e-1a2b3c4d5e6f"
        self.run_hook(self.payload("Bash", {"command": f"COACH_ROLE=verifier python3 {VERIFY} holdout"}, "{P}",
                                   session=session), COACH_ROLE="verifier")
        (row,) = self.rows()
        self.assertEqual(row[1:], ["holdout.read", "-", "Bash", session])

    def test_role_env_config(self):
        self.write_config({"role_env": "TRAIL_ROLE"})
        read = self.payload("Read", {"file_path": "{I}/answer-key/holdout/L01.md"})
        self.assertIn("deny", self.run_hook(read, COACH_ROLE="verifier").stdout)
        before = len(self.rows())
        self.assertEqual(self.run_hook(read, TRAIL_ROLE="verifier").stdout, "")
        self.assertEqual(self.new_rules(before), {"holdout.read"})
        bash = self.payload("Bash", {"command": f"TRAIL_ROLE=verifier python3 {VERIFY} holdout"}, "{I}")
        self.assertEqual(self.run_hook(bash, TRAIL_ROLE="verifier").stdout, "")
        self.assertIn("deny", self.run_hook(bash).stdout)  # the role on the command line alone (R34)
        denied = self.run_hook(read).stdout
        self.assertIn("deny", denied)
        self.assertNotIn("TRAIL_ROLE", denied)

    def test_replay_root_config(self):
        mine = os.path.join(self.tmp, "replays")
        read = self.payload("Read", {"file_path": os.path.join(mine, "run-1", "work", "a.md")})
        self.assertEqual(self.run_hook(read).stdout, "")  # not the default replay root
        self.write_config({"replay_root": mine})
        self.assertIn("deny", self.run_hook(read).stdout)
        self.write_config({"replay_root": None})
        self.assertEqual(self.run_hook(self.payload("Read", {"file_path": "/tmp/agent-replay/r/a.md"})).stdout, "")

    def test_padding_after_the_read_cannot_time_it_out(self):
        pads = (" x" * 400000, "\necho a" * 50000)
        for name, command in (("a literal path", "cat {I}/answer-key/holdout/L01.md;"),
                              ("a relative glob", "cd {I}/answer-key && cat h*/L01.md;")):
            for pad in pads:
                with self.subTest(name=name, pad=len(pad)):
                    before = len(self.rows())
                    start = time.monotonic()
                    proc = self.run_hook(self.payload("Bash", {"command": command + " echo" + pad}, "{P}"))
                    self.assertIn("deny", proc.stdout)
                    self.assertLess(time.monotonic() - start, 3)
                    self.assertEqual(self.new_rules(before), {"holdout.deny"})

    def test_holdout_dirs_config(self):
        other = os.path.join(self.tmp, "keys", "hidden")
        os.makedirs(other)
        self.write_config({"holdout_dirs": [other]})
        read = self.payload("Read", {"file_path": os.path.join(other, "L01.md")})
        self.assertIn("deny", self.run_hook(read).stdout)
        default = self.payload("Read", {"file_path": "{I}/answer-key/holdout/L01.md"})
        self.assertEqual(self.run_hook(default).stdout, "")  # holdout_dirs replaces the IMPROVE_HOME default

    def run_without_improve_home(self, stdin):
        env = self.env()
        del env["IMPROVE_HOME"]
        return subprocess.run([sys.executable, "-I", HOOK], input=stdin, capture_output=True, text=True, env=env,
                              timeout=20)

    def test_holdout_control_off_is_logged(self):
        read = self.payload("Read", {"file_path": "{I}/answer-key/holdout/L01.md"})
        self.write_config({"holdout_dirs": []})
        self.assertEqual(self.run_hook(read).stdout, "")
        self.assertEqual([r[1:] for r in self.rows()], [["holdout.off", "-", "Read", "sess-1"]])
        self.write_config({})
        read = self.payload("Read", {"file_path": "{I}/answer-key/holdout/L01.md"}, session="sess-2")
        proc = self.run_without_improve_home(read)  # an app or IDE launch that never saw IMPROVE_HOME
        self.assertEqual((proc.returncode, proc.stdout), (0, ""))
        self.assertEqual([r[1] for r in self.rows()], ["holdout.off", "holdout.off"])

    def test_holdout_off_is_logged_once_per_session(self):
        write = self.payload("Write", {"file_path": "/srv/trail-notes/report_v2.md", "content": "x"})
        for _ in range(3):
            self.run_without_improve_home(write)
        self.assertEqual([r[1] for r in self.rows()], ["holdout.off"] + ["copy.version"] * 3)
        other = self.payload("Read", {"file_path": "/srv/trail-notes/notes.md"}, session="sess-2")
        self.run_without_improve_home(other)
        self.run_without_improve_home(other)
        self.assertEqual([r[4] for r in self.rows() if r[1] == "holdout.off"], ["sess-1", "sess-2"])
        unknown = json.dumps({"tool_name": "Read", "tool_input": {"file_path": "/srv/trail-notes/notes.md"}})
        self.run_without_improve_home(unknown)
        self.run_without_improve_home(unknown)  # no session id: nothing to key on, so every call logs
        self.assertEqual([r[4] for r in self.rows() if r[1] == "holdout.off"], ["sess-1", "sess-2", "-", "-"])

    def test_holdout_off_once_survives_parallel_calls(self):
        guard = load_module()
        cfg = guard.merge_config({"holdout_dirs": []})
        data = {"session_id": "sess-9", "tool_name": "Read", "tool_input": {"file_path": "/srv/x.md"}}
        threads = [threading.Thread(target=guard.guard_call, args=(data, cfg, self.log)) for _ in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual([r[1:] for r in self.rows()], [["holdout.off", "-", "Read", "sess-9"]])

    def test_no_holdout_off_row_while_a_holdout_is_known(self):
        self.run_hook(self.payload("Read", {"file_path": "/srv/trail-notes/notes.md"}))
        self.write_config({"holdout_dirs": [os.path.join(self.tmp, "keys", "hidden")]})
        self.run_without_improve_home(self.payload("Read", {"file_path": "/srv/trail-notes/notes.md"}))
        self.assertEqual(self.rows(), [])


class FailOpenTest(GuardCase):
    BAD_INPUT = [  # (name, stdin)
        ("malformed JSON", "{not json"),
        ("empty input", ""),
        ("a JSON list", "[1, 2]"),
    ]
    BAD_CONFIG = [  # (name, file text)
        ("an unknown key", '{"block_rule": ["copy.bak"]}'),
        ("an unknown rule id", '{"block_rules": ["H9.nope"]}'),
        ("an old numbered rule id", '{"block_rules": ["H2.bak"]}'),
        ("a bad replay_root", '{"replay_root": ""}'),
        ("a replay_root list", '{"replay_root": ["/tmp/agent-replay"]}'),
        ("a bad role_env", '{"role_env": "COACH ROLE"}'),
        ("a wrong type", '{"root_dirs": "~/Desktop"}'),
        ("a bad alarm", '{"alarm_seconds": true}'),
        ("not an object", '"x"'),
        ("broken JSON", "{"),
    ]

    def test_bad_input_fails_open_and_logs(self):
        for name, stdin in self.BAD_INPUT:
            with self.subTest(name):
                before = len(self.rows())
                proc = self.run_hook(stdin)
                self.assertEqual((proc.returncode, proc.stdout), (0, ""))
                self.assertEqual([r[1] for r in self.rows()[before:]], ["guard-error"])

    def test_bad_config_fails_open_and_logs(self):
        read = self.payload("Read", {"file_path": "{I}/answer-key/holdout/L01.md"})
        default_log = os.path.join(self.home, ".cache", "coach-guard.tsv")
        for name, text in self.BAD_CONFIG:
            with self.subTest(name):
                with open(self.config, "w", encoding="utf-8") as fh:
                    fh.write(text)
                before = len(self.rows(default_log))
                proc = self.run_hook(read)
                self.assertEqual((proc.returncode, proc.stdout), (0, ""))  # fails open, even for the holdout
                self.assertEqual([r[1] for r in self.rows(default_log)[before:]], ["guard-error"])

    def test_bad_config_logs_to_its_own_guard_log(self):
        self.write_config({"block_rule": []})
        self.run_hook(self.payload("Read", {"file_path": "{P}/a.md"}, session="s-2"))
        self.assertEqual([r[1:] for r in self.rows()], [["guard-error", "-", "-", "-"]])

    def test_exception_fails_open(self):
        module = load_module()

        def boom(*_args):
            raise RuntimeError("synthetic failure")

        stdin = io.StringIO(self.payload("Read", {"file_path": "{I}/answer-key/holdout/L01.md"}, session="s-9"))
        out = io.StringIO()
        with mock.patch.dict(os.environ, self.env(), clear=True), mock.patch.object(module, "holdout_access", boom), \
                redirect_stdout(out):
            self.assertEqual(module.run_hook(stdin), 0)
        self.assertEqual(out.getvalue(), "")
        self.assertEqual([r[1:] for r in self.rows()], [["guard-error", "-", "Read", "s-9"]])

    def test_holdout_read_is_logged_before_a_later_error(self):
        module = load_module()

        def boom(*_args):
            raise RuntimeError("synthetic failure")

        stdin = io.StringIO(self.payload("Read", {"file_path": "{I}/answer-key/holdout/L01.md"}, session="s-7"))
        with mock.patch.dict(os.environ, self.env(COACH_ROLE="verifier"), clear=True), \
                mock.patch.object(module, "layout_hits", boom), redirect_stdout(io.StringIO()):
            self.assertEqual(module.run_hook(stdin), 0)
        self.assertEqual([r[1] for r in self.rows()], ["holdout.read", "guard-error"])

    def test_timeout_fails_open(self):
        self.write_config({"alarm_seconds": 0.3})
        start = time.monotonic()
        proc = subprocess.Popen([sys.executable, "-I", HOOK], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, env=self.env())
        try:
            code = proc.wait(timeout=10)  # stdin stays open, so only the alarm can end the read
            out = proc.stdout.read()
        finally:
            proc.stdin.close()
            proc.stdout.close()
            proc.stderr.close()
        self.assertEqual((code, out), (0, b""))
        self.assertLess(time.monotonic() - start, 5)
        self.assertEqual([r[1] for r in self.rows()], ["guard-error"])

    def test_arguments_never_turn_the_guard_off(self):
        read = self.payload("Read", {"file_path": "{I}/answer-key/holdout/L01.md"})
        write = self.payload("Write", {"file_path": "/srv/trail-notes/report_v2.md", "content": "x"})
        for args in (("--bogus",), ("extra", "words")):
            with self.subTest(args):
                before = len(self.rows())
                proc = self.run_hook(read, args=args)
                self.assertEqual(proc.returncode, 0)
                self.assertEqual(json.loads(proc.stdout)["hookSpecificOutput"]["permissionDecision"], "deny")
                self.assertTrue(proc.stderr.startswith("layout_guard: ignoring"), proc.stderr)
                self.assertEqual(self.run_hook(write, args=args).returncode, 0)
                self.assertEqual([r[1] for r in self.rows()[before:]], ["holdout.deny", "copy.version"])
        self.assertEqual(self.run_hook("", args=("--bogus",)).returncode, 0)  # bad input: still 0


class LogAndConfigTest(GuardCase):
    def test_log_row_format(self):
        session = "0b5e7c1a-2f44-4c1b-9d7e-1a2b3c4d5e6f"
        self.run_hook(self.payload("Write", {"file_path": "{P}/report_v2.md", "content": "x"}, session=session))
        (row,) = self.rows()
        self.assertEqual(len(row), 5)
        self.assertRegex(row[0], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d[+-]\d{4}$")
        self.assertEqual(row[1:], ["copy.version", "trail-notes", "Write", session])
        with open(self.log, encoding="utf-8") as fh:
            text = fh.read()
        self.assertNotIn("/", text)
        self.assertNotIn("report", text)

    def test_every_row_has_five_columns_and_no_paths(self):
        for name, tool, tool_input, cwd, extra, _deny, _rule in HOLDOUT_CASES[:12]:
            self.run_hook(self.payload(tool, tool_input, cwd), **extra)
        rows = self.rows()
        self.assertTrue(rows)
        self.assertTrue(all(len(r) == 5 for r in rows))
        self.assertFalse(any("/" in cell for r in rows for cell in r))

    def test_project_key(self):
        cases = [  # (name, config, file_path, key)
            ("no project roots: '-'", {"project_roots": []}, "{P}/report_v2.md", "-"),
            ("the first folder is the key, even an NN- folder", {}, "{H}/projects/01-active/trail-notes/report_v2.md",
             "01-active"),
            ("a folder outside the roots never becomes a key", {}, "/Volumes/share/projects/trail-notes/run.bak",
             "-"),
        ]
        for name, extra, path, key in cases:
            with self.subTest(name):
                self.write_config(extra)
                before = len(self.rows())
                self.run_hook(self.payload("Write", {"file_path": path, "content": "x"}))
                self.assertEqual(self.rows()[before][2], key)

    def test_session_id_with_path_characters_is_dropped(self):
        self.run_hook(self.payload("Write", {"file_path": "{P}/report_v2.md"}, session="../etc/x y"))
        self.assertEqual(self.rows()[0][4], "-")

    def test_lint_keys_are_accepted(self):
        self.write_config({"lint_tools": ["Task"], "round_parents": ["review"], "skip_roots": [],
                           "companion_parents": [], "local_roots": ["~"]})
        self.run_hook(self.payload("Write", {"file_path": "{P}/report_v2.md", "content": "x"}))
        self.assertEqual([r[1] for r in self.rows()], ["copy.version"])

    def test_defaults_without_a_config_file(self):
        # a fixed path outside every default tmp root, so where TMPDIR points cannot change the rows
        # (under /tmp/agent-* the copy rules skip the file; elsewhere under /tmp it adds tmp.outside)
        stdin = self.payload("Write", {"file_path": "/srv/trail-notes/report_v2.md", "content": "x"})
        proc = self.run_hook(stdin, COACH_HOOKS_CONFIG="")
        self.assertEqual(proc.returncode, 0)
        rows = self.rows(os.path.join(self.home, ".cache", "coach-guard.tsv"))
        self.assertEqual([r[1:3] for r in rows], [["copy.version", "-"]])


class RegisteredCommandTest(GuardCase):
    """The guard's command string from settings-example.json, run by /bin/sh as Claude Code runs it."""

    def setUp(self):
        super().setUp()
        self.kit = os.path.join(self.tmp, "my kit")  # a clone path with a space
        os.symlink(ROOT, self.kit)
        self.python = fake_python(os.path.join(self.tmp, "bin"), f"exec {shlex.quote(sys.executable)} \"$@\"")
        self.read = self.payload("Read", {"file_path": "{I}/answer-key/holdout/L01.md"})

    def command(self, kit=None, improve=None):
        text = registered_command("layout_guard")
        self.assertEqual((text.count(KIT_PLACEHOLDER), text.count(IMPROVE_PLACEHOLDER)), (1, 1), text)
        return text.replace(KIT_PLACEHOLDER, kit or self.kit).replace(IMPROVE_PLACEHOLDER, improve or self.improve)

    def run_command(self, stdin, kit=None, path=None, improve=None, **extra):
        env = self.env(PATH=path or self.python, **extra)
        if "IMPROVE_HOME" not in extra:
            del env["IMPROVE_HOME"]  # an app or IDE launch: only the command's default reaches the guard
        return subprocess.run(["/bin/sh", "-c", self.command(kit, improve)], input=stdin, capture_output=True,
                              text=True, env=env, timeout=20)

    def test_a_home_variable_path_expands_and_guards(self):
        os.symlink(ROOT, os.path.join(self.home, "coach-loop"))  # the clone, under the scratch HOME
        proc = self.run_command(self.read, kit="$HOME/coach-loop", improve="$HOME/improve")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertEqual([r[1] for r in self.rows()], ["holdout.deny"])

    def test_a_path_that_is_not_absolute_is_reported_off(self):
        os.symlink(ROOT, os.path.join(self.home, "coach-loop"))
        for kit in ("~/coach-loop", "not-here/coach-loop"):  # ~ stays literal inside double quotes
            with self.subTest(kit):
                proc = self.run_command(self.read, kit=kit)
                self.assertEqual((proc.returncode, proc.stdout), (1, ""))  # a non-blocking error, never the block
                self.assertIn("coach-loop hook is off", proc.stderr)
                self.assertIn("not an absolute path", proc.stderr)
        self.assertEqual(self.rows(), [])

    def test_a_clone_path_with_a_space_still_guards(self):
        proc = self.run_command(self.read)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertEqual([r[1] for r in self.rows()], ["holdout.deny"])

    def test_improve_home_from_the_environment_wins_over_the_default(self):
        other = os.path.join(self.tmp, "other improve")
        os.makedirs(os.path.join(other, "answer-key", "holdout"))
        proc = self.run_command(self.read, IMPROVE_HOME=other)
        self.assertEqual((proc.returncode, proc.stdout), (0, ""))
        self.assertEqual(self.rows(), [])

    def test_a_missing_hook_file_allows_quietly(self):
        proc = self.run_command(self.read, kit=os.path.join(self.tmp, "gone kit"))
        self.assertEqual((proc.returncode, proc.stdout, proc.stderr), (0, "", ""))

    def test_a_crash_is_a_non_blocking_error_never_the_block_code(self):
        broken = os.path.join(self.tmp, "broken kit")
        os.makedirs(os.path.join(broken, "hooks"))
        with open(os.path.join(broken, "hooks", "layout_guard.py"), "w", encoding="utf-8") as fh:
            fh.write("def broken(:\n")
        proc = self.run_command(self.read, kit=broken)
        self.assertEqual((proc.returncode, proc.stdout), (1, ""))
        self.assertIn("SyntaxError", proc.stderr)  # shown in the session as a hook error
        cases = [("python3 exits 1", "exit 1", 1), ("python3 exits 2, the block code", "exit 2", 1),
                 ("python3 is killed", "kill -9 $$", 137)]
        for number, (name, body, code) in enumerate(cases):
            with self.subTest(name):
                path = fake_python(os.path.join(self.tmp, f"bin-{number}"), body)
                self.assertEqual(self.run_command(self.read, path=path).returncode, code)
        empty = os.path.join(self.tmp, "no-python")
        os.makedirs(empty)
        self.assertEqual(self.run_command(self.read, path=empty).returncode, 127)  # no python3 on PATH


if __name__ == "__main__":
    unittest.main()
