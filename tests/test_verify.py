"""Tests for scripts/verify.py: role refusal, holdout printing, skip-list sync, score writing
(whole-key counts, the verifier's backing and taste, and promote.py refusing a draft changed
after scoring), replay (with repeat runs) and validate through a fake replay module. Everything
runs in temp dirs."""
import hashlib
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _homeguard  # noqa: E402,F401  (first: a temp HOME only, and the home watched)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
VERIFY = os.path.join(SCRIPTS, "verify.py")
PROMOTE = os.path.join(SCRIPTS, "promote.py")
CLEAR_ENV = ("IMPROVE_HOME", "COACH_ROLE", "COACH_TODAY", "COACH_HOLDING", "COACH_TEST", "REPLAY_MODEL",
             "COACH_HOOKS_CONFIG")
sys.dont_write_bytecode = True
sys.path.insert(0, SCRIPTS)

import _common  # noqa: E402

TRAIN = "# L01: Keep it short\n\n## L01-c1\n- situation: a\n\n## L01-c2\n- situation: b\n"
HOLDOUT = "# H1: Hidden\n\n## H1-c1\n- situation: hidden case text\n"

FAKE_REPLAY = '''
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _common


def run_replay(home, candidate, case_files, max_cases=None, holdout_ok=False, repeat=1, kind="dry"):
    log = os.environ.get("FAKE_REPLAY_LOG")
    if log:
        with open(log, "w") as fh:
            json.dump({"files": [os.path.basename(f) for f in case_files], "max_cases": max_cases,
                       "holdout_ok": holdout_ok, "repeat": repeat, "kind": kind}, fh)
    status = os.environ.get("FAKE_REPLAY_STATUS", "PASS")
    if status == "RAISE":
        raise RuntimeError("runner broke")
    if status == "SLEEP":  # stopped from outside, like replay.on_signals: SIGTERM or Ctrl-C
        import signal
        import time

        def stop(_sig, _frame):
            raise KeyboardInterrupt

        signal.signal(signal.SIGTERM, stop)
        signal.signal(signal.SIGINT, signal.default_int_handler)
        open(os.environ["FAKE_REPLAY_READY"], "w").close()
        time.sleep(60)
    if status == "JUNK":
        return {"replay_status": "MAYBE"}
    out = {"replay_live": "1/2", "replay_candidate": "2/2", "replay_status": status,
           "replay_sha256": _common.sha256_file(candidate), "replay_model": "test-model", "replay_runs": repeat}
    if status == "BADRUNS":
        out.update(replay_status="PASS", replay_runs="0")
    if "FAKE_REPLAY_NOISY" in os.environ:
        cases, per_case = os.environ["FAKE_REPLAY_NOISY"].split(" ")
        out.update(replay_noisy=0 if cases == "-" else len(cases.split(",")), replay_noisy_cases=cases,
                   replay_per_case=per_case)
    return out


def summary_line(summary):
    keys = ("live", "candidate", "status", "sha256", "model", "runs", "noisy", "noisy_cases", "per_case")
    return " ".join("replay_%s=%s" % (k, summary["replay_" + k]) for k in keys if "replay_" + k in summary)


if __name__ == "__main__":
    if sys.argv[1:2] == ["validate"]:
        print("validated %d files" % (len(sys.argv) - 2))
        sys.exit(int(os.environ.get("FAKE_VALIDATE_RC", "0")))
    sys.exit(2)
'''


