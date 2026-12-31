"""Tests for hooks/workflow_lint.py.

A must-block and a must-allow corpus run through the hook as a subprocess with
JSON on stdin, then fail-open, timeout, log row, config and --check checks.
Every run uses a temp HOME and a temp guard log.
"""
import importlib.util
import io
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _homeguard  # noqa: E402,F401  (first: a temp HOME only, and the home watched)

sys.dont_write_bytecode = True  # keep hooks/ free of __pycache__ when the module is imported

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOK = os.path.join(ROOT, "hooks", "workflow_lint.py")
P = "~/projects/trail-notes"  # synthetic project, never created
FIX = "reuse one folder per round, overwrite it"

# (name, tool, tool_input field, text, text that must be in stderr). {HOME} is the temp home.
MUST_BLOCK = [
    (".build/<x>-<date> through const OUT", "Workflow", "script",
     f"const OUT = '{P}/.build/redesign-2026-11-20'\nawait agent(`Write ${{OUT}}/a.md`)", ".build/redesign/"),
    ("review/<date>-<x> through ${ROOT}", "Workflow", "script",
     f"const ROOT = '{P}'\nagent(`Save screenshots to ${{ROOT}}/review/2026-11-20-polish-3/`)", "review/polish/"),
    ("a *_v2/ folder", "Task", "prompt", f"Write ONLY inside {P}/deck_v2/", "trail-notes/deck/"),
    ("a *_final/ folder", "Task", "prompt", f"Create {P}/mock_final/ and put index.html there", "trail-notes/mock/"),
    ("a <name>-<date>/ rerun folder in a round parent", "Task", "prompt", f"mkdir -p {P}/out/rerun-2026-11-17/ first",
     "out/rerun/"),
    ("a bare date folder anywhere", "Task", "prompt", f"Write {P}/notes/2026-11-20/a.md", "notes/<topic>/"),
    ("a bare vN folder in a round parent", "Task", "prompt", f"Write only inside {P}/review/v4/", "review/<topic>/"),
    ("a bare vN folder below a hidden folder", "Task", "prompt", f"Write only inside {P}/.build/mockups/v4/",
     ".build/mockups/<topic>/"),
    ("a <name>-<date>/ folder below a hidden folder", "Task", "prompt", f"Write {P}/.build/ridge-walk-2026-11-20/a.md",
     ".build/ridge-walk/"),
    # dates computed when the script runs
    ("a JS date variable in a template", "Workflow", "script",
     f"const date = new Date().toISOString().slice(0, 10); const OUT = `{P}/review/${{date}}`",
     "review/<topic>/"),
    ("an inline toISOString in a template", "Task", "prompt",
     f"Write {P}/.build/run-${{new Date().toISOString().slice(0,10)}}/a.md", ".build/run/"),
    ("a shell $(date) folder", "Task", "prompt", f"mkdir -p {P}/review/$(date +%F)", "review/<topic>/"),
    ("a shell variable set from $(date)", "Workflow", "script", f"STAMP=$(date +%F)\nmkdir -p {P}/review/$STAMP",
     "review/<topic>/"),
    ("a Python strftime suffix", "Workflow", "script",
     f"OUT_DIR = '{P}/.build/eval-' + time.strftime('%Y-%m-%d')", ".build/eval/"),
    ("a Python f-string", "Workflow", "script", f'OUT = f"{P}/.build/qa-2026-11-20"',
     "use ~/projects/trail-notes/.build/qa/"),
    ("a Python f-string field", "Workflow", "script",
     f'OUT = f"{P}/review/{{datetime.now():%Y-%m-%d}}"', "review/<topic>/"),
    ("a vN-<word> folder", "Task", "prompt", f"Write only inside {P}/mockups/v6-concepts/", "mockups/concepts/"),
    ("a roundN folder", "Workflow", "script",
     f"const OUT = '{P}/.build/ask/round2'\nagent(`Write ${{OUT}}/redo.json`)", ".build/ask/"),
    ("a dated assets folder", "Task", "prompt", f"Render the slides into {P}/reports/assets/2026-10-29-slides/",
     "assets/slides/"),
    ("(logs <folder>)", "Task", "prompt", f"Run the checks once more (logs {P}/.build/qa3-final/)", ".build/qa3/"),
    ("'Build the plan <folder>'", "Task", "prompt", f"Build the plan {P}/.build/map-tiles-v2/plan.md",
     ".build/map-tiles/"),
    (".scratch/<compact date>/", "Task", "prompt", f"Write the notes to {P}/.scratch/20261124/notes.md",
     ".scratch/<topic>/"),
    ("a bare mock-v3/ folder", "Task", "prompt", "Write the mockups into mock-v3/ and stop.", "use mock/"),
    ("an absolute home path", "Task", "prompt", "Write {HOME}/projects/trail-notes/.build/x-2026-11-20/a.md",
     "~/projects/trail-notes/.build/x/"),
    ("a ${HOME} path", "Agent", "prompt", "Write ${HOME}/projects/trail-notes/review/2026-11-20-pass/x.md",
     "review/pass/"),
    ("a Python OUT_DIR assignment", "Workflow", "script",
     f'OUT_DIR = "{P}/.build/run-2026-11-20"\nopen(OUT_DIR + "/a.json", "w")', ".build/run/"),
    ("a cp destination", "Task", "prompt", f"cp notes.md {P}/backups/2026-11-20/", "backups/<topic>/"),
    ("a redirect", "Task", "prompt", f"Run the build > {P}/out/2026-11-20/log.txt", "out/<topic>/"),
    ("a description field", "Task", "description", f"write to {P}/round-7/", "trail-notes/<topic>/"),
    ("a command field", "Task", "command", f"mkdir -p {P}/.build/site-v2/", ".build/site/"),
]

