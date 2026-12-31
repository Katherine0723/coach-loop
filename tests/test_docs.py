"""Tests that the docs agree with the code: links resolve, and each documented interface (config keys,
fixed lists, score lines, exit codes, login and replay behavior) matches what the scripts do.

Each test pins one place where the docs once drifted from the code.
"""
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _homeguard  # noqa: E402,F401  (first: a temp HOME only, and the home watched)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
sys.dont_write_bytecode = True
sys.path.insert(0, SCRIPTS)

import _common  # noqa: E402
import promote  # noqa: E402
import publish_edits  # noqa: E402
import replay_cases  # noqa: E402

DOC_DIRS = ("docs", "skills", "templates")
FENCE = re.compile(r"^```.*?^```", re.M | re.S)
INLINE_CODE = re.compile(r"`[^`\n]*`")
LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")
HEADING = re.compile(r"^#{1,6} +(.+?) *#*$", re.M)
CLEAR_ENV = ("IMPROVE_HOME", "COACH_ROLE", "COACH_TODAY", "COACH_HOLDING", "REPLAY_MODEL", "COACH_HOOKS_CONFIG")


def read(rel, root=ROOT):
    with open(os.path.join(root, rel), encoding="utf-8") as fh:
        return fh.read()


def doc_files():
    """README.md and every Markdown file under docs/, skills/ and templates/, relative to the repo."""
    found = ["README.md"]
    for top in DOC_DIRS:
        for folder, _, names in os.walk(os.path.join(ROOT, top)):
            found += [os.path.relpath(os.path.join(folder, n), ROOT) for n in names if n.endswith(".md")]
    return sorted(found)


def slug(heading):
    """GitHub's anchor for a heading: lower case, punctuation dropped, spaces as hyphens."""
    text = heading.replace("`", "").strip().lower()
    return re.sub(r"[^\w\- ]", "", text).replace(" ", "-")


def anchors(rel, root=ROOT):
    seen, out = {}, set()
    for heading in HEADING.findall(FENCE.sub("", read(rel, root))):
        base = slug(heading)
        count = seen.get(base, 0)
        seen[base] = count + 1
        out.add(base if count == 0 else f"{base}-{count}")
    return out


def section(text, heading):
    """The text under a heading line, up to the next heading of the same or a higher level."""
    level = len(heading) - len(heading.lstrip("#"))
    start = text.index(heading + "\n") + len(heading) + 1
    stop = re.search(r"^#{1,%d} " % level, text[start:], re.M)
    return text[start:start + stop.start()] if stop else text[start:]


def bad_links(rel, root=ROOT):
    """The relative links in one Markdown file that name no file, or no heading of the file they name."""
    bad = []
    for url in LINK.findall(INLINE_CODE.sub("", FENCE.sub("", read(rel, root)))):
        if re.match(r"[a-z][a-z0-9+.-]*:", url):
            continue
        path, _, frag = url.partition("#")
        target = os.path.normpath(os.path.join(os.path.dirname(rel), path)) if path else rel
        full = os.path.join(root, target)
        if not os.path.exists(full):
            bad.append(f"{rel}: {url} (no such file)")
        elif frag and target.endswith(".md") and frag not in anchors(target, root):
            bad.append(f"{rel}: {url} (no such heading)")
    return bad


class LinkTests(unittest.TestCase):
    def test_relative_links_and_anchors_resolve(self):
        self.assertEqual([bad for rel in doc_files() for bad in bad_links(rel)], [])


QUICKSTART = "## Your first real loop (about an hour)"
PLACEHOLDER_NOTE = publish_edits.NOTE
PUBLISH_DATE = "2026-03-02"


