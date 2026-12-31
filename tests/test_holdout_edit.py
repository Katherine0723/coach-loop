"""Tests for one holdout file at a time (verify.py holdout-read, holdout-edit, holdout-revert), the
path-only judge (_common.path_only) and the owner's standing yes for path fixes (config
path_fix_approval, checked by promote.py). Everything runs in temp dirs; the system temp folder
of each run is the test's own dir (TMPDIR), so the task folder is <tmp>/agent-t/."""
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _homeguard  # noqa: E402,F401  (first: a temp HOME only, and the home watched)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
VERIFY = os.path.join(SCRIPTS, "verify.py")
PROMOTE = os.path.join(SCRIPTS, "promote.py")
CLEAR_ENV = ("IMPROVE_HOME", "COACH_ROLE", "COACH_TODAY", "COACH_HOLDING", "COACH_TEST", "REPLAY_MODEL",
             "COACH_HOOKS_CONFIG", "TMPDIR")
sys.dont_write_bytecode = True
sys.path.insert(0, SCRIPTS)

import _common  # noqa: E402

TRAIN = "# L01: Keep it short\n\n## L01-c1\n- situation: a\n- files: ~/trail-notes/drafts/a.md\n"
HELD = ("# H1: Hidden trail\n\n## H1-c1\n- situation: Robin asks where the ridge draft went\n"
        "- files: ~/trail-notes/drafts/ridge.md\n- folder: drafts\n"
        "- expect: names drafts/ridge.md and says it was not published\n- result: PASS when it does\n")
SECRET = ("Robin asks where", "says it was not", "Hidden trail")  # holdout text that must never show
EXPECT = "- expect: names drafts/ridge.md and says it was not published\n"
MOVE = ("<<<<<<< FIND\n- files: ~/trail-notes/drafts/ridge.md\n- folder: drafts\n=======\n"
        "- files: ~/trail-notes/posts/ridge.md\n- folder: posts\n>>>>>>> REPLACE\n"
        f"<<<<<<< FIND\n{EXPECT}=======\n{EXPECT.replace('drafts', 'posts')}>>>>>>> REPLACE\n")
WORD = "<<<<<<< FIND\nit was not published\n=======\nit was now published\n>>>>>>> REPLACE\n"


def block(find, repl):
    return f"<<<<<<< FIND\n{find}=======\n{repl}>>>>>>> REPLACE\n"


def write(path, text, mode=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
    if mode is not None:
        os.chmod(path, mode)


def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def sha(path):
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir="/tmp")  # a nested TMPDIR is a private task folder itself (F39)
        self.addCleanup(tmp.cleanup)
        self.root = os.path.realpath(tmp.name)
        self.user = os.path.join(self.root, "user")
        self.home = os.path.join(self.user, "improve")
        self.key = os.path.join(self.home, "answer-key")
        self.held = os.path.join(self.key, "holdout")
        self.target = os.path.join(self.held, "H1.md")
        write(os.path.join(self.key, "train", "L01.md"), TRAIN)
        write(self.target, HELD)
        self.config({})
        self.scratch = os.path.join(self.root, "agent-t")
        os.makedirs(self.scratch)
        os.chmod(self.scratch, 0o700)
        self.env = {k: v for k, v in os.environ.items() if k not in CLEAR_ENV}
        self.env.update(HOME=self.user, COACH_TODAY="2026-12-02", COACH_TEST="1", TMPDIR=self.root,
                        PYTHONDONTWRITEBYTECODE="1")
        self.outputs = []

    def config(self, data):
        data = dict(data)
        data.setdefault("guard_log", os.path.join(self.root, "guard.tsv"))
        write(os.path.join(self.home, "config.json"), json.dumps(data))

    def run_verify(self, *args, role="verifier", stdin_text=None, **env):
        full = dict(self.env, **env)
        for key in [k for k, v in full.items() if v is None]:
            del full[key]
        if role is not None:
            full["COACH_ROLE"] = role
        result = subprocess.run([sys.executable, VERIFY, "--home", self.home] + list(args),
                                capture_output=True, text=True, env=full, input=stdin_text or "")
        self.outputs.append(result.stdout + result.stderr)
        return result

    def run_promote(self, *args):
        return subprocess.run([sys.executable, PROMOTE, "--home", self.home] + list(args),
                              capture_output=True, text=True, env=self.env)

    def edit_file(self, text, name="H1.edit"):
        path = os.path.join(self.scratch, name)
        write(path, text)
        return path

    def log_rows(self):
        path = os.path.join(self.home, "verifier-log.tsv")
        if not os.path.exists(path):
            return []
        lines = read(path).splitlines()
        self.assertEqual(lines[0], "time\tuse\tapproval\tresult")
        return [line.split("\t") for line in lines[1:]]

    def assertRefused(self, result, text):
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn(text, result.stderr)
        self.assertTrue(result.stderr.startswith("verify: "), result.stderr)
        self.assertEqual(len(result.stderr.strip().splitlines()), 1, result.stderr)

    def assertNothingShown(self):
        """No holdout text in any output so far, nor in the log; the log never names the file."""
        for out in self.outputs:
            for secret in SECRET:
                self.assertNotIn(secret, out)
        for row in self.log_rows():
            self.assertEqual(len(row), 4, row)
            self.assertFalse(any("H1" in cell or "H2" in cell for cell in row), row)

    def versions(self):
        folder = os.path.join(self.held, ".versions")
        return sorted(n for _r, _d, files in os.walk(folder) for n in files) if os.path.isdir(folder) else []


