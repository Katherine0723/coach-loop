"""Tests for scripts/answer_key.py: add prints counts only and never a lesson id, splits whole
lessons by a random or given seed, refuses duplicates (case ignored), unsafe lessons and the
unedited template, creates the copies new and read-only; stats prints counts only."""
import io
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _homeguard  # noqa: E402,F401  (first: a temp HOME only, and the home watched)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
ANSWER_KEY = os.path.join(SCRIPTS, "answer_key.py")
CLEAR_ENV = ("IMPROVE_HOME", "COACH_ROLE", "COACH_TODAY", "COACH_HOLDING", "COACH_TEST", "REPLAY_MODEL",
             "COACH_HOOKS_CONFIG")
sys.dont_write_bytecode = True
sys.path.insert(0, SCRIPTS)


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def open_tree(path):
    for root, dirs, files in os.walk(path):
        for name in dirs + files:
            os.chmod(os.path.join(root, name), 0o700)
    if os.path.isdir(path):
        os.chmod(path, 0o700)


def writable(path):
    return bool(os.stat(path).st_mode & (stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH))


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(open_tree, tmp.name)
        self.root = os.path.realpath(tmp.name)
        self.src = os.path.join(self.root, "src")
        self.env = {k: v for k, v in os.environ.items() if k not in CLEAR_ENV}
        self.env.update(HOME=os.path.join(self.root, "user"), COACH_TODAY="2026-11-28", COACH_TEST="1",
                        PYTHONDONTWRITEBYTECODE="1")
        self.home = self.make_home("improve")

    def make_home(self, name):
        home = os.path.join(self.root, name)
        for split in ("train", "holdout"):
            os.makedirs(os.path.join(home, "answer-key", split))
        write(os.path.join(home, "config.json"), json.dumps({}))
        return home

    def lesson(self, lid, cases=1, title=None, extra=""):
        body = f"# {title or lid + ': a lesson'}\n\n- target: `house-rules.md`\n- kind: length\n"
        for n in range(1, cases + 1):
            body += f"\n## {lid}-c{n}\n- situation: case {n}\n- expected: short\n- check: rubric: short\n"
        path = os.path.join(self.src, f"{lid}.md")
        write(path, body + extra)
        return path

    def run_ak(self, *args, home=None, **env):
        return subprocess.run([sys.executable, ANSWER_KEY, "--home", home or self.home] + list(args),
                              capture_output=True, text=True, env=dict(self.env, **env))

    def split_of(self, home=None):
        home = home or self.home
        return {split: sorted(os.listdir(os.path.join(home, "answer-key", split))) for split in ("train", "holdout")}

    def assertRefused(self, result, text):
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn(text, result.stderr)
        self.assertTrue(result.stderr.startswith("answer_key: "), result.stderr)
        self.assertEqual(len(result.stderr.strip().splitlines()), 1, result.stderr)

    def assertNoSplitNamed(self, result):
        self.assertNotIn("train", result.stdout + result.stderr)
        self.assertNotIn("holdout", result.stdout + result.stderr)
        self.assertIsNone(re.search(r"\bL\d", result.stdout + result.stderr), result.stderr)