class ReadmeTests(unittest.TestCase):
    """Checks on README.md, and on the CHANGELOG heading publishing dates. PublishEditTests runs
    each of them on a published copy too, by setting `root` to the copy."""
    root = ROOT

    def setUp(self):
        self.text = read("README.md", self.root)

    def test_readme_links_resolve(self):
        self.assertEqual(bad_links("README.md", self.root), [])

    def test_readme_says_how_to_use_it_with_your_agent(self):
        steps = section(self.text, QUICKSTART)
        for word in ("templates/house-rules.md", "`AGENTS.md` or `CLAUDE.md`", "plain words", "`loop-coach`",
                     "`COACH_ROLE=verifier`", "weekly coach report", "find_corrections.py",
                     "promote.py\" --level 2 --approved <ref>", "`$IMPROVE_HOME/correction-phrases.tsv`"):
            self.assertIn(word, steps)
        # the 5-minute offline demo comes first, then the first real loop, with honest times in both headings
        self.assertLess(self.text.index("## Try it in 5 minutes, offline"), self.text.index(QUICKSTART))
        self.assertNotIn("about 5 minutes)", self.text)
        # publishing fills in OWNER and deletes the note that explains it, in the same step
        if "OWNER/" in self.text:
            self.assertIn("`OWNER` in this README and the guides " + PLACEHOLDER_NOTE, self.text)
        else:
            self.assertNotIn(PLACEHOLDER_NOTE, self.text)
        self.assertIn("the two `chmod` lines", self.text)

    def test_quickstart_states_python_and_bash_before_the_commands(self):
        before = self.text[:self.text.index(QUICKSTART)]  # the who-this-is-for box, above the first real loop
        for word in ("Python 3.9 or newer", "bash", "macOS or Linux", "WSL2", "Who this is for", "Not for",
                     "Teams and fleets"):
            self.assertIn(word, before)

    def test_add_draws_its_own_seed_and_the_sources_are_moved(self):
        add = self.text.index('answer_key.py" add L01.md L02.md L03.md\n')
        self.assertGreater(self.text.index("mv L01.md L02.md L03.md "), add)
        docs = [("README.md", self.text)] + [(rel, t) for rel, t in text_files(self.root) if rel.startswith(DOC_DIRS)]
        self.assertEqual([rel for rel, t in docs if "SPLIT_SEED" in t], [])

    def test_honest_limits_name_coach_test(self):
        self.assertIn("COACH_TEST=1", section(self.text, "## Honest limits"))

    def test_the_release_heading_says_unreleased_only_before_publishing(self):
        version = json.loads(read(".claude-plugin/plugin.json", self.root))["version"]
        heading = re.findall(r"^## \[" + re.escape(version) + r"\] - (.*)$", read("CHANGELOG.md", self.root), re.M)
        self.assertEqual(len(heading), 1, heading)
        # publish_edits.py writes the date in the same step that fills in OWNER
        if "OWNER/" in self.text and heading[0] == "unreleased":
            return
        self.assertRegex(heading[0], r"^\d{4}-\d{2}-\d{2}$")
        self.assertIsNotNone(datetime.datetime.strptime(heading[0], "%Y-%m-%d"))


class LoginAndReplayTests(unittest.TestCase):
    def test_claude_login_wording_matches_the_own_config_dir(self):
        self.assertTrue('CLAUDE_CONFIG_DIR=os.path.join(box.run, "claude")' in read("scripts/replay.py"))
        for rel in ("docs/autonomy-levels.md", "docs/configuration.md", "docs/protocol.md"):
            self.assertTrue("may not carry over" in read(rel), rel)
        for rel in doc_files() + ["scripts/replay.py"]:
            self.assertIsNone(re.search(r"saved login works|so its login works", read(rel)), rel)

    def test_kept_run_folders_say_they_hold_case_text_and_how_to_remove_them(self):
        self.assertTrue("chmod -R u+w" in read("scripts/replay.py"))
        protocol = read("docs/protocol.md")
        self.assertTrue("holds case text" in protocol)
        self.assertTrue("chmod -R u+w <folder> && rm -rf <folder>" in protocol)
        self.assertTrue("holds case text" in read("docs/autonomy-levels.md"))

    def test_replay_model_is_documented_as_the_model_that_ran(self):
        for rel in ("docs/configuration.md", "docs/protocol.md"):
            self.assertTrue("model_requested" in read(rel), rel)
            self.assertTrue("full id" in read(rel), rel)

    def test_every_lang_code_is_documented(self):
        row = next(line for line in read("docs/protocol.md").splitlines() if line.startswith("| `lang` |"))
        for code in replay_cases.LANGS:
            self.assertTrue(f"`{code}`" in row, code)


class GateDocTests(unittest.TestCase):
    def test_every_config_key_is_in_the_reference_and_the_default_block_is_the_template(self):
        text = read("docs/configuration.md")
        for key in _common.DEFAULTS:
            self.assertTrue(f"| `{key}` |" in text, key)
        block = re.search(r"The default file, written compactly:\n\n```json\n(.*?)\n```", text, re.S).group(1)
        self.assertEqual(json.loads(block), json.loads(read("templates/config.json")))

    def test_fixed_never_level3_list_is_documented(self):
        text = read("docs/configuration.md")
        for pattern in promote.LEVEL3_NEVER:
            name = pattern[2:] if pattern.startswith("*/") else pattern
            self.assertTrue(name in text, pattern)

    def test_score_file_example_has_key_sha256(self):
        self.assertTrue('f"key_sha256: {c.key_sha256(home)}"' in read("scripts/verify.py"))
        self.assertTrue("key_sha256: <sha256 of the answer key>" in read("docs/protocol.md"))

    def test_safety_does_not_call_the_test_label_closed(self):
        text = read("docs/safety.md")
        row = next(line for line in text.splitlines() if line.startswith("| Test variables |"))
        self.assertNotIn("| Closed |", row)
        self.assertIn("COACH_TEST=1", section(text, "## Honest limits"))

    def test_manifest_columns_are_described_not_copied_as_prose(self):
        fields = _common.MANIFEST_HEADER.strip().split("\t")
        prose = ", ".join(fields).lower()
        for rel in doc_files():
            text = read(rel).lower()
            self.assertFalse(prose in text, rel)
            self.assertFalse("| " + " | ".join(fields) + " |" in text, rel)


class ExitCodeDocTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = os.path.realpath(tmp.name)
        self.env = {k: v for k, v in os.environ.items() if k not in CLEAR_ENV}
        self.env.update(HOME=self.root, COACH_TEST="1", PYTHONDONTWRITEBYTECODE="1")

    def test_lint_check_error_exit_is_documented(self):
        lint = os.path.join(ROOT, "hooks", "workflow_lint.py")
        result = subprocess.run([sys.executable, lint, "--check", os.path.join(self.root, "missing.sh")],
                                capture_output=True, text=True, env=self.env, stdin=subprocess.DEVNULL)
        self.assertEqual(result.returncode, 3, result.stderr)
        self.assertTrue("1 on a hit and 3 on an error" in read("docs/protocol.md"))

    def test_template_refusals_name_the_path_as_the_add_doc_says(self):
        home = os.path.join(self.root, "improve")
        for split in ("train", "holdout"):
            os.makedirs(os.path.join(home, "answer-key", split))
        with open(os.path.join(home, "config.json"), "w", encoding="utf-8") as fh:
            fh.write("{}")
        copy = os.path.join(self.root, "L21.md")
        shutil.copy(os.path.join(ROOT, "templates", "answer-key-case.md"), copy)
        result = subprocess.run([sys.executable, os.path.join(SCRIPTS, "answer_key.py"), "--home", home,
                                 "add", copy], capture_output=True, text=True, env=self.env)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn(copy, result.stderr)
        bullet = next(line for line in read("docs/protocol.md").splitlines()
                      if line.startswith("- `add` refuses the whole batch"))
        clash, _, other = bullet.partition("The other refusals")
        self.assertIn("never an id", clash)
        self.assertNotIn("template", clash)
        self.assertIn("file path", other)
        self.assertIn("template", other)


def load_hook(name):
    """Import a hook module by path (its main() only runs as a script)."""
    import importlib.util
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, "hooks", name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def bullet(text, rule_id):
    return next(line for line in text.splitlines() if line.startswith(f"- **{rule_id}**"))


class TemplateDefaultTests(unittest.TestCase):
    def test_layout_template_does_not_claim_a_default_owner(self):
        self.assertEqual(_common.DEFAULTS["owners"], [])
        text = read("templates/layout-rules.md")
        self.assertNotIn("By default the files agent owns", text)
        self.assertIn("If another agent owns this file, add", text)

    def test_cited_rule_ids_exist(self):
        cite = re.compile(r"(house-rules|layout-rules)\.md`? \(([A-Z]+\d+)\)")
        shipped = {stem: set(re.findall(r"^- \*\*([A-Z]+\d+)\*\*", read(f"templates/{stem}.md"), re.M))
                   for stem in ("house-rules", "layout-rules")}
        for rel in doc_files():
            text = read(rel)
            defined = set(re.findall(r"\*\*([A-Z]+\d+)\*\*", text))
            for stem, rule in cite.findall(text):
                self.assertTrue(rule in shipped[stem] or rule in defined, f"{rel} cites {stem}.md ({rule})")

    def test_layout_l2_folder_is_exempt_from_the_copy_rules(self):
        text = read("templates/layout-rules.md")
        folder = re.search(r"to the project's `([^`]+)/`", bullet(text, "L2")).group(1)
        for hook in ("layout_guard", "workflow_lint"):
            self.assertIn(f"/{folder}/", load_hook(hook).DEFAULTS["name_ok_parts"], hook)
        self.assertIn("holding folder", bullet(text, "L2"))
        self.assertIn(f"`{folder}/`", bullet(text, "L6"))
        self.assertNotIn("archive/", read("templates/answer-key-case.md"))

    def test_replay_case_template_says_repeat_runs_per_side(self):
        import replay
        text = read("templates/replay-case.md")
        self.assertNotIn("twice", text)
        self.assertIn(f"replay.repeat times ({replay.DEFAULT_REPEAT} by default) on each side", text)
        self.assertIn("majority", text)


class LimitAndLedgerDocTests(unittest.TestCase):
    def test_skill_text_limits_are_not_called_code(self):
        text = read("docs/configuration.md")
        line = next(x for x in text.splitlines() if "10 drafts per target" in x)
        code_part, _, skill_part = line.partition("coach skill's text")
        self.assertNotIn("10 drafts", code_part)
        self.assertNotIn("approval questions", code_part)
        self.assertIn("10 drafts", skill_part)
        self.assertIn("3 approval questions", skill_part)
        skill = read("skills/loop-coach/SKILL.md")
        self.assertIn("Up to 10 drafts", skill)
        self.assertIn("At most 3 approval questions", skill)
        for word in ("MAX_DRAFTS", "MAX_QUESTIONS"):
            for name in os.listdir(SCRIPTS):
                if name.endswith(".py"):
                    self.assertNotIn(word, read(os.path.join("scripts", name)), name)

    def test_the_ledger_only_grows_and_the_coach_never_writes_it(self):
        text = read("docs/protocol.md")
        line = next(x for x in text.splitlines() if x.startswith("- The revert appends its own ledger row"))
        self.assertIn("never rewritten", line)
        self.assertIn("`chain`", text)
        skill = read("skills/loop-coach/SKILL.md")
        self.assertIn("You never write the ledger", skill)
        self.assertIn("promote.py\" --due --apply", skill)
        self.assertNotIn("result` cell", skill)

    def test_every_replay_key_is_documented_and_every_documented_key_is_real(self):
        text = read("docs/configuration.md")
        table = section(text, "### replay")
        documented = set(re.findall(r"^\| `(\w+)` \|", table, re.M))
        self.assertEqual(documented, set(_common.DEFAULTS["replay"]))
        self.assertEqual(_common.DEFAULTS["replay"]["pass_env"], [])