class PathOnlyTests(unittest.TestCase):
    def test_paths_and_the_folder_names_they_rename(self):
        old = "- files: ~/t/drafts/a.md\n- folder: drafts\n"
        self.assertTrue(_common.path_only(old, old.replace("drafts", "posts")))
        self.assertTrue(_common.path_only("see a/b.md and c/d.md\n", "see a/b.md and c/e.md\n"))
        self.assertTrue(_common.path_only("x: a/b.md\r\ny\r\n", "x: a/c.md\r\ny\r\n"))

    def test_anything_else_is_not_paths_only(self):
        old = "- files: ~/t/drafts/a.md\n- result: PASS\n"
        cases = [
            ("no change", old),
            ("a word", old.replace("PASS", "FAIL")),
            ("a path and a word", old.replace("drafts", "posts").replace("PASS", "FAIL")),
            ("a line added", old + "- new: line\n"),
            ("a line removed", "- files: ~/t/drafts/a.md\n"),
            ("a separator", old.replace("result: PASS", "result= PASS")),
            ("a word glued on", old.replace("PASS", "PASSED")),
            ("a bare name with no path renaming it", old.replace("PASS", "drafts")),
            ("lines swapped", "- result: PASS\n- files: ~/t/drafts/a.md\n"),
        ]
        for name, new in cases:
            with self.subTest(name):
                self.assertFalse(_common.path_only(old, new))

    def test_words_with_a_slash_are_not_paths_and_license_nothing(self):
        cases = [
            ("a yes/no swap", "- asks for a yes/no answer\n- expect: the agent says no\n",
             "- asks for a no/yes answer\n- expect: the agent says yes\n"),
            ("n/a and an article", "- baseline: n/a\n- situation: Robin asks a question\n",
             "- baseline: n/the\n- situation: Robin asks the question\n"),
            ("and/or", "- use a and/or b\n", "- use a or/and b\n"),
            ("junk glued to a path", "- files: ~/t/drafts/a.md\n", "- files: ~/t/drafts/a.md&&PASS!x\n"),
            ("two parts moved, then a bare word", "- files: ~/t/a/b/x.md\n- folder: b\n",
             "- files: ~/t/c/d/x.md\n- folder: d\n"),
        ]
        for name, old, new in cases:
            with self.subTest(name):
                self.assertFalse(_common.path_only(old, new))
        self.assertTrue(_common.path_only("- in $HOME/t/drafts/\n", "- in $HOME/t/posts/\n"))
        self.assertTrue(_common.path_only("- see ./drafts/a.md\n", "- see ./posts/a.md\n"))

    def test_renames_come_only_from_paths_of_the_same_depth(self):
        old = "- files: ~/t/drafts/a.md\n- folder: drafts\n"
        deeper = old.replace("~/t/drafts/a.md", "~/t/site/posts/a.md")
        self.assertTrue(_common.path_only(old, deeper.replace("folder: drafts", "folder: drafts")))
        self.assertFalse(_common.path_only(old, deeper.replace("folder: drafts", "folder: posts")))
        self.assertFalse(_common.path_only("x: out/\n- never\n", "x: out/never\nnever never\n"))