# (name, tool, tool_input field, text)
MUST_ALLOW = [
    ("a date in prose", "Task", "prompt", "Since 2026-10-20 readers asked twice; summarize it."),
    ("a read of a dated input", "Task", "prompt",
     f"Read {P}/.build/redesign-2026-11-21/README.md, then write {P}/.build/redesign/summary.md"),
    ("/tmp/agent-*", "Task", "prompt", "Write /tmp/agent-trail/2026-11-20-run/notes.md"),
    ("a dated file name", "Task", "prompt", f"Write {P}/posts/2026-11-26-trail-update.md"),
    ("a git branch name", "Task", "prompt", "Run git checkout -b backup/wip-2026-11-20 in the repo"),
    ("a semver tag", "Task", "prompt", "git -C repo archive release/site-v2.0.0 > /tmp/agent-trail/a.tar"),
    ("a remote path", "Task", "prompt", "Write outputs only under /mnt/shared/runs/2026-11-02-run/"),
    ("a dated report's own assets folder", "Task", "prompt",
     f"Write {P}/reports/2026-10-28-season-report.md and put its figures into "
     f"{P}/reports/assets/2026-10-28-season-report/"),
    ("v1/v2 in prose", "Task", "prompt", "The model never writes prose in v1/v2; v3 adds the intent step."),
    ("rows of a dated input", "Task", "prompt",
     f"Write {P}/eval/questions.json from rows 46 to 75 of {P}/.build/round3/cases.json"),
    ("the holding folder", "Task", "prompt", "Move the old draft to ~/.local/share/coach-loop/holding/2026-11-20/"),
    # bare vN outside round parents and hidden folders: API, schema and library folders
    ("an API version folder", "Task", "prompt", "Add the endpoint to src/api/v2/routes.py"),
    ("a migration version folder", "Task", "prompt", "Write the migration into db/migrations/v3/0004_add_index.sql"),
    ("a proto version folder", "Task", "prompt", "Generate the stubs into gen/proto/v1/"),
    ("a k8s version folder", "Task", "prompt", "Create deploy/k8s/v1/service.yaml"),
    ("a run-time date outside round folders", "Task", "prompt",
     f"Write {P}/posts/${{new Date().getFullYear()}}/a.md"),
    # name_ok_parts: library folders
    ("node_modules", "Task", "prompt", f"Write {P}/node_modules/zod/v4/index.js"),
    ("node_modules with a -vN name", "Task", "prompt", f"Write {P}/node_modules/foo-v2/index.js"),
    (".venv site-packages", "Task", "prompt", ".venv/lib/python3.12/site-packages/x/v1/__init__.py"),
    ("a version copy in superseded/", "Task", "prompt", f"Move the deck to {P}/deliverables/superseded/deck_v2/"),
    # suffix dates outside round parents and hidden folders
    ("a suffix-dated folder outside round folders", "Task", "prompt",
     f"Write {P}/trips/ridge-walk-2026-11-20/route.md"),
    ("a compact suffix date outside round folders", "Task", "prompt",
     f"Write the outputs to {P}/results/exp_20261120/"),
    # past tense: a slip that already happened
    ("did: wrote ... to", "Task", "prompt", "did: wrote the built site to .build/site-2026-11-20/"),
    ("went into", "Task", "prompt", "the build went into .build/site-2026-11-20/"),
    ("a URL", "Task", "prompt", "Write a summary of https://example.com/blog/2026-11-20/post-v2/ to notes.md"),
    ("a dated folder outside round folders", "Task", "prompt", f"Write {P}/trips/2026-11-20-ridge-walk/route.md"),
    ("a stable folder", "Workflow", "script", f"agent(`Write {P}/.build/redesign/summary.md`)"),
    ("a stable final/ folder", "Task", "prompt", f"Write into {P}/final/"),
    ("a compare against an earlier round", "Task", "prompt",
     f"Compare the new page against {P}/review/2026-11-20-polish/shot.png"),
    ("a git internals path", "Task", "prompt", f"Write {P}/.git/rebase-2026-11-20/x"),
    ("no text fields at all", "Task", "subagent_type", "general-purpose"),
]