class NoKnowledgeAgentTests(unittest.TestCase):
    FALLBACK = re.compile(r"[Ii]f (?:you have|there is) (?:a |no )?knowledge agent|[Ii]f a knowledge agent|"
                          r"[Ww]ith(?:out)? (?:a|no) knowledge agent|[Ww]hen there is no knowledge agent|"
                          r"[Ww]ithout one|[Ii]f (?:you have|there is) (?:one|none)|if you have none")

    def test_every_knowledge_agent_step_has_a_fallback(self):
        for rel in ("skills/safe-move/SKILL.md", "skills/loop-builder/SKILL.md"):
            for line in read(rel).splitlines():
                if "knowledge agent" in line and not line.startswith("#"):
                    self.assertRegex(line, self.FALLBACK, f"{rel}: {line[:60]}")


class RenamedTermTests(unittest.TestCase):
    """Role, message and signal names were renamed once; the old ones must not come back."""
    OLD = re.compile(r"(?i:\b(?:context|structure|domain) agents?\b|\bmoved paths\b|\blayout finding\b|"
                     r"\bstructure (?:numbers|finding)\b|\blesson applied\b)|\bkind: [A-J]\b")

    def test_old_names_are_gone(self):
        files = doc_files() + ["AGENTS.md"]
        for top in DOC_DIRS:
            for folder, _, names in os.walk(os.path.join(ROOT, top)):
                files += [os.path.relpath(os.path.join(folder, n), ROOT) for n in names if n.endswith(".json")]
        for rel in files:
            for number, line in enumerate(read(rel).splitlines(), 1):
                self.assertIsNone(self.OLD.search(line), f"{rel}:{number}")


class GateChangeDocTests(unittest.TestCase):
    def test_new_file_of_any_kind_is_a_question(self):
        row = next(x for x in read("docs/autonomy-levels.md").splitlines() if x.startswith("| new file or skill shape |"))
        self.assertIn("any file, not only a `SKILL.md`", row)
        self.assertIn("Not a new file (any target", read("skills/loop-coach/SKILL.md"))
        self.assertIn("A new file of any kind is always a question.", read("skills/loop-coach/references/candidate-format.md"))
        self.assertNotIn("a new skill,", read("README.md"))

    def test_read_only_and_vol_refusals_are_listed_at_every_level(self):
        readme = section(read("docs/safety.md"), "## What promote.py never writes")
        coach = read("skills/loop-coach/SKILL.md")
        gate1 = next(x for x in read("docs/protocol.md").splitlines() if x.startswith("| 1 | control surface"))
        for text in (readme, coach, gate1):
            self.assertIn("read-only", text)
            self.assertIn("`/.vol/`", text)

    def test_domain_match_has_no_folder_rule_and_init_locks_the_key(self):
        text = read("docs/configuration.md")
        self.assertIn("A `domains[].match` pattern matches the path itself only", text)
        self.assertIn("`init.py` locks", text)
        self.assertIn("locks the `read_only` paths", section(read("docs/protocol.md"), "## Step 0: set up the improve home"))