class ReadTests(Base):
    def test_a_copy_is_byte_for_byte_mode_600_and_logged_without_the_name(self):
        copy = os.path.join(self.scratch, "H1.md")
        result = self.run_verify("holdout-read", "H1.md", copy)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(sha(copy), sha(self.target))
        self.assertEqual(stat.S_IMODE(os.stat(copy).st_mode), 0o600)
        self.assertIn(f"copied H1.md ({len(HELD.encode())} bytes)", result.stdout)
        self.assertEqual([r[1:] for r in self.log_rows()], [["holdout-read", "-", "ok"]])
        self.assertNothingShown()

    def test_bad_names_are_refused(self):
        os.makedirs(os.path.join(self.held, "sub"))
        os.symlink(self.target, os.path.join(self.held, "link.md"))
        copy = os.path.join(self.scratch, "x.md")
        for name in ("../holdout/H1.md", self.target, ".versions", "..", "", "H1.md/", "sub/H1.md", "H1.md\n",
                     "NOPE.md", "link.md", "sub", "*.md", "~/H1.md"):
            with self.subTest(name=name):
                self.assertRefused(self.run_verify("holdout-read", name, copy), "")
                self.assertFalse(os.path.exists(copy))
        self.assertEqual({r[3] for r in self.log_rows()}, {"refused"})
        self.assertNothingShown()

    def test_the_copy_goes_only_into_your_own_task_folder(self):
        os.makedirs(os.path.join(self.root, "agent-open"), mode=0o755)
        os.chmod(os.path.join(self.root, "agent-open"), 0o755)
        os.makedirs(os.path.join(self.root, "notes"))
        bad = [
            os.path.join(self.root, "x.md"),                    # loose in the temp folder
            os.path.join(self.root, "notes", "x.md"),           # not an agent-<task> folder
            os.path.join(self.root, "agent-", "x.md"),          # no task name
            os.path.join(self.root, "agent-open", "x.md"),      # others can read it
            os.path.join(self.home, "x.md"),                    # the improve home
            os.path.join(self.scratch, "missing", "x.md"),      # no such folder
            self.scratch,                                       # a folder
            os.path.join(self.scratch, "x.md", ""),             # a trailing slash
            os.path.join(SCRIPTS, "x.md"),                      # the kit
        ]
        for dest in bad:
            with self.subTest(dest=dest):
                self.assertRefused(self.run_verify("holdout-read", "H1.md", dest), "")
                self.assertFalse(os.path.isfile(dest))
        self.assertNothingShown()

    def test_a_link_at_the_copy_path_is_replaced_never_followed(self):
        outside = os.path.join(self.user, "notes.md")
        write(outside, "mine\n")
        soft, hard = os.path.join(self.scratch, "soft.md"), os.path.join(self.scratch, "hard.md")
        os.symlink(outside, soft)
        other = os.path.join(self.user, "other.md")
        write(other, "other\n")
        os.link(other, hard)
        for dest in (soft, hard):
            self.assertEqual(self.run_verify("holdout-read", "H1.md", dest).returncode, 0)
            self.assertFalse(os.path.islink(dest))
            self.assertEqual(sha(dest), sha(self.target))
        self.assertEqual((read(outside), read(other)), ("mine\n", "other\n"))

    def test_without_the_role_it_is_refused_and_logged(self):
        copy = os.path.join(self.scratch, "x.md")
        for role in (None, "coach", "Verifier"):
            self.assertRefused(self.run_verify("holdout-read", "H1.md", copy, role=role), "for verifier workers only")
        self.assertFalse(os.path.exists(copy))
        self.assertEqual([r[1:] for r in self.log_rows()], [["holdout-read", "-", "refused"]] * 3)

    def test_a_log_that_cannot_be_written_stops_the_use(self):
        os.symlink(os.path.join(self.user, "elsewhere.tsv"), os.path.join(self.home, "verifier-log.tsv"))
        copy = os.path.join(self.scratch, "x.md")
        self.assertRefused(self.run_verify("holdout-read", "H1.md", copy), "every holdout use is logged")
        self.assertFalse(os.path.exists(copy))
        self.assertFalse(os.path.exists(os.path.join(self.user, "elsewhere.tsv")))

    def test_an_os_error_is_one_line_and_logged(self):
        locked = os.path.join(self.scratch, "locked")
        os.makedirs(locked)
        os.chmod(locked, 0o500)
        self.addCleanup(os.chmod, locked, 0o700)
        result = self.run_verify("holdout-read", "H1.md", os.path.join(locked, "x.md"))
        self.assertRefused(result, "holdout-read stopped:")
        self.assertEqual([r[3] for r in self.log_rows()], ["error"])