def load_module():
    spec = importlib.util.spec_from_file_location("workflow_lint_under_test", HOOK)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class LintCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = os.path.realpath(self._tmp.name)
        self.home = os.path.join(self.tmp, "home")
        os.makedirs(self.home)
        self.log = os.path.join(self.tmp, "guard.tsv")
        self.config = os.path.join(self.tmp, "hooks.json")
        self.write_config({})

    def tearDown(self):
        self._tmp.cleanup()

    def write_config(self, extra):
        data = {"guard_log": self.log, "project_roots": ["~/projects"]}
        data.update(extra)
        with open(self.config, "w", encoding="utf-8") as fh:
            json.dump(data, fh)

    def env(self, **extra):
        env = {k: v for k, v in os.environ.items()
               if k not in ("COACH_ROLE", "IMPROVE_HOME", "COACH_KIT", "COACH_HOOKS_CONFIG")}
        env.update(HOME=self.home, COACH_HOOKS_CONFIG=self.config)
        env.update(extra)
        return env

    def payload(self, tool, field, text, session="sess-1", cwd=None):
        text = text.replace("{HOME}", self.home)
        cwd = os.path.join(self.home, "projects", "trail-notes") if cwd is None else cwd
        return json.dumps({"session_id": session, "cwd": cwd, "tool_name": tool, "tool_input": {field: text}})

    def run_hook(self, stdin, args=(), **env):
        return subprocess.run([sys.executable, "-I", HOOK, *args], input=stdin, capture_output=True, text=True,
                              env=self.env(**env), timeout=20)

    def rows(self, path=None):
        path = path or self.log
        if not os.path.exists(path):
            return []
        with open(path, encoding="utf-8") as fh:
            return [line.rstrip("\n").split("\t") for line in fh if line.strip()]


class MustBlockTest(LintCase):
    def test_must_block_corpus(self):
        for name, tool, field, text, fragment in MUST_BLOCK:
            with self.subTest(name):
                before = len(self.rows())
                proc = self.run_hook(self.payload(tool, field, text))
                self.assertEqual(proc.returncode, 2, proc.stderr)
                self.assertIn(fragment, proc.stderr)
                self.assertIn(FIX, proc.stderr)
                self.assertIn("coach: allow-dated <reason>", proc.stderr)
                self.assertEqual([r[1] for r in self.rows()[before:]], ["lint.block"])

    def test_existing_folder_is_named_in_the_message(self):
        os.makedirs(os.path.join(self.home, "projects", "trail-notes", ".build", "old-2026-11-20"))
        proc = self.run_hook(self.payload("Task", "prompt", f"Write {P}/.build/old-2026-11-20/a.md"))
        self.assertEqual(proc.returncode, 2)
        self.assertIn("already exists", proc.stderr)

    def test_script_path_is_read(self):
        script = os.path.join(self.tmp, "flow.js")
        with open(script, "w", encoding="utf-8") as fh:
            fh.write(MUST_BLOCK[0][3])
        stdin = json.dumps({"tool_name": "Workflow", "session_id": "s", "cwd": self.tmp,
                            "tool_input": {"scriptPath": "flow.js"}})
        self.assertEqual(self.run_hook(stdin).returncode, 2)