class AddTests(Base):
    def test_add_prints_counts_only_and_locks_the_copies(self):
        paths = [self.lesson(f"L0{i}") for i in range(1, 4)]
        result = self.run_ak("add", *paths, "--seed", "s1")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "added 3 lessons: 2 train, 1 holdout\n")
        self.assertNotIn("L0", result.stdout + result.stderr)
        split = self.split_of()
        self.assertEqual((len(split["train"]), len(split["holdout"])), (2, 1))
        self.assertEqual(sorted(split["train"] + split["holdout"]), ["L01.md", "L02.md", "L03.md"])
        for name in split["train"]:
            path = os.path.join(self.home, "answer-key", "train", name)
            self.assertEqual(read(path), read(os.path.join(self.src, name)))
            self.assertFalse(writable(path))
        self.assertFalse(writable(os.path.join(self.home, "answer-key", "holdout")))

    def test_one_lesson_warns_that_a_small_batch_gives_the_split_away(self):
        result = self.run_ak("add", self.lesson("L01"))
        self.assertEqual(result.stdout, "added 1 lesson: 1 train, 0 holdout\n")
        self.assertIn("answer_key: warning: a batch of fewer than 3 lessons", result.stderr)
        result = self.run_ak("add", *[self.lesson(f"L1{i}") for i in range(3)])
        self.assertEqual(result.stderr, "")

    def test_split_is_deterministic_by_seed(self):
        paths = [self.lesson(f"L{i:02d}") for i in range(1, 11)]
        other = self.make_home("other")
        self.assertEqual(self.run_ak("add", *paths, "--seed", "a").returncode, 0)
        self.assertEqual(self.run_ak("add", *paths, "--seed", "a", home=other).returncode, 0)
        self.assertEqual(self.split_of(), self.split_of(other))
        self.assertEqual(len(self.split_of()["holdout"]), 3)  # 30% of 10 cases
        differs = False
        for n in range(20):
            home = self.make_home(f"seed{n}")
            self.assertEqual(self.run_ak("add", *paths, "--seed", f"s{n}", home=home).returncode, 0)
            differs = differs or self.split_of(home) != self.split_of()
        self.assertTrue(differs, "every seed gave the same split")

    def test_default_seed_is_random_and_never_shown_or_stored(self):
        paths = [self.lesson(f"L{i:02d}") for i in range(1, 11)]
        splits = []
        for n in range(6):
            home = self.make_home(f"rand{n}")
            result = self.run_ak("add", *paths, home=home)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIsNone(re.search(r"[0-9a-f]{16}", result.stdout + result.stderr))
            files = sorted(os.listdir(os.path.join(home, "answer-key", "train")) +
                           os.listdir(os.path.join(home, "answer-key", "holdout")))
            self.assertEqual(files, sorted(os.path.basename(p) for p in paths))
            self.assertEqual(sorted(os.listdir(home)), [".lock", "answer-key", "config.json"])
            self.assertEqual(os.path.getsize(os.path.join(home, ".lock")), 0)  # the home lock holds nothing
            splits.append(self.split_of(home))
        dated = self.make_home("dated")
        self.run_ak("add", *paths, "--seed", "2026-11-28", home=dated)
        self.assertFalse(all(split == self.split_of(dated) for split in splits), "the default seed is the date")
        self.assertGreater(len({json.dumps(x, sort_keys=True) for x in splits}), 1, "every run gave the same split")

    def test_share_is_kept_over_the_whole_key(self):
        for i in range(1, 11):
            self.assertEqual(self.run_ak("add", self.lesson(f"L{i:02d}"), "--seed", "x").returncode, 0)
        self.assertEqual(len(self.split_of()["holdout"]), 3)

    def test_holdout_share_option(self):
        paths = [self.lesson(f"L{i:02d}") for i in range(1, 5)]
        self.assertEqual(self.run_ak("add", *paths, "--holdout-share", "0").stdout, "added 4 lessons: 4 train, 0 holdout\n")
        for bad in ("1", "-0.1", "lots"):
            self.assertRefused(self.run_ak("add", paths[0], "--holdout-share", bad), "--holdout-share")

    def test_refuses_a_lesson_already_in_either_split_without_naming_it(self):
        first = [self.lesson(f"L{i:02d}") for i in range(1, 5)]
        self.assertEqual(self.run_ak("add", *first, "--seed", "a").returncode, 0)
        before = self.split_of()
        for path in first:
            fresh = self.lesson("L99")
            result = self.run_ak("add", fresh, path)
            self.assertRefused(result, "an id in this batch is already in the key")
            self.assertNoSplitNamed(result)
        self.assertEqual(self.split_of(), before)  # nothing from the batch was copied

    def test_ids_compare_without_case(self):
        self.assertEqual(self.run_ak("add", self.lesson("L01"), "--holdout-share", "0").returncode, 0)
        low = os.path.join(self.src, "low.md")
        write(low, "# l01: different lesson\n\n## l01-c1\n- situation: other\n")
        result = self.run_ak("add", low)
        self.assertRefused(result, "an id in this batch is already in the key")
        self.assertNoSplitNamed(result)
        self.assertEqual(self.split_of()["train"], ["L01.md"])
        self.assertIn("a lesson", read(os.path.join(self.home, "answer-key", "train", "L01.md")))
        case_only = os.path.join(self.src, "case.md")
        write(case_only, "# L02: new lesson\n\n## L01-C1\n- situation: other\n")
        self.assertRefused(self.run_ak("add", case_only), "an id in this batch is already in the key")

    def test_refuses_duplicates_in_a_batch_and_reused_case_ids(self):
        one = self.lesson("L01")
        self.assertRefused(self.run_ak("add", one, one), "lesson files 1 and 2 share an id")
        clash = self.lesson("L02", extra="\n## L01-c1\n- situation: copied id\n")
        self.assertRefused(self.run_ak("add", one, clash), "lesson files 1 and 2 share an id")
        twice = self.lesson("L03", extra="\n## L03-C1\n- situation: copied id\n")
        self.assertRefused(self.run_ak("add", twice), "lesson file 1 uses one case id twice")
        self.assertEqual(self.run_ak("add", one).returncode, 0)
        result = self.run_ak("add", clash)
        self.assertRefused(result, "an id in this batch is already in the key")
        self.assertNoSplitNamed(result)

    def test_a_copy_is_never_written_over_an_existing_file(self):
        import answer_key
        self.assertEqual(self.run_ak("add", self.lesson("L01"), "--holdout-share", "0").returncode, 0)
        other = os.path.join(self.src, "other.md")
        write(other, "# L01: a different lesson\n\n## X9-c1\n- situation: other\n")
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, self.env, clear=True), mock.patch.object(answer_key, "check_batch"), \
                redirect_stdout(out), redirect_stderr(err):
            rc = answer_key.main(["--home", self.home, "add", self.lesson("L05"), other, "--holdout-share", "0"])
        self.assertEqual(rc, 2)
        self.assertIn("an id in this batch is already in the key", err.getvalue())
        self.assertEqual(self.split_of()["train"], ["L01.md"])  # the batch's other copy was taken back
        self.assertIn("a lesson", read(os.path.join(self.home, "answer-key", "train", "L01.md")))

    def test_refuses_the_unedited_template(self):
        template = os.path.join(ROOT, "templates", "answer-key-case.md")
        copy = os.path.join(self.src, "L01.md")
        os.makedirs(self.src, exist_ok=True)
        shutil.copy(template, copy)
        self.assertRefused(self.run_ak("add", copy), "the template's how-to comment")
        text = read(template)
        write(copy, text.split("<!--")[0])
        self.assertRefused(self.run_ak("add", copy), "the template's example lesson")
        self.assertEqual(self.split_of(), {"train": [], "holdout": []})

    def test_refuses_bad_lessons(self):
        empty = os.path.join(self.src, "L05.md")
        write(empty, "# L05: no cases\n\n- target: x\n")
        self.assertRefused(self.run_ak("add", empty), "no case")
        nameless = os.path.join(self.src, "keep it short.md")
        write(nameless, "# Keep it short\n\n## c1\n- situation: x\n")
        self.assertRefused(self.run_ak("add", nameless), "no lesson id")
        ip = ".".join(["10", "2", "3", "4"])
        unsafe = self.lesson("L06", extra=f"- source: the host at {ip}\n")
        self.assertRefused(self.run_ak("add", unsafe), "holds what looks like private data or a secret (ipv4)")
        self.assertRefused(self.run_ak("add", os.path.join(self.src, "nope.md")), "no lesson file")
        self.assertEqual(self.split_of(), {"train": [], "holdout": []})

    def test_id_from_the_file_name(self):
        path = self.lesson("L09", title="Keep it short")
        self.assertEqual(self.run_ak("add", path).returncode, 0)
        self.assertEqual(self.split_of()["train"], ["L09.md"])

    def test_adds_into_a_locked_key(self):
        for split in ("train", "holdout"):
            os.chmod(os.path.join(self.home, "answer-key", split), 0o555)
        os.chmod(os.path.join(self.home, "answer-key"), 0o555)
        paths = [self.lesson(f"L0{i}") for i in range(1, 4)]
        self.assertEqual(self.run_ak("add", *paths).returncode, 0)
        self.assertEqual(sum(len(v) for v in self.split_of().values()), 3)
        for split in ("train", "holdout"):
            for name in self.split_of()[split]:
                self.assertFalse(writable(os.path.join(self.home, "answer-key", split, name)))
        self.assertFalse(writable(os.path.join(self.home, "answer-key", "train")))

    def test_usage_and_missing_key(self):
        self.assertRefused(self.run_ak("add"), "usage:")
        self.assertRefused(self.run_ak("peek"), "usage:")
        self.assertRefused(self.run_ak("add", self.lesson("L01"), "--bogus"), "unknown flag --bogus")
        self.assertRefused(self.run_ak("add", self.lesson("L01"), "--seed"), "--seed needs a value")
        self.assertRefused(self.run_ak("add", self.lesson("L01"), "--seed", " "), "--seed needs a value")
        self.assertRefused(self.run_ak("stats", "extra"), "usage:")
        result = subprocess.run([sys.executable, ANSWER_KEY, "stats", "--home"], capture_output=True, text=True, env=self.env)
        self.assertRefused(result, "--home needs a value")
        self.assertRefused(self.run_ak("stats", home=os.path.join(self.root, "nothing")), "run init.py first")
        empty = os.path.join(self.root, "empty")
        os.makedirs(empty)
        unset = subprocess.run([sys.executable, ANSWER_KEY, "stats"], capture_output=True, text=True, cwd=empty,
                               env={k: v for k, v in self.env.items() if k != "IMPROVE_HOME"})
        self.assertRefused(unset, "IMPROVE_HOME is not set, so it looked in ./improve")  # F41: says where it looked