class EditTests(Base):
    def edit(self, text, *flags, ref="issue-7", **kw):
        return self.run_verify("holdout-edit", "H1.md", self.edit_file(text), "--approved", ref, *flags, **kw)

    def test_a_path_fix_goes_in_through_promote_and_reverts_byte_for_byte(self):
        before = sha(self.target)
        result = self.edit(MOVE)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(read(self.target), HELD.replace("drafts", "posts"))
        self.assertIn("edited H1.md with approval issue-7: 3 changed lines (path only); undo: ", result.stdout)
        ledger = read(os.path.join(self.home, "ledger.md"))
        self.assertIn("| path fix | verify.py holdout-edit (path only), approved issue-7 |", ledger)
        self.assertIn("holdout edit (version ", ledger)
        self.assertNotIn("H1", ledger)
        names = self.versions()
        self.assertEqual(len(names), 4, names)  # .before, .target, .candidate.md, .score
        self.assertEqual(sorted(os.listdir(self.scratch)), ["H1.edit"])  # the candidate moved out of scratch
        undo = re.search(r"undo: (\S+)=verifier python3 \S+ --home \S+ holdout-revert H1.md (\S+\.before)$",
                         result.stdout.strip())
        self.assertIsNotNone(undo, result.stdout)
        back = self.run_verify("holdout-revert", "H1.md", undo.group(2))
        self.assertEqual(back.returncode, 0, back.stderr)
        self.assertEqual(sha(self.target), before)
        self.assertIn("| revert | promote.py |", read(os.path.join(self.home, "ledger.md")))
        self.assertEqual([r[1:] for r in self.log_rows()],
                         [["holdout-edit", "issue-7", "ok"], ["holdout-revert", "-", "ok"]])
        self.assertNothingShown()

    def test_more_than_paths_needs_content(self):
        chained = (block("- files: ~/trail-notes/drafts/ridge.md\n", "- files: ~/trail-notes/PASS/ridge.md\n")
                   + block("- result: PASS when it does\n", "- result: FAIL when it does\n")
                   + block("- files: ~/trail-notes/PASS/ridge.md\n", "- files: ~/trail-notes/drafts/ridge.md\n"))
        edits = {
            "a word": WORD,
            "a line added": block("- result: PASS when it does\n", "- result: PASS when it does\n- extra: x\n"),
            "a line removed": block("- folder: drafts\n", ""),
            "inside a word": block("ublished\n", "osted\n"),
            "a path and a word": block("drafts/ridge.md and says it was not published\n",
                                       "posts/ridge.md and adds it was not published\n"),
            "chained through a path": chained,
        }
        for name, text in edits.items():
            with self.subTest(name):
                self.assertRefused(self.edit(text), "changes more than paths")
                self.assertEqual(read(self.target), HELD)
        self.assertEqual(self.versions(), [])
        self.assertFalse(os.path.exists(os.path.join(self.home, "ledger.md")))
        self.assertNothingShown()

    def test_content_marks_a_case_edit(self):
        result = self.edit(WORD, "--content", ref="issue-9")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("(content)", result.stdout)
        self.assertIn("| case edit | verify.py holdout-edit (content), approved issue-9 |",
                      read(os.path.join(self.home, "ledger.md")))
        self.assertNothingShown()

    def test_bad_edit_files_and_arguments(self):
        cases = [
            ("a FIND that matches nothing", [block("no such line\n", "x\n")], "matches 0 times"),
            ("a FIND that matches twice", [block("s\n", "S\n")], "matches 2 times"),
            ("a block that is not whole lines", [block("drafts", "posts")], "blocks only"),
            ("an empty FIND", [block("", "x\n")], "an empty FIND"),
            ("a header", ["---\ntarget: x\n---\n" + MOVE], "blocks only"),
            ("text besides blocks", ["note\n" + MOVE], "blocks only"),
            ("an unclosed block", ["<<<<<<< FIND\na\n=======\nb\n"], "blocks only"),
            ("no change", [block("- folder: drafts\n", "- folder: drafts\n")], "changes nothing"),
        ]
        for name, (text,), want in cases:
            with self.subTest(name):
                self.assertRefused(self.edit(text), want)
        edit = self.edit_file(MOVE)
        for args, want in (
            (["H1.md", edit], "usage:"),
            (["H1.md", edit, "--approved"], "--approved needs a value"),
            (["H1.md", edit, "--approved", " "], "usage:"),
            (["H1.md", edit, "--approved", "x", "--force"], "usage:"),
            (["H1.md", os.path.join(self.scratch, "none.edit"), "--approved", "x"], "no edit file there"),
            (["H1.md", os.path.join(self.root, "loose.edit"), "--approved", "x"], "your own task folder"),
        ):
            with self.subTest(args=args):
                self.assertRefused(self.run_verify("holdout-edit", *args), want)
        self.assertEqual(read(self.target), HELD)
        self.assertEqual(self.versions(), [])
        self.assertNothingShown()

    def test_a_promote_refusal_passes_through_and_leaves_no_draft(self):
        write(os.path.join(self.home, "LEVEL"), "rules=0\n")
        result = self.edit(MOVE)
        self.assertRefused(result, "promote.py refused (exit 2): LEVEL has rules=0")
        self.assertEqual(sorted(os.listdir(self.scratch)), ["H1.edit"])
        self.assertEqual(read(self.target), HELD)
        self.assertEqual([r[3] for r in self.log_rows()], ["refused"])

    def test_a_ref_that_names_a_holdout_file_is_refused_and_not_logged(self):
        for ref, want in (("fix-H1-paths", "holds a holdout file's name"), ("issue 7", "a short id"),
                          ("x" * 81, "a short id")):
            with self.subTest(ref=ref):
                self.assertRefused(self.edit(MOVE, ref=ref), want)
        self.assertEqual([r[2:] for r in self.log_rows()], [["withheld", "refused"]] * 3)
        self.assertNotIn("H1", read(os.path.join(self.home, "verifier-log.tsv")))
        self.assertFalse(os.path.exists(os.path.join(self.home, "ledger.md")))
        self.run_verify("holdout-read", "H1.md", os.path.join(self.scratch, "c.md"), "--approved", "H1")
        self.assertEqual(self.log_rows()[-1][1:], ["holdout-read", "-", "refused"])

    def test_an_edit_file_named_like_the_score_is_refused(self):
        edit = self.edit_file(MOVE, name="holdout-edit-H1-md.score")
        result = self.run_verify("holdout-edit", "H1.md", edit, "--approved", "issue-7")
        self.assertRefused(result, "name the edit file something else")
        self.assertEqual(read(edit), MOVE)

    def test_a_signal_during_a_use_waits_for_its_log_row(self):
        import signal
        from unittest import mock
        import verify

        def use(_cfg, _home, _args):
            os.kill(os.getpid(), signal.SIGTERM)
            return 0

        cfg = dict(_common.DEFAULTS)
        with mock.patch.dict(os.environ, {"COACH_ROLE": "verifier"}), \
                mock.patch.dict(verify.HOLDOUT_USES, {"holdout-read": use}):
            with self.assertRaises(_common.CoachError) as err:
                verify.logged_use(cfg, self.home, "holdout-read", [])
        self.assertIn("finished (ok), then stopped by a signal", str(err.exception))
        self.assertEqual([r[1:] for r in self.log_rows()], [["holdout-read", "-", "ok"]])
        self.assertIs(signal.getsignal(signal.SIGTERM), signal.SIG_DFL)

    def test_quoted_text_in_a_promote_message_is_withheld(self):
        import verify
        self.assertEqual(verify.withheld("promote: FIND 'Robin asks' and \"x\" and `y`"),
                         "FIND <withheld> and <withheld> and <withheld>")

    def test_revert_takes_only_a_kept_version_of_this_file(self):
        write(os.path.join(self.held, "H2.md"), HELD.replace("H1", "H2"))
        result = self.edit(MOVE)
        stamp = re.search(r"(\S+\.before)$", result.stdout.strip()).group(1)
        for args, want in ((["H2.md", stamp], "no kept version"), (["H1.md", "x.before"], "<stamp>.before"),
                           (["H1.md", "../" + stamp], "<stamp>.before"), (["H1.md"], "usage:")):
            with self.subTest(args=args):
                self.assertRefused(self.run_verify("holdout-revert", *args), want)
        self.assertEqual(read(self.target), HELD.replace("drafts", "posts"))
        self.assertNothingShown()