class MustAllowTest(LintCase):
    def test_must_allow_corpus(self):
        for name, tool, field, text in MUST_ALLOW:
            with self.subTest(name):
                proc = self.run_hook(self.payload(tool, field, text))
                self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertEqual(proc.stderr, "")
        self.assertEqual(self.rows(), [])

    def test_tools_outside_lint_tools_pass(self):
        text = f"Write {P}/.build/x-2026-11-20/a.md"
        self.assertEqual(self.run_hook(self.payload("Bash", "command", text)).returncode, 0)
        self.write_config({"lint_tools": ["Task"]})
        self.assertEqual(self.run_hook(self.payload("Workflow", "script", text)).returncode, 0)
        self.assertEqual(self.run_hook(self.payload("Task", "prompt", text)).returncode, 2)


class EscapeHatchTest(LintCase):
    CASES = [  # (name, text, exit code, log rule)
        ("// marker with a reason passes", "// coach: allow-dated Robin asked for a dated freeze\n"
         f"const OUT = '{P}/.build/freeze-2026-11-18'\nagent(`Copy the build into ${{OUT}}`)", 0, "lint.allow"),
        ("# marker with a reason passes", "# coach: allow-dated Robin wants one folder per trip\n"
         f"Write {P}/review/2026-11-20-trip/a.md", 0, "lint.allow"),
        ("a marker without a reason still blocks", "// coach: allow-dated\n"
         f"const OUT = '{P}/.build/freeze-2026-11-18'\nagent(`Copy the build into ${{OUT}}`)", 2, "lint.block"),
        ("a marker inside a line does not count", f"Write {P}/.build/x-2026-11-20/a.md # coach: allow-dated why",
         2, "lint.block"),
    ]

    def test_escape_hatch(self):
        for name, text, code, rule in self.CASES:
            with self.subTest(name):
                before = len(self.rows())
                proc = self.run_hook(self.payload("Workflow", "script", text))
                self.assertEqual(proc.returncode, code, proc.stderr)
                self.assertEqual([r[1] for r in self.rows()[before:]], [rule])