def sha(path):
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir="/tmp")  # a nested TMPDIR is a private task folder itself (F39)
        self.addCleanup(tmp.cleanup)
        self.root = os.path.realpath(tmp.name)
        self.user = os.path.join(self.root, "user")
        self.home = os.path.join(self.user, "improve")
        self.log = os.path.join(self.root, "guard.tsv")
        for folder in ("answer-key/train", "answer-key/holdout", "candidates"):
            os.makedirs(os.path.join(self.home, folder))
        self.config({})
        self.env = {k: v for k, v in os.environ.items() if k not in CLEAR_ENV}
        self.env.update(HOME=self.user, COACH_TODAY="2026-11-28", COACH_TEST="1", PYTHONDONTWRITEBYTECODE="1")
        self.cand = os.path.join(self.home, "candidates", "short.candidate.md")
        write(self.cand, "---\ntarget: ~/agents/style-rules.md\n---\n<<<<<<< FIND\na\n=======\nb\n>>>>>>> REPLACE\n")

    def config(self, data):
        data = dict(data)
        data.setdefault("guard_log", self.log)
        write(os.path.join(self.home, "config.json"), json.dumps(data))

    def key(self, train=True, holdout=True):
        if train:
            write(os.path.join(self.home, "answer-key", "train", "L01.md"), TRAIN)
        if holdout:
            write(os.path.join(self.home, "answer-key", "holdout", "H1.md"), HOLDOUT)

    def run_verify(self, *args, role="verifier", script=VERIFY, stdin_text="", **env):
        full = dict(self.env, **env)
        for key in [k for k, v in full.items() if v is None]:
            del full[key]
        if role is not None:
            full["COACH_ROLE"] = role
        return subprocess.run([sys.executable, script, "--home", self.home] + list(args), input=stdin_text,
                              capture_output=True, text=True, env=full)

    def assertFails(self, result, code, text):
        self.assertEqual(result.returncode, code, result.stdout + result.stderr)
        self.assertIn(text, result.stderr)
        self.assertTrue(result.stderr.startswith("verify: "), result.stderr)
        self.assertEqual(len(result.stderr.strip().splitlines()), 1, result.stderr)

    def skip_ids(self):
        path = os.path.join(self.home, "skip-sessions.txt")
        return [s for s in read(path).splitlines() if s and not s.startswith("#")]


class RoleTests(Base):
    def test_refuses_without_the_verifier_role(self):
        self.key()
        for role in (None, "coach", ""):
            result = self.run_verify("holdout", role=role)
            self.assertFails(result, 2, "for verifier workers only (COACH_ROLE=verifier)")
            self.assertNotIn("hidden case text", result.stdout)

    def test_role_env_comes_from_config(self):
        self.key()
        self.config({"role_env": "TRAIL_ROLE"})
        self.assertFails(self.run_verify("holdout"), 2, "(TRAIL_ROLE=verifier)")
        result = self.run_verify("holdout", role=None, TRAIL_ROLE="verifier")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_usage(self):
        self.assertFails(self.run_verify(), 2, "usage:")
        self.assertFails(self.run_verify("peek"), 2, "usage:")
        self.assertFails(self.run_verify("holdout", "extra"), 2, "usage:")
        self.assertFails(self.run_verify("validate", "extra"), 2, "usage:")
        self.assertFails(self.run_verify("replay"), 2, "usage:")
        result = subprocess.run([sys.executable, VERIFY, "holdout", "--home"], capture_output=True, text=True,
                                env=dict(self.env, COACH_ROLE="verifier"))
        self.assertFails(result, 2, "--home needs a value")

    def test_no_answer_key(self):
        shutil.rmtree(os.path.join(self.home, "answer-key"))
        self.assertFails(self.run_verify("holdout"), 2, "no answer key")

    def test_bad_config(self):
        write(os.path.join(self.home, "config.json"), json.dumps({"role_envv": "X"}))
        self.assertFails(self.run_verify("holdout"), 2, "config.json: unknown key 'role_envv'")


class HoldoutTests(Base):
    def test_prints_every_holdout_file_in_order(self):
        write(os.path.join(self.home, "answer-key", "holdout", "H2.md"), "# H2: two\n\n## H2-c1\n- situation: z")
        self.key()
        result = self.run_verify("holdout")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, f"===== H1.md\n{HOLDOUT}===== H2.md\n# H2: two\n\n## H2-c1\n- situation: z\n")

    def test_empty_holdout(self):
        result = self.run_verify("holdout")
        self.assertEqual((result.returncode, result.stdout), (0, "no holdout cases yet\n"))