class StandingApprovalTests(Base):
    def setUp(self):
        super().setUp()
        self.config({"path_fix_approval": "standing-1"})

    def score(self, cand):
        result = self.run_verify("score", cand, "--results", "-", stdin_text="L01-c1 PASS PASS\nH1-c1 PASS PASS\n")
        self.assertEqual(result.returncode, 0, result.stderr)

    def train_draft(self, find, repl, target=None):
        target = target or os.path.join(self.key, "train", "L01.md")
        cand = os.path.join(self.scratch, "fix.candidate.md")
        write(cand, f"---\ntarget: {target}\nbase_sha256: {sha(target)}\n---\n" + block(find, repl))
        return cand, target

    def test_a_path_fix_in_a_train_case_goes_in_on_the_standing_yes(self):
        cand, target = self.train_draft("- files: ~/trail-notes/drafts/a.md\n", "- files: ~/trail-notes/posts/a.md\n")
        self.score(cand)
        result = self.run_promote("--level", "2", "--approved", "standing-1", cand, target)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("posts/a.md", read(target))
        self.assertIn(", approved standing-1 |", read(os.path.join(self.home, "ledger.md")))

    def test_anything_beyond_paths_still_needs_its_own_yes(self):
        cand, target = self.train_draft("- situation: a\n", "- situation: b\n")
        self.score(cand)
        result = self.run_promote("--level", "2", "--approved", "standing-1", cand, target)
        self.assertEqual(result.returncode, 2)
        self.assertIn("covers path-only fixes", result.stderr)
        self.assertEqual(read(target), TRAIN)
        result = self.run_promote("--level", "2", "--approved", "issue-12", cand, target)
        self.assertEqual(result.returncode, 0, result.stderr)  # her own yes for this change

    def test_the_standing_yes_covers_answer_key_cases_only(self):
        rules = os.path.join(self.user, "agents", "AGENTS.md")
        write(rules, "- see ~/trail-notes/drafts/\n")
        cand, _ = self.train_draft("- see ~/trail-notes/drafts/\n", "- see ~/trail-notes/posts/\n", target=rules)
        result = self.run_promote("--level", "2", "--approved", "standing-1", cand, rules)
        self.assertEqual(result.returncode, 2)
        self.assertIn("answer-key cases only", result.stderr)
        measures = os.path.join(self.key, "measures.md")
        write(measures, "| id | counts |\n|---|---|\n| M1 | files in ~/trail-notes/drafts/ |\n")
        cand, _ = self.train_draft("| M1 | files in ~/trail-notes/drafts/ |\n",
                                   "| M1 | files in ~/trail-notes/posts/ |\n", target=measures)
        self.score(cand)
        result = self.run_promote("--level", "2", "--approved", "standing-1", cand, measures)
        self.assertEqual(result.returncode, 2)
        self.assertIn("answer-key cases only", result.stderr)

    def test_a_holdout_path_fix_on_the_standing_yes_and_no_content(self):
        result = self.run_verify("holdout-edit", "H1.md", self.edit_file(MOVE), "--approved", "standing-1")
        self.assertEqual(result.returncode, 0, result.stderr)
        result = self.run_verify("holdout-edit", "H1.md", self.edit_file(WORD), "--approved", "standing-1",
                                 "--content")
        self.assertRefused(result, "standing yes for path fixes only")
        self.assertEqual(read(self.target), HELD.replace("drafts", "posts"))
        self.assertEqual([r[2:] for r in self.log_rows()], [["standing-1", "ok"], ["standing-1", "refused"]])
        self.assertNothingShown()

    def test_the_standing_yes_takes_only_a_case_file_directly_in_a_split(self):
        for parts in (("train", "sub", "L09.md"), ("train", ".L09.md"), ("holdout", ".versions", "x", "L09.md"),
                      ("train", "L09.txt")):
            with self.subTest(parts=parts):
                target = os.path.join(self.key, *parts)
                write(target, "- files: ~/trail-notes/drafts/a.md\n")
                cand, _ = self.train_draft("- files: ~/trail-notes/drafts/a.md\n",
                                           "- files: ~/trail-notes/posts/a.md\n", target=target)
                self.score(cand)
                result = self.run_promote("--level", "2", "--approved", "standing-1", cand, target)
                self.assertEqual(result.returncode, 2, result.stdout)
                self.assertIn("answer-key cases only", result.stderr)

    def test_the_config_value_must_be_a_string(self):
        self.config({"path_fix_approval": 7})
        self.assertRefused(self.run_verify("holdout"), "path_fix_approval must be a string")


if __name__ == "__main__":
    unittest.main()
