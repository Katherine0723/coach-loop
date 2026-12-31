"""The suite's own guard (tests/_homeguard.py): no test runs with HOME outside a temp folder, and
the tripwire at exit names a kit file (SKILL.md, a listed rules or instruction name, or a .md in a
skills or rules folder) changed in an agent folder, and skips the agents' own runtime files. It
watches only what _homeguard's docstring lists, not deletions, .json files or any other path."""
import os
import pwd
import subprocess
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _homeguard  # noqa: E402

TESTS = os.path.dirname(os.path.abspath(__file__))


class HomeGuardTests(unittest.TestCase):
    def test_the_suite_refuses_to_start_with_the_real_home(self):
        login = pwd.getpwuid(os.getuid()).pw_dir
        if _homeguard.under_temp(login):
            self.skipTest("the login home is itself in a temp folder")
        env = dict(os.environ, HOME=login, PYTHONDONTWRITEBYTECODE="1")
        run = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", TESTS], capture_output=True,
                             text=True, env=env, timeout=120)
        self.assertEqual(run.returncode, 2, run.stderr[-2000:])
        self.assertIn(f"coach-loop tests: HOME is {os.path.realpath(login)}, not a temp folder", run.stderr)
        self.assertNotIn("Ran ", run.stderr)
        self.assertEqual(len(run.stderr.strip().splitlines()), 1, run.stderr)

    def test_the_watch_names_kit_files_and_skips_agent_runtime_files(self):
        """Minor 2: in an agent folder only a file a kit test could write counts (SKILL.md, the rules and
        instruction names, .md in a skills or rules folder); an agent's own tool-results .txt, a
        transcript, a plan or a memory note under projects/ does not fail the run."""
        with tempfile.TemporaryDirectory() as login:
            stamp = time.time() - 1
            kit = ["skills/x/SKILL.md", "rules/style.md", "AGENTS.md"]
            other = ["projects/p/s1/tool-results/out.txt", "projects/p/s1.jsonl", "projects/p/memory/note.md",
                     "plans/plan.md", "skills/x/notes.txt", "settings.json", "projects/code-review/SKILL.md"]
            for rel in kit + other:
                path = os.path.join(login, ".claude", rel)
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write("x\n")
            found = sorted(os.path.relpath(p, os.path.join(login, ".claude")) for p in _homeguard.changes(stamp, login)
                           if p.startswith(login))
            self.assertEqual(found, sorted(kit))
            self.assertEqual([p for p in _homeguard.changes(time.time() + 60, login) if p.startswith(login)], [])

if __name__ == "__main__":
    unittest.main()