class SkipListTests(Base):
    ROWS = (
        "2026-11-26T18:00:00\tholdout.read\t-\tBash\tsess-aaa\n"
        "2026-11-26T18:00:01\tholdout.deny\t-\tRead\tsess-bbb\n"
        "2026-11-26T18:00:02\tholdout.read\t-\tRead\tsess-ccc\n"
        "2026-11-26T18:00:03\tholdout.read\t-\tBash\tsess-aaa\n"
        "2026-11-26T18:00:04\tholdout.read\t-\tBash\tbad;id\n"
        "2026-11-26T18:00:05\tholdout.read\t-\tBash\t-\n"
        "short row\n"
    )

    def test_holdout_read_rows_join_the_skip_list_once(self):
        self.key()
        write(self.log, self.ROWS)
        self.assertEqual(self.run_verify("holdout").returncode, 0)
        self.assertEqual(self.skip_ids(), ["sess-aaa", "sess-ccc"])
        self.assertEqual(self.run_verify("holdout").returncode, 0)
        self.assertEqual(self.skip_ids(), ["sess-aaa", "sess-ccc"])
        with open(self.log, "a", encoding="utf-8") as fh:
            fh.write("2026-11-27T09:00:00\tholdout.read\t-\tBash\tsess-ddd\n")
        self.run_verify("holdout")
        self.assertEqual(self.skip_ids(), ["sess-aaa", "sess-ccc", "sess-ddd"])
        self.assertTrue(read(os.path.join(self.home, "skip-sessions.txt")).startswith("# "))

    def test_default_guard_log_is_under_home(self):
        self.key()
        write(os.path.join(self.home, "config.json"), "{}")
        write(os.path.join(self.user, ".cache", "coach-guard.tsv"), self.ROWS)
        self.assertEqual(self.run_verify("holdout").returncode, 0)
        self.assertEqual(self.skip_ids(), ["sess-aaa", "sess-ccc"])

    @unittest.skipIf(hasattr(os, "geteuid") and os.geteuid() == 0, "root reads any file")
    def test_an_unreadable_guard_log_is_reported_not_fatal(self):
        self.key()
        write(self.log, self.ROWS)
        os.chmod(self.log, 0)
        self.addCleanup(os.chmod, self.log, 0o600)
        result = self.run_verify("holdout")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("verify: cannot read the guard log", result.stderr)
        self.assertIn("===== H1.md", result.stdout)

    def test_no_guard_log_is_fine(self):
        self.key()
        self.assertEqual(self.run_verify("holdout").returncode, 0)
        self.assertEqual(self.skip_ids(), [])


ALL_PASS = "L01-c1 FAIL PASS\nL01-c2 PASS PASS\nH1-c1 PASS PASS\n"