class FailOpenTest(LintCase):
    BAD_INPUT = [  # (name, stdin)
        ("malformed JSON", "{not json"),
        ("empty input", ""),
        ("a JSON list", "[1, 2]"),
        ("a missing scriptPath file", json.dumps({"tool_name": "Workflow",
                                                  "tool_input": {"scriptPath": "/nonexistent/flow.js"}})),
    ]
    BAD_CONFIG = [  # (name, file text)
        ("an unknown key", '{"lint_tool": ["Task"]}'),
        ("a wrong type", '{"round_parents": "review"}'),
        ("a list with a non-string", '{"skip_roots": [3]}'),
        ("a bad alarm", '{"alarm_seconds": 0}'),
        ("not an object", "[]"),
        ("broken JSON", "{"),
    ]

    def test_bad_input_fails_open_and_logs(self):
        for name, stdin in self.BAD_INPUT:
            with self.subTest(name):
                before = len(self.rows())
                proc = self.run_hook(stdin)
                self.assertEqual(proc.returncode, 0)
                self.assertEqual([r[1] for r in self.rows()[before:]], ["guard-error"])

    def test_bad_config_fails_open_and_logs(self):
        block = self.payload("Task", "prompt", f"Write {P}/.build/x-2026-11-20/a.md")
        default_log = os.path.join(self.home, ".cache", "coach-guard.tsv")
        for name, text in self.BAD_CONFIG:
            with self.subTest(name):
                with open(self.config, "w", encoding="utf-8") as fh:
                    fh.write(text)
                before = len(self.rows(default_log))
                proc = self.run_hook(block)
                self.assertEqual(proc.returncode, 0)
                self.assertEqual([r[1] for r in self.rows(default_log)[before:]], ["guard-error"])

    def test_bad_config_logs_to_its_own_guard_log(self):
        self.write_config({"lint_tool": ["Task"]})
        self.assertEqual(self.run_hook(self.payload("Task", "prompt", "x")).returncode, 0)
        self.assertEqual([r[1] for r in self.rows()], ["guard-error"])

    def test_missing_config_file_fails_open(self):
        proc = self.run_hook(self.payload("Task", "prompt", f"Write {P}/.build/x-2026-11-20/a.md"),
                             COACH_HOOKS_CONFIG=os.path.join(self.tmp, "nope.json"))
        self.assertEqual(proc.returncode, 0)
        self.assertEqual([r[1] for r in self.rows(os.path.join(self.home, ".cache", "coach-guard.tsv"))],
                         ["guard-error"])

    def test_exception_fails_open(self):
        module = load_module()

        def boom(*_args):
            raise RuntimeError("synthetic failure")

        stdin = io.StringIO(self.payload("Task", "prompt", f"Write {P}/.build/x-2026-11-20/a.md", session="s-9"))
        with mock.patch.dict(os.environ, self.env(), clear=True), mock.patch.object(module, "find_violations", boom):
            self.assertEqual(module.run_hook(stdin), 0)
        self.assertEqual([r[1:] for r in self.rows()], [["guard-error", "-", "Task", "s-9"]])

    def test_timeout_fails_open(self):
        self.write_config({"alarm_seconds": 0.3})
        start = time.monotonic()
        proc = subprocess.Popen([sys.executable, "-I", HOOK], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, env=self.env())
        try:
            code = proc.wait(timeout=10)  # stdin stays open, so only the alarm can end the read
        finally:
            proc.stdin.close()
            proc.stdout.close()
            proc.stderr.close()
        self.assertEqual(code, 0)
        self.assertLess(time.monotonic() - start, 5)
        self.assertEqual([r[1] for r in self.rows()], ["guard-error"])