class PublishRoundDocTests(unittest.TestCase):
    """The docs half of the publish review: hook commands, the first week with your own agent,
    install routes, the security channel, replay pooling and the revert and home gates."""

    def test_hook_commands_in_safety_are_the_settings_example(self):
        with open(os.path.join(ROOT, "hooks", "settings-example.json"), encoding="utf-8") as fh:
            groups = json.load(fh)["hooks"]["PreToolUse"]
        commands = [h["command"] for g in groups for h in g["hooks"]]
        safety = read("docs/safety.md")
        guard = next(cmd for cmd in commands if "layout_guard.py" in cmd)
        for cmd in commands:
            self.assertIn(cmd, safety)
            self.assertIn('f="/path/to/coach-loop/hooks/', cmd)  # double quotes: a space is safe, $HOME expands
            self.assertIn("is not an absolute path", cmd)  # a ~ path says it is off instead of passing
        self.assertFalse(guard.endswith("; exit 0"))
        self.assertIn('IMPROVE_HOME="${IMPROVE_HOME:-', guard)
        hooks = section(read("docs/safety.md"), "## Hooks (opt-in)")
        for text in (safety, hooks, read("docs/configuration.md")):
            self.assertIn("`holdout.off`", text)
        self.assertIn("non-blocking", hooks)

    def test_install_guides_copy_the_skills(self):
        for rel in ("docs/adopt/solo-developer.md", "docs/adopt/research-lab.md", "docs/adopt/team.md"):
            day1 = section(read(rel), "## Day 1: install")
            self.assertIn("install_skills.py", day1, rel)
        solo = section(read("docs/adopt/solo-developer.md"), "## Day 1: install")
        self.assertIn("only if you never promote", solo)
        writer = read("docs/adopt/writer-creator.md")
        self.assertNotIn("Taste areas stay approvals whatever the level", writer)
        self.assertIn("`--taste mechanical` can go in at level 3", writer)

    def test_security_reports_go_through_private_vulnerability_reporting(self):
        security, conduct = read("SECURITY.md"), read("CODE_OF_CONDUCT.md")
        for text in (security, conduct):
            self.assertNotIn("repository profile", text)
            self.assertIn("private vulnerability reporting", text)
        self.assertRegex(security, r"gh api -X PUT repos/[^/\s]+/coach-loop/private-vulnerability-reporting")
        self.assertIn("/security/advisories/new", read(".github/ISSUE_TEMPLATE/config.yml"))
        self.assertIn("Contributions are licensed under the MIT License", read("CONTRIBUTING.md"))

    def test_replay_floor_and_pooling_are_documented(self):
        import verify
        floor = f"at least {_common.LEVEL3_MIN_RUNS} pooled runs"
        repeat = next(x for x in read("docs/configuration.md").splitlines() if x.startswith("| `repeat` |"))
        self.assertIn(floor, repeat)
        self.assertIn(f"refuses `--repeat` below {_common.LEVEL3_MIN_RUNS}", repeat)
        for rel in ("docs/autonomy-levels.md", "skills/loop-verifier/SKILL.md",
                    "skills/loop-verifier/references/scoring.md", "docs/protocol.md", "docs/safety.md"):
            self.assertIn("pool", read(rel), rel)
        for rel in ("skills/loop-verifier/SKILL.md", "skills/loop-verifier/references/scoring.md"):
            self.assertNotIn("below `replay.repeat`", read(rel), rel)
            self.assertIn(f"refuses `--repeat` below {_common.LEVEL3_MIN_RUNS}", read(rel), rel)
        score = section(read("docs/protocol.md"), "## Step 4: score the candidate")
        for key in verify.NOISY_FIELDS:
            self.assertIn(f"replay_{key}: ", score, key)

    def test_revert_and_home_gates_are_documented(self):
        cell = promote.version_cell("x", "<stamp>", "<sha>")[len("x "):]
        protocol = read("docs/protocol.md")
        self.assertIn(cell, protocol)
        self.assertNotIn("a revert can itself be reverted", protocol)
        levels = section(read("docs/autonomy-levels.md"), "## The four levels")
        self.assertIn("ledger row that a promotion wrote", levels)
        self.assertIn("protected section", levels)
        for rel in ("docs/safety.md", "docs/protocol.md"):
            text = read(rel)
            self.assertNotIn("`LEVEL` with `ledger.md` or `config.json`", text, rel)  # LEVEL may be missing
            for marker in ("`answer-key/`",) + tuple(f"`{name}`" for name in promote.HOME_MARKERS):
                self.assertIn(marker, text, rel)
        self.assertEqual(promote.HOME_MARKERS, ("LEVEL", "ledger.md", "config.json"))

    def test_lang_codes_are_listed_alphabetically(self):
        row = next(line for line in read("docs/protocol.md").splitlines() if line.startswith("| `lang` |"))
        listed = re.search(r"\(([^)]*)\)", row).group(1)
        codes = re.findall(r"`([a-z]{2})`", listed)
        self.assertEqual(codes, sorted(codes))
        self.assertEqual(sorted(codes), sorted(replay_cases.LANGS))
        self.assertIn('"root_dirs": ["~/projects", "~/code"]', read("docs/configuration.md"))


def text_files(root):
    """(path relative to root, text) for every UTF-8 file under root, outside .git and caches."""
    for folder, dirs, names in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in (".git", "__pycache__"))
        for name in sorted(names):
            full = os.path.join(folder, name)
            if os.path.islink(full) or not os.path.isfile(full):
                continue
            try:
                with open(full, encoding="utf-8") as fh:
                    text = fh.read()
            except UnicodeDecodeError:  # a binary file is not text, and publishing never edits one
                continue
            yield os.path.relpath(full, root), text


def outside_tests(rel):
    return rel.split(os.sep)[0] != "tests"