class ScoreTests(Base):
    def score_lines(self):
        return read(self.cand.replace(".candidate.md", ".score")).splitlines()

    def score(self, *extra, results=ALL_PASS, **env):
        return self.run_verify("score", self.cand, "--results", "-", *extra, stdin_text=results, **env)

    def test_writes_a_score_counted_from_the_results(self):
        self.key()
        result = self.score()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "scored short.candidate.md: PASS, 0 failed of 3 (live 2/3, candidate 3/3)\n")
        self.assertEqual(self.score_lines(), [
            "result: PASS", "cases: 3", "failed: 0", "holdout: yes", "live: 2/3", "candidate: 3/3",
            "train_results: L01-c1:F:P,L01-c2:P:P", "holdout_live: 1/1", "holdout_candidate: 1/1",
            f"candidate_sha256: {sha(self.cand)}", f"key_sha256: {_common.key_sha256(self.home)}", "date: 2026-11-28",
        ])
        self.assertNotIn("H1", read(self.cand.replace(".candidate.md", ".score")))  # holdout ids never reach it
        self.assertEqual([f for f in os.listdir(os.path.dirname(self.cand)) if f.endswith(".tmp")], [])

    def test_a_train_score_holds_no_holdout_count_and_never_counts_for_level_3(self):
        """F31: the drafts the coach chooses among are scored on train cases only."""
        self.key()
        train = "L01-c1 FAIL PASS\nL01-c2 PASS PASS\n"
        result = self.score("--train", results=train)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "scored short.candidate.md on the train cases: PASS, 0 failed of 2 "
                                        "(live 1/2, candidate 2/2)\n")
        lines = self.score_lines()
        self.assertIn("holdout: no", lines)
        self.assertFalse([line for line in lines if line.startswith("holdout_")], lines)
        self.assertFails(self.score("--train"), 2, "that case id is not a train case")  # ALL_PASS names H1-c1
        self.assertFalse(os.path.exists(os.path.join(self.home, "key-scores.tsv")))  # the holdout was never in

    def test_the_whole_key_is_scored_for_one_draft_of_a_target_per_window(self):
        """F31: another draft of the same target gets the whole key only after one_change_per_days."""
        self.key()
        self.assertEqual(self.score().returncode, 0)
        self.assertEqual(self.score().returncode, 0)  # the same draft again: the key may have changed
        write(self.cand, read(self.cand).replace("\nb\n", "\nc\n"))  # a second draft
        self.assertFails(self.score(), 2, "no score on the whole key: it was already scored or replayed for another "
                                          "draft of this target on 2026-11-28")
        self.assertFails(self.run_verify("replay", self.cand), 2, "no replay on the whole key")
        self.assertEqual(self.score("--train", results="L01-c1 FAIL PASS\nL01-c2 PASS PASS\n").returncode, 0)
        self.assertFails(self.score(COACH_TODAY="2026-12-04"), 2, "wait until 2026-12-05")
        self.assertEqual(self.score(COACH_TODAY="2026-12-05").returncode, 0)
        other = os.path.join(self.home, "candidates", "other.candidate.md")  # another target: its own window
        write(other, read(self.cand).replace("style-rules.md", "other-rules.md"))
        self.assertEqual(self.run_verify("score", other, "--results", "-", stdin_text=ALL_PASS).returncode, 0)
        rows = read(os.path.join(self.home, "key-scores.tsv")).splitlines()
        self.assertEqual(rows[0], "date\tslug\tdraft")
        self.assertEqual([(r.split("\t")[0], r.split("\t")[1].rsplit("-", 1)[0]) for r in rows[1:]],
                         [("2026-11-28", "agents-style-rules-md"), ("2026-12-05", "agents-style-rules-md"),
                          ("2026-11-28", "agents-other-rules-md")])
        self.assertEqual(os.stat(os.path.join(self.home, "key-scores.tsv")).st_mode & 0o777, 0o600)

    def test_a_failing_case_on_the_candidate_is_a_fail(self):
        self.key()
        result = self.score(results="l01-c1 fail fail  # case does not matter\nL01-c2 pass pass\n\nH1-c1 PASS FAIL\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("scored short.candidate.md: FAIL, 2 failed of 3", result.stdout)
        lines = self.score_lines()
        for want in ("result: FAIL", "failed: 2", "live: 2/3", "candidate: 1/3", "holdout_candidate: 0/1"):
            self.assertIn(want, lines)

    def test_typed_counts_are_refused(self):
        self.key()
        self.assertFails(self.run_verify("score", self.cand, "PASS", "0", "2/3", "3/3"), 2,
                         "no count is typed by hand")
        self.assertFalse(os.path.exists(self.cand.replace(".candidate.md", ".score")))

    def test_the_results_name_every_case_of_the_key_once(self):
        self.key()
        for results, want in (("L01-c1 PASS PASS\nH1-c1 PASS PASS\n", "the results name 2 of the key's 3 cases"),
                              (ALL_PASS + "L01-c1 PASS PASS\n", "results line 4: that case is given twice"),
                              (ALL_PASS + "X9-c1 PASS PASS\n", "results line 4: that case id is not in the key"),
                              ("L01-c1 PASS\n", "results line 1: write"),
                              ("L01-c1 PASS MAYBE\n", "results line 1: write")):
            result = self.score(results=results)
            self.assertFails(result, 2, want)
            self.assertNotIn("H1", result.stderr)
        self.assertFalse(os.path.exists(self.cand.replace(".candidate.md", ".score")))

    def test_a_results_file_must_sit_in_a_private_task_folder(self):
        self.key()
        loose = os.path.join(self.root, "results.txt")
        write(loose, ALL_PASS)
        self.assertFails(self.run_verify("score", self.cand, "--results", loose, TMPDIR=self.root), 2,
                         "goes in your own task folder")
        private = os.path.join(self.root, "agent-score")
        os.makedirs(private, mode=0o700)
        write(os.path.join(private, "results.txt"), ALL_PASS)
        result = self.run_verify("score", self.cand, "--results", os.path.join(private, "results.txt"), TMPDIR=self.root)
        self.assertEqual(result.returncode, 0, result.stderr)
        coach_side = os.path.join(self.home, "candidates", "res.txt")  # where the coach reads
        write(coach_side, ALL_PASS)
        os.symlink(coach_side, os.path.join(private, "link.txt"))
        os.link(coach_side, os.path.join(private, "hard.txt"))
        for name in ("link.txt", "hard.txt"):
            self.assertFails(self.run_verify("score", self.cand, "--results", os.path.join(private, name),
                                             TMPDIR=self.root), 2, "plain file")

    def test_a_replay_of_this_draft_that_disagrees_is_refused(self):
        self.key()
        score = self.cand.replace(".candidate.md", ".score")
        base = f"replay_status: PASS\nreplay_sha256: {sha(self.cand)}\n"
        write(score, base + "replay_per_case: L01-c1:0/3:1/3\nreplay_holdout: -\n")
        self.assertFails(self.score(), 2, "fails train case L01-c1 on most candidate runs (1/3 passed)")
        write(score, base + "replay_per_case: L01-c1:0/3:3/3\nreplay_holdout: 1/1:0/1\n")
        self.assertFails(self.score(), 2, "fails 1 holdout case(s) on the candidate, but the results fail 0")
        self.assertEqual(self.score(results=ALL_PASS.replace("H1-c1 PASS PASS", "H1-c1 PASS FAIL")).returncode, 0)
        write(score, "replay_status: PASS\nreplay_sha256: other\nreplay_per_case: L01-c1:0/3:0/3\n")
        self.assertEqual(self.score().returncode, 0)  # a replay of another draft says nothing about this one

    def test_backing_and_taste_are_the_verifiers(self):
        self.key()
        result = self.score("--backing", "explicit-once", "--taste=mechanical")
        self.assertEqual(result.returncode, 0, result.stderr)
        lines = self.score_lines()
        self.assertIn("backing: explicit-once", lines)
        self.assertIn("taste: mechanical", lines)
        self.assertLess(lines.index("taste: mechanical"), lines.index(f"candidate_sha256: {sha(self.cand)}"))
        self.assertEqual(self.score().returncode, 0)
        self.assertNotIn("backing: explicit-once", self.score_lines())  # a new score states its own
        self.assertFails(self.score("--taste", "loud"), 2, "--taste is mechanical or creative")
        self.assertFails(self.score("--backing", "maybe"), 2,
                         "--backing is explicit-once or explicit-repeated or inferred")
        self.assertFails(self.score("--backing"), 2, "needs a value")

    def test_coach_today_without_coach_test_is_refused(self):
        self.key()
        self.assertFails(self.score(COACH_TEST=None), 2, "COACH_TODAY is set, but is for tests only")
        self.assertFalse(os.path.exists(self.cand.replace(".candidate.md", ".score")))

    def test_keeps_replay_lines(self):
        self.key()
        score = self.cand.replace(".candidate.md", ".score")
        write(score, "result: FAIL\ncases: 3\nreplay_status: PASS\nreplay_model: test-model\n")
        self.assertEqual(self.score().returncode, 0)
        lines = self.score_lines()
        self.assertIn("replay_status: PASS", lines)
        self.assertIn("replay_model: test-model", lines)
        self.assertIn("result: PASS", lines)
        self.assertNotIn("result: FAIL", lines)

    def test_nothing_to_score(self):
        self.key(holdout=False)
        self.assertFails(self.score(), 3, "has no case yet")
        self.key(train=False)
        os.remove(os.path.join(self.home, "answer-key", "train", "L01.md"))
        self.assertFails(self.score(), 3, "has no case yet")
        self.assertFalse(os.path.exists(self.cand.replace(".candidate.md", ".score")))

    def test_bad_arguments(self):
        self.key()
        self.assertFails(self.run_verify("score", self.cand, "--results", "-", "extra", stdin_text=ALL_PASS), 2,
                         "usage:")
        other = os.path.join(self.root, "notes.md")
        write(other, "x\n")
        self.assertFails(self.run_verify("score", other, "--results", "-", stdin_text=ALL_PASS), 2, "no candidate file")

    def test_promote_reads_backing_from_the_score_and_refuses_a_changed_draft(self):
        self.key()
        target = os.path.join(self.user, "agents", "style-rules.md")
        write(target, "# Style rules\n\n- one\n")
        write(os.path.join(self.home, "LEVEL"), "rules=3\n")
        write(os.path.join(self.home, "answer-key", "measures.md"),
              "| id | counts | command | direction | baseline |\n|---|---|---|---|---|\n| M1 | misses | `echo 1` | lower | 1 |\n")
        self.config({"domains": [{"name": "rules", "match": ["*/agents/*"], "replay": False}]})
        write(os.path.join(self.home, "answer-key", "train", "L01.md"),  # the rule the change may touch (R18)
              TRAIN.replace("\n\n## L01-c1", "\n\n- target: `style-rules.md (# Style rules)`\n\n## L01-c1", 1))
        write(self.cand, f"---\ntarget: {target}\nlesson: L01\nbacking: explicit-once\nnumber: M1\n"
                         f"base_sha256: {sha(target)}\n---\n"
                         "<<<<<<< FIND\n- one\n=======\n- uno\n>>>>>>> REPLACE\n")
        promote = [sys.executable, PROMOTE, "--home", self.home, "--check", "--level", "3", self.cand, target]
        self.assertEqual(self.score().returncode, 0)
        result = subprocess.run(promote, capture_output=True, text=True, env=self.env)
        self.assertEqual(result.returncode, 2)
        self.assertIn("confirmed by the verifier", result.stderr)  # the candidate's own backing line does not count
        self.assertEqual(self.score("--backing", "explicit-once").returncode, 0)
        result = subprocess.run(promote, capture_output=True, text=True, env=self.env)
        self.assertEqual(result.returncode, 0, result.stderr)
        write(os.path.join(self.home, "answer-key", "train", "L02.md"), TRAIN.replace("L01", "L02"))
        result = subprocess.run(promote, capture_output=True, text=True, env=self.env)
        self.assertEqual(result.returncode, 2)
        self.assertIn("the answer key changed since this score", result.stderr)  # new cases were never scored
        more = ALL_PASS + "L02-c1 FAIL PASS\nL02-c2 PASS PASS\n"
        self.assertEqual(self.score("--backing", "explicit-once", results=more).returncode, 0)
        result = subprocess.run(promote, capture_output=True, text=True, env=self.env)
        self.assertEqual(result.returncode, 0, result.stderr)
        typed = read(self.cand.replace(".candidate.md", ".score")).replace("train_results:", "typed:")
        write(self.cand.replace(".candidate.md", ".score"), typed)
        result = subprocess.run(promote, capture_output=True, text=True, env=self.env)
        self.assertEqual(result.returncode, 2)
        self.assertIn("not counted from per-case results", result.stderr)
        self.assertEqual(self.score("--backing", "explicit-once", results=more).returncode, 0)
        with open(self.cand, "a", encoding="utf-8") as fh:
            fh.write("\n")
        result = subprocess.run(promote, capture_output=True, text=True, env=self.env)
        self.assertEqual(result.returncode, 2)
        self.assertIn("candidate_sha256 differs", result.stderr)


class FakeReplayBase(Base):
    """verify.py and _common.py copied next to a fake replay.py."""

    def setUp(self):
        super().setUp()
        self.bin = os.path.join(self.root, "kit", "scripts")
        os.makedirs(self.bin)
        for name in ("verify.py", "_common.py", "_patterns.py"):
            shutil.copy(os.path.join(SCRIPTS, name), self.bin)
        write(os.path.join(self.bin, "replay.py"), FAKE_REPLAY)
        self.fake = os.path.join(self.bin, "verify.py")
        self.replay_log = os.path.join(self.root, "replay-call.json")
        self.key()

    def replay(self, *args, **env):
        return self.run_verify("replay", self.cand, *args, script=self.fake, FAKE_REPLAY_LOG=self.replay_log, **env)


class ReplayTests(FakeReplayBase):
    def test_pass_writes_replay_lines_and_keeps_the_score(self):
        self.assertEqual(self.run_verify("score", self.cand, "--results", "-", script=self.fake,
                                         stdin_text=ALL_PASS).returncode, 0)
        result = self.replay("--max-cases", "4")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("replay written to short.score: PASS, live 1/2, candidate 2/2, 3 run(s) per side", result.stdout)
        lines = read(self.cand.replace(".candidate.md", ".score")).splitlines()
        self.assertIn("result: PASS", lines)
        for want in ("replay_live: 1/2", "replay_candidate: 2/2", "replay_status: PASS", f"replay_sha256: {sha(self.cand)}",
                     "replay_model: test-model", "replay_runs: 3", "replay_date: 2026-11-28"):
            self.assertIn(want, lines)
        call = json.loads(read(self.replay_log))
        self.assertEqual(call, {"files": ["L01.md", "H1.md"], "max_cases": 4, "holdout_ok": True, "repeat": 3,
                                "kind": "key"})
        self.assertEqual(self.replay(FAKE_REPLAY_STATUS="PASS").returncode, 0)
        lines = read(self.cand.replace(".candidate.md", ".score")).splitlines()
        self.assertEqual(sum(1 for line in lines if line.startswith("replay_status:")), 1)

    def test_repeat_from_the_flag_and_from_config(self):
        self.assertEqual(self.replay("--repeat", "5").returncode, 0)
        self.assertEqual(json.loads(read(self.replay_log))["repeat"], 5)
        self.assertIn("replay_runs: 5", read(self.cand.replace(".candidate.md", ".score")))
        self.config({"replay": {"repeat": 1}})  # never below LEVEL3_MIN_RUNS, whatever config says
        self.assertEqual(self.replay().returncode, 0)
        self.assertEqual(json.loads(read(self.replay_log))["repeat"], 3)
        self.assertIn("replay_runs: 3", read(self.cand.replace(".candidate.md", ".score")))
        self.config({"replay": {"repeat": 4}})
        self.assertEqual(self.replay().returncode, 0)
        self.assertEqual(json.loads(read(self.replay_log))["repeat"], 4)
        self.assertFails(self.replay("--repeat", "0"), 2, "--repeat needs a whole number")
        self.assertFails(self.replay("--repeat", "2"), 2, "--repeat is 3 or more")

    def score_text(self):
        return read(self.cand.replace(".candidate.md", ".score"))

    def test_noisy_cases_and_per_case_runs_go_into_the_score(self):
        result = self.replay(FAKE_REPLAY_NOISY="L01-c1 L01-c1:2/3:3/3,holdout-1:3/3:3/3")
        self.assertEqual(result.returncode, 0, result.stderr)
        lines = self.score_text().splitlines()
        for want in ("replay_noisy: 1", "replay_noisy_cases: L01-c1", "replay_per_case: L01-c1:2/3:3/3,holdout-1:3/3:3/3"):
            self.assertIn(want, lines)
        old = read(os.path.join(self.bin, "replay.py"))  # a summary dict alone, with no summary_line
        write(os.path.join(self.bin, "replay.py"),
              old.split("\n\ndef summary_line")[0] + "\n\nif __name__" + old.split("\n\nif __name__")[1])
        self.assertEqual(self.replay(FAKE_REPLAY_NOISY="- -").returncode, 0)
        lines = self.score_text().splitlines()
        for want in ("replay_noisy: 0", "replay_noisy_cases: -", "replay_per_case: -"):
            self.assertIn(want, lines)

    def test_a_holdout_case_id_or_a_malformed_case_list_is_refused(self):
        self.assertEqual(self.replay().returncode, 0)
        kept = self.score_text()
        for value in ("- H1-c1:3/3:3/3", "h1-C1 -", "- L01-c1:2/3", "L01-c1|x -", "- L01-c1:2/3:3/3,"):
            result = self.replay(FAKE_REPLAY_NOISY=value)
            self.assertEqual(result.returncode, 1, value + result.stderr)
            self.assertNotIn("H1", result.stdout + result.stderr, value)
            self.assertNotIn("Traceback", result.stderr)
            self.assertEqual(self.score_text(), kept, value)

    def test_the_verifiers_runs_are_key_runs_never_dry_runs(self):
        for args in ((), ("--repeat", "3"), ("--max-cases", "1")):
            self.assertEqual(self.replay(*args).returncode, 0, args)
            self.assertEqual(json.loads(read(self.replay_log))["kind"], "key", args)
        old = read(os.path.join(self.bin, "replay.py"))  # an older replay.py with no run kind still runs
        write(os.path.join(self.bin, "replay.py"), old.replace(', kind="dry"):', "):").replace(', "kind": kind}', "}"))
        self.assertEqual(self.replay().returncode, 0)
        self.assertNotIn("kind", json.loads(read(self.replay_log)))

    def test_a_replay_module_without_repeat_counts_one_run(self):
        old = read(os.path.join(self.bin, "replay.py"))
        write(os.path.join(self.bin, "replay.py"), old.replace(", repeat=1, kind=", ", kind=").replace(
            ', "repeat": repeat, "kind"', ', "kind"').replace(', "replay_runs": repeat}', "}"))
        result = self.replay()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("repeat", json.loads(read(self.replay_log)))
        self.assertIn("replay_runs: 1", read(self.cand.replace(".candidate.md", ".score")))

    def test_status_exit_codes(self):
        for status, code in (("PARTIAL", 0), ("FAIL", 1), ("ERROR", 1), ("NONE", 3)):
            result = self.replay(FAKE_REPLAY_STATUS=status)
            self.assertEqual(result.returncode, code, status + result.stderr)
            self.assertIn(f"replay_status: {status}", read(self.cand.replace(".candidate.md", ".score")))

    def test_runner_problems_are_one_line(self):
        self.assertFails(self.replay(FAKE_REPLAY_STATUS="RAISE"), 1, "replay failed: RuntimeError: runner broke")
        self.assertFails(self.replay(FAKE_REPLAY_STATUS="JUNK"), 1, "unreadable summary")
        self.assertFails(self.replay(FAKE_REPLAY_STATUS="BADRUNS"), 1, "unreadable summary")
        self.assertFails(self.replay("--max-cases", "0"), 2, "--max-cases")

    def test_a_stopped_replay_prints_one_line_and_no_traceback(self):
        ready = os.path.join(self.root, "ready")
        for sig in (signal.SIGTERM, signal.SIGINT):
            if os.path.exists(ready):
                os.remove(ready)
            env = dict(self.env, COACH_ROLE="verifier", FAKE_REPLAY_STATUS="SLEEP", FAKE_REPLAY_READY=ready)
            proc = subprocess.Popen([sys.executable, self.fake, "--home", self.home, "replay", self.cand],
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env)
            deadline = time.monotonic() + 30
            while not os.path.exists(ready) and proc.poll() is None and time.monotonic() < deadline:
                time.sleep(0.05)
            proc.send_signal(sig)
            _out, err = proc.communicate(timeout=30)
            self.assertEqual((proc.returncode, err), (2, "verify: stopped\n"), sig)

    def test_replay_syncs_the_skip_list(self):
        write(self.log, "t\tholdout.read\t-\tBash\tsess-rep\n")
        self.replay()
        self.assertEqual(self.skip_ids(), ["sess-rep"])


class MissingReplayTests(Base):
    def test_replay_and_validate_need_replay_py(self):
        kit = os.path.join(self.root, "bare", "scripts")
        os.makedirs(kit)
        for name in ("verify.py", "_common.py", "_patterns.py"):
            shutil.copy(os.path.join(SCRIPTS, name), kit)
        self.key()
        script = os.path.join(kit, "verify.py")
        self.assertFails(self.run_verify("replay", self.cand, script=script), 2, "cannot load replay.py")
        self.assertFails(self.run_verify("validate", script=script), 2, "replay.py is missing")


class ValidateTests(FakeReplayBase):
    def test_passes_every_case_file_and_the_exit_code(self):
        write(self.log, "t\tholdout.read\t-\tBash\tsess-val\n")
        result = self.run_verify("validate", script=self.fake)
        self.assertEqual((result.returncode, result.stdout), (0, "validated 2 files\n"))
        self.assertEqual(self.skip_ids(), ["sess-val"])
        self.assertEqual(self.run_verify("validate", script=self.fake, FAKE_VALIDATE_RC="1").returncode, 1)

    def test_no_case_files(self):
        os.remove(os.path.join(self.home, "answer-key", "train", "L01.md"))
        os.remove(os.path.join(self.home, "answer-key", "holdout", "H1.md"))
        self.assertFails(self.run_verify("validate", script=self.fake), 3, "no case files")


class ScratchFolderTests(unittest.TestCase):
    def test_a_temp_folder_nested_in_tmp_decides_the_same_way_every_run(self):
        import verify
        from unittest import mock
        outer = tempfile.mkdtemp(prefix="agent-cl-nest-", dir="/tmp")
        self.addCleanup(shutil.rmtree, outer, True)
        os.chmod(outer, 0o755)  # an outer agent folder that is not private, as under a nested TMPDIR
        nested_tmp = os.path.join(outer, "T")
        task = os.path.join(nested_tmp, "agent-task")
        os.makedirs(task)
        os.chmod(task, 0o700)
        with mock.patch.object(verify.tempfile, "gettempdir", return_value=nested_tmp):
            for _ in range(5):
                got = verify.scratch_file("/nowhere-home", os.path.join(task, "copy.md"), "the copy")
                self.assertEqual(got, os.path.join(os.path.realpath(task), "copy.md"))


if __name__ == "__main__":
    unittest.main()
