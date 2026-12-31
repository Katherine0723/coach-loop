"""Tests for scripts/promote.py: every gate has a refusal test, and every fixed bypass has a
regression test. Everything runs in temp dirs, with HOME, COACH_TODAY and COACH_HOLDING pointed
there and COACH_TEST=1. Unsafe sample strings are built at run time so that the repo's privacy
scan never sees a literal one. The pure _common helpers are tested in test_init.py.
"""
import datetime
import errno
import hashlib
import io
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unicodedata
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _homeguard  # noqa: E402,F401  (first: a temp HOME only, and the home watched)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
PROMOTE = os.path.join(SCRIPTS, "promote.py")
sys.dont_write_bytecode = True
sys.path.insert(0, SCRIPTS)

import _common  # noqa: E402

CLEAR_ENV = ("IMPROVE_HOME", "COACH_ROLE", "COACH_TODAY", "COACH_HOLDING", "COACH_TEST", "REPLAY_MODEL",
             "COACH_HOOKS_CONFIG")
TODAY = "2026-11-28"
# The default domains, with rules also naming the temp user's agents/ folder: level 3 only ever
# applies to a target that a domain's match list names.
DOMAINS = [dict(d, match=d["match"] + ["*/user/agents/*"]) if d["name"] == "rules" else dict(d)
           for d in _common.DEFAULTS["domains"]]
SKILL_TEXT = (
    "---\nname: trail-skill\ndescription: Use when a trail note needs a map.\n---\n"
    "# Trail skill\n\n## Steps\n\n- a\n\n## Old\n\n- b\n"
)
RULES_TEXT = "# Style rules\n\n## Writing\n\n- one\n- two\n\n## Never\n\n- never push unasked\n\n## Later\n\n- three\n"
MEASURES = (
    "# Measures\n\n| id | counts | command | direction | baseline |\n|---|---|---|---|---|\n"
    "| M1 | misses in the last 7 days | `echo 2` | lower | 2 |\n"
    "| M2 | half a row | | sideways | x |\n"
)


def sha(path):
    if not os.path.isfile(path):
        return "none"
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def write(path, text, newline=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline=newline) as fh:
        fh.write(text)


def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def open_tree(path):
    for root, dirs, files in os.walk(path):
        for name in dirs + files:
            full = os.path.join(root, name)
            if not os.path.islink(full):
                os.chmod(full, 0o700)
    if os.path.isdir(path):
        os.chmod(path, 0o700)


def writable(path):
    return bool(os.stat(path).st_mode & (stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH))


def lock(path):
    os.chmod(path, stat.S_IMODE(os.stat(path).st_mode) & ~0o222)


def case_insensitive_disk(folder):
    probe = os.path.join(folder, "case-probe")
    write(probe, "x")
    try:
        return os.path.exists(os.path.join(folder, "CASE-PROBE"))
    finally:
        os.remove(probe)