class StatsTests(Base):
    def test_counts_only(self):
        result = self.run_ak("stats")
        self.assertEqual(result.stdout, "train: 0 lessons, 0 cases\nholdout: 0 lessons, 0 cases\n"
                                        "holdout share: 0% of cases (no cases yet)\n")
        paths = [self.lesson("L01", cases=2), self.lesson("L02", cases=1), self.lesson("L03", cases=1)]
        self.assertEqual(self.run_ak("add", *paths, "--seed", "z").returncode, 0)
        out = self.run_ak("stats").stdout
        self.assertNotIn("L0", out)
        lines = out.splitlines()
        self.assertEqual(len(lines), 3)
        split = self.split_of()
        self.assertTrue(lines[0].startswith(f"train: {len(split['train'])} lesson"))
        self.assertTrue(lines[1].startswith(f"holdout: {len(split['holdout'])} lesson"))
        cases = {"L01.md": 2, "L02.md": 1, "L03.md": 1}
        held = sum(cases[n] for n in split["holdout"])
        self.assertEqual(lines[2], f"holdout share: {round(100 * held / 4)}% of cases")



class LockedKeyTests(Base):
    @unittest.skipIf(hasattr(os, "geteuid") and os.geteuid() == 0, "root ignores write bits")
    def test_add_works_on_the_key_init_locked(self):
        home = os.path.join(self.root, "fresh")
        init = subprocess.run([sys.executable, os.path.join(SCRIPTS, "init.py"), "--home", home],
                              capture_output=True, text=True, env=self.env)
        self.assertEqual(init.returncode, 0, init.stderr)
        key = os.path.join(home, "answer-key")
        self.assertFalse(writable(key))
        self.assertFalse(writable(os.path.join(key, "train")))
        paths = [self.lesson(f"L0{n}") for n in (1, 2, 3)]
        result = self.run_ak("add", *paths, "--seed", "s", home=home)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.count("added 3 lessons"), 1)
        split = self.split_of(home)
        self.assertEqual(sorted(n for names in split.values() for n in names if n.endswith(".md")),
                         ["L01.md", "L02.md", "L03.md"])
        for path in [key] + [os.path.join(key, s) for s in ("train", "holdout")]:
            self.assertFalse(writable(path), path)
        stats = self.run_ak("stats", home=home).stdout.splitlines()
        self.assertEqual(sum(int(line.split()[1]) for line in stats[:2]), 3, stats)