class LogAndConfigTest(LintCase):
    BLOCK = f"Write {P}/.build/x-2026-11-20/a.md"

    def test_log_row_format(self):
        self.run_hook(self.payload("Task", "prompt", self.BLOCK, session="0b5e7c1a-2f44-4c1b-9d7e-1a2b3c4d5e6f"))
        (row,) = self.rows()
        self.assertEqual(len(row), 5)
        self.assertRegex(row[0], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d[+-]\d{4}$")
        self.assertEqual(row[1:], ["lint.block", "trail-notes", "Task", "0b5e7c1a-2f44-4c1b-9d7e-1a2b3c4d5e6f"])
        with open(self.log, encoding="utf-8") as fh:
            text = fh.read()
        self.assertNotIn("/", text)
        self.assertNotIn(".build", text)

    def test_session_id_with_path_characters_is_dropped(self):
        self.run_hook(self.payload("Task", "prompt", self.BLOCK, session="../etc/x y"))
        self.assertEqual(self.rows()[0][4], "-")

    def test_project_key(self):
        cases = [  # (name, config, text, cwd, key)
            ("no project roots: '-'", {"project_roots": []}, self.BLOCK, None, "-"),
            ("the first folder is the key, even an NN- folder", {},
             "Write ~/projects/01-active/trail-notes/.build/x-2026-11-20/a", None, "01-active"),
            ("a relative path takes the key from cwd", {}, "Write .build/x-2026-11-20/a.md", None, "trail-notes"),
            ("a path outside the roots: '-'", {}, "Write /Volumes/share/trail-notes/review/2026-11-20/a.md",
             "/Volumes/share", "-"),
        ]
        for name, extra, text, cwd, key in cases:
            with self.subTest(name):
                self.write_config(extra)
                before = len(self.rows())
                self.assertEqual(self.run_hook(self.payload("Task", "prompt", text, cwd=cwd)).returncode, 2)
                self.assertEqual(self.rows()[before][2], key)

    def test_round_parents_config(self):
        text = f"Write {P}/drafts/2026-11-20-polish/a.md"
        self.assertEqual(self.run_hook(self.payload("Task", "prompt", text)).returncode, 0)
        self.write_config({"round_parents": ["drafts"]})
        self.assertEqual(self.run_hook(self.payload("Task", "prompt", text)).returncode, 2)
        review = f"Write {P}/review/2026-11-20-polish/a.md"
        self.assertEqual(self.run_hook(self.payload("Task", "prompt", review)).returncode, 0)

    def test_skip_roots_config(self):
        text = "Write ~/scratch/run-2026-11-20/x.md"
        self.assertEqual(self.run_hook(self.payload("Task", "prompt", text)).returncode, 2)
        self.write_config({"skip_roots": ["~/scratch/"]})
        self.assertEqual(self.run_hook(self.payload("Task", "prompt", text)).returncode, 0)

    def test_local_roots_config(self):
        text = "Write outputs only under /mnt/shared/review/2026-11-02-run/"
        self.assertEqual(self.run_hook(self.payload("Task", "prompt", text)).returncode, 0)  # remote: not checked
        self.write_config({"local_roots": ["~", "/mnt/"]})
        self.assertEqual(self.run_hook(self.payload("Task", "prompt", text)).returncode, 2)

    def test_name_ok_parts_config(self):
        text = f"Write {P}/vendor/lib/.build/x-2026-11-20/a.md"
        self.assertEqual(self.run_hook(self.payload("Task", "prompt", text)).returncode, 2)
        self.write_config({"name_ok_parts": ["/vendor/"]})
        self.assertEqual(self.run_hook(self.payload("Task", "prompt", text)).returncode, 0)
        lib = f"Write {P}/node_modules/foo-v2/index.js"  # the list replaces the default
        self.assertEqual(self.run_hook(self.payload("Task", "prompt", lib)).returncode, 2)

    def test_a_library_part_after_the_round_folder_does_not_hide_it(self):
        text = f"Write {P}/.build/x-2026-11-20/node_modules/a.js"
        self.assertEqual(self.run_hook(self.payload("Task", "prompt", text)).returncode, 2)

    def test_layout_guard_keys_are_accepted(self):
        self.write_config({"block_rules": ["copy.bak"], "role_env": "COACH_ROLE", "holdout_dirs": [],
                           "replay_root": "/tmp/agent-replay", "root_dirs": [], "name_ok_roots": []})
        self.assertEqual(self.run_hook(self.payload("Task", "prompt", self.BLOCK)).returncode, 2)
        self.assertEqual([r[1] for r in self.rows()], ["lint.block"])

    def test_messages_never_show_a_string_prefix_or_the_run_time_marker(self):
        cases = [  # (script, text that must be in stderr)
            (f'OUT = f"{P}/.build/qa-2026-11-20"', f"  {P}/.build/qa-2026-11-20/  (dated)"),
            (f"STAMP=$(date +%F)\nmkdir -p {P}/review/$STAMP", "review/<date at run time>/"),
        ]
        for script, want in cases:
            with self.subTest(script):
                proc = self.run_hook(self.payload("Workflow", "script", script))
                self.assertEqual(proc.returncode, 2)
                self.assertIn(want, proc.stderr)
                self.assertNotIn("${f}", proc.stderr)
                self.assertNotIn("run-time-date", proc.stderr)

    def test_defaults_without_a_config_file(self):
        proc = subprocess.run([sys.executable, "-I", HOOK], input=self.payload("Task", "prompt", self.BLOCK),
                              capture_output=True, text=True, env=self.env(COACH_HOOKS_CONFIG=""), timeout=20)
        self.assertEqual(proc.returncode, 2)
        (row,) = self.rows(os.path.join(self.home, ".cache", "coach-guard.tsv"))
        self.assertEqual(row[1:3], ["lint.block", "-"])


class CheckCliTest(LintCase):
    def write(self, name, text):
        path = os.path.join(self.tmp, name)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
        return path

    def test_hits_exit_1_with_line_numbers(self):
        path = self.write("flow.js", "// plan\n\nagent(`Write ~/projects/trail-notes/review/2026-11-20-a/x.md`)\n")
        proc = self.run_hook("", args=("--check", path))
        self.assertEqual(proc.returncode, 1)
        self.assertRegex(proc.stdout, re.escape(path) + r":3: .*review/2026-11-20-a/ \(dated\): " + FIX)
        self.assertEqual(self.rows(), [])  # the CLI never writes the hook log

    def test_clean_and_allowed_files_exit_0(self):
        clean = self.write("clean.js", "agent(`Write ~/projects/trail-notes/review/polish/x.md`)\n")
        allowed = self.write("allowed.js", "# coach: allow-dated a dated freeze for the launch\n"
                                           "agent(`Write ~/projects/trail-notes/review/2026-11-20-a/x.md`)\n")
        proc = self.run_hook("", args=("--check", clean, allowed))
        self.assertEqual(proc.returncode, 0, proc.stdout)
        self.assertIn("allowed", proc.stdout)

    def test_check_errors_never_exit_2(self):
        block = self.payload("Task", "prompt", LogAndConfigTest.BLOCK)
        for name, args, code in (("no files", ("--check",), 0),
                                 ("a missing file", ("--check", "/nonexistent/x.js"), 3)):
            with self.subTest(name):
                proc = self.run_hook(block, args=args)  # registered as a hook by mistake: JSON on stdin
                self.assertEqual(proc.returncode, code)  # 2 would block every Workflow, Task and Agent call
                self.assertTrue(proc.stderr.startswith("workflow_lint: "), proc.stderr)
                self.assertNotIn("Traceback", proc.stderr)
        self.assertIn("usage: workflow_lint.py", self.run_hook(block, args=("--check",)).stderr)

    @unittest.skipUnless(hasattr(os, "openpty"), "needs a pseudo-terminal")
    def test_check_with_no_files_at_a_terminal_is_a_usage_error(self):
        main, other = os.openpty()
        self.addCleanup(os.close, main)
        try:
            proc = subprocess.run([sys.executable, "-I", HOOK, "--check"], stdin=other, capture_output=True,
                                  text=True, env=self.env(), timeout=20)
        finally:
            os.close(other)
        self.assertEqual(proc.returncode, 3)
        self.assertIn("--check needs at least one FILE; usage: workflow_lint.py", proc.stderr)

    def test_hook_mode_argument_slip_still_lints(self):
        block = self.payload("Task", "prompt", LogAndConfigTest.BLOCK)
        clean = self.payload("Task", "prompt", "Write ~/projects/trail-notes/review/polish/x.md")
        for args in (("--bogus",), ("extra", "words")):
            with self.subTest(args):
                before = len(self.rows())
                proc = self.run_hook(clean, args=args)
                self.assertEqual(proc.returncode, 0)  # a slip alone never blocks the call
                self.assertTrue(proc.stderr.startswith("workflow_lint: ignoring"), proc.stderr)
                self.assertIn("--check", proc.stderr)
                proc = self.run_hook(block, args=args)
                self.assertEqual(proc.returncode, 2, proc.stderr)  # the real block still happens
                self.assertNotIn("Traceback", proc.stderr)
                self.assertEqual([r[1] for r in self.rows()[before:]], ["lint.block"])

    def registered(self, kit, path, stdin):
        """The lint's command string from settings-example.json, run by /bin/sh as Claude Code runs it."""
        with open(os.path.join(ROOT, "hooks", "settings-example.json"), encoding="utf-8") as fh:
            groups = json.load(fh)["hooks"]["PreToolUse"]
        (text,) = [h["command"] for g in groups for h in g["hooks"] if "/hooks/workflow_lint.py" in h["command"]]
        self.assertEqual(text.count("/path/to/coach-loop"), 1, text)
        return subprocess.run(["/bin/sh", "-c", text.replace("/path/to/coach-loop", kit)], input=stdin,
                              capture_output=True, text=True, env=self.env(PATH=path), timeout=20)

    def test_the_registered_command(self):
        bin_dir = os.path.join(self.tmp, "bin")
        os.makedirs(bin_dir)
        with open(os.path.join(bin_dir, "python3"), "w", encoding="utf-8") as fh:
            fh.write(f"#!/bin/sh\nexec {shlex.quote(sys.executable)} \"$@\"\n")
        os.chmod(os.path.join(bin_dir, "python3"), 0o755)
        kit = os.path.join(self.tmp, "my kit")  # a clone path with a space
        os.symlink(ROOT, kit)
        block = self.payload("Task", "prompt", LogAndConfigTest.BLOCK)
        proc = self.registered(kit, bin_dir, block)
        self.assertEqual(proc.returncode, 2, proc.stderr)  # the lint keeps its real block code
        self.assertIn(FIX, proc.stderr)
        clean = self.payload("Task", "prompt", "Write ~/projects/trail-notes/review/polish/x.md")
        self.assertEqual(self.registered(kit, bin_dir, clean).returncode, 0)
        gone = self.registered(os.path.join(self.tmp, "gone kit"), bin_dir, block)
        self.assertEqual((gone.returncode, gone.stderr), (0, ""))  # a missing file allows quietly
        broken = os.path.join(self.tmp, "broken kit")
        os.makedirs(os.path.join(broken, "hooks"))
        with open(os.path.join(broken, "hooks", "workflow_lint.py"), "w", encoding="utf-8") as fh:
            fh.write("def broken(:\n")
        crash = self.registered(broken, bin_dir, block)
        self.assertEqual(crash.returncode, 1)  # a non-blocking error shown in the session
        self.assertIn("SyntaxError", crash.stderr)
        self.assertEqual(self.registered(kit, os.path.join(self.tmp, "home"), block).returncode, 127)

    def test_the_registered_command_with_home_and_tilde(self):
        bin_dir = os.path.join(self.tmp, "bin")
        os.makedirs(bin_dir)
        with open(os.path.join(bin_dir, "python3"), "w", encoding="utf-8") as fh:
            fh.write(f"#!/bin/sh\nexec {shlex.quote(sys.executable)} \"$@\"\n")
        os.chmod(os.path.join(bin_dir, "python3"), 0o755)
        os.symlink(ROOT, os.path.join(self.home, "coach-loop"))
        block = self.payload("Task", "prompt", LogAndConfigTest.BLOCK)
        proc = self.registered("$HOME/coach-loop", bin_dir, block)  # expands inside double quotes
        self.assertEqual(proc.returncode, 2, proc.stderr)
        self.assertIn(FIX, proc.stderr)
        for kit in ("~/coach-loop", "not-here/coach-loop"):
            with self.subTest(kit):
                off = self.registered(kit, bin_dir, block)
                self.assertEqual(off.returncode, 1)  # reported in the session, and never the block code
                self.assertIn("coach-loop hook is off", off.stderr)

    def test_past_tense_in_docs_is_not_a_hit(self):
        doc = self.write("learning.md", "- did: wrote the built site to .build/site-2026-11-20/\n"
                                        "- the build went into .build/site-2026-11-20/ again\n")
        proc = self.run_hook("", args=("--check", doc))
        self.assertEqual((proc.returncode, proc.stdout), (0, ""))

    def test_a_past_tense_verb_before_into_is_not_a_write(self):
        for text in ("The last run wrote into .build/x-2026-11-20/ by mistake; use .build/x/ now",
                     "Earlier we saved into review/2026-11-20-polish/",
                     "We saved the frames into review/2026-11-20-polish/ last week",
                     "It rendered into .build/x-2026-11-20/ before the fix"):
            with self.subTest(text):
                self.assertEqual(self.run_hook(self.payload("Task", "prompt", text)).returncode, 0)
        for text in ("Save into review/2026-11-20-polish/", "Screenshots are saved into review/round2/",
                     "Put the screenshots into review/round2/", "Frames get rendered into .build/x-2026-11-20/"):
            with self.subTest(text):
                self.assertEqual(self.run_hook(self.payload("Task", "prompt", text)).returncode, 2)

    def test_bad_config_is_an_error_in_check_mode(self):
        self.write_config({"lint_tool": []})
        proc = self.run_hook("", args=("--check", self.write("a.js", "x")))
        self.assertEqual(proc.returncode, 3)
        self.assertIn("unknown config key", proc.stderr)


if __name__ == "__main__":
    unittest.main()
