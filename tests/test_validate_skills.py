"""Tests for scripts/validate_skills.py.

Run from the repo root:
  python3 -m unittest tests.test_validate_skills -v
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _homeguard  # noqa: E402,F401  (first: a temp HOME only, and the home watched)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "validate_skills.py")

GOOD_FRONT = (
    "---\n"
    "name: {name}\n"
    "description: Formats hiking notes for the trail-notes site. Use when a note needs front matter. "
    "Not for images.\n"
    "license: MIT\n"
    "---\n"
)
GOOD_BODY = (
    "# Notes formatter\n\n"
    "Read references/style.md when you format a note.\n"
    "See [the style guide](references/style.md#headings) and [example.com](https://example.com/references/none.md).\n"
    "Run `python3 \"$COACH_KIT/scripts/promote.py\" --check` from a clone.\n"
)
GOOD_EVALS = {
    "skill_name": "notes-formatter",
    "evals": [
        {"id": i, "prompt": "Format note %d" % i, "expected_output": "A formatted note",
         "files": [], "assertions": ["has front matter"]}
        for i in (1, 2, 3)
    ],
}


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write(text)


class ValidateSkillsTest(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.skills = os.path.join(self.tmp.name, "skills")
        os.makedirs(self.skills)

    def make_skill(self, name="notes-formatter", folder=None, front=None, body=GOOD_BODY,
                   evals=GOOD_EVALS, files=None):
        folder = folder or name
        skill_dir = os.path.join(self.skills, folder)
        text = (front if front is not None else GOOD_FRONT.format(name=name)) + body
        write(os.path.join(skill_dir, "SKILL.md"), text)
        write(os.path.join(skill_dir, "references", "style.md"), "# Style\n\nShort lines.\n")
        if evals is not None:
            data = dict(GOOD_EVALS, skill_name=name) if evals is GOOD_EVALS else evals
            write(os.path.join(skill_dir, "evals", "evals.json"), json.dumps(data))
        for rel, content in (files or {}).items():
            write(os.path.join(skill_dir, rel), content)
        return skill_dir

    def run_script(self, *args):
        env = dict(os.environ, HOME=self.tmp.name)
        return subprocess.run([sys.executable, SCRIPT] + list(args), capture_output=True, text=True,
                              env=env, cwd=self.tmp.name)

    def assert_problem(self, needle, *args):
        res = self.run_script(*(args or (self.skills,)))
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertIn(needle, res.stdout)
        return res

    # good cases

    def test_good_skill_passes(self):
        self.make_skill()
        res = self.run_script(self.skills)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn("1 skill(s) checked, no problems", res.stdout)

    def test_single_skill_folder_as_argument(self):
        skill_dir = self.make_skill()
        res = self.run_script(skill_dir)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    def test_folded_description_passes(self):
        front = ("---\nname: notes-formatter\ndescription: >\n  Formats hiking notes: front matter and tags.\n"
                 "  Use when a note needs front matter. Not for images.\nlicense: MIT\n---\n")
        self.make_skill(front=front)
        res = self.run_script(self.skills)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    def test_quoted_colon_and_metadata_map_pass(self):
        front = ('---\nname: notes-formatter\ndescription: "Formats notes: tags. Use when tagging."\n'
                 'license: MIT\ncompatibility: Requires Python 3.9 or later\nmetadata:\n  author: example-org\n'
                 '  version: "1.0"\nallowed-tools: Bash(git:*) Read\n---\n')
        self.make_skill(front=front)
        res = self.run_script(self.skills)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    def test_body_with_499_lines_passes(self):
        self.make_skill(body="line\n" * 499)
        res = self.run_script(self.skills)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    def test_repo_skills_pass(self):
        res = subprocess.run([sys.executable, SCRIPT, os.path.join(ROOT, "skills")], capture_output=True,
                             text=True, env=dict(os.environ, HOME=self.tmp.name))
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    # frontmatter problems

    def test_missing_frontmatter(self):
        self.make_skill(front="# No frontmatter\n")
        self.assert_problem("no frontmatter")

    def test_unclosed_frontmatter(self):
        self.make_skill(front="---\nname: notes-formatter\ndescription: Formats notes. Use when tagging.\n")
        self.assert_problem("not closed")

    def test_crlf_line_endings(self):
        self.make_skill(front=GOOD_FRONT.format(name="notes-formatter").replace("\n", "\r\n"))
        self.assert_problem("LF line endings")

    def test_name_must_match_folder(self):
        self.make_skill(name="notes-formatter", folder="formatter")
        self.assert_problem("does not match the folder name")

    def test_bad_names(self):
        bad_names = ("Notes-Formatter", "notes--formatter", "-notes", "notes-", "notes_formatter", "a" * 65)
        for pos, bad in enumerate(bad_names):
            with self.subTest(name=bad):
                self.skills = os.path.join(self.tmp.name, "skills-%d" % pos)
                os.makedirs(self.skills)
                self.make_skill(name=bad)
                res = self.run_script(self.skills)
                self.assertEqual(res.returncode, 1, res.stdout)
                self.assertTrue("must be lower-case" in res.stdout or "chars (limit 64)" in res.stdout, res.stdout)

    def test_reserved_word_in_name(self):
        self.make_skill(name="claude-notes")
        self.assert_problem("reserved word")

    def test_missing_name(self):
        self.make_skill(front="---\ndescription: Formats notes. Use when tagging.\n---\n")
        self.assert_problem("name is missing")

    def test_missing_description(self):
        self.make_skill(front="---\nname: notes-formatter\n---\n")
        self.assert_problem("description is missing")

    def test_empty_description(self):
        self.make_skill(front="---\nname: notes-formatter\ndescription: \"\"\n---\n")
        self.assert_problem("description is missing or empty")

    def test_description_too_long(self):
        front = "---\nname: notes-formatter\ndescription: %s\n---\n" % ("a" * 1025)
        self.make_skill(front=front)
        self.assert_problem("description is 1025 chars")

    def test_description_with_angle_brackets(self):
        front = "---\nname: notes-formatter\ndescription: Formats notes in a <note> tag. Use when tagging.\n---\n"
        self.make_skill(front=front)
        self.assert_problem("angle brackets")

    def test_unknown_key(self):
        front = GOOD_FRONT.format(name="notes-formatter").replace("license: MIT\n", "argument-hint: FILE\n")
        self.make_skill(front=front)
        self.assert_problem("unknown frontmatter key 'argument-hint'")

    def test_flow_style_list(self):
        front = GOOD_FRONT.format(name="notes-formatter").replace("license: MIT\n", "allowed-tools: [Read, Grep]\n")
        self.make_skill(front=front)
        self.assert_problem("flow style")

    def test_unquoted_colon(self):
        front = "---\nname: notes-formatter\ndescription: Use this skill when: the note is new.\n---\n"
        self.make_skill(front=front)
        self.assert_problem("quote this value")

    def test_triple_dash_inside_frontmatter(self):
        front = "---\nname: notes-formatter\ndescription: \"Formats a---b notes. Use when tagging.\"\n---\n"
        self.make_skill(front=front)
        self.assert_problem("'---' inside the frontmatter")

    def test_duplicate_key(self):
        front = GOOD_FRONT.format(name="notes-formatter").replace("license: MIT\n", "license: MIT\nlicense: MIT\n")
        self.make_skill(front=front)
        self.assert_problem("duplicate key 'license'")

    def test_compatibility_too_long(self):
        front = GOOD_FRONT.format(name="notes-formatter").replace(
            "license: MIT\n", "compatibility: %s\n" % ("b" * 501))
        self.make_skill(front=front)
        self.assert_problem("compatibility is 501 chars")

    def test_metadata_must_be_map(self):
        front = GOOD_FRONT.format(name="notes-formatter").replace("license: MIT\n", "metadata: v1\n")
        self.make_skill(front=front)
        self.assert_problem("metadata must be a map")

    # body problems

    def test_body_too_long(self):
        self.make_skill(body="line\n" * 500)
        self.assert_problem("body has 500 lines")

    def test_missing_reference_path(self):
        self.make_skill(body="Read references/missing.md when you start.\n")
        self.assert_problem("missing file: references/missing.md")

    def test_missing_script_path(self):
        self.make_skill(body="Run scripts/build.py first.\n")
        self.assert_problem("missing file: scripts/build.py")

    def test_existing_script_path_passes(self):
        self.make_skill(body="Run scripts/build.py first.\n", files={"scripts/build.py": "print('ok')\n"})
        res = self.run_script(self.skills)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    def test_missing_link(self):
        self.make_skill(body="See [the guide](docs/guide.md).\n")
        self.assert_problem("missing file: docs/guide.md")

    def test_link_leaving_the_skill(self):
        self.make_skill(body="See [the other skill](../other/SKILL.md).\n")
        self.assert_problem("link leaves the skill folder")

    def test_absolute_link(self):
        self.make_skill(body="See [the guide](/etc/guide.md).\n")
        self.assert_problem("link is not relative")

    def test_env_var_and_url_paths_are_not_checked(self):
        body = ("Run `python3 \"$IMPROVE_HOME/scripts/x.py\"` and see https://example.com/scripts/y.py.\n"
                "Placeholders like references/<name>.md and globs like scripts/*.py are fine.\n")
        self.make_skill(body=body)
        res = self.run_script(self.skills)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    # evals and references

    def test_evals_name_mismatch_and_too_few(self):
        bad = {"skill_name": "other", "evals": [{"id": 1, "prompt": "p", "expected_output": "e"}]}
        self.make_skill(evals=bad)
        res = self.assert_problem("skill_name 'other' does not match")
        self.assertIn("needs at least 3", res.stdout)

    def test_evals_bad_case_fields(self):
        bad = {"skill_name": "notes-formatter", "evals": [
            {"id": 1, "prompt": "", "expected_output": "e"},
            {"id": 1, "prompt": "p", "expected_output": "e"},
            {"id": "3", "prompt": "p", "expected_output": "e", "files": ["evals/files/none.md"]},
        ]}
        self.make_skill(evals=bad)
        res = self.assert_problem("prompt must be a non-empty string")
        self.assertIn("duplicate id 1", res.stdout)
        self.assertIn("id must be an integer", res.stdout)
        self.assertIn("file not found", res.stdout)

    def test_evals_invalid_json(self):
        skill_dir = self.make_skill(evals=None)
        write(os.path.join(skill_dir, "evals", "evals.json"), "{not json")
        self.assert_problem("not valid JSON")

    def test_long_reference_needs_contents(self):
        self.make_skill(files={"references/long.md": "# Long\n" + "text\n" * 120})
        self.assert_problem("no table of contents")

    def test_long_reference_with_contents_passes(self):
        self.make_skill(files={"references/long.md": "# Long\n\n## Contents\n- a\n" + "text\n" * 120})
        res = self.run_script(self.skills)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    # discovery and exit codes

    def test_lower_case_skill_file_name(self):
        write(os.path.join(self.skills, "notes-formatter", "skill.md"), GOOD_FRONT.format(name="notes-formatter"))
        self.assert_problem("name the skill file SKILL.md")

    def test_nested_skill_is_flagged(self):
        write(os.path.join(self.skills, "group", "notes-formatter", "SKILL.md"),
              GOOD_FRONT.format(name="notes-formatter"))
        self.assert_problem("skills must be direct children")

    def test_no_skills_exits_3(self):
        res = self.run_script(self.skills)
        self.assertEqual(res.returncode, 3, res.stdout + res.stderr)
        self.assertTrue(res.stderr.startswith("validate_skills: no SKILL.md found"))

    def test_missing_folder_exits_2(self):
        res = self.run_script(os.path.join(self.tmp.name, "nope"))
        self.assertEqual(res.returncode, 2)
        self.assertTrue(res.stderr.startswith("validate_skills: not a folder"))
        self.assertNotIn("Traceback", res.stderr)

    def test_bad_option_is_one_line(self):
        res = self.run_script("--bogus")
        self.assertEqual(res.returncode, 2)
        self.assertEqual(len(res.stderr.strip().splitlines()), 1, res.stderr)


if __name__ == "__main__":
    unittest.main()
