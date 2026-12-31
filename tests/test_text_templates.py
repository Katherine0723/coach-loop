"""Tests for the starting rule templates, the example candidate and lessons, and the contributor text.

The rule templates are what every adoption guide tells you to copy, so they must stay short, keep stable
R and L ids, and agree with the candidate and the lessons that cite them.
"""
import hashlib
import os
import re
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _homeguard  # noqa: E402,F401  (first: a temp HOME only, and the home watched)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
TEMPLATES = os.path.join(ROOT, "templates")
sys.dont_write_bytecode = True
sys.path.insert(0, SCRIPTS)

import _common  # noqa: E402

CLEAR_ENV = ("IMPROVE_HOME", "COACH_ROLE", "COACH_TODAY", "COACH_HOLDING", "REPLAY_MODEL", "COACH_HOOKS_CONFIG")
RULE_RE = re.compile(r"^- \*\*([A-Z]+)(\d+)\*\* ", re.M)
CITE_RE = re.compile(r"`(house-rules|layout-rules)\.md \(([A-Z]+\d+)\)`")
DIGEST_CITE_RE = re.compile(r"`~/agents/house-rules\.md` \(([A-Z]+\d+)\)")
DASHES = ("\u2013", "\u2014")
OWNED_TEXT = (
    "templates/house-rules.md", "templates/layout-rules.md", "templates/candidate.md",
    "templates/answer-key-case.md", "templates/replay-case.md", "templates/weekly-digest.md",
    "AGENTS.md", "CONTRIBUTING.md", "SECURITY.md", "CHANGELOG.md", ".github/pull_request_template.md",
    ".github/ISSUE_TEMPLATE/bug.yml", ".github/ISSUE_TEMPLATE/adoption.yml", ".github/ISSUE_TEMPLATE/config.yml",
    ".claude-plugin/plugin.json", ".claude-plugin/marketplace.json",
)


def read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
        return fh.read()


def rule_ids(text):
    return [(prefix, int(number)) for prefix, number in RULE_RE.findall(text)]


def clean_env(home):
    env = {k: v for k, v in os.environ.items() if k not in CLEAR_ENV}
    env.update(HOME=home, PYTHONDONTWRITEBYTECODE="1", COACH_TEST="1")  # test mode: env HOME counts
    return env


class RuleTemplateTests(unittest.TestCase):
    def check_rules(self, name, prefix, max_lines, max_chars):
        text = read(f"templates/{name}")
        self.assertLessEqual(len(text.splitlines()), max_lines, f"{name} is over its line cap")
        self.assertLessEqual(len(text), max_chars, f"{name} is over its character cap")
        ids = rule_ids(text)
        self.assertTrue(ids, f"{name} has no rules")
        self.assertLessEqual(len(ids), 15, f"{name} has more than 15 rules")
        self.assertEqual(ids, [(prefix, n) for n in range(1, len(ids) + 1)],
                         f"{name} ids must be {prefix}1, {prefix}2, ... in order")
        self.assertIn("<your-project>", text)
        self.assertIn(f"{max_lines} lines", text, f"{name} header must state its line cap")
        self.assertIn(f"~/agents/{name}", text, f"{name} header must say where to save it")
        return text

    def test_house_rules_are_short_with_r_ids_and_a_never_section(self):
        text = self.check_rules("house-rules.md", "R", 40, 6000)
        self.assertIn("\n## Never\n", text)
        protected = re.compile(_common.DEFAULTS["protected_headings"])
        self.assertTrue(any(protected.match(line) for line in text.splitlines()), "the Never heading must be protected")

    def test_layout_rules_are_short_with_l_ids_and_one_holding_folder(self):
        text = self.check_rules("layout-rules.md", "L", 25, 4000)
        self.assertIn("~/.local/share/coach-loop/holding/", text)
        self.assertIn("MANIFEST.tsv", text)
        self.assertNotRegex(text, r"holding/(<date>|YYYY|\d{4}-\d{2}-\d{2})", "holding is one folder, not dated ones")

    def test_rule_caps_match_the_default_config(self):
        caps = _common.DEFAULTS["caps"]
        self.assertLessEqual(len(read("templates/house-rules.md").splitlines()), caps["house-rules.md"]["lines"])
        self.assertLessEqual(len(read("templates/layout-rules.md").splitlines()), caps["layout-rules.md"]["lines"])


class CandidateTemplateTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.user = os.path.realpath(tmp.name)
        self.candidate = os.path.join(TEMPLATES, "candidate.md")

    def test_find_matches_once_and_base_hash_is_the_shipped_template(self):
        head, blocks = _common.parse_candidate(self.candidate)
        rules = read("templates/house-rules.md")
        new = _common.apply_blocks(rules, blocks)
        self.assertNotEqual(new, rules)
        with open(os.path.join(TEMPLATES, "house-rules.md"), "rb") as fh:
            self.assertEqual(head["base_sha256"], hashlib.sha256(fh.read()).hexdigest())
        self.assertEqual(head["target"], "~/agents/house-rules.md")

    def test_documented_file_name_is_the_printed_slug(self):
        text = read("templates/candidate.md")
        self.assertIn('_common.py" --slug ~/agents/house-rules.md', text)
        self.assertIn("candidates/$SLUG.candidate.md", text)

    def test_documented_commands_pass_promote_check(self):
        env = clean_env(self.user)
        agents = os.path.join(self.user, "agents")
        home = os.path.join(agents, "improve")
        init = subprocess.run([sys.executable, os.path.join(SCRIPTS, "init.py"), "--home", home],
                              env=env, capture_output=True, text=True)
        self.assertEqual(init.returncode, 0, init.stderr)
        target = os.path.join(agents, "house-rules.md")
        with open(target, "w", encoding="utf-8") as fh:
            fh.write(read("templates/house-rules.md"))
        with mock.patch.dict(os.environ, {"HOME": self.user, "COACH_TEST": "1"}):
            slug = _common.slug_of(os.path.join(agents, "house-rules.md"))
        cand = os.path.join(home, "candidates", slug + ".candidate.md")
        with open(cand, "w", encoding="utf-8") as fh:
            fh.write(read("templates/candidate.md"))
        run = subprocess.run([sys.executable, os.path.join(SCRIPTS, "promote.py"), "--home", home, "--check",
                              cand, target], env=env, capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        self.assertIn("check ok: 1 changed lines", run.stdout)


class CitedIdTests(unittest.TestCase):
    def ids_in(self, name):
        return {f"{p}{n}" for p, n in rule_ids(read(f"templates/{name}"))}

    def test_lessons_cite_rules_that_exist(self):
        known = {"house-rules": self.ids_in("house-rules.md"), "layout-rules": self.ids_in("layout-rules.md")}
        for name in ("answer-key-case.md", "replay-case.md"):
            cites = CITE_RE.findall(read(f"templates/{name}"))
            self.assertTrue(cites, name)
            for stem, rule in cites:
                self.assertIn(rule, known[stem], f"{name} cites {stem}.md ({rule}), which does not exist")

    def test_weekly_digest_cites_rules_that_exist(self):
        cites = DIGEST_CITE_RE.findall(read("templates/weekly-digest.md"))
        self.assertTrue(cites)
        self.assertLessEqual(set(cites), self.ids_in("house-rules.md"))

    def test_case_templates_validate(self):
        files = [os.path.join(TEMPLATES, n) for n in ("replay-case.md", "answer-key-case.md")]
        run = subprocess.run([sys.executable, os.path.join(SCRIPTS, "replay.py"), "validate"] + files,
                             env=clean_env(tempfile.gettempdir()), capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        self.assertIn("0 problems", run.stdout)


class ContributorTextTests(unittest.TestCase):
    def test_examples_rule_names_only_the_fictional_user(self):
        for name in ("AGENTS.md", "CONTRIBUTING.md"):
            text = read(name).lower()
            self.assertIn("robin", text, name)
            self.assertIn("trail-notes", text, name)
            self.assertIn("no examples taken from real work or real people.", text, name)

    def test_dash_rule_is_written_in_fresh_words(self):
        for name in ("AGENTS.md", "CONTRIBUTING.md"):
            text = read(name)
            self.assertIn("Write without long dashes", text, name)
            self.assertNotIn("No em dashes and no en dashes", text, name)

    def test_no_em_or_en_dashes(self):
        for name in OWNED_TEXT:
            text = read(name)
            for dash in DASHES:
                self.assertNotIn(dash, text, f"{name} has an em or en dash")
        found = []  # every text file in the repo, as the pull request template's grep checks
        for folder, dirs, files in os.walk(ROOT):
            dirs[:] = [d for d in dirs if d not in (".git", "__pycache__")]
            for file in files:
                try:
                    with open(os.path.join(folder, file), encoding="utf-8") as fh:
                        body = fh.read()
                except (UnicodeDecodeError, OSError):
                    continue
                if any(dash in body for dash in DASHES):
                    found.append(os.path.relpath(os.path.join(folder, file), ROOT))
        self.assertEqual(found, [])


if __name__ == "__main__":
    unittest.main()