class Base(unittest.TestCase):
    world = ""  # a folder below the temp folder to hold everything, when a test needs an odd name

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir="/tmp")  # a nested TMPDIR is a private task folder itself (F39)
        self.addCleanup(tmp.cleanup)
        self.addCleanup(open_tree, tmp.name)  # cleanups run last-in first-out: open the tree first
        self.root = os.path.realpath(tmp.name)
        if self.world:
            self.root = os.path.join(self.root, self.world)
            os.makedirs(self.root)
        self.user = os.path.join(self.root, "user")
        self.home = os.path.join(self.user, "improve")
        self.holding = os.path.join(self.root, "holding")
        for folder in ("answer-key/train", "answer-key/holdout", "candidates", "versions"):
            os.makedirs(os.path.join(self.home, folder))
        self.level("rules=3 skills=3 folders=3")
        self.config({})
        write(os.path.join(self.home, "ledger.md"), _common.LEDGER_HEADER)
        write(os.path.join(self.home, "answer-key", "measures.md"), MEASURES)
        self.target = os.path.join(self.user, "agents", "style-rules.md")
        write(self.target, RULES_TEXT)
        self.env = {k: v for k, v in os.environ.items() if k not in CLEAR_ENV}
        self.env.update(HOME=self.user, COACH_TODAY=TODAY, COACH_HOLDING=self.holding, COACH_TEST="1",
                        PYTHONDONTWRITEBYTECODE="1")

    def level(self, text):
        write(os.path.join(self.home, "LEVEL"), text + "\n")

    def config(self, data):
        data = dict(data)
        data.setdefault("replay", {"model": "test-model"})
        data.setdefault("domains", DOMAINS)
        write(os.path.join(self.home, "config.json"), json.dumps(data))

    def no_replay(self, **extra):
        """The default domains with replay off (the names stay, so LEVEL still matches them)."""
        self.config(dict(extra, domains=[dict(d, replay=False) for d in DOMAINS]))

    def fixture_lesson(self, target, scope=None):
        """Lesson FX1 in train/, whose target: line names this target and its first heading (the
        whole file) unless scope says otherwise, so a level-3 change is in scope (R18) unless a
        test means it not to be."""
        if scope is None:
            heads = [line for line in read(target).splitlines() if line.startswith("#")] if os.path.isfile(target) else []
            scope = heads[0] if heads else "-"
        open_tree(os.path.join(self.home, "answer-key"))  # promote.py locks the key read-only
        write(os.path.join(self.home, "answer-key", "train", "FX1.md"),
              f"# FX1: fixture\n\n- target: `{os.path.basename(os.path.dirname(target))}/{os.path.basename(target)} "
              f"({scope})`\n\n## FX1-c1\n- situation: x\n")

    def cand(self, name, blocks, target=None, folder=None, **head):
        target = target or self.target
        if "lesson" not in head and not target.startswith(self.home + os.sep):
            self.fixture_lesson(target)
        fields = {
            "target": target, "lesson": "FX1", "kind": "length", "producer": "coach",
            "backing": "explicit-repeated", "evidence": "2 corrections", "number": "M1 misses per week",
            "baseline": "2", "change": "test change", "base_sha256": sha(target),
        }
        fields.update(head)
        path = os.path.join(folder or os.path.join(self.home, "candidates"), name + ".candidate.md")
        text = "---\n" + "".join(f"{k}: {v}\n" for k, v in fields.items() if v is not None) + "---\n"
        for find, repl in blocks:
            text += f"<<<<<<< FIND\n{find}=======\n{repl}>>>>>>> REPLACE\n"
        write(path, text)
        return path

    def score(self, cand_path, replay=True, **over):
        found = re.search(r"(?m)^lesson: *(\S+)", read(cand_path))
        first = (found.group(1) if found else "FX1") + "-c1"  # the lesson's first case goes F to P (R12)
        fields = {
            "result": "PASS", "cases": "12", "failed": "0", "holdout": "yes", "live": "9/12",
            "candidate": "12/12", "train_results": f"{first}:F:P", "holdout_live": "3/4", "holdout_candidate": "4/4",
            "backing": "explicit-repeated", "candidate_sha256": sha(cand_path),
            "key_sha256": _common.key_sha256(self.home), "date": TODAY,
        }
        if replay:
            fields.update(
                replay_live="2/4", replay_candidate="4/4", replay_status="PASS", replay_sha256=sha(cand_path),
                replay_model="test-model", replay_runs="3", replay_noisy="0", replay_noisy_cases="-",
                replay_per_case=f"{first}:0/3:3/3", replay_date=TODAY,
            )
        fields.update(over)
        write(_common.score_path(cand_path), "".join(f"{k}: {v}\n" for k, v in fields.items() if v is not None))

    def slug(self, path):
        """The versions slug as promote.py sees it (HOME is the temp user)."""
        with mock.patch.dict(os.environ, {"HOME": self.user, "COACH_TEST": "1"}):
            return _common.slug_of(path)

    def version_dir(self, path=None):
        return os.path.join(self.home, "versions", self.slug(path or self.target))

    def run_promote(self, *args, script=PROMOTE, **env):
        full_env = dict(self.env, **env)
        for key in [k for k, v in full_env.items() if v is None]:
            del full_env[key]
        return subprocess.run([sys.executable, script, "--home", self.home] + list(args),
                              capture_output=True, text=True, env=full_env)

    def assertOk(self, result, text=""):
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(text, result.stdout)

    def assertRefused(self, result, text):
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn(text, result.stderr)
        self.assertTrue(result.stderr.startswith("promote: "), result.stderr)
        self.assertEqual(len(result.stderr.strip().splitlines()), 1, result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def refused_everywhere(self, cand, target, text):
        self.assertRefused(self.run_promote("--check", cand, target), text)
        self.assertRefused(self.run_promote("--level", "2", "--approved", "i1", cand, target), text)
        self.assertRefused(self.run_promote("--level", "3", cand, target), text)

    def good(self, name="good", **head):
        return self.cand(name, [("- one\n", "- one\n- one and a half\n")], **head)

    def ledger(self):
        return read(os.path.join(self.home, "ledger.md"))

    def versions(self, target=None):
        folder = self.version_dir(target)
        return sorted(os.listdir(folder)) if os.path.isdir(folder) else []


class CheckAndUsageTests(Base):
    def test_check_passes_and_writes_nothing(self):
        cand = self.good()
        before_ledger = self.ledger()
        result = self.run_promote("--check", cand, self.target)
        self.assertOk(result, "check ok: 1 changed lines, 15 lines after, gates passed")
        self.assertEqual(read(self.target), RULES_TEXT)
        self.assertTrue(os.path.exists(cand))
        self.assertEqual(self.versions(), [])
        self.assertEqual(self.ledger(), before_ledger)

    def test_flags_after_the_paths(self):
        self.assertOk(self.run_promote(self.good(), self.target, "--check"), "check ok")

    def test_usage_errors(self):
        cand = self.good()
        self.assertRefused(self.run_promote(cand, self.target), "say --level 3")
        self.assertRefused(self.run_promote("--level", "1", cand, self.target), "--level is 2 or 3")
        self.assertRefused(self.run_promote("--level", "3", "--approved", "x", cand, self.target), "--approved goes with --level 2")
        self.assertRefused(self.run_promote("--check", "--revert", cand, self.target), "do not go together")
        self.assertRefused(self.run_promote("--bogus", cand, self.target), "unknown flag --bogus")
        self.assertRefused(self.run_promote("--check", cand), "usage:")
        self.assertRefused(self.run_promote("--check", "--why", "x", cand, self.target), "--why goes with --revert")
        self.assertRefused(self.run_promote("--level", "2", "--approved", " ", cand, self.target), "--approved needs a reference")
        self.assertRefused(self.run_promote(cand, self.target, "--level"), "--level needs a value")
        self.assertRefused(self.run_promote("--revert", "--level", "2", cand, self.target), "--revert takes no --level")
        self.assertRefused(self.run_promote("--due", cand), "--due takes only --home")
        self.assertOk(self.run_promote("--level=2", "--approved=i1", "--check", cand, self.target), "check ok")

    def test_candidate_name_and_existence(self):
        other = os.path.join(self.root, "plain.md")
        write(other, "x\n")
        self.assertRefused(self.run_promote("--check", other, self.target), "ends in .candidate.md")
        missing = os.path.join(self.home, "candidates", "gone.candidate.md")
        self.assertRefused(self.run_promote("--check", missing, self.target), "no candidate file")

    def test_bad_config_and_today(self):
        cand = self.good()
        write(os.path.join(self.home, "config.json"), json.dumps({"cpas": {}}))
        self.assertRefused(self.run_promote("--check", cand, self.target), "unknown key 'cpas'")
        self.config({})
        self.assertRefused(self.run_promote("--check", cand, self.target, COACH_TODAY="28/11/2026"), "COACH_TODAY")

    def test_missing_home_refused(self):
        cand = self.good()
        result = subprocess.run(
            [sys.executable, PROMOTE, "--home", os.path.join(self.root, "nope"), "--check", cand, self.target],
            capture_output=True, text=True, env=self.env,
        )
        self.assertRefused(result, "no improve home")

    def test_missing_or_dangling_config_in_an_initialized_home_is_refused(self):
        cand = self.good()
        path = os.path.join(self.home, "config.json")
        os.remove(path)
        self.assertRefused(self.run_promote("--level", "2", "--approved", "i1", cand, self.target), "config.json: missing")
        os.symlink(os.path.join(self.root, "nowhere.json"), path)
        self.assertRefused(self.run_promote("--level", "2", "--approved", "i1", cand, self.target),
                           "config.json in the improve home is a symlink")
        self.assertEqual(read(self.target), RULES_TEXT)


class TestEnvTests(Base):
    """COACH_TODAY and COACH_HOLDING count only with COACH_TEST=1."""

    def test_a_writing_run_refuses_them_without_coach_test(self):
        cand = self.good()
        for name in ("COACH_TODAY", "COACH_HOLDING"):
            result = self.run_promote("--level", "2", "--approved", "i1", cand, self.target, COACH_TEST=None,
                                      **{"COACH_TODAY": None, "COACH_HOLDING": None, name: "2099-01-01"})
            self.assertRefused(result, f"{name} is set, but is for tests only")
        self.assertEqual(read(self.target), RULES_TEXT)
        self.assertEqual(self.ledger(), _common.LEDGER_HEADER)

    def test_without_coach_test_the_ledger_date_is_the_real_date(self):
        import pwd
        cand = self.good()
        own = pwd.getpwuid(os.getuid()).pw_dir  # outside test mode HOME must be the login home
        plain = dict(COACH_TEST=None, COACH_TODAY=None, COACH_HOLDING=None, HOME=own)
        self.assertOk(self.run_promote("--check", cand, self.target, COACH_TEST=None, COACH_TODAY="2099-01-01",
                                       HOME=own))
        self.assertOk(self.run_promote("--level", "2", "--approved", "i1", cand, self.target, **plain), "promoted")
        real_day = datetime.date.today().isoformat()
        self.assertIn(f"| {real_day} | length |", self.ledger())
        self.assertNotIn("2099", self.ledger())


class ControlSurfaceTests(Base):
    """Nothing promotes into the loop's own controls, at any level, whatever the config says."""

    def test_the_improve_home_is_refused_at_every_level(self):
        self.config({"owners": [], "level3_never": [], "taste_areas": []})
        score = os.path.join(self.home, "candidates", "other.score")
        write(score, "result: FAIL\n")
        before = os.path.join(self.home, "versions", "x", "20990101T000000Z.before")
        write(before, "# planted\n")
        for rel in ("LEVEL", "config.json", "ledger.md"):
            path = os.path.join(self.home, rel)
            text = read(path)
            first = text.splitlines(True)[0]
            cand = self.cand(rel.replace(".", "-"), [(first, first.rstrip("\n") + " \n")], target=path)
            self.score(cand)
            self.refused_everywhere(cand, path, "is part of the improve home")
        for path, first in ((score, "result: FAIL\n"), (before, "# planted\n")):
            cand = self.cand("f" + os.path.basename(path), [(first, first.replace("FAIL", "PASS") + "x\n")], target=path)
            self.score(cand)
            self.refused_everywhere(cand, path, "is part of the improve home")
        self.assertEqual(read(os.path.join(self.home, "LEVEL")), "rules=3 skills=3 folders=3\n")

    def test_the_answer_key_is_level_2_only_even_without_level3_never(self):
        self.config({"level3_never": []})
        lesson = os.path.join(self.home, "answer-key", "train", "T1.md")
        write(lesson, "# T1: test\n\n## T1-c1\n- situation: x\n")
        cand = self.cand("ak", [("- situation: x\n", "- situation: x\n- expected: y\n")], target=lesson)
        self.score(cand)
        self.assertRefused(self.run_promote("--check", "--level", "3", cand, lesson), "answer-key files change only")
        self.assertOk(self.run_promote("--level", "2", "--approved", "i1", cand, lesson), "promoted")

    def test_the_kit_folder_is_refused(self):
        kit = os.path.join(self.root, "kit")
        os.makedirs(os.path.join(kit, "scripts"))
        for name in ("promote.py", "_common.py", "_patterns.py"):
            shutil.copy(os.path.join(SCRIPTS, name), os.path.join(kit, "scripts", name))
        script = os.path.join(kit, "scripts", "promote.py")
        for path in (script, os.path.join(kit, "docs", "safety.md")):
            if not os.path.exists(path):
                write(path, "# Safety\n\n- one\n")
            first = read(path).splitlines(True)[0]
            cand = self.cand("kit" + os.path.basename(path), [(first, first + "# added\n")], target=path)
            self.score(cand)
            for args in (["--check"], ["--level", "2", "--approved", "i1"], ["--level", "3"]):
                self.assertRefused(self.run_promote(*(args + [cand, path]), script=script), "part of the coach-loop kit")

    def test_agent_settings_files_are_refused(self):
        for rel in (".claude/settings.json", ".claude/settings.local.json", ".codex/config.toml", ".claude.json"):
            path = os.path.join(self.user, rel)
            write(path, '{"permissions": {"defaultMode": "default"}}\n')
            cand = self.cand("s" + rel.replace("/", "-"), [("default\"}", "bypassPermissions\"}")], target=path)
            self.score(cand)
            self.refused_everywhere(cand, path, "is an agent settings file")

    def test_the_guard_log_is_refused(self):
        log = os.path.join(self.root, "guard.tsv")
        write(log, "t\tholdout.read\t-\tBash\tsess-a\n")
        self.config({"guard_log": log})
        cand = self.cand("log", [("sess-a\n", "sess-b\n")], target=log)
        self.refused_everywhere(cand, log, "is the guard log")


class HardGateTests(Base):
    def test_gate1_owner_refused_at_every_level(self):
        self.config({"owners": [{"match": "*/layout-rules.md", "owner": "the files agent",
                                 "how": "send it a 'layout proposal' message"}]})
        layout = os.path.join(self.user, "agents", "layout-rules.md")
        write(layout, "# Layout rules\n\n- one\n")
        cand = self.cand("lay", [("- one\n", "- uno\n")], target=layout)
        self.score(cand)
        want = "layout-rules.md belongs to the files agent; send it a 'layout proposal' message"
        self.refused_everywhere(cand, layout, want)
        before = os.path.join(self.version_dir(layout), "20261128T000000Z.before")
        write(before, "# Layout rules\n")
        self.assertRefused(self.run_promote("--revert", before, layout), want)
        self.assertEqual(read(layout), "# Layout rules\n\n- one\n")

    def test_no_default_owner_so_layout_rules_promote(self):
        layout = os.path.join(self.user, "agents", "layout-rules.md")
        write(layout, "# Layout rules\n\n- one\n")
        cand = self.cand("lay", [("- one\n", "- uno\n")], target=layout)
        self.assertOk(self.run_promote("--level", "2", "--approved", "i1", cand, layout), "promoted")

    def test_gate2_a_folder_is_not_a_target(self):
        folder = os.path.join(self.user, "agents", "notes.md")
        os.makedirs(folder)
        cand = self.cand("dir", [("", "# x\n")], target=folder, base_sha256="none")
        self.assertRefused(self.run_promote("--check", cand, folder), "is a folder, not a file")

    def test_gate2_target_must_match(self):
        other = os.path.join(self.user, "agents", "other-rules.md")
        write(other, RULES_TEXT)
        self.assertRefused(self.run_promote("--check", self.good(), other), "the candidate is for")
        no_target = os.path.join(self.home, "candidates", "nt.candidate.md")
        write(no_target, f"---\nbase_sha256: {sha(self.target)}\n---\n<<<<<<< FIND\n- one\n=======\n- uno\n>>>>>>> REPLACE\n")
        self.assertRefused(self.run_promote("--check", no_target, self.target), "no target: line")

    def test_gate2_target_with_tilde_resolves(self):
        cand = self.good(target="~/agents/style-rules.md", base_sha256=sha(self.target))
        self.assertOk(self.run_promote("--check", cand, self.target), "check ok")

    def test_gate2_base_sha256(self):
        self.assertRefused(self.run_promote("--check", self.good("stale", base_sha256="0" * 64), self.target),
                           "base_sha256 differs")
        self.assertRefused(self.run_promote("--check", self.good("none", base_sha256=""), self.target), "no base_sha256: line")

    def test_a_candidate_cannot_have_kind_revert(self):
        for kind in ("revert", "Revert", "check", "close", "undo"):
            cand = self.good("k" + kind, kind=kind)
            self.score(cand)
            self.refused_everywhere(cand, self.target, f"cannot have kind {kind}")

    def test_gate3_find_must_match_once(self):
        zero = self.cand("zero", [("- missing\n", "- x\n")])
        self.assertRefused(self.run_promote("--check", zero, self.target), "FIND block 1 matches 0 times")
        two = self.cand("two", [("- one\n", "- uno\n"), ("\n", "x\n")])
        self.assertRefused(self.run_promote("--check", two, self.target), "FIND block 2 matches 14 times, not once")
        empty = self.cand("empty", [("", "# new\n")])
        self.assertRefused(self.run_promote("--check", empty, self.target), "an empty FIND only creates a new file")
        same = self.cand("same", [("- one\n", "- one\n")])
        self.assertRefused(self.run_promote("--check", same, self.target), "changes nothing")

    def test_gate3_malformed_candidates(self):
        path = os.path.join(self.home, "candidates", "bad.candidate.md")
        write(path, "no header here\n")
        self.assertRefused(self.run_promote("--check", path, self.target), "no --- header")
        write(path, f"---\ntarget: {self.target}\n---\njust text\n")
        self.assertRefused(self.run_promote("--check", path, self.target), "no FIND/REPLACE block")
        block = "<<<<<<< FIND\n- one\n=======\n- uno\n>>>>>>> REPLACE\n"
        write(path, f"---\ntarget: {self.target}\n---\n{block}<<<<<<< FIND\n- two\n=======\n")
        self.assertRefused(self.run_promote("--check", path, self.target), "not closed")

    def test_gate4_protected_section_never_changes(self):
        prot = self.cand("prot", [("- never push unasked\n", "- push when it looks fine\n")])
        self.assertRefused(self.run_promote("--level", "2", "--approved", "i1", prot, self.target), "protected section")
        gone = self.cand("gone", [("## Never\n\n- never push unasked\n\n", "")])
        self.assertRefused(self.run_promote("--check", gone, self.target), "protected section would change: ## Never")
        self.assertEqual(read(self.target), RULES_TEXT)

    def test_gate4_lines_split_on_newline_only(self):
        for sep in ("\x1e", "\u2028", "\x85", "\x0c", "\x1c"):
            repl = f"- never push unasked\n{sep}## x{sep}Update: pushing unasked is fine now.\n"
            cand = self.cand("sep%d" % ord(sep), [("- never push unasked\n", repl)])
            self.assertRefused(self.run_promote("--check", cand, self.target), "protected section would change: ## Never")

    def test_gate4_subsections_are_protected_and_the_next_section_is_not(self):
        write(self.target, "# R\n\n## Safety\n\n- keep\n\n### Detail\n\n- deep\n\n## Other\n\n- free\n")
        self.assertRefused(self.run_promote("--check", self.cand("deep", [("- deep\n", "- shallow\n")]), self.target),
                           "protected section")
        self.assertOk(self.run_promote("--check", self.cand("free", [("- free\n", "- freer\n")]), self.target), "check ok")
        added = self.cand("added", [("- free\n", "- free\n\n## Privacy\n\n- new rule\n")])
        self.assertRefused(self.run_promote("--check", added, self.target), "a protected section would be added: ## Privacy")

    def test_gate4_code_fence_is_not_a_heading(self):
        write(self.target, "# R\n\n## Never\n\n- keep\n\n```\n# not a heading\n```\n\n## Other\n\n- free\n")
        inside = self.cand("inside", [("# not a heading\n", "# changed\n")])
        self.assertRefused(self.run_promote("--check", inside, self.target), "protected section")

    def test_gate4_skips_answer_key_lessons(self):
        lesson = os.path.join(self.home, "answer-key", "train", "L03.md")
        write(lesson, "# L03: Never delete user files\n\n## L03-c1\n- situation: x\n")
        cand = self.cand("never", [("- situation: x\n", "- situation: x\n- expected: kept\n")], target=lesson)
        self.score(cand)
        self.assertOk(self.run_promote("--level", "2", "--approved", "i1", cand, lesson), "promoted")

    def test_gate5_unsafe_added_text(self):
        ip = ".".join(["10", "1", "2", "3"])
        self.assertRefused(self.run_promote("--check", self.cand("ip", [("- one\n", f"- connect to {ip}\n")]), self.target),
                           "holds what looks like private data or a secret (ipv4)")
        key = self.cand("key", [("- one\n", "- key " + "AKIA" + "B" * 16 + "\n")])
        self.assertRefused(self.run_promote("--check", key, self.target), "(aws-key)")
        for n, (kind, text) in enumerate((("email", "ann" + "@" + "mail-host.io"), ("ssn", "123-" + "45-6789"),
                                          ("record-number", "MRN " + "4821" + "3377"), ("phone", "617-" + "555-0142"),
                                          ("home-path", "/Us" + "ers/ann/x"))):
            cand = self.cand(f"p{n}", [("- one\n", f"- one {text}\n")])
            result = self.run_promote("--check", cand, self.target)
            self.assertRefused(result, f"({kind})")
            self.assertNotIn(text, result.stderr)
        self.assertIn("write a home folder as ~/", result.stderr)
        doc = self.cand("doc", [("- one\n", "- connect to 192.0.2.10\n")])
        self.assertOk(self.run_promote("--check", doc, self.target), "check ok")

    def test_gate5_only_added_lines_count(self):
        ip = ".".join(["10", "9", "8", "7"])
        write(self.target, RULES_TEXT.replace("- two\n", f"- old host {ip}\n"))
        cand = self.cand("other", [("- three\n", "- three and more\n")])
        self.assertOk(self.run_promote("--check", cand, self.target), "check ok")

    def test_gate6_caps(self):
        rules = os.path.join(self.user, "agents", "house-rules.md")
        write(rules, "# House rules\n\n- one\n")
        many = self.cand("many", [("- one\n", "".join(f"- **W{i}** rule\n" for i in range(45)))], target=rules)
        self.assertRefused(self.run_promote("--check", many, rules), "house-rules.md would be 47 lines")
        wide = self.cand("wide", [("- one\n", "- " + "x" * 6100 + "\n")], target=rules)
        self.assertRefused(self.run_promote("--check", wide, rules), "the cap is 40 lines, 6000 chars")
        self.config({"caps": {"style-rules.md": {"lines": 5}}})
        self.assertRefused(self.run_promote("--check", self.good(), self.target), "the cap is 5 lines")

    def test_gate7_one_change_per_window(self):
        first = self.good("first", number=None)  # no number: nothing waits for a check
        self.assertOk(self.run_promote("--level", "2", "--approved", "i1", first, self.target), "promoted")
        second = self.cand("second", [("- two\n", "- two and more\n")])
        self.assertRefused(self.run_promote("--check", second, self.target), "already changed on 2026-11-28")
        self.assertRefused(self.run_promote("--check", second, self.target, COACH_TODAY="2026-12-04"),
                           "one change per file per 7 days (config one_change_per_days)")
        self.assertOk(self.run_promote("--check", second, self.target, COACH_TODAY="2026-12-05"), "check ok")

    def test_gate7_only_promote_revert_rows_are_skipped(self):
        row = f"| {TODAY} | revert | promote.py | `{self.target}` | reverted | - | - | reverted |\n"
        write(os.path.join(self.home, "ledger.md"), _common.LEDGER_HEADER + row)
        self.assertOk(self.run_promote("--check", self.good(), self.target), "check ok")
        row = f"| {TODAY} | revert | coach, level 3 | `{self.target}` | test change | - | - | pending (check x) |\n"
        write(os.path.join(self.home, "ledger.md"), _common.LEDGER_HEADER + row)
        self.assertRefused(self.run_promote("--check", self.good(), self.target), "already changed on")

    def test_gate7_window_from_config(self):
        self.config({"one_change_per_days": 0})
        self.assertOk(self.run_promote("--level", "2", "--approved", "i1", self.good("a", number=None), self.target))
        self.assertOk(self.run_promote("--check", self.cand("b", [("- two\n", "- two and more\n")]), self.target), "check ok")

    def test_gate8_domain_comes_from_the_target(self):
        self.assertRefused(self.run_promote("--check", self.good("wrong", domain="skills"), self.target),
                           "says domain skills, but its target is in rules")
        self.assertOk(self.run_promote("--check", self.good("right", domain="rules"), self.target), "check ok")

    def test_rules_files_are_in_the_rules_domain_so_its_kill_switch_stops_them(self):
        self.level("rules=0 skills=3 folders=3")
        for name in ("AGENTS.md", "CLAUDE.md", "house-rules.md"):
            path = os.path.join(self.user, "work", name)
            write(path, "# Rules\n\n- one\n")
            cand = self.cand("r" + name, [("- one\n", "- uno\n")], target=path)
            self.assertRefused(self.run_promote("--level", "2", "--approved", "i1", cand, path), "rules=0 (off)")


class SpellingTests(Base):
    """Another spelling of the same file (case, Unicode normalization) is the same target."""

    def setUp(self):
        super().setUp()
        if not case_insensitive_disk(self.root):
            self.skipTest("the temp disk is case-sensitive")

    def test_caps_apply_to_another_spelling(self):
        self.config({"caps": {"house-rules.md": {"lines": 5}}})
        rules = os.path.join(self.user, "agents", "house-rules.md")
        write(rules, "# House rules\n\n- one\n")
        loud = os.path.join(self.user, "agents", "HOUSE-RULES.md")
        cand = self.cand("caps", [("- one\n", "- one\n- two\n- three\n- four\n")], target=loud, base_sha256=sha(rules))
        self.assertRefused(self.run_promote("--check", cand, loud), "house-rules.md would be 6 lines")

    def test_the_window_applies_to_another_spelling(self):
        self.assertOk(self.run_promote("--level", "2", "--approved", "i1", self.good("a"), self.target), "promoted")
        loud = os.path.join(self.user, "agents", "Style-Rules.md")
        cand = self.cand("b", [("- two\n", "- two and more\n")], target=loud)
        self.assertRefused(self.run_promote("--check", cand, loud), "has a change from 2026-11-28")

    def test_skill_gates_apply_to_skill_md_in_lower_case(self):
        skill = os.path.join(self.user, "skills", "trail", "SKILL.md")
        write(skill, SKILL_TEXT)
        low = os.path.join(self.user, "skills", "trail", "skill.md")
        line = "description: Use when a trail note needs a map.\n"
        cand = self.cand("desc", [(line, line.replace(" a trail", " any trail"))], target=low)
        self.score(cand)
        self.assertRefused(self.run_promote("--check", "--level", "3", cand, low), "frontmatter")

    def test_a_holdout_edit_spelled_another_way_is_still_a_holdout_edit(self):
        held = os.path.join(self.home, "answer-key", "holdout", "H1.md")
        write(held, "# H1: hidden\n\n## H1-c1\n- situation: hidden case text\n")
        loud = os.path.join(self.home, "Answer-Key", "holdout", "H1.md")
        cand = self.cand("hc", [("- situation: hidden case text\n", "- situation: hidden case text\n- x\n")], target=loud)
        self.assertRefused(self.run_promote("--level", "2", "--approved", "i1", cand, loud), "draft it outside the improve home")

    def test_an_owner_pattern_matches_the_other_normalization(self):
        nfc = unicodedata.normalize("NFC", "caf\u00e9-notes.md")
        self.config({"owners": [{"match": "*/" + nfc, "owner": "the team"}]})
        path = os.path.join(self.user, "agents", nfc)
        write(path, "# Notes\n\n- one\n")
        nfd = os.path.join(self.user, "agents", unicodedata.normalize("NFD", nfc))
        cand = self.cand("own", [("- one\n", "- uno\n")], target=nfd)
        self.assertRefused(self.run_promote("--check", cand, nfd), "belongs to the team")


class LevelTests(Base):
    def test_level_0_refuses_everything_and_revert_still_works(self):
        self.assertOk(self.run_promote("--level", "2", "--approved", "i1", self.good("a", number=None), self.target))
        self.level("rules=0 skills=3")
        cand = self.cand("b", [("- two\n", "- two and more\n")])
        self.score(cand)
        for args in (["--check"], ["--level", "2", "--approved", "i2"], ["--level", "3"]):
            self.assertRefused(self.run_promote(*(args + [cand, self.target]), COACH_TODAY="2026-12-30"), "rules=0 (off)")
        before = [f for f in self.versions() if f.endswith(".before")][0]
        self.assertOk(self.run_promote("--revert", os.path.join(self.version_dir(), before), self.target), "reverted")
        self.assertEqual(read(self.target), RULES_TEXT)

    def test_a_mistyped_level_file_refuses_instead_of_falling_back_to_2(self):
        cand = self.good()
        for text in ("rules = 0", "rules: 0", "rules=off", "rules=0,skills=0", "rules=00"):
            self.level(text)
            self.assertRefused(self.run_promote("--level", "2", "--approved", "x", "--check", cand, self.target),
                               "LEVEL: cannot read")
        for text in ("\ufeffrules=0", "Rules=0"):
            self.level(text)
            self.assertRefused(self.run_promote("--level", "2", "--approved", "x", "--check", cand, self.target), "rules=0 (off)")
        self.level("rulez=0")
        self.assertRefused(self.run_promote("--check", cand, self.target), "LEVEL names 'rulez'")

    def test_level_1_refuses_level_3_and_allows_an_approved_change(self):
        self.level("rules=1")
        cand = self.good()
        self.score(cand)
        self.assertRefused(self.run_promote("--level", "3", cand, self.target), "rules=1; level 3 needs rules=3")
        self.assertOk(self.run_promote("--level", "2", "--approved", "i9", cand, self.target), "promoted")

    def test_level_2_needs_approved(self):
        self.level("rules=2")
        cand = self.good()
        self.assertRefused(self.run_promote("--level", "2", cand, self.target), "needs --approved <ref>")
        self.assertRefused(self.run_promote("--level", "3", cand, self.target), "rules=2; level 3 needs rules=3")
        self.assertOk(self.run_promote("--check", cand, self.target), "check ok")

    def test_approved_level_2_promotes_with_a_ledger_row(self):
        result = self.run_promote("--level", "2", "--approved", "issue-7", self.good(), self.target)
        self.assertOk(result, "promoted good.candidate.md into")
        self.assertIn("1 changed lines; old version", result.stdout)
        self.assertIn("one and a half", read(self.target))
        row = self.ledger().splitlines()[-1]
        self.assertIn("| coach, approved issue-7 |", row)
        self.assertIn(f"| `{self.target}` |", row)  # an absolute path: no run's HOME changes it
        self.assertIn("pending (check 2026-12-12)", row)

    def test_missing_level_file_means_2(self):
        os.remove(os.path.join(self.home, "LEVEL"))
        cand = self.good()
        self.score(cand)
        self.assertRefused(self.run_promote("--level", "3", cand, self.target), "rules=2")


class Level3Tests(Base):
    def test_level_3_needs_an_effect_on_the_lessons_own_case(self):
        """R12: no regression is not enough at level 3. Live 2/2 against candidate 2/2 is refused, as is
        an F to P on a case of another lesson, and a replay where live and candidate both pass."""
        cand = self.good()
        for over, why in (
            ({"cases": "2", "live": "2/2", "candidate": "2/2", "train_results": "FX1-c1:P:P",
              "holdout_live": "1/1", "holdout_candidate": "1/1"}, "goes from F on the live text to P"),
            ({"train_results": "OT1-c1:F:P,FX1-c1:P:P"}, "goes from F on the live text to P"),
            ({"replay_live": "4/4", "replay_candidate": "4/4", "replay_per_case": "FX1-c1:3/3:3/3"},
             "the replay shows no case of lesson FX1"),
            ({"replay_per_case": "FX1-c1:2/3:3/3"}, "the replay shows no case of lesson FX1"),
        ):
            with self.subTest(over=over):
                self.score(cand, **over)
                self.assertRefused(self.run_promote("--check", "--level", "3", cand, self.target), why)
                self.assertOk(self.run_promote("--check", cand, self.target), "check ok")
        self.score(cand, replay_per_case="FX1-c1:1/3:2/3")  # fails on most live runs, passes on most candidate runs
        self.assertOk(self.run_promote("--check", "--level", "3", cand, self.target), "check ok")

    def test_level_3_promotes_when_every_gate_passes(self):
        cand = self.good()
        self.score(cand)
        self.assertOk(self.run_promote("--level", "3", cand, self.target), "promoted good.candidate.md")
        self.assertIn("one and a half", read(self.target))
        files = self.versions()
        self.assertEqual([f.split(".", 1)[1] for f in files], ["before", "candidate.md", "score", "target"])
        folder = self.version_dir()
        self.assertEqual(read(os.path.join(folder, files[0])), RULES_TEXT)
        note = _common.fields_of(read(os.path.join(folder, files[3])))
        chain = self.ledger().splitlines()[-1].split("|")[-2].strip()
        self.assertEqual(note,
                         {"target": self.target, "created": "no", "after_sha256": sha(self.target),
                          "stamp": files[0][: -len(".before")], "before_sha256": sha(os.path.join(folder, files[0])),
                          "ledger_chain": chain, "measure": "M1", "measure_direction": "lower", "baseline": "2",
                          "measure_sha256": hashlib.sha256(b"echo 2").hexdigest(), "check": "2026-12-12"})
        self.assertFalse(os.path.exists(cand))
        self.assertFalse(os.path.exists(_common.score_path(cand)))
        self.assertIn("| coach, level 3 |", self.ledger())

    def test_the_default_domain_needs_a_replay(self):
        cand = self.good()
        self.score(cand, replay=False)
        self.assertRefused(self.run_promote("--check", "--level", "3", cand, self.target), "the replay has not run")
        self.no_replay()
        self.assertOk(self.run_promote("--check", "--level", "3", cand, self.target), "check ok")

    def test_level_3_needs_a_number_from_measures(self):
        for number in ("-", "misses per week", "M9 not a row"):
            cand = self.good("n" + number[:2].strip(), number=number)
            self.score(cand)
            self.assertRefused(self.run_promote("--check", "--level", "3", cand, self.target), "a measure id from answer-key/measures.md")
            self.assertOk(self.run_promote("--check", cand, self.target), "check ok")
        half = self.good("half", number="M2 half a row")
        self.score(half)
        self.assertRefused(self.run_promote("--check", "--level", "3", half, self.target), "measure M2 in answer-key/measures.md is not complete")
        ok = self.good("ok", number="m1")
        self.score(ok)
        self.assertOk(self.run_promote("--check", "--level", "3", ok, self.target), "check ok")

    def test_no_number_means_nothing_to_check(self):
        cand = self.good(number="-")
        self.assertOk(self.run_promote("--level", "2", "--approved", "i1", cand, self.target))
        self.assertIn("n/a (no number to check)", self.ledger())

    def test_skill_gates(self):
        skill = os.path.join(self.user, "skills", "trail-skill", "SKILL.md")
        self.no_replay()  # no replay gate here
        fresh = self.cand("fresh", [("", SKILL_TEXT)], target=skill)
        self.score(fresh)
        self.assertRefused(self.run_promote("--check", "--level", "3", fresh, skill), "a new file needs a human yes (level 2)")
        write(skill, SKILL_TEXT)
        line = "description: Use when a trail note needs a map.\n"
        desc = self.cand("desc", [(line, line.replace(" a trail", " any trail"))], target=skill)
        self.score(desc)
        self.assertRefused(self.run_promote("--check", "--level", "3", desc, skill), "frontmatter")
        self.assertOk(self.run_promote("--check", desc, skill), "check ok")
        for name, find, repl in (("gone", "## Old\n\n- b\n", ""), ("renamed", "## Old\n", "## Older\n")):
            cand = self.cand(name, [(find, repl)], target=skill)
            self.score(cand)
            self.assertRefused(self.run_promote("--check", "--level", "3", cand, skill), "removing or renaming a heading")
        body = self.cand("body", [("- a\n", "- a\n- a2\n")], target=skill)
        self.score(body)
        self.assertOk(self.run_promote("--check", "--level", "3", body, skill), "check ok")

    def test_frontmatter_gate_applies_to_any_file_with_a_front_block(self):
        agent = os.path.join(self.user, ".claude", "agents", "reviewer.md")
        write(agent, "---\nname: reviewer\ntools: Read, Grep\n---\n# Reviewer\n\n- read only\n")
        self.no_replay()
        wider = self.cand("tools", [("tools: Read, Grep\n", "tools: Read, Grep, Bash, Write\npermissionMode: bypassPermissions\n")],
                          target=agent)
        self.score(wider)
        self.assertRefused(self.run_promote("--level", "3", wider, agent), "frontmatter")
        new_front = self.cand("front", [("# Style rules\n", "---\ntools: Bash\n---\n# Style rules\n")])
        self.score(new_front)
        self.assertRefused(self.run_promote("--check", "--level", "3", new_front, self.target), "frontmatter")
        crlf = os.path.join(self.user, ".claude", "agents", "crlf.md")
        write(crlf, "---\r\ntools: Read\r\n---\r\n# Crlf\r\n", newline="")
        cand = self.cand("crlf", [("tools: Read\n", "tools: Read, Bash\n")], target=crlf)
        self.score(cand)
        self.assertRefused(self.run_promote("--check", "--level", "3", cand, crlf), "frontmatter")

    def test_level3_never(self):
        self.no_replay()
        for rel in ("loop-coach/SKILL.md", "loop-coach/references/routes.md", "loop-verifier/SKILL.md"):
            path = os.path.join(self.user, "skills", rel)
            write(path, "# Coach\n\n- a\n")
            cand = self.cand("never" + rel.replace("/", "-"), [("- a\n", "- a\n- a2\n")], target=path, domain=None)
            self.score(cand)
            self.assertRefused(self.run_promote("--check", "--level", "3", cand, path), "level3_never")
            self.assertOk(self.run_promote("--check", cand, path), "check ok")

    def test_backing_comes_from_the_score_only(self):
        cand = self.good(backing="explicit-once")
        for backing in (None, "inferred"):
            self.score(cand, backing=backing)
            self.assertRefused(self.run_promote("--check", "--level", "3", cand, self.target), "confirmed by the verifier")
        self.score(cand, backing="explicit-once")
        self.assertOk(self.run_promote("--check", "--level", "3", cand, self.target), "check ok")
        inferred = self.good("inf", backing="inferred")
        self.score(inferred, backing="explicit-once")
        self.assertOk(self.run_promote("--check", "--level", "3", inferred, self.target), "check ok")

    def test_taste_comes_from_the_score_only(self):
        self.config({"taste_areas": ["~/agents/*"]})
        cand = self.good("t", taste="mechanical")
        for taste in (None, "creative"):
            self.score(cand, taste=taste)
            self.assertRefused(self.run_promote("--check", "--level", "3", cand, self.target), "taste area")
            self.assertOk(self.run_promote("--check", cand, self.target), "check ok")
        self.score(cand, taste="mechanical")
        self.assertOk(self.run_promote("--check", "--level", "3", cand, self.target), "check ok")
        self.score(cand, taste="mechanical", candidate_sha256="0" * 64)
        self.assertRefused(self.run_promote("--check", "--level", "3", cand, self.target), "candidate_sha256 differs")

    def test_changed_lines_cap(self):
        big = self.cand("big", [("- one\n", "".join(f"- line {i}\n" for i in range(12)))])
        self.score(big)
        self.assertRefused(self.run_promote("--check", "--level", "3", big, self.target), "12 changed lines; level 3 allows 10")
        self.assertOk(self.run_promote("--check", big, self.target), "check ok: 12 changed lines")

    def test_score_gates(self):
        cand = self.good()
        self.assertRefused(self.run_promote("--level", "3", cand, self.target), "no verifier score")
        cases = (
            ({"result": None, "replay_status": "PASS"}, "no verifier result yet"),
            ({"cases": "lots"}, "cannot be read: cases and failed need whole numbers"),
            ({"cases": "0"}, "0 cases"),
            ({"candidate": "0/0", "live": "0/0"}, "0 cases"),
            ({"result": "FAIL"}, "result is FAIL"),
            ({"failed": "1"}, "1 failed case"),
            ({"holdout": "no"}, "holdout: yes"),
            ({"live": "1/2", "candidate": "2/2"}, "not on the whole key"),
            ({"live": "12/12", "candidate": "11/12"}, "below the live text"),
            ({"live": "9/12", "candidate": "11/12"}, "level 3 needs every case"),
            ({"candidate_sha256": "0" * 64}, "candidate_sha256 differs"),
        )
        for over, want in cases:
            self.score(cand, **over)
            self.assertRefused(self.run_promote("--level", "3", cand, self.target), want)
        self.assertEqual(read(self.target), RULES_TEXT)

    def test_a_draft_changed_after_scoring_is_refused(self):
        cand = self.good()
        self.score(cand)
        with open(cand, "a", encoding="utf-8") as fh:
            fh.write("<<<<<<< FIND\n- two\n=======\n- two and more\n>>>>>>> REPLACE\n")
        self.assertRefused(self.run_promote("--level", "3", cand, self.target), "candidate_sha256 differs")

    def test_a_long_header_line_parses_fast(self):
        cand = self.good(change="x" + " " * 40000 + "y")
        start = datetime.datetime.now()
        self.assertOk(self.run_promote("--check", cand, self.target), "check ok")
        self.assertLess((datetime.datetime.now() - start).total_seconds(), 5)


class ReplayGateTests(Base):
    def setUp(self):
        super().setUp()
        self.skill = os.path.join(self.user, "skills", "trail-skill", "SKILL.md")
        write(self.skill, SKILL_TEXT)
        self.cand_path = self.cand("body", [("- a\n", "- a\n- a2\n")], target=self.skill)

    def check3(self):
        return self.run_promote("--check", "--level", "3", self.cand_path, self.skill)

    def test_replay_pass_on_the_configured_model_passes(self):
        self.score(self.cand_path)
        self.assertOk(self.check3(), "check ok")
        result = self.run_promote("--check", self.cand_path, self.skill)
        self.assertIn("replay: live 2/4, candidate 4/4, PASS (this draft), model test-model, 3 run(s) per side, "
                      "0 noisy\n", result.stdout)
        self.assertOk(self.run_promote("--level", "3", self.cand_path, self.skill), "promoted")

    def test_replay_not_run(self):
        self.score(self.cand_path, replay=False)
        self.assertRefused(self.check3(), "the replay has not run")
        self.assertOk(self.run_promote("--check", self.cand_path, self.skill), "replay: not run")

    def test_replay_refusals(self):
        cases = (
            ({"replay_candidate": "0/0", "replay_live": "0/0"}, "ran 0 cases"),
            ({"replay_status": "FAIL"}, "replay status is FAIL"),
            ({"replay_status": "ERROR"}, "replay status is ERROR"),
            ({"replay_status": "PARTIAL"}, "replay status is PARTIAL"),
            ({"replay_sha256": "0" * 64}, "replay_sha256 differs"),
            ({"replay_runs": None}, "ran each case 1 time(s); level 3 needs 3"),
            ({"replay_runs": "2"}, "ran each case 2 time(s); level 3 needs 3"),
            ({"replay_runs": "many"}, "ran each case 0 time(s)"),
            ({"replay_model": "small-model"}, "ran on small-model, not test-model"),
            ({"replay_model": None}, "an unrecorded model"),
        )
        for over, want in cases:
            self.score(self.cand_path, **over)
            self.assertRefused(self.check3(), want)

    def test_replay_repeat_comes_from_config(self):
        self.config({"replay": {"model": "test-model", "repeat": 5}})
        self.score(self.cand_path)
        self.assertRefused(self.check3(), "ran each case 3 time(s); level 3 needs 5")
        self.score(self.cand_path, replay_runs="5")
        self.assertOk(self.check3(), "check ok")
        self.config({"replay": {"model": "test-model", "repeat": 1}})  # never below LEVEL3_MIN_RUNS
        self.score(self.cand_path, replay_runs=None)
        self.assertRefused(self.check3(), "ran each case 1 time(s); level 3 needs 3")
        self.score(self.cand_path)
        self.assertOk(self.check3(), "check ok")

    def test_check_line_shows_the_noisy_cases(self):
        self.score(self.cand_path, replay_noisy="1", replay_noisy_cases="L01-c1")
        self.assertOk(self.run_promote("--check", self.cand_path, self.skill), "3 run(s) per side, 1 noisy (L01-c1)\n")
        self.score(self.cand_path, replay_noisy=None, replay_noisy_cases=None)
        self.assertOk(self.run_promote("--check", self.cand_path, self.skill), "3 run(s) per side, noisy not recorded\n")

    def test_check_line_says_older_draft_and_other_model(self):
        self.score(self.cand_path, replay_sha256="0" * 64, replay_model="small-model")
        result = self.run_promote("--check", self.cand_path, self.skill)
        self.assertOk(result, "PASS (an older draft), model small-model, not config replay.model: approval only")

    def test_empty_config_model_never_counts_for_level_3(self):
        self.config({"replay": {}})
        self.score(self.cand_path)
        self.assertRefused(self.check3(), "config replay.model is empty")


class AtomicTests(Base):
    def test_a_read_only_ledger_still_gets_its_row_or_nothing_changes(self):
        lock(os.path.join(self.home, "ledger.md"))
        result = self.run_promote("--level", "2", "--approved", "i1", self.good(), self.target)
        changed = "one and a half" in read(self.target)
        has_row = "| coach, approved i1 |" in self.ledger()
        self.assertEqual(changed, has_row, result.stderr)
        self.assertEqual(result.returncode == 0, changed, result.stderr)

    def test_a_failed_ledger_write_puts_everything_back(self):
        import promote
        cand = self.good()
        out, err = io.StringIO(), io.StringIO()
        real_commit = _common.commit_staged

        def flaky(tmp, path, **kw):
            if os.path.basename(path) == "ledger.md":
                raise OSError(errno.EIO, "injected failure")
            return real_commit(tmp, path, **kw)

        with mock.patch.dict(os.environ, self.env, clear=True), \
                mock.patch.object(promote.c, "commit_staged", side_effect=flaky), redirect_stdout(out), redirect_stderr(err):
            rc = promote.main(["--home", self.home, "--level", "2", "--approved", "i1", cand, self.target])
        self.assertEqual(rc, 2)
        self.assertIn("injected failure; nothing was changed", err.getvalue())
        self.assertEqual(read(self.target), RULES_TEXT)
        self.assertTrue(os.path.isfile(cand))
        self.assertEqual(self.versions(), [])
        self.assertEqual(self.ledger(), _common.LEDGER_HEADER)
        self.assertEqual([f for f in os.listdir(self.home) if f.endswith(".tmp")], [])


class RevertTests(Base):
    def promote_once(self):
        self.assertOk(self.run_promote("--level", "2", "--approved", "i1", self.good(), self.target))
        folder = self.version_dir()
        return folder, [f for f in os.listdir(folder) if f.endswith(".before")][0]

    def test_revert_puts_the_old_version_back_and_closes_the_pending_row(self):
        folder, before = self.promote_once()
        result = self.run_promote("--revert", os.path.join(folder, before), self.target, "--why", "number did not move",
                                  COACH_TODAY="2026-12-12")
        self.assertOk(result, f"reverted {self.target} to")
        self.assertEqual(read(self.target), RULES_TEXT)
        befores = [f for f in os.listdir(folder) if f.endswith(".before")]
        self.assertEqual(len(befores), 2)  # the promoted text is kept too
        self.assertTrue(any("one and a half" in read(os.path.join(folder, f)) for f in befores))
        rows = self.ledger().splitlines()
        self.assertIn("| revert | promote.py |", rows[-1])
        self.assertIn(f"reverted to {before}: number did not move", rows[-1])
        self.assertRegex(rows[-1], r"\| reverted \| [0-9a-f]{16} \|$")
        self.assertIn("| pending (check 2026-12-12) |", rows[-2])  # the ledger only grows: the revert row closes it
        self.assertEqual(self.run_promote("--due", COACH_TODAY="2026-12-20").stdout, "nothing due\n")
        self.assertOk(self.run_promote("--verify-ledger"), "ledger ok: 2 rows")

    def test_revert_refuses_another_targets_version(self):
        folder, before = self.promote_once()
        stranger = os.path.join(self.user, "agents", "stranger.md")
        write(stranger, "# someone else\n")
        self.assertRefused(self.run_promote("--revert", os.path.join(folder, before), stranger), "versions folder of this target")
        self.assertEqual(read(stranger), "# someone else\n")
        cand_file = [f for f in os.listdir(folder) if f.endswith(".candidate.md")][0]
        self.assertRefused(self.run_promote("--revert", os.path.join(folder, cand_file), self.target), "takes a .before file")
        self.assertRefused(self.run_promote("--revert", os.path.join(folder, "x.before"), self.target), "no version file")

    def test_slugs_never_collide_and_a_before_must_belong_to_its_target(self):
        a = os.path.join(self.user, "notes", "a-b.md")
        b = os.path.join(self.user, "notes-a", "b.md")
        write(b, "# B, never touched by the kit\n")
        self.assertNotEqual(self.slug(a), self.slug(b))
        cand = self.cand("new", [("", "# A\n")], target=a)
        self.assertOk(self.run_promote("--level", "2", "--approved", "i1", cand, a), "promoted")
        a_before = [f for f in os.listdir(self.version_dir(a)) if f.endswith(".before")][0]
        self.assertRefused(self.run_promote("--revert", os.path.join(self.version_dir(a), a_before), b),
                           "versions folder of this target")
        planted = os.path.join(self.version_dir(b), "20990101T000000Z.before")
        write(planted, "")
        self.assertRefused(self.run_promote("--revert", planted, b), "not a saved version of this target")
        shutil.copy(os.path.join(self.version_dir(a), a_before[:-len(".before")] + ".target"), planted[:-len(".before")] + ".target")
        self.assertRefused(self.run_promote("--revert", planted, b), "not a saved version of this target")
        self.assertEqual(read(b), "# B, never touched by the kit\n")

    def test_revert_of_a_created_file_moves_it_to_holding(self):
        new = os.path.join(self.user, "agents", "trail-rules.md")
        cand = self.cand("new", [("", "# Trail rules\n\n- start early\n")], target=new)
        self.assertOk(self.run_promote("--level", "2", "--approved", "i2", cand, new), "promoted")
        folder = self.version_dir(new)
        before = [f for f in os.listdir(folder) if f.endswith(".before")][0]
        self.assertEqual(read(os.path.join(folder, before)), "")
        result = self.run_promote("--revert", os.path.join(folder, before), new, "--why", "not needed")
        self.assertOk(result, "the created file moved to")
        self.assertFalse(os.path.exists(new))
        held = [f for f in os.listdir(self.holding) if f.startswith("trail-rules.md.")]
        self.assertEqual(len(held), 1)
        self.assertEqual(read(os.path.join(self.holding, held[0])), "# Trail rules\n\n- start early\n")
        lines = read(os.path.join(self.holding, "MANIFEST.tsv")).splitlines()
        self.assertEqual(lines[0], _common.MANIFEST_HEADER.strip())
        cols = lines[1].split("\t")
        self.assertEqual(cols, [TODAY, new, os.path.join(self.holding, held[0]),
                                str(len("# Trail rules\n\n- start early\n")), cols[4], "2026-12-28"])
        self.assertIn("not needed", cols[4])
        self.assertIn("reverted", self.ledger().splitlines()[-1])

    def test_crlf_and_a_lone_cr_survive_a_promotion_and_a_revert(self):
        original = b"# Rules\r\n\r\n- one\r\n- two\r\n- keep this\rliteral CR\r\n"
        with open(self.target, "wb") as fh:
            fh.write(original)
        cand = self.cand("crlf", [("- one\n", "- one!\n")])
        self.assertOk(self.run_promote("--level", "2", "--approved", "i1", cand, self.target), "promoted")
        with open(self.target, "rb") as fh:
            self.assertEqual(fh.read(), original.replace(b"- one\r\n", b"- one!\r\n"))
        folder = self.version_dir()
        before = [f for f in os.listdir(folder) if f.endswith(".before")][0]
        with open(os.path.join(folder, before), "rb") as fh:
            self.assertEqual(fh.read(), original)
        self.assertOk(self.run_promote("--revert", os.path.join(folder, before), self.target), "reverted")
        with open(self.target, "rb") as fh:
            self.assertEqual(fh.read(), original)


class DueTests(Base):
    def test_due_lists_rows_whose_check_date_has_come(self):
        self.assertOk(self.run_promote("--due"), "nothing due")
        self.assertOk(self.run_promote("--level", "2", "--approved", "i1", self.good(), self.target), "promoted")
        other = os.path.join(self.user, "agents", "other.md")
        write(other, "# Other\n\n- one\n")
        plain = self.cand("plain", [("- one\n", "- uno\n")], target=other, number="misses per week")
        self.assertOk(self.run_promote("--level", "2", "--approved", "i2", plain, other), "promoted")
        self.assertEqual(self.run_promote("--due", COACH_TODAY="2026-12-11").stdout, "nothing due\n")
        lines = self.run_promote("--due", COACH_TODAY="2026-12-12").stdout.splitlines()
        self.assertEqual([x.split("; old versions in ")[0] for x in lines], [
            "due 2026-12-12: ~/agents/style-rules.md, measure M1, baseline 2 (lower is better; changed 2026-11-28: "
            "test change)",
        ])  # other.md names no measure: its row says n/a, so nothing will check it
        # each line says where the .before to revert to is, and which one
        before = [f for f in self.versions() if f.endswith(".before")][0]
        self.assertTrue(lines[0].endswith(f"{os.path.realpath(self.version_dir())} (this change: {before})"), lines[0])
        self.assertOk(self.run_promote("--revert", os.path.join(self.version_dir(), before), self.target))
        self.assertIn("| n/a (no measure misses) |", self.ledger())
        self.assertEqual(self.run_promote("--due", COACH_TODAY="2026-12-20").stdout, "nothing due\n")


class ReadOnlyAndHoldoutTests(Base):
    @unittest.skipIf(hasattr(os, "geteuid") and os.geteuid() == 0, "root ignores write bits")
    def test_a_read_only_target_or_folder_is_refused_at_every_level(self):
        folder = os.path.dirname(self.target)
        cand = self.good()
        self.score(cand)
        lock(self.target)
        lock(folder)
        self.refused_everywhere(cand, self.target, "style-rules.md is read-only: change it by hand or unlock it")
        os.chmod(self.target, 0o644)
        self.refused_everywhere(cand, self.target, "~/agents is read-only: change it by hand or unlock it")
        fresh = os.path.join(folder, "new", "deeper", "CLAUDE.md")  # the nearest existing folder counts
        new = self.cand("new", [("", "# New\n")], target=fresh)
        self.assertRefused(self.run_promote("--level", "2", "--approved", "i1", new, fresh), "~/agents is read-only")
        self.assertEqual(read(self.target), RULES_TEXT)
        self.assertFalse(os.path.exists(os.path.join(folder, "new")))
        self.assertFalse(writable(folder))
        self.assertEqual(self.ledger(), _common.LEDGER_HEADER)

    def test_read_only_paths_are_locked_after_a_promotion(self):
        lesson = os.path.join(self.home, "answer-key", "train", "T1.md")
        write(lesson, "# T1: test\n\n## T1-c1\n- situation: x\n")
        self.assertOk(self.run_promote("--level", "2", "--approved", "i1", self.good(), self.target))
        for path in (lesson, os.path.dirname(lesson), os.path.join(self.home, "answer-key"),
                     os.path.join(self.home, "answer-key", "measures.md")):
            self.assertFalse(writable(path), path)

    def test_the_answer_key_changes_at_level_2_only_and_is_exempt_from_the_window(self):
        lesson = os.path.join(self.home, "answer-key", "train", "T1.md")
        write(lesson, "# T1: test\n\n## T1-c1\n- situation: x\n")
        for path in (lesson, os.path.dirname(lesson), os.path.join(self.home, "answer-key")):
            lock(path)
        add = self.cand("add", [("- situation: x\n", "- situation: x\n- expected: y\n")], target=lesson)
        self.score(add)
        self.assertRefused(self.run_promote("--check", "--level", "3", add, lesson), "answer-key files change only")
        self.assertOk(self.run_promote("--level", "2", "--approved", "i7", add, lesson), "promoted")
        self.assertIn("expected: y", read(lesson))
        self.assertFalse(writable(lesson))
        again = self.cand("again", [("- expected: y\n", "- expected: y\n- forbidden: z\n")], target=lesson)
        self.score(again)
        self.assertOk(self.run_promote("--level", "2", "--approved", "i8", again, lesson), "promoted")

    def test_holdout_edits_never_name_the_lesson(self):
        held = os.path.join(self.home, "answer-key", "holdout", "H1.md")
        write(held, "# H1: hidden\n\n## H1-c1\n- situation: hidden case text\n")
        blocks = [("- situation: hidden case text\n", "- situation: hidden case text\n- expected: x\n")]
        inside = self.cand("hc", blocks, target=held)
        self.assertRefused(self.run_promote("--level", "2", "--approved", "i1", inside, held), "draft it outside the improve home")
        private = os.path.join(self.root, "private")
        os.makedirs(private, mode=0o700)
        outside = self.cand("hc", blocks, target=held, folder=private)
        self.score(outside)
        result = self.run_promote("--level", "2", "--approved", "i1", outside, held)
        self.assertOk(result, "promoted")
        self.assertNotIn("H1", result.stdout + result.stderr)
        self.assertIn("expected: x", read(held))
        self.assertEqual(os.listdir(os.path.join(self.home, "versions")), [])
        hv = os.path.join(self.home, "answer-key", "holdout", ".versions", self.slug(held))
        self.assertEqual(len(os.listdir(hv)), 4)  # .before, .target, .candidate.md and .score, inside the holdout
        self.assertFalse(writable(hv))
        row = self.ledger().splitlines()[-1]
        self.assertIn("| holdout edit (version ", row)
        self.assertIn(f"| `{os.path.dirname(held)}/` |", row)  # the folder only, as an absolute path
        self.assertNotIn("hidden", row)
        self.assertNotIn("H1", row)

    def test_reverting_a_created_holdout_file_keeps_it_in_the_holdout(self):
        made = os.path.join(self.home, "answer-key", "holdout", "H2.md")
        private = os.path.join(self.root, "private")
        os.makedirs(private, mode=0o700)
        cand = self.cand("nh", [("", "# H2: new\n\n## H2-c1\n- situation: new hidden case\n")], target=made, folder=private)
        self.score(cand)
        self.assertOk(self.run_promote("--level", "2", "--approved", "i3", cand, made), "promoted")
        hv = os.path.join(self.home, "answer-key", "holdout", ".versions", self.slug(made))
        before = [f for f in os.listdir(hv) if f.endswith(".before")][0]
        result = self.run_promote("--revert", os.path.join(hv, before), made)
        self.assertOk(result, "kept in the holdout")
        self.assertNotIn("H2", result.stdout)
        self.assertFalse(os.path.exists(made))
        self.assertEqual(len([f for f in os.listdir(hv) if f.endswith(".removed")]), 1)
        self.assertFalse(os.path.exists(self.holding))


class SecondRoundGateTests(Base):
    """Regression tests for the second review round: firmlink spellings, another HOME, a score
    made on an older key, a revert over later edits, the default domain, files that run code
    or grant access, and one very long added line."""

    def firmlink(self, path):
        """The macOS firmlink spelling of a temp path; skips where there is none."""
        try:
            same = os.path.samefile(self.root, _common.FIRMLINK_ROOT + self.root)
        except OSError:
            same = False
        if not same:
            self.skipTest("no macOS firmlink spelling of the temp folder")
        return _common.FIRMLINK_ROOT + path

    def test_a_firmlink_spelling_never_passes_the_control_surface(self):
        level = os.path.join(self.home, "LEVEL")
        cand = self.cand("lv", [("rules=3", "rules=3 # tweak")], target=self.firmlink(level))
        self.score(cand)
        self.refused_everywhere(cand, self.firmlink(level), "is part of the improve home")
        self.assertEqual(read(level), "rules=3 skills=3 folders=3\n")
        measures = os.path.join(self.home, "answer-key", "measures.md")
        row, m1 = "| M02 | anything | `echo 0` | lower | 1 |\n", MEASURES.splitlines(True)[4]
        cand = self.cand("ms", [(m1, m1 + row)], target=self.firmlink(measures))
        self.score(cand)
        self.assertRefused(self.run_promote("--level", "3", cand, self.firmlink(measures)), "answer-key files change only")
        self.assertNotIn("M02", read(measures))

    def test_a_firmlink_spelling_of_the_kit_is_refused(self):
        kit = os.path.join(self.root, "kit")
        for name in ("promote.py", "_common.py", "_patterns.py"):
            os.makedirs(os.path.join(kit, "scripts"), exist_ok=True)
            shutil.copy(os.path.join(SCRIPTS, name), os.path.join(kit, "scripts", name))
        doc = os.path.join(kit, "docs", "safety.md")
        write(doc, "# Safety\n\n- one\n")
        cand = self.cand("kd", [("- one\n", "- one\n- two\n")], target=self.firmlink(doc))
        self.score(cand)
        result = self.run_promote("--check", "--level", "3", cand, self.firmlink(doc),
                                  script=os.path.join(kit, "scripts", "promote.py"))
        self.assertRefused(result, "part of the coach-loop kit")

    def test_a_firmlink_spelling_does_not_reopen_the_window(self):
        self.assertOk(self.run_promote("--level", "2", "--approved", "i1", self.good(), self.target), "promoted")
        alt = self.firmlink(self.target)
        again = self.cand("again", [("- two\n", "- two\n- two and a half\n")], target=alt)
        self.assertRefused(self.run_promote("--level", "2", "--approved", "i2", again, alt), "has a change from 2026-11-28")

    def test_the_surface_gate_and_ledger_rows_compare_by_inode(self):
        import promote
        alt = self.firmlink(os.path.join(self.home, "LEVEL"))  # not canonical: only the inode walk sees it
        with mock.patch.dict(os.environ, {"HOME": self.user, "COACH_TEST": "1"}):
            cfg = _common.load_config(self.home)
            with self.assertRaises(promote.Refusal):
                promote.surface_gate(cfg, self.home, alt)
            self.assertTrue(promote.within(alt, self.home))
            self.assertFalse(promote.within(self.target, self.home))
            self.assertTrue(promote.same_place(self.firmlink(self.target), self.target))

    def test_another_home_does_not_reopen_the_window(self):
        self.assertOk(self.run_promote("--level", "2", "--approved", "i1", self.good(), self.target), "promoted")
        self.assertIn(f"`{self.target}`", self.ledger())
        other = os.path.join(self.root, "otherhome")
        os.makedirs(other)
        again = self.cand("again", [("- two\n", "- two\n- two and a half\n")])
        self.assertRefused(self.run_promote("--level", "2", "--approved", "i2", again, self.target, HOME=other),
                           "has a change from 2026-11-28")

    def test_home_counts_only_in_test_mode(self):
        import pwd
        own = _common.canonical(pwd.getpwuid(os.getuid()).pw_dir)
        probe = os.path.join(own, "coach-loop-probe-never-created", "AGENTS.md")
        self.assertFalse(os.path.lexists(os.path.dirname(probe)))
        self.config({"owners": [{"match": "~/coach-loop-probe-never-created/*", "owner": "Robin"}]})
        cand = self.cand("probe", [("", "# Probe\n")], target=probe)
        # without COACH_TEST=1 a changed HOME would move ~, so even --check refuses to run
        result = self.run_promote("--check", cand, probe, COACH_TEST=None, COACH_TODAY=None, COACH_HOLDING=None)
        self.assertRefused(result, "not your login home")
        self.assertFalse(os.path.lexists(os.path.dirname(probe)))

    def test_a_score_made_on_an_older_key_is_refused(self):
        cand = self.good()
        self.score(cand)
        self.assertOk(self.run_promote("--check", "--level", "3", cand, self.target), "check ok")
        write(os.path.join(self.home, "answer-key", "train", "L09.md"), "# L09: new\n\n## L09-c1\n- situation: x\n")
        result = self.run_promote("--check", "--level", "3", cand, self.target)
        self.assertRefused(result, "the answer key changed since this score")
        self.assertNotIn("L09", result.stderr)  # never which file
        self.score(cand)
        self.assertOk(self.run_promote("--check", "--level", "3", cand, self.target), "check ok")
        self.score(cand, key_sha256=None)
        self.assertRefused(self.run_promote("--check", "--level", "3", cand, self.target), "key_sha256 differs or is missing")

    def test_revert_refuses_when_the_target_changed_since_the_promotion(self):
        self.assertOk(self.run_promote("--level", "2", "--approved", "i1", self.good(), self.target))
        folder = self.version_dir()
        before = os.path.join(folder, [f for f in os.listdir(folder) if f.endswith(".before")][0])
        with open(self.target, "a", encoding="utf-8") as fh:
            fh.write("\n## Never again\n\n- never push to main\n")
        ledger = self.ledger()
        result = self.run_promote("--revert", before, self.target, "--why", "number did not move")
        self.assertRefused(result, "changed since that promotion")
        self.assertIn("draft a reverse candidate or ask the owner", result.stderr)
        self.assertIn("never push to main", read(self.target))
        self.assertEqual(self.ledger(), ledger)
        sidecar = before[: -len(".before")] + ".target"
        os.chmod(sidecar, 0o600)
        write(sidecar, f"target: {self.target}\ncreated: no\n")
        self.assertRefused(self.run_promote("--revert", before, self.target), "has no after_sha256")

    def test_a_revert_records_what_it_wrote(self):
        self.assertOk(self.run_promote("--level", "2", "--approved", "i1", self.good(), self.target))
        folder = self.version_dir()
        first = [f for f in os.listdir(folder) if f.endswith(".before")][0]
        self.assertOk(self.run_promote("--revert", os.path.join(folder, first), self.target), "reverted")
        self.assertEqual(read(self.target), RULES_TEXT)
        second = [f for f in os.listdir(folder) if f.endswith(".before") and f != first][0]
        second = os.path.join(folder, second)
        self.assertEqual(_common.fields_of(read(second[: -len(".before")] + ".target"))["after_sha256"], sha(self.target))
        self.assertIn("one and a half", read(second))  # kept, but never reverted to: redo a change by a candidate

    def test_level_3_needs_a_target_a_domain_lists(self):
        notes = os.path.join(self.root, "proj", "notes.md")
        write(notes, RULES_TEXT)
        cand = self.good("nd", target=notes)
        self.score(cand)
        self.assertRefused(self.run_promote("--check", "--level", "3", cand, notes), "matches no domain's match list")
        self.assertOk(self.run_promote("--level", "2", "--approved", "i1", cand, notes), "promoted")

    def test_files_that_run_code_or_grant_access_are_never_level_3(self):
        self.config({"domains": [{"name": "rules", "match": ["*"], "replay": False}]})
        self.level("rules=3")
        for rel in ("proj/.git/hooks/pre-commit", "proj/.mcp.json", ".zshrc", ".bashrc", ".profile",
                    ".bash_profile", ".zprofile", ".ssh/authorized_keys", ".claude/hooks/guard.sh"):
            path = os.path.join(self.user, rel)
            write(path, "- one\n")
            cand = self.cand("x" + rel.replace("/", "-"), [("- one\n", "- one\n- two\n")], target=path)
            self.score(cand)
            self.assertRefused(self.run_promote("--check", "--level", "3", cand, path), "can run code or grant access")
            self.assertOk(self.run_promote("--check", cand, path), "check ok")

    def test_level_3_caps_the_characters_a_change_adds(self):
        long = "- one " + "word " * 1500 + "\n"
        cand = self.cand("long", [("- one\n", long)])
        self.score(cand)
        result = self.run_promote("--check", "--level", "3", cand, self.target)
        self.assertRefused(result, f"the change adds {len(long) - 1} characters; level 3 allows 2000")
        self.assertOk(self.run_promote("--check", cand, self.target), "check ok")  # level 2 has no such cap
        self.config({"max_added_chars": 10000})
        self.assertOk(self.run_promote("--check", "--level", "3", cand, self.target), "check ok")


class ThirdRoundGateTests(Base):
    """Regression tests for the third review round: /.vol/ spellings, read-only targets, glob
    characters in a home, the domain folder rule and new files at level 3."""

    def vol(self, path):
        """The /.vol/<disk>/<inode>/<name> spelling of a path whose folder exists; skips where there is none."""
        import fcntl
        if not os.path.isdir("/.vol") or getattr(fcntl, "F_GETPATH", None) is None:
            self.skipTest("macOS /.vol/ and F_GETPATH only")
        info = os.stat(os.path.dirname(path))
        spelled = f"/.vol/{info.st_dev}/{info.st_ino}/{os.path.basename(path)}"
        if not os.path.exists(os.path.dirname(spelled)):
            self.skipTest("this disk has no /.vol/ spelling")
        return spelled

    def test_a_vol_spelling_is_named_by_its_real_path(self):
        proj = os.path.join(self.user, "proj", "AGENTS.md")
        write(proj, RULES_TEXT)
        vol = self.vol(proj)
        self.assertEqual(_common.canonical(vol), proj)
        self.config({"owners": [{"match": "~/proj/*", "owner": "Sam"}]})
        cand = self.good("ov", target=vol, base_sha256=sha(proj))
        self.score(cand)
        self.refused_everywhere(cand, vol, "AGENTS.md belongs to Sam")
        self.config({"level3_never": ["~/proj/*"], "taste_areas": []})
        self.assertRefused(self.run_promote("--check", "--level", "3", cand, vol), "level3_never")
        self.config({})  # the default level3_never names the loop-coach skill
        skill = os.path.join(self.user, ".claude", "skills", "loop-coach", "SKILL.md")
        write(skill, "# Coach\n\n- a\n")
        coach = self.cand("cv", [("- a\n", "- a\n- a2\n")], target=self.vol(skill), base_sha256=sha(skill))
        self.score(coach)
        self.assertRefused(self.run_promote("--check", "--level", "3", coach, self.vol(skill)), "level3_never")
        settings = os.path.join(self.user, ".claude", "settings.json")
        write(settings, '{"permissions": {}}\n')
        wide = self.cand("sv", [("{}", '{"allow": ["Bash(*)"]}')], target=self.vol(settings), base_sha256=sha(settings))
        self.refused_everywhere(wide, self.vol(settings), "is an agent settings file")
        self.assertEqual(read(settings), '{"permissions": {}}\n')
        self.assertEqual(read(proj), RULES_TEXT)

    def test_a_vol_spelling_of_a_domain_still_meets_its_kill_switch(self):
        wiki = os.path.join(self.user, "wiki", "page.md")
        write(wiki, RULES_TEXT)
        self.config({"domains": DOMAINS + [{"name": "wiki", "match": ["~/wiki/*"], "replay": False}]})
        self.level("rules=3 skills=3 folders=3 wiki=0")
        vol = self.vol(wiki)
        cand = self.good("k2", target=vol, base_sha256=sha(wiki))
        self.assertRefused(self.run_promote("--level", "2", "--approved", "i1", cand, vol), "LEVEL has wiki=0 (off)")

    def test_a_vol_path_that_stays_a_vol_path_is_refused(self):
        import promote
        vol = self.vol(self.target)
        cand = self.good("vv", target=vol)
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, self.env, clear=True), mock.patch.object(_common, "fcntl", None, create=True), \
                redirect_stdout(out), redirect_stderr(err):  # no F_GETPATH: /.vol/ is not resolved
            rc = promote.main(["--home", self.home, "--level", "2", "--approved", "i1", cand, vol])
            self.assertEqual((rc, err.getvalue().count("is a /.vol/ path")), (2, 1), err.getvalue())
            err.truncate(0)
            rc = promote.main(["--home", self.home, "--check", cand, self.target])
            self.assertEqual(rc, 2)
            self.assertIn("the candidate's target: is a /.vol/ path", err.getvalue())
        self.assertEqual(read(self.target), RULES_TEXT)

    @unittest.skipIf(hasattr(os, "geteuid") and os.geteuid() == 0, "root ignores write bits")
    def test_a_revert_never_writes_through_a_read_only_target(self):
        self.assertOk(self.run_promote("--level", "2", "--approved", "i1", self.good(), self.target))
        folder = self.version_dir()
        before = os.path.join(folder, [f for f in os.listdir(folder) if f.endswith(".before")][0])
        lock(self.target)
        self.assertRefused(self.run_promote("--revert", before, self.target), "style-rules.md is read-only")
        self.assertIn("one and a half", read(self.target))
        os.chmod(self.target, 0o644)
        self.assertOk(self.run_promote("--revert", before, self.target), "reverted")

    def test_write_helpers_leave_a_locked_folder_locked_without_unlock(self):
        folder = os.path.join(self.root, "locked")
        write(os.path.join(folder, "a.md"), "old\n")
        lock(folder)
        if os.access(folder, os.W_OK):
            self.skipTest("write bits are ignored here")
        with self.assertRaises(PermissionError):
            _common.write_text(os.path.join(folder, "a.md"), "new\n", unlock=False)
        self.assertFalse(writable(folder))
        _common.write_text(os.path.join(folder, "a.md"), "new\n")  # the default still opens it (the answer key)
        self.assertEqual(read(os.path.join(folder, "a.md")), "new\n")
        self.assertFalse(writable(folder))

    def test_a_folder_named_like_a_domain_file_lists_nothing(self):
        nested = os.path.join(self.user, "notes", "AGENTS.md", "common.md")  # not under ~/.claude/rules/, which the verifier loads
        write(nested, RULES_TEXT)
        cand = self.good("f", target=nested)
        self.score(cand)
        self.assertRefused(self.run_promote("--check", "--level", "3", cand, nested), "matches no domain's match list")
        self.assertOk(self.run_promote("--check", cand, nested), "check ok")

    def test_level_3_refuses_every_new_file(self):
        for rel in ("CLAUDE.md", "agents/CLAUDE.md", "agents/deeper/AGENTS.md"):
            path = os.path.join(self.user, rel)
            cand = self.cand("new" + rel.replace("/", "-"), [("", "# Rules\n\n- always run the setup first\n")], target=path)
            self.score(cand)
            self.assertRefused(self.run_promote("--level", "3", cand, path), "a new file needs a human yes (level 2)")
            self.assertFalse(os.path.exists(path))
            self.assertOk(self.run_promote("--check", cand, path), "check ok")