class PrivateDataAndRemoveTests(Base):
    """add runs the same patterns as privacy_scan.py, plus config deny_file; remove takes a lesson
    out to the holding folder without saying its split (F21)."""

    def test_add_refuses_what_the_privacy_scan_would_flag(self):
        samples = {"email": "robin.k" + "@" + "mail-host.io", "record-number": "MRN " + "4821" + "3377",
                   "birth-date": "DOB " + "1961-04-09", "ssn": "123-" + "45-6789", "phone": "(617) " + "555-0142",
                   "card-number": "4111 1111 " + "1111 1111", "home-path": "/Us" + "ers/robin/notes"}
        for n, (kind, text) in enumerate(samples.items(), 10):
            path = self.lesson(f"L{n}", extra=f"- source: {text}\n")
            result = self.run_ak("add", path)
            self.assertRefused(result, f"({kind})")
            self.assertNotIn(text, result.stderr)
        self.assertEqual(self.split_of(), {"train": [], "holdout": []})

    def test_a_deny_file_word_is_refused_and_the_file_must_sit_outside_the_home(self):
        deny = os.path.join(self.root, "deny.txt")
        write(deny, "# mine\nTrailcorp\n")
        write(os.path.join(self.home, "config.json"), json.dumps({"deny_file": deny}))
        self.assertRefused(self.run_ak("add", self.lesson("L20", extra="- source: the Trailcorp notes\n")),
                           "(deny)")
        inside = os.path.join(self.home, "deny.txt")
        write(inside, "Trailcorp\n")
        write(os.path.join(self.home, "config.json"), json.dumps({"deny_file": inside}))
        self.assertRefused(self.run_ak("add", self.lesson("L21")), "deny_file must sit outside the improve home")
        write(os.path.join(self.home, "config.json"), json.dumps({"deny_file": os.path.join(self.root, "gone.txt")}))
        self.assertRefused(self.run_ak("add", self.lesson("L22")), "cannot read the deny file")

    def test_remove_moves_a_lesson_to_holding_without_its_split(self):
        paths = [self.lesson(f"L0{i}") for i in range(1, 4)]
        self.assertEqual(self.run_ak("add", *paths).returncode, 0)
        holding = os.path.join(self.root, "holding")
        for lid in ("L01", "L02", "L03"):
            result = self.run_ak("remove", lid, COACH_HOLDING=holding)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout, "removed 1 lesson and 0 kept versions to the holding folder; "
                                            "the next purge question offers them\n")
            for word in ("train", "holdout"):
                self.assertNotIn(word, result.stdout + result.stderr)
            self.assertIn("warning: answer_key.py stats run before and after a remove differ", result.stderr)
        self.assertEqual(self.split_of(), {"train": [], "holdout": []})
        rows = read(os.path.join(holding, "MANIFEST.tsv")).splitlines()[1:]
        self.assertEqual(len(rows), 3)
        for row in rows:
            cols = row.split("\t")
            self.assertTrue(cols[1].endswith("/answer-key/" + os.path.basename(cols[1])), cols[1])
            self.assertNotIn("train", cols[1] + cols[2])
            self.assertNotIn("holdout", cols[1] + cols[2])
            self.assertEqual(cols[5], "2026-11-28")
            self.assertEqual(os.stat(cols[2]).st_mode & 0o777, 0o400)
        self.assertRefused(self.run_ak("remove", "L01", COACH_HOLDING=holding), "no lesson with that id in the key")

    def test_remove_never_follows_a_linked_lesson_and_moves_nothing_when_holding_is_locked(self):
        paths = [self.lesson(f"L0{i}") for i in range(1, 4)]
        self.assertEqual(self.run_ak("add", *paths).returncode, 0)
        outside = os.path.join(self.root, "AGENTS.md")
        write(outside, "# real rules\n")
        train = os.path.join(self.home, "answer-key", "train")
        open_tree(train)
        os.symlink(outside, os.path.join(train, "L09.md"))
        holding = os.path.join(self.root, "holding")
        self.assertRefused(self.run_ak("remove", "L09", COACH_HOLDING=holding), "not a plain file in the key")
        self.assertEqual(read(outside), "# real rules\n")
        os.remove(os.path.join(train, "L09.md"))
        os.makedirs(holding)
        os.chmod(holding, 0o555)
        self.addCleanup(os.chmod, holding, 0o700)
        self.assertRefused(self.run_ak("remove", "L01", COACH_HOLDING=holding), "read-only; nothing was moved")
        self.assertEqual(sorted(self.split_of()["train"] + self.split_of()["holdout"]), ["L01.md", "L02.md", "L03.md"])
        self.assertRefused(self.run_ak("remove", "../x", COACH_HOLDING=holding), "usage:")


if __name__ == "__main__":
    unittest.main()