def publish_copy(dest):
    """Copy the repo's text files to dest and make the publish edits there with publish_edits.py,
    the same command a release build runs. Returns what it printed."""
    for rel, text in text_files(ROOT):
        os.makedirs(os.path.join(dest, os.path.dirname(rel)), exist_ok=True)
        with open(os.path.join(dest, rel), "w", encoding="utf-8") as fh:
            fh.write(text)
    done = subprocess.run([sys.executable, os.path.join(SCRIPTS, "publish_edits.py"), "--owner", "Example-Org",
                           "--date", PUBLISH_DATE, dest], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    return done.stdout


def run_publish_edits(*args):
    return subprocess.run([sys.executable, os.path.join(SCRIPTS, "publish_edits.py"), *args],
                          capture_output=True, text=True)


class PublishEditTests(unittest.TestCase):
    def test_the_publish_edits_leave_no_owner_and_the_readme_checks_pass(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        copy = os.path.realpath(tmp.name)
        out = publish_copy(copy)
        self.assertRegex(out, r"(?m)^changed \d+ files, \d+ lines$")
        self.assertEqual([rel for rel, text in text_files(copy) if outside_tests(rel) and "OWNER/" in text], [])
        # the release checklist's own check reads the same before and after the rewrite (verify round)
        check = "Check that no placeholder owner (the word `OWNER` followed by a slash) is left outside `tests/`."
        self.assertIn(check, read("CONTRIBUTING.md"))
        self.assertIn(check, read("CONTRIBUTING.md", copy))
        readme = read("README.md", copy)
        self.assertNotIn(PLACEHOLDER_NOTE, readme)
        self.assertNotIn("\n\n\n", readme)
        version = json.loads(read(".claude-plugin/plugin.json", copy))["version"]
        self.assertIn(f"\n## [{version}] - {PUBLISH_DATE}\n", read("CHANGELOG.md", copy))
        # Example-Org in the dev repo; in a copy that is already published, the real owner
        self.assertRegex(readme, r"https://github\.com/(?!OWNER/)" + publish_edits.LOGIN + "/coach-loop")
        for name in unittest.defaultTestLoader.getTestCaseNames(ReadmeTests):
            with self.subTest(check=name):
                check = ReadmeTests(name)
                check.root = copy
                check.setUp()
                getattr(check, name)()


    def test_only_github_logins_and_real_dates_are_accepted(self):
        url = r"https://github\.com/" + publish_edits.LOGIN + "/coach-loop"
        for login in ("a", "Example-Org", "a1-b2-c3", "x" * 39):
            self.assertIsNotNone(re.fullmatch(publish_edits.LOGIN, login), login)
            self.assertRegex(f"https://github.com/{login}/coach-loop", url)
        for login in ("-x", "x-", "x--y", "x" * 40, "", "x_y", "x.y"):
            self.assertIsNone(re.fullmatch(publish_edits.LOGIN, login), login)
            self.assertNotRegex(f"https://github.com/{login}/coach-loop", url)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        missing = os.path.join(tmp.name, "missing")
        for login, date, root in (("-x", PUBLISH_DATE, tmp.name), ("x" * 40, PUBLISH_DATE, tmp.name),
                                  ("a", "2026-02-30", tmp.name), ("a", "2026-3-2", tmp.name),
                                  ("a", PUBLISH_DATE, missing)):
            with self.subTest(login=login, date=date, root=root):
                self.assertEqual(run_publish_edits("--owner", login, "--date", date, root).returncode, 2)

    def test_a_tree_without_the_release_heading_is_left_as_it_was(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        files = {"README.md": "# x\n\nhttps://github.com/OWNER/coach-loop\n", "CHANGELOG.md": "# Changelog\n",
                 os.path.join(".claude-plugin", "plugin.json"): '{"version": "0.1.0"}\n'}
        for rel, text in files.items():
            os.makedirs(os.path.join(tmp.name, os.path.dirname(rel)), exist_ok=True)
            with open(os.path.join(tmp.name, rel), "w", encoding="utf-8") as fh:
                fh.write(text)
        done = run_publish_edits("--owner", "a", "--date", PUBLISH_DATE, tmp.name)
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertIn("nothing written", done.stderr)
        for rel, text in files.items():
            self.assertEqual(read(rel, tmp.name), text, rel)

    def test_the_note_goes_with_one_blank_line_and_paragraphs_stay_apart(self):
        note = f"   `OWNER` {PLACEHOLDER_NOTE}.\n"
        self.assertEqual(publish_edits.drop_note(f"a\n\n{note}\nb\n"), ("a\n\nb\n", 2))
        self.assertEqual(publish_edits.drop_note(f"a\n{note}\nb\n"), ("a\n\nb\n", 1))
        self.assertEqual(publish_edits.drop_note("a\n\nb\n"), ("a\n\nb\n", 0))


class HoldoutHonestyTests(unittest.TestCase):
    """A coach that drafted a lesson knows its topic and ids and can read train/, so it can tell
    which of its drafts went to the holdout. The docs say so and claim no more."""
    OVERSTATED = re.compile(r"not which side it landed on|hides cases and checks, not topics|"
                            r"anyone who knows the ids can")

    def test_docs_say_what_the_holdout_hides_for_coach_drafted_lessons(self):
        for rel in ("README.md", "docs/protocol.md", "docs/safety.md", "docs/autonomy-levels.md",
                    "docs/learning-from-corrections.md"):
            self.assertIsNone(self.OVERSTATED.search(read(rel)), rel)
        for rel in ("docs/protocol.md", "docs/safety.md", "docs/autonomy-levels.md"):
            self.assertIn("missing from `train/`", read(rel), rel)
        adding = section(read("docs/protocol.md"), "### Adding lessons: split by lesson")
        for words in ("never reads holdout files", "denies and logs", "only if you edit",
                      "you or another agent wrote", "Write or rewrite some lessons yourself"):
            self.assertIn(words, adding)


class PhraseFileDocTests(unittest.TestCase):
    def test_the_phrase_file_is_documented_where_the_code_reads_it(self):
        self.assertTrue(os.path.isfile(os.path.join(ROOT, "templates", "correction-phrases.tsv")))
        self.assertIn('"correction-phrases.tsv"', read("scripts/init.py"))
        self.assertIn('"correction-phrases.tsv"', read("scripts/find_corrections.py"))
        for rel in ("docs/learning-from-corrections.md", "docs/configuration.md"):
            text = read(rel)
            for words in ("`$IMPROVE_HOME/correction-phrases.tsv`", "templates/correction-phrases.tsv",
                          "`init.py`", "add your own"):
                self.assertIn(words, text, rel)
        self.assertIn("`<ide_selection>`", read("docs/learning-from-corrections.md"))


class LinkedControlFileDocTests(unittest.TestCase):
    def test_the_home_control_files_must_be_regular_files(self):
        for rel in ("docs/safety.md", "docs/configuration.md"):
            text = read(rel)
            self.assertIn("`LEVEL`, `config.json` and `ledger.md` must be regular files", text, rel)
            self.assertIn("through a link inside the home", text, rel)


class CiPinTests(unittest.TestCase):
    def test_actions_are_pinned_by_commit_and_there_is_no_dependabot(self):
        uses = re.findall(r"^\s*- uses: (\S+)(.*)$", read(".github/workflows/ci.yml"), re.M)
        self.assertTrue(uses)
        pins = {}
        for ref, comment in uses:
            self.assertRegex(ref, r"^[\w.-]+/[\w.-]+@[0-9a-f]{40}$")
            self.assertRegex(comment, r"^ # v\d+\.\d+\.\d+$", ref)
            pins.setdefault(ref.split("@")[0], set()).add((ref, comment))
        self.assertEqual({name: len(seen) for name, seen in pins.items()}, {name: 1 for name in pins})
        self.assertFalse(os.path.exists(os.path.join(ROOT, ".github", "dependabot.yml")))


# A tripwire, not a proof: the common write calls written on one line (a file opened to write, a
# folder made or removed, a file moved, removed or chmodded, a temp file, a subprocess, the kit's file
# helpers), counted per file. A change here means a write was added or removed: check docs/safety.md "Where
# the kit writes" and then update the count. Other forms (a call over two lines, a mode passed by
# keyword, pathlib, the kit's other writing functions) are not counted.
WRITE_CALL = re.compile(
    r"\bopen\(.*,\s*[\"'][wax]b?\+?[\"']|os\.open\(.*O_(?:WRONLY|RDWR|CREAT|APPEND)|\bwrite_text\(|\bwrite_bytes\(|"
    r"\bstage_bytes\(|\bcommit_staged\(|\bmake_dirs\(|os\.makedirs\(|os\.mkdir\(|mkdtemp\(|mkstemp\(|os\.rename\(|"
    r"os\.replace\(|os\.link\(|os\.symlink\(|shutil\.(?!which)\w+\(|os\.chmod\(|os\.remove\(|os\.unlink\(|os\.rmdir\(|"
    r"\bmove_file\(|\bremove_file\(|subprocess\.(?:run|Popen|call|check_call|check_output)\(")
WRITE_CALLS = {
    "scripts/_common.py": 23, "scripts/answer_key.py": 13, "scripts/holding.py": 2, "scripts/init.py": 7,
    "scripts/install_skills.py": 10, "scripts/privacy_scan.py": 2, "scripts/promote.py": 24,
    "scripts/publish_edits.py": 1, "scripts/replay.py": 35, "scripts/verify.py": 11, "hooks/layout_guard.py": 2,
    "hooks/workflow_lint.py": 2, "docs/demo/make_demo.py": 2, "examples/walkthrough/toy_agent.py": 2,
}
WRITE_NAMED = {"scripts/_common.py": None,  # the helpers the others call
               "examples/walkthrough/toy_agent.py": "run.sh"}  # writes in its run folder


def write_calls():
    """file -> the number of write calls in it, for every .py file of the kit's code."""
    out = {}
    for folder in ("scripts", "hooks", os.path.join("docs", "demo"), os.path.join("examples", "walkthrough")):
        for name in sorted(os.listdir(os.path.join(ROOT, folder))):
            if name.endswith(".py"):
                rel = f"{folder}/{name}".replace(os.sep, "/")
                n = sum(1 for line in read(rel).splitlines() if WRITE_CALL.search(line) and "os.devnull" not in line
                        and not line.lstrip().startswith(("def ", "#")))
                if n:
                    out[rel] = n
    return out


class WriteListTests(unittest.TestCase):
    """docs/safety.md "Where the kit writes" names each script and hook that has a counted write call (verify round)."""

    def test_every_write_call_is_counted_and_its_script_is_in_the_list(self):
        self.assertEqual(write_calls(), WRITE_CALLS, "a write call was added or removed: check README "
                         "'Where the kit writes', then update WRITE_CALLS in tests/test_docs.py")
        listed = section(read("docs/safety.md"), "## Where the kit writes")
        for rel in WRITE_CALLS:
            name = WRITE_NAMED.get(rel, os.path.basename(rel))
            if name:
                self.assertIn(name, listed, rel)
        self.assertIn("Where the kit writes", read("AGENTS.md"))
        self.assertIn("Where the kit writes", read("docs/safety.md"))

    def test_the_count_sees_a_new_write(self):
        self.assertTrue(WRITE_CALL.search('    with open(os.path.join(root, "x"), "w") as fh:'))
        self.assertTrue(WRITE_CALL.search("    shutil.copytree(a, b)"))
        self.assertTrue(WRITE_CALL.search("    os.rmdir(root)"))
        self.assertFalse(WRITE_CALL.search('    with open(path, encoding="utf-8") as fh:'))
        self.assertFalse(WRITE_CALL.search('    path = shutil.which("claude")'))


class StarRoundDocTests(unittest.TestCase):
    def test_the_verifier_replays_at_level_2_only_on_request(self):
        """R8, a tripwire on the wording: at level 2 the verifier and coach skip the paid replay unless
        the owner asks, or the domain is at level 3 with replay.model set."""
        verifier = read("skills/loop-verifier/SKILL.md")
        self.assertIn("either the owner asked for a replay, or `$IMPROVE_HOME/LEVEL` has that domain at 3 and "
                      "config `replay.model` is set", verifier)
        self.assertIn("report `replay: not run`", verifier)
        self.assertIn("When no replay runs, judge it by reading", read("skills/loop-verifier/references/scoring.md"))
        self.assertIn("only when the owner asks for one or the domain is at level 3 with config `replay.model` set",
                      read("skills/loop-coach/SKILL.md"))
        self.assertNotIn("It replays the candidate, then", read("README.md"))

    def test_the_first_loop_matches_what_the_coach_asks_for(self):
        """R10, a tripwire on the wording: one verifier session kept open for the pass, no separate
        bar request, a first-draft stop, and the README's count of passes and requests to match."""
        coach = read("skills/loop-coach/SKILL.md")
        self.assertNotIn("**The bar.**", coach)
        self.assertIn("one verifier session for the whole pass and keep it open", coach)
        self.assertIn("Stop at the first draft that passes every train case", coach)
        self.assertIn("When `verify.py` exits 3", coach)
        readme = read("README.md")
        self.assertIn("two coach passes (or one that waits while you add lessons), one verifier session you keep "
                      "open, and at least two requests", readme)
        self.assertIn("a train score for each draft", readme)
        self.assertNotIn("two requests into it", readme)
        self.assertIn("a train score for each draft", read("docs/protocol.md"))
        self.assertNotIn("one coach session and one verifier session", readme)

    def test_a_gamed_measure_is_a_stated_limit(self):
        """R14: no counter-measure in code, so the limit says what a gamed measure does, and no page
        claims the report shows a second measure."""
        self.assertIn("A measure the agent can game is kept", read("README.md"))
        self.assertNotIn("which you read in the report", read("docs/safety.md"))
        self.assertIn("kept (0)", read("docs/safety.md"))

    def test_the_first_screen_states_support_in_two_tiers_and_the_plugin_matches(self):
        """Final pass: Claude Code and Codex logs are the only ones find_corrections.py reads, and the
        README says the other agents log corrections by hand; plugin.json's pitch is the tagline."""
        import find_corrections
        self.assertEqual(set(find_corrections.AGENTS) - {"auto", "all"}, {"claude", "codex"})
        readme = read("README.md")
        first = readme[:readme.index("## Try it in 5 minutes, offline")]
        self.assertIn("**Works with:** Claude Code and Codex, whose session logs it reads", first)
        self.assertIn("With Cursor, Gemini CLI or Copilot CLI you get the same rules, skills and `promote.py`, "
                      "and you write the corrections down by hand", first)
        self.assertIn("Unlike a line you add to `CLAUDE.md` by hand", first)
        tagline = "Correct your coding agent once, and it keeps the fix."
        self.assertIn(tagline, first)
        self.assertTrue(json.loads(read(".claude-plugin/plugin.json"))["description"].startswith(tagline[:-1]))


if __name__ == "__main__":
    unittest.main()