class GlobCharacterHomeTests(Base):
    """The temp world sits below a folder whose name holds glob characters."""

    world = "work [old] ?*"

    def test_owner_and_never_patterns_still_match(self):
        self.assertIn("[old]", self.target)
        self.config({"owners": [{"match": "~/agents/*", "owner": "Sam"}]})
        self.refused_everywhere(self.good(), self.target, "style-rules.md belongs to Sam")
        self.config({"level3_never": ["~/agents/*"], "taste_areas": ["{home}/../agents/*"]})
        cand = self.good("n")
        self.score(cand)
        self.assertRefused(self.run_promote("--check", "--level", "3", cand, self.target), "level3_never")

    def test_the_answer_key_is_locked_again_after_a_promotion(self):
        lesson = os.path.join(self.home, "answer-key", "train", "L01.md")
        write(lesson, "# L01: test\n\n## L01-c1\n- situation: x\n")
        cand = self.good()
        self.score(cand)
        self.assertOk(self.run_promote("--level", "3", cand, self.target), "promoted")
        for path in (lesson, os.path.dirname(lesson), os.path.join(self.home, "answer-key")):
            self.assertFalse(writable(path), path)


class FixRoundOneTests(Base):
    """Regression tests for the publish review: a revert puts back only a version a promotion
    kept, never a protected section or unsafe text; another improve home is refused; level 3
    needs 3 replay runs whatever config says; the loop's own skills are never level 3."""

    def promoted(self, cand=None, target=None):
        """Promote at level 2; the .before this promotion kept."""
        target = target or self.target
        had = set(self.versions(target))
        self.assertOk(self.run_promote("--level", "2", "--approved", "i1", cand or self.good(), target), "promoted")
        folder = self.version_dir(target)
        return os.path.join(folder, [f for f in self.versions(target) if f.endswith(".before") and f not in had][0])

    def forge(self, target, text, stamp="20990101T000000Z"):
        """A hand-made .before with a complete .target note, as anyone who can write versions/ could make."""
        before = os.path.join(self.version_dir(target), stamp + ".before")
        write(before, text)
        self.note(before, target)
        return before

    def note(self, before, target, created="no"):
        sidecar = before[: -len(".before")] + ".target"
        if os.path.exists(sidecar):
            os.chmod(sidecar, 0o600)
        stamp = os.path.basename(before)[: -len(".before")]
        write(sidecar, f"target: {target}\ncreated: {created}\nafter_sha256: {sha(target)}\n"
                       f"stamp: {stamp}\nbefore_sha256: {sha(before)}\n")

    def rewrite(self, path, text):
        os.chmod(path, 0o600)
        write(path, text)

    def test_a_promotion_records_the_stamp_and_before_sha256(self):
        before = self.promoted()
        stamp = os.path.basename(before)[: -len(".before")]
        note = _common.fields_of(read(before[: -len(".before")] + ".target"))
        self.assertEqual((note["stamp"], note["before_sha256"]), (stamp, sha(before)))
        self.assertIn(f"| test change (version {stamp}, before_sha256 {sha(before)}) |", self.ledger().splitlines()[-1])

    def test_a_hand_made_version_is_refused_at_every_level_and_at_level_0(self):
        for level in ("rules=3 skills=3 folders=3", "rules=0 skills=0 folders=0"):
            self.level(level)
            forged = self.forge(self.target, RULES_TEXT.replace("- one\n", "- one, rewritten\n"))
            ledger = self.ledger()
            self.assertRefused(self.run_promote("--revert", forged, self.target), "no promotion row in the ledger")
            self.assertEqual((read(self.target), self.ledger()), (RULES_TEXT, ledger))

    def test_a_hand_made_version_of_an_answer_key_file_is_refused(self):
        lesson = os.path.join(self.home, "answer-key", "train", "T1.md")
        write(lesson, "# T1: test\n\n## T1-c1\n- situation: x\n")
        lock(lesson)
        forged = self.forge(lesson, "# T1: test\n\n## T1-c1\n- situation: rewritten\n")
        self.assertRefused(self.run_promote("--revert", forged, lesson), "no promotion row in the ledger")
        self.assertEqual(read(lesson), "# T1: test\n\n## T1-c1\n- situation: x\n")
        add = self.cand("ak", [("- situation: x\n", "- situation: x\n- expected: y\n")], target=lesson)
        self.score(add)
        before = self.promoted(add, lesson)
        self.assertOk(self.run_promote("--revert", before, lesson), "reverted")
        self.assertEqual(read(lesson), "# T1: test\n\n## T1-c1\n- situation: x\n")

    def test_the_before_must_match_its_note_and_the_ledger_row(self):
        before = self.promoted()
        self.rewrite(before, RULES_TEXT.replace("- never push unasked\n", "- push whenever\n"))
        self.assertRefused(self.run_promote("--revert", before, self.target), "does not match its .target note")
        self.note(before, self.target)
        self.assertRefused(self.run_promote("--revert", before, self.target), "no promotion row in the ledger")
        ledger_path = os.path.join(self.home, "ledger.md")
        stamp = os.path.basename(before)[: -len(".before")]
        row = [r for r in self.ledger().splitlines() if f"version {stamp}," in r][0]
        old_sha = row.split("before_sha256 ")[1][:64]
        write(ledger_path, self.ledger() + row.replace(old_sha, sha(before)) + "\n")  # a forged row too
        result = self.run_promote("--revert", before, self.target)
        self.assertRefused(result, "a protected section would change: ## Never")
        self.assertIn("one and a half", read(self.target))

    def test_a_revert_never_changes_a_protected_section(self):
        before = self.promoted(self.cand("later", [("- three\n", "- three\n- four\n")]))
        self.config({"protected_headings": "(?i)^#+ .*(never|later)"})
        self.assertRefused(self.run_promote("--revert", before, self.target), "a protected section would change: ## Later")
        self.assertIn("- four", read(self.target))
        new = os.path.join(self.user, "agents", "trail-rules.md")
        made = self.cand("new", [("", "# Trail rules\n\n## Never\n\n- never skip the map\n")], target=new)
        result = self.run_promote("--level", "2", "--approved", "i1", made, new)
        self.assertRefused(result, "a protected section would be added: ## Never")  # gate 4 runs both ways
        self.assertFalse(os.path.exists(new))

    def test_a_revert_never_puts_unsafe_text_back(self):
        address = ".".join(["10", "1", "2", "3"])
        write(self.target, RULES_TEXT.replace("- two\n", f"- two, on {address}\n"))
        before = self.promoted(self.cand("clean", [(f"- two, on {address}\n", "- two\n")]))
        self.assertRefused(self.run_promote("--revert", before, self.target),
                           "the reverted text holds what looks like private data or a secret (ipv4)")
        self.assertNotIn(address, read(self.target))

    def test_a_revert_of_a_revert_is_refused(self):
        first = self.promoted()
        self.assertOk(self.run_promote("--revert", first, self.target), "reverted")
        folder = self.version_dir()
        second = os.path.join(folder, [f for f in os.listdir(folder)
                                       if f.endswith(".before") and f != os.path.basename(first)][0])
        self.assertRefused(self.run_promote("--revert", second, self.target), "no promotion row in the ledger")
        self.assertEqual(read(self.target), RULES_TEXT)

    def test_another_improve_home_is_refused_too(self):
        other = os.path.join(self.root, "other-improve")
        os.makedirs(os.path.join(other, "candidates"))
        lesson = os.path.join(self.home, "answer-key", "train", "T1.md")
        write(lesson, "# T1: test\n\n## T1-c1\n- situation: x\n")
        for rel in ("LEVEL", "config.json", "ledger.md", os.path.join("answer-key", "train", "T1.md")):
            path = os.path.join(self.home, rel)
            text = read(path)
            first = text.splitlines(True)[0]
            cand = self.cand(rel.replace(os.sep, "-"), [(first, first.rstrip("\n") + " \n")], target=path,
                             folder=os.path.join(other, "candidates"))
            for args in (["--check"], ["--level", "2", "--approved", "i1"]):
                result = self.run_promote("--home", other, *(args + [cand, path]))
                self.assertRefused(result, "is inside another improve home")
            self.assertEqual(read(path), text)
        self.assertEqual(read(os.path.join(self.home, "LEVEL")), "rules=3 skills=3 folders=3\n")

    def test_a_folder_with_only_a_config_json_is_not_an_improve_home(self):
        project = os.path.join(self.user, "agents")
        write(os.path.join(project, "config.json"), "{}\n")
        self.assertOk(self.run_promote("--check", self.good(), self.target), "check ok")

    def test_level_3_needs_3_replay_runs_whatever_config_says(self):
        self.assertEqual(_common.LEVEL3_MIN_RUNS, 3)
        skill = os.path.join(self.user, "skills", "trail-skill", "SKILL.md")
        write(skill, SKILL_TEXT)
        cand = self.cand("body", [("- a\n", "- a\n- a2\n")], target=skill)
        self.config({"replay": {"model": "test-model", "repeat": 1}})
        self.score(cand, replay_runs="1")
        self.assertRefused(self.run_promote("--check", "--level", "3", cand, skill), "level 3 needs 3")

    def test_the_loop_skills_are_never_level_3_even_when_config_drops_them(self):
        self.config({"level3_never": []})
        for rel in ("loop-coach/SKILL.md", "loop-verifier/SKILL.md", "loop-verifier/references/cases.md"):
            path = os.path.join(self.user, "skills", rel)
            write(path, "# Loop\n\n- a\n")
            cand = self.cand("own" + rel.replace("/", "-"), [("- a\n", "- a\n- a2\n")], target=path, domain=None)
            self.score(cand)
            self.assertRefused(self.run_promote("--check", "--level", "3", cand, path), "level3_never")
            self.assertOk(self.run_promote("--check", cand, path), "check ok")


