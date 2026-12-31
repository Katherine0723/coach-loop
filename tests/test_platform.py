"""The kit refuses native Windows with one clear line instead of matching paths wrongly, the hooks
say they are off there, and no shell or Python file holds a carriage return (F2)."""
import importlib.util
import io
import os
import subprocess
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _homeguard  # noqa: E402,F401  (first: a temp HOME only, and the home watched)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
sys.dont_write_bytecode = True


def load(path):
    spec = importlib.util.spec_from_file_location(os.path.basename(path)[:-3] + "_under_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class PlatformTests(unittest.TestCase):
    def test_the_scripts_refuse_native_windows_with_one_line(self):
        code = f"import sys; sys.path.insert(0, {SCRIPTS!r}); import _common; _common.refuse_native_windows('nt')"
        result = subprocess.run([sys.executable, "-I", "-B", "-c", code], capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(result.stderr, "coach-loop runs on macOS, Linux or Windows through WSL2, not on native Windows\n")
        for name in ("promote.py", "verify.py", "find_corrections.py", "answer_key.py", "init.py", "replay.py",
                     "holding.py", "ledger_tools.py"):
            with open(os.path.join(SCRIPTS, name), encoding="utf-8") as fh:
                self.assertRegex(fh.read(), r"(?m)^import _common as c", name)  # so each one meets the check

    def test_the_hooks_say_they_are_off(self):
        for name in ("layout_guard.py", "workflow_lint.py"):
            with self.subTest(name):
                hook = load(os.path.join(ROOT, "hooks", name))
                out, err = io.StringIO(), io.StringIO()
                with mock.patch.object(hook.os, "name", "nt"), redirect_stdout(out), redirect_stderr(err):
                    code = hook.main([])
                self.assertEqual(code, 1)
                self.assertEqual(err.getvalue(), "coach-loop hook is off: native Windows is not supported (use WSL2)\n")
                self.assertEqual(out.getvalue(), "")  # never a deny or an allow decision

    def test_no_shell_or_python_file_holds_a_carriage_return(self):
        found = []
        for folder, dirs, files in os.walk(ROOT):
            dirs[:] = [d for d in dirs if d not in (".git", "__pycache__")]
            for name in files:
                if name.endswith((".sh", ".py")):
                    with open(os.path.join(folder, name), "rb") as fh:
                        if b"\r" in fh.read():
                            found.append(os.path.relpath(os.path.join(folder, name), ROOT))
        self.assertEqual(found, [])
        with open(os.path.join(ROOT, ".gitattributes"), encoding="utf-8") as fh:
            self.assertIn("* text=auto eol=lf", fh.read())


if __name__ == "__main__":
    unittest.main()
