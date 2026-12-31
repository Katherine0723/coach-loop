"""Tests for scripts/install_skills.py: installing the kit's skills, and upgrading them without
losing the lessons promoted into them (F30). A copy of the kit plays the newer clone."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _homeguard  # noqa: E402,F401  (first: a temp HOME only, and the home watched)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.dont_write_bytecode = True


def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


class InstallTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = os.path.realpath(tmp.name)
        self.kit = os.path.join(self.root, "kit")
        for part in ("scripts", "skills", "templates", ".claude-plugin"):
            shutil.copytree(os.path.join(ROOT, part), os.path.join(self.kit, part),
                            ignore=shutil.ignore_patterns("__pycache__"))
        self.skills = os.path.join(self.root, "project", ".claude", "skills")
        self.holding = os.path.join(self.root, "holding")
        self.env = {k: v for k, v in os.environ.items() if k not in ("IMPROVE_HOME", "COACH_TODAY", "COACH_HOLDING")}
        self.env.update(HOME=os.path.join(self.root, "user"), COACH_TEST="1", COACH_HOLDING=self.holding,
                        PYTHONDONTWRITEBYTECODE="1")

    def install(self, *args):
        return subprocess.run([sys.executable, os.path.join(self.kit, "scripts", "install_skills.py"), "--to",
                               self.skills, "--home", os.path.join(self.root, "improve"), *args],
                              capture_output=True, text=True, env=self.env, timeout=60)

    def bump(self, version, line):
        """The newer clone: a new version and one changed line in loop-builder above its Lessons."""
        plugin = os.path.join(self.kit, ".claude-plugin", "plugin.json")
        data = json.loads(read(plugin))
        data["version"] = version
        write(plugin, json.dumps(data))
        skill = os.path.join(self.kit, "skills", "loop-builder", "SKILL.md")
        write(skill, read(skill).replace("# Loop builder\n", f"# Loop builder\n\n{line}\n", 1))

    def test_a_fresh_install_marks_each_copy_and_a_rerun_changes_nothing(self):
        result = self.install()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines(), [f"{n}: installed" for n in
                                                      ("loop-builder", "loop-coach", "loop-verifier", "safe-move")])
        text = read(os.path.join(self.skills, "loop-coach", "SKILL.md"))
        self.assertIn("metadata:\n  kit: coach-loop\n  version: \"0.1.0\"\n  kit_sha256: \"", text)
        self.assertIn("## Lessons", text)
        again = self.install()
        self.assertTrue(all(line.endswith(": up to date") for line in again.stdout.splitlines()), again.stdout)
        check = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "validate_skills.py"), self.skills],
                               capture_output=True, text=True)
        self.assertEqual(check.returncode, 0, check.stdout + check.stderr)

    def test_an_upgrade_keeps_the_lessons_and_holds_the_old_folder(self):
        self.install()
        installed = os.path.join(self.skills, "loop-builder", "SKILL.md")
        write(installed, read(installed) + "- Run the full test command before you say done (2026-11-28, 2 corrections)\n")
        self.bump("0.2.0", "A line the newer kit added.")
        result = self.install("--only", "loop-builder")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("loop-builder: upgraded: 1 lesson line(s) kept", result.stdout)
        text = read(installed)
        self.assertIn("A line the newer kit added.", text)
        self.assertIn("- Run the full test command before you say done", text)
        self.assertIn('version: "0.2.0"', text)
        rows = read(os.path.join(self.holding, "MANIFEST.tsv")).splitlines()[1:]
        self.assertEqual(len(rows), 1)
        held = rows[0].split("\t")[2]
        self.assertIn("- Run the full test command", read(os.path.join(held, "SKILL.md")))

    def test_it_never_overwrites_your_own_skill_or_a_changed_copy(self):
        own = os.path.join(self.skills, "safe-move", "SKILL.md")
        write(own, "---\nname: safe-move\ndescription: my own mover\n---\n\n# Mine\n")
        self.install()
        self.assertEqual(read(own), "---\nname: safe-move\ndescription: my own mover\n---\n\n# Mine\n")
        coach = os.path.join(self.skills, "loop-coach", "SKILL.md")
        write(coach, read(coach).replace("# Loop coach", "# Loop coach, edited by hand", 1))
        self.bump("0.2.0", "x")
        result = self.install()
        self.assertIn("safe-move: skipped: a folder of that name that is not this kit's copy", result.stdout)
        self.assertIn("loop-coach: skipped: its text above ## Lessons changed since it was installed", result.stdout)
        adopted = self.install("--only", "safe-move", "--adopt")
        self.assertIn("safe-move: upgraded", adopted.stdout)
        self.assertIn("kit: coach-loop", read(own))

    def test_a_skill_whose_change_waits_for_its_check_is_left_alone(self):
        self.install()
        target = os.path.realpath(os.path.join(self.skills, "loop-builder", "SKILL.md"))
        home = os.path.join(self.root, "improve")
        row = (f"| 2026-11-28 | length | coach, approved i1 | `{target}` | a lesson (version 20261128T000000Z, "
               f"before_sha256 {'0' * 64}) | M1 x | 2 | pending (check 2026-12-12) | {'a' * 16} |\n")
        write(os.path.join(home, "ledger.md"), read(os.path.join(ROOT, "templates", "ledger.md")) + row)
        write(os.path.join(home, "config.json"), "{}")
        self.bump("0.2.0", "x")
        result = self.install("--only", "loop-builder")
        self.assertIn("loop-builder: waits: a change to it waits for its check", result.stdout)
        self.assertNotIn("x\n", read(target).split("## Lessons")[0][-3:])


if __name__ == "__main__":
    unittest.main()