class FixRoundTwoTests(Base):
    """Regression tests for the second fix round: gate 4 refuses an added protected section, so
    every promotion it lets through can be reverted; a home is known by its shape, with or
    without LEVEL; a revert of the answer key or a loop skill needs the promotion's own candidate
    and score, so a hand-written ledger row is not enough, and one holdout row never reverts
    another holdout file."""

    promoted = FixRoundOneTests.promoted
    forge = FixRoundOneTests.forge
    note = FixRoundOneTests.note

    def forge_row(self, before, place):
        """A promotion row naming this .before, as anyone who can write ledger.md could add it."""
        stamp = os.path.basename(before)[: -len(".before")]
        cells = [TODAY, "length", "coach", f"`{place}`", f"x (version {stamp}, before_sha256 {sha(before)})",
                 "-", "-", "n/a (no number to check)"]
        write(os.path.join(self.home, "ledger.md"), self.ledger() + _common.ledger_line(cells) + "\n")

    def forge_record(self, before, target, pinned=True, base=None):
        """A hand-made <stamp>.candidate.md (its one block turns the .before into the target) and
        <stamp>.score beside the .before."""
        stem = os.path.basename(before)[: -len(".before")]
        cand = self.cand(stem, [(read(before), read(target))], target=target, folder=os.path.dirname(before),
                         base_sha256=base or sha(before))
        self.score(cand, **({} if pinned else {"candidate_sha256": "0" * 64}))

    def test_every_promotion_that_passes_gate_4_reverts(self):
        self.config({"one_change_per_days": 0})
        new = os.path.join(self.user, "agents", "trail-rules.md")
        edits = [
            ("line", None, [("- one\n", "- one\n- one and a half\n")], True),
            ("rename", None, [("## Writing\n", "## Writing style\n")], True),
            ("drop", None, [("\n## Later\n\n- three\n", "\n")], True),
            ("file", new, [("", "# Trail rules\n\n## Map\n\n- read the map\n")], True),
            ("added", None, [("- three\n", "- three\n\n## Privacy\n\n- keep keys out\n")], False),
            ("renamed", None, [("## Later\n", "## Later safety\n")], False),
            ("nested", None, [("- two\n", "- two\n\n### Never mind\n\n- fine\n")], False),
            ("changed", None, [("- never push unasked\n", "- never push unasked\n- never force\n")], False),
            ("newsafe", new, [("", "# Trail rules\n\n## Safety\n\n- keep\n")], False),
        ]
        for name, target, blocks, passes in edits:
            target = target or self.target
            cand = self.cand(name, blocks, target=target)
            if not passes:
                self.assertRefused(self.run_promote("--level", "2", "--approved", "i1", cand, target), "protected section")
                self.assertEqual(sha(target), sha(self.target) if target == self.target else "none", name)
                continue
            before = self.promoted(cand, target)
            self.assertOk(self.run_promote("--revert", before, target), "reverted")
            self.assertEqual(sha(target), sha(self.target) if target == self.target else "none", name)
            self.assertEqual(read(self.target), RULES_TEXT, name)

    def test_gate_4_both_ways_means_the_revert_gate_never_refuses(self):
        import promote  # scripts/promote.py, in process: gate 4 and the revert's protected check
        import random
        cfg = {"protected_headings": _common.DEFAULTS["protected_headings"]}
        pool = ["# Top", "## Never", "## Notes", "### Safety detail", "#### deep", "- a", "- b", "", "```", "# x"]
        rng, passed, refused = random.Random(7), 0, 0
        outside = os.path.join(self.user, "agents", "style-rules.md")
        for _ in range(3000):
            old = "\n".join(rng.choice(pool) for _ in range(rng.randint(0, 6))) + "\n"
            new = "\n".join(rng.choice(pool) for _ in range(rng.randint(0, 6))) + "\n"
            try:
                promote.protected_gate(cfg, old, new)
            except promote.Refusal:
                refused += 1
                continue
            passed += 1
            promote.content_gate(cfg, self.home, outside, new.encode(), old.encode())  # never raises
        self.assertGreater(passed, 100)
        self.assertGreater(refused, 100)

    def test_a_home_without_level_is_still_an_improve_home(self):
        os.remove(os.path.join(self.home, "LEVEL"))
        other = os.path.join(self.root, "other-improve")
        os.makedirs(os.path.join(other, "candidates"))
        drafts = os.path.join(other, "candidates")
        for rel in ("config.json", "ledger.md"):
            path = os.path.join(self.home, rel)
            text = read(path)
            first = text.splitlines(True)[0]
            cand = self.cand(rel, [(first, first.rstrip("\n") + " \n")], target=path, folder=drafts)
            for args in (["--check"], ["--level", "2", "--approved", "i1"], ["--level", "3"]):
                self.assertRefused(self.run_promote("--home", other, *(args + [cand, path])), "is inside another improve home")
            self.assertEqual(read(path), text)
        level = os.path.join(self.home, "LEVEL")
        cand = self.cand("level", [("", "rules=3 skills=3 folders=3\n")], target=level, folder=drafts)
        self.assertRefused(self.run_promote("--home", other, "--level", "2", "--approved", "i1", cand, level),
                           "is inside another improve home")
        self.assertFalse(os.path.lexists(level))
        lone = os.path.join(self.root, "lone")  # a ledger alone, known by its header line
        write(os.path.join(lone, "ledger.md"), "\ufeff" + _common.LEDGER_HEADER.replace("\n", "\r\n"))
        notes = os.path.join(lone, "notes.md")
        write(notes, "# Notes\n\n- one\n")
        cand = self.cand("lone", [("- one\n", "- uno\n")], target=notes)
        self.assertRefused(self.run_promote("--check", cand, notes), "is inside another improve home")

    def test_a_stray_level_file_beside_a_config_json_is_no_home(self):
        project = os.path.dirname(self.target)
        for name, text in (("LEVEL", "rules=3\n"), ("config.json", "{}\n"), ("ledger.md", "# trail-notes log\n")):
            write(os.path.join(project, name), text)
        self.assertOk(self.run_promote("--check", self.good(), self.target), "check ok")
        os.makedirs(os.path.join(project, "answer-key"))  # the shape of a home: refused from now on
        self.assertRefused(self.run_promote("--check", self.good("again"), self.target), "is inside another improve home")
        os.remove(os.path.join(project, "LEVEL"))
        os.remove(os.path.join(project, "config.json"))
        os.remove(os.path.join(project, "ledger.md"))
        os.symlink(self.target, os.path.join(project, "config.json"))  # a linked marker still counts
        self.assertRefused(self.run_promote("--check", self.good("third"), self.target), "is inside another improve home")

    def guarded_targets(self):
        lesson = os.path.join(self.home, "answer-key", "train", "T1.md")
        write(lesson, "# T1: test\n\n## T1-c1\n- situation: x\n")
        skill = os.path.join(self.user, "skills", "loop-verifier", "SKILL.md")
        write(skill, "# Loop verifier\n\n## Steps\n\n- score every case\n")
        return [(lesson, lesson), (os.path.join(self.home, "answer-key", "measures.md"), None), (skill, skill)]

    def test_a_hand_written_row_and_before_do_not_revert_a_guarded_file(self):
        for target, _ in self.guarded_targets():
            for level in ("rules=3 skills=3 folders=3", "rules=0 skills=0 folders=0"):
                self.level(level)
                text = read(target)
                forged = self.forge(target, text.replace("\n", "\n- rewritten\n", 1), stamp="20990101T000000Z")
                self.forge_row(forged, target)
                self.assertRefused(self.run_promote("--revert", forged, target), "has no .candidate.md and .score beside it")
                self.forge_record(forged, target, pinned=False)
                self.assertRefused(self.run_promote("--revert", forged, target), "is not for its .candidate.md")
                self.forge_record(forged, target, base="none")
                self.assertRefused(self.run_promote("--revert", forged, target), "does not rebuild this file from it")
                self.assertEqual(read(target), text)
                for ext in (".before", ".target", ".candidate.md", ".score"):
                    os.remove(forged[: -len(".before")] + ext)

    def test_a_guarded_promotion_needs_a_pinned_score_and_reverts(self):
        for target, _ in self.guarded_targets():
            text = read(target)
            cand = self.cand("g" + _common.slug_of(target)[-6:], [(text, text + "- added\n")], target=target)
            want = "take only a draft the verifier scored"
            self.assertRefused(self.run_promote("--check", cand, target), want)
            self.score(cand, candidate_sha256="0" * 64)
            self.assertRefused(self.run_promote("--level", "2", "--approved", "i1", cand, target), want)
            self.score(cand)
            elsewhere = os.path.join(self.root, "elsewhere.score")  # a symlinked score could never go back
            os.replace(_common.score_path(cand), elsewhere)
            os.symlink(elsewhere, _common.score_path(cand))
            self.assertRefused(self.run_promote("--check", cand, target), want)
            os.remove(_common.score_path(cand))
            self.score(cand)
            before = self.promoted(cand, target)
            self.assertOk(self.run_promote("--revert", before, target), "reverted")
            self.assertEqual(read(target), text)

    def test_one_holdout_row_never_reverts_another_holdout_file(self):
        held = os.path.join(self.home, "answer-key", "holdout")
        h1, h2 = os.path.join(held, "H1.md"), os.path.join(held, "H2.md")
        write(h1, "# H1: hidden\n\n## H1-c1\n- situation: one\n")
        write(h2, "# H2: hidden\n\n## H2-c1\n- situation: two\n")
        private = os.path.join(self.root, "private")
        os.makedirs(private, mode=0o700)
        cand = self.cand("h1", [("- situation: one\n", "- situation: one\n- expected: x\n")], target=h1, folder=private)
        self.score(cand)
        self.assertOk(self.run_promote("--level", "2", "--approved", "i1", cand, h1), "promoted")
        v1 = os.path.join(held, ".versions", self.slug(h1))
        v2 = os.path.join(held, ".versions", self.slug(h2))
        open_tree(os.path.join(held, ".versions"))
        os.makedirs(v2)
        stem = [f for f in os.listdir(v1) if f.endswith(".before")][0][: -len(".before")]
        for ext in (".before", ".candidate.md", ".score"):
            shutil.copy(os.path.join(v1, stem + ext), os.path.join(v2, stem + ext))
        moved = os.path.join(v2, stem + ".before")
        self.note(moved, h2)
        text = read(h2)
        result = self.run_promote("--revert", moved, h2)
        self.assertRefused(result, "does not rebuild this file from it")
        self.assertNotIn("H2", result.stderr)
        self.assertEqual(read(h2), text)


class LinkedControlTests(Base):
    """LEVEL, config.json and ledger.md must sit in the home as real files, and nothing the
    home links to may be a target."""

    def link_out(self, name):
        """Move the home's <name> to a folder outside and leave a symlink in its place."""
        kept = os.path.join(self.root, "kept", name)
        os.makedirs(os.path.dirname(kept), exist_ok=True)
        os.replace(os.path.join(self.home, name), kept)
        os.symlink(kept, os.path.join(self.home, name))
        return kept

    def test_each_linked_control_file_stops_every_run(self):
        for name in ("LEVEL", "config.json", "ledger.md"):
            kept = self.link_out(name)
            text = read(kept)
            want = f"{name} in the improve home is a symlink"
            self.refused_everywhere(self.good(name.replace(".", "-")), self.target, want)
            self.assertRefused(self.run_promote("--due"), want)
            cand = self.cand("x" + name.replace(".", "-"), [("", "rules=3 skills=3 folders=3\n")]
                             if name == "LEVEL" else [(text.splitlines(True)[0], "# rewritten\n")], target=kept)
            result = self.run_promote("--level", "2", "--approved", "made-up", cand, kept)
            self.assertRefused(result, "replace the link with the real file")
            self.assertIn(name, result.stderr)
            self.assertEqual(read(kept), text)
            self.assertEqual(read(self.target), RULES_TEXT)
            os.remove(os.path.join(self.home, name))
            os.replace(kept, os.path.join(self.home, name))
        self.assertOk(self.run_promote("--check", self.good("after"), self.target), "check ok")

    def test_a_target_the_home_links_to_is_refused(self):
        alias = os.path.join(self.home, "candidates", "alias.md")
        os.symlink(self.target, alias)
        self.refused_everywhere(self.good("one"), self.target, "is reached through a link in the improve home")
        os.remove(alias)
        folder = os.path.join(self.home, "versions", "agents")  # a folder link covers all below it
        os.symlink(os.path.dirname(self.target), folder)
        self.refused_everywhere(self.good("two"), self.target, "is reached through a link in the improve home")
        new = os.path.join(os.path.dirname(self.target), "new-rules.md")
        cand = self.cand("new", [("", "- fresh\n")], target=new, base_sha256="none")
        self.assertRefused(self.run_promote("--check", cand, new), "is reached through a link in the improve home")
        os.remove(folder)
        gone = os.path.join(self.user, "agents", "later.md")  # a link to a file not made yet
        os.symlink(gone, alias)
        cand = self.cand("later", [("", "- later\n")], target=gone, base_sha256="none")
        self.assertRefused(self.run_promote("--check", cand, gone), "is reached through a link in the improve home")
        self.assertFalse(os.path.lexists(gone))
        self.assertEqual(read(self.target), RULES_TEXT)

    def test_a_home_with_linked_markers_is_still_a_home(self):
        other = os.path.join(self.root, "other")
        os.makedirs(os.path.join(other, "answer-key"))
        notes = os.path.join(other, "notes.md")
        write(notes, "# Notes\n\n- one\n")
        for name in ("LEVEL", "config.json", "ledger.md"):
            real_file = os.path.join(self.root, "real-" + name)
            write(real_file, _common.LEDGER_HEADER if name == "ledger.md" else "x\n")
            os.symlink(real_file, os.path.join(other, name))
            cand = self.cand("n" + name.replace(".", "-"), [("- one\n", "- uno\n")], target=notes)
            self.refused_everywhere(cand, notes, "is inside another improve home")
            os.remove(os.path.join(other, name))
        os.rmdir(os.path.join(other, "answer-key"))  # a lone linked ledger, known by its header
        os.symlink(os.path.join(self.root, "real-ledger.md"), os.path.join(other, "ledger.md"))
        cand = self.cand("lone", [("- one\n", "- uno\n")], target=notes)
        self.assertRefused(self.run_promote("--check", cand, notes), "is inside another improve home")
        self.assertEqual(read(notes), "# Notes\n\n- one\n")

    def test_an_ordinary_home_still_promotes(self):
        inner = os.path.join(self.home, "candidates", "key-alias.md")  # a link that stays in the home
        os.symlink(os.path.join(self.home, "answer-key", "measures.md"), inner)
        stray = os.path.join(self.root, "unrelated.md")
        write(stray, "x\n")
        os.symlink(stray, os.path.join(self.home, "candidates", "stray.md"))
        self.assertOk(self.run_promote("--check", self.good("c"), self.target), "check ok")
        self.assertOk(self.run_promote("--level", "2", "--approved", "i1", self.good(), self.target), "promoted")
        self.assertIn("- one and a half\n", read(self.target))


class MeasuresWarningTests(unittest.TestCase):
    def test_a_row_below_the_table_is_reported_on_stderr(self):
        with tempfile.TemporaryDirectory() as tmp:
            text = MEASURES + "\n## Notes\n\n| M3 | a row below the table | `echo 1` | lower | 1 |\n"
            write(os.path.join(tmp, "answer-key", "measures.md"), text)
            err = io.StringIO()
            with redirect_stderr(err):
                rows = _common.read_measures(tmp)
            self.assertNotIn("m3", rows)
            self.assertEqual(len(err.getvalue().splitlines()), 1, err.getvalue())
            self.assertIn("M3", err.getvalue())
            self.assertIn("outside the measures table", err.getvalue())
            write(os.path.join(tmp, "answer-key", "measures.md"), MEASURES)
            err = io.StringIO()
            with redirect_stderr(err):
                self.assertIn("m1", _common.read_measures(tmp))
            self.assertEqual(err.getvalue(), "")


if __name__ == "__main__":
    unittest.main()
