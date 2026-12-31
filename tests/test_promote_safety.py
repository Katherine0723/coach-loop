"""Tests for the level-3 safety nets that live in code: the home lock, the hash-chained ledger,
the baseline promote.py measures itself, the keep-or-revert check, and the files level 3 never
writes. The fixture is test_promote.Base: temp dirs, HOME in the temp folder, COACH_TEST=1.
"""
import io
import json
import os
import shutil
import subprocess
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _homeguard  # noqa: E402,F401  (first: a temp HOME only, and the home watched)

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_promote import MEASURES, PROMOTE, RULES_TEXT, SKILL_TEXT, Base, open_tree, read, sha, write  # noqa: E402

import _common  # noqa: E402  (test_promote put scripts/ on the path)

COUNT_MEASURES = MEASURES + "| M5 | misses counted in a file | `cat {count}` | lower | 4 |\n"


class LockTests(Base):
    def popen(self, *args):
        return subprocess.Popen([sys.executable, PROMOTE, "--home", self.home] + list(args),
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=self.env)

    def test_parallel_promotions_to_different_files_each_get_a_ledger_row(self):
        self.no_replay()
        runs = []
        for n in range(5):
            target = os.path.join(self.user, "agents", f"t{n}.md")
            write(target, f"# T{n}\n\n- one\n")
            cand = self.cand(f"c{n}", [("- one\n", "- one\n- two\n")], target=target)
            runs.append(self.popen("--level", "2", "--approved", f"i{n}", cand, target))
        for proc in runs:
            out, err = proc.communicate(timeout=120)
            self.assertEqual(proc.returncode, 0, err)
        rows = [line for line in self.ledger().splitlines() if line.startswith("| 2026-")]
        self.assertEqual(len(rows), 5, self.ledger())
        for n in range(5):
            self.assertIn(f"t{n}.md", self.ledger())

    def test_two_promotions_to_one_file_give_one_change(self):
        self.no_replay()
        a = self.cand("a", [("- one\n", "- one A\n")])
        b = self.cand("b", [("- two\n", "- two B\n")])
        runs = [self.popen("--level", "2", "--approved", "ia", a, self.target),
                self.popen("--level", "2", "--approved", "ib", b, self.target)]
        results = [(p.returncode, err) for p in runs for _out, err in [p.communicate(timeout=120)]]
        self.assertEqual(sorted(code for code, _ in results), [0, 2], results)
        refused = [err for code, err in results if code == 2][0]
        self.assertIn("base_sha256 differs", refused)
        rows = [line for line in self.ledger().splitlines() if line.startswith("| 2026-")]
        self.assertEqual(len(rows), 1)
        text = read(self.target)
        self.assertEqual(("- one A" in text) + ("- two B" in text), 1, text)

    def test_the_lock_file_sits_in_the_home_and_is_private(self):
        self.no_replay()
        cand = self.good()
        self.assertOk(self.run_promote("--level", "2", "--approved", "i1", cand, self.target))
        lock = os.path.join(self.home, ".lock")
        self.assertTrue(os.path.isfile(lock))
        self.assertEqual(os.stat(lock).st_mode & 0o077, 0)


class ChainTests(Base):
    def setUp(self):
        super().setUp()
        self.no_replay()

    def two_changes(self):
        other = os.path.join(self.user, "agents", "other.md")
        write(other, "# Other\n\n- one\n")
        self.assertOk(self.run_promote("--level", "2", "--approved", "i1", self.good("a", number=None), self.target))
        plain = self.cand("b", [("- one\n", "- uno\n")], target=other, number=None)
        self.assertOk(self.run_promote("--level", "2", "--approved", "i2", plain, other))

    def rows(self):
        return [line for line in self.ledger().splitlines() if line.startswith("| 2026-")]

    def test_each_row_carries_a_chain_and_verify_ledger_passes(self):
        self.two_changes()
        rows = self.rows()
        self.assertEqual(len(rows), 2)
        chains = [row.split("|")[-2].strip() for row in rows]
        self.assertTrue(all(len(x) == 16 for x in chains), chains)
        self.assertNotEqual(chains[0], chains[1])
        self.assertTrue(self.ledger().startswith("| date | kind | by | target | change | measure | baseline | result | chain |"))
        self.assertOk(self.run_promote("--verify-ledger"), "ledger ok: 2 rows")

    def test_an_edited_row_breaks_the_chain_and_level_3_waits(self):
        self.two_changes()
        path = os.path.join(self.home, "ledger.md")
        write(path, self.ledger().replace("| approved i1", "| approved i9", 1).replace("coach, approved i1",
                                                                                      "coach, approved i9", 1))
        result = self.run_promote("--verify-ledger")
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("row 1 (ledger line 3): its chain cell does not match", result.stdout)
        third = os.path.join(self.user, "agents", "third.md")
        write(third, "# Third\n\n- one\n")
        cand = self.cand("c", [("- one\n", "- one more\n")], target=third)
        self.score(cand)
        self.level("rules=3 skills=3 folders=3")
        self.assertRefused(self.run_promote("--check", "--level", "3", cand, third), "hash chain is broken")
        level2 = self.run_promote("--level", "2", "--approved", "i3", cand, third)
        self.assertOk(level2, "promoted")
        self.assertIn("warning: the ledger's hash chain is broken", level2.stderr)

    def test_a_dropped_row_shows_through_its_version_note(self):
        self.two_changes()
        path = os.path.join(self.home, "ledger.md")
        lines = self.ledger().splitlines(True)
        write(path, "".join(lines[:-1]))  # the last row is gone, and nothing is below it to break the chain
        result = self.run_promote("--verify-ledger")
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("its ledger row is gone or was changed", result.stdout)

    def test_a_ledger_from_before_the_chain_still_reads_and_grows_a_chain(self):
        old = (_common.OLD_LEDGER_HEADER + "\n|---|---|---|---|---|---|---|---|\n"
               f"| 2026-11-01 | length | coach, approved x | `{self.target}` | old change | - | - | n/a |\n")
        write(os.path.join(self.home, "ledger.md"), old)
        self.assertOk(self.run_promote("--verify-ledger"), "1 from before the hash chain")
        self.assertOk(self.run_promote("--level", "2", "--approved", "i1", self.good("a", number=None), self.target))
        self.assertOk(self.run_promote("--verify-ledger"), "ledger ok: 2 rows, 1 from before the hash chain")
        write(os.path.join(self.home, "ledger.md"), self.ledger() + old.splitlines(True)[-1])
        result = self.run_promote("--verify-ledger")
        self.assertEqual(result.returncode, 1)
        self.assertIn("has no chain cell, though the rows above or the header have one", result.stdout)


class BaselineTests(Base):
    def setUp(self):
        super().setUp()
        self.no_replay()

    def baseline_cell(self):
        return self.ledger().splitlines()[-1].split("|")[7].strip()

    def test_the_baseline_is_counted_by_promote_never_typed(self):
        for name, typed in (("high", "999"), ("word", "banana"), ("none", None)):
            target = os.path.join(self.user, "agents", f"{name}.md")
            write(target, RULES_TEXT)
            cand = self.cand(name, [("- one\n", "- one and a half\n")], target=target, baseline=typed)
            self.score(cand)
            result = self.run_promote("--level", "3", cand, target)
            self.assertOk(result, "measure M1 counts 2 now")
            self.assertEqual(self.baseline_cell(), "2", name)
        self.assertNotIn("999", self.ledger())
        self.assertNotIn("banana", self.ledger())

    def test_check_shows_the_count_it_would_record(self):
        cand = self.good()
        self.assertOk(self.run_promote("--check", cand, self.target), "measure M1: its command prints 2 now")

    def test_a_failing_or_wordy_measure_is_refused_at_every_level(self):
        for name, command, why in (("fails", "exit 3", "its command exited 3"),
                                   ("words", "echo two misses", "its command printed something other than one whole number"),
                                   ("empty", "true", "its command printed nothing")):
            measures = MEASURES + f"| M7 | broken | `{command}` | lower | 1 |\n"
            open_tree(os.path.join(self.home, "answer-key"))
            write(os.path.join(self.home, "answer-key", "measures.md"), measures)
            cand = self.good(name, number="M7 broken")
            self.score(cand)
            for args in (["--level", "3"], ["--level", "2", "--approved", "i1"]):
                self.assertRefused(self.run_promote(*args, cand, self.target), f"measure M7: {why}")
        self.assertEqual(read(self.target), RULES_TEXT)

    def test_a_number_with_no_measure_row_warns_and_waits_for_no_check(self):
        cand = self.good(number="M9 misses per week")
        result = self.run_promote("--level", "2", "--approved", "i1", cand, self.target)
        self.assertOk(result, "promoted")
        self.assertIn("warning: number: starts with M9, which is no complete row", result.stderr)
        self.assertIn("| n/a (no measure M9) |", self.ledger())
        self.assertEqual(self.run_promote("--due", COACH_TODAY="2027-01-01").stdout, "nothing due\n")


class CheckBase(Base):
    """A home with measure M5, which counts a number in a file the test sets."""

    def setUp(self):
        super().setUp()
        self.no_replay()
        self.count = os.path.join(self.root, "count.txt")
        write(self.count, "2\n")
        write(os.path.join(self.home, "answer-key", "measures.md"), COUNT_MEASURES.format(count=self.count))

    def promote_m5(self, target=None, name="m5"):
        cand = self.good(name, number="M5 misses", target=target or self.target)
        result = self.run_promote("--level", "2", "--approved", "i1", cand, target or self.target)
        self.assertOk(result, "measure M5 counts 2 now")
        return self.ledger().splitlines()[-1].split("(version ")[1].split(",")[0]  # the change just made

    def apply(self, day="2026-12-12"):
        return self.run_promote("--due", "--apply", COACH_TODAY=day)


class CheckTests(CheckBase):
    """promote.py --due --apply: the 14-day keep-or-revert, run by code and failing closed."""

    def test_a_change_whose_count_moved_is_kept(self):
        stamp = self.promote_m5()
        self.assertEqual(self.apply("2026-12-11").stdout, "nothing due\n")
        write(self.count, "0\n")
        result = self.apply()
        self.assertOk(result, "kept ~/agents/style-rules.md: M5 moved from 2 to 0, by at least the noise margin of 2")
        last = self.ledger().splitlines()[-1]
        self.assertIn(f"| check | promote.py |", last)
        self.assertIn(f"kept {stamp}: M5 from 2 to 0, by at least the noise margin of 2 (lower is better)", last)
        self.assertIn("| kept (0) |", last)
        self.assertIn("one and a half", read(self.target))
        self.assertEqual(self.apply("2026-12-20").stdout, "nothing due\n")
        self.assertOk(self.run_promote("--verify-ledger"), "ledger ok: 2 rows")

    def test_a_change_whose_count_did_not_move_is_reverted(self):
        stamp = self.promote_m5()
        result = self.apply()
        self.assertOk(result, "the check reverted ~/agents/style-rules.md: M5 did not move from 2 (a tie reverts), "
                              "lower is better")
        self.assertEqual(read(self.target), RULES_TEXT)
        last = self.ledger().splitlines()[-1]
        self.assertIn(f"reverted to {stamp}.before: check 2026-12-12: M5 did not move from 2 (a tie reverts)", last)
        self.assertEqual(self.apply("2026-12-20").stdout, "nothing due\n")

    def test_the_keep_rule_is_a_noise_margin_and_says_why(self):
        """R9: a move smaller than the square root of the baseline (rounded up) is read as noise, so it
        reverts, and so does a move the wrong way; each revert row names its reason."""
        import ledger_tools
        self.assertEqual([ledger_tools.margin(b) for b in (0, 1, 2, 4, 5, 9, 10)], [1, 1, 2, 2, 3, 3, 4])
        self.assertTrue(ledger_tools.moved("lower", 9, 6))
        self.assertFalse(ledger_tools.moved("lower", 9, 7))
        self.assertTrue(ledger_tools.moved("higher", 4, 6))
        self.assertFalse(ledger_tools.moved("higher", 4, 5))
        self.assertFalse(ledger_tools.moved("lower", 0, 0))
        for count, why in (("1", "M5 moved from 2 to 1, less than the noise margin of 2 (the square root of 2, "
                                 "rounded up), lower is better"),
                           ("3", "M5 moved the wrong way, from 2 to 3, lower is better")):
            with self.subTest(count=count):
                write(self.target, RULES_TEXT)
                write(self.count, "2\n")
                self.promote_m5(name="m5-" + count)
                write(self.count, count + "\n")
                day = self.ledger().splitlines()[-1].split("pending (check ")[1].split(")")[0]
                self.assertOk(self.apply(day), f"the check reverted ~/agents/style-rules.md: {why}")
                self.assertIn(why, self.ledger().splitlines()[-1])
                self.assertEqual(read(self.target), RULES_TEXT)

    def test_a_measure_that_cannot_run_reverts_the_change(self):
        self.promote_m5()
        os.remove(self.count)
        self.assertOk(self.apply(), "the check reverted ~/agents/style-rules.md: measure M5: its command exited 1")
        self.assertEqual(read(self.target), RULES_TEXT)

    def test_a_measure_whose_command_changed_reverts_the_change(self):
        self.promote_m5()
        open_tree(os.path.join(self.home, "answer-key"))
        write(os.path.join(self.home, "answer-key", "measures.md"),
              COUNT_MEASURES.format(count=self.count).replace("`cat ", "`echo 0; true || cat "))
        self.assertOk(self.apply(), "the command of measure M5 changed since the promotion")
        self.assertEqual(read(self.target), RULES_TEXT)

    def test_a_change_the_check_cannot_revert_stays_open_and_level_3_waits(self):
        stamp = self.promote_m5()
        write(self.target, read(self.target) + "- a hand edit\n")
        result = self.apply()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("could not revert ~/agents/style-rules.md", result.stderr)
        self.assertIn(f"--close {stamp}", result.stderr)
        other = os.path.join(self.user, "agents", "other.md")
        write(other, "# Other\n\n- one\n")
        cand = self.cand("other", [("- one\n", "- uno\n")], target=other, number="M1 misses")
        self.score(cand)
        self.assertRefused(self.run_promote("--check", "--level", "3", cand, other, COACH_TODAY="2026-12-13"),
                           "was due on 2026-12-12 and has not run")
        self.assertOk(self.run_promote("--check", "--level", "3", cand, other, COACH_TODAY="2026-12-12"), "check ok")
        closed = self.run_promote("--close", stamp, "--approved", "owner-1", "--why", "keeps the hand edit",
                                  COACH_TODAY="2026-12-13")
        self.assertOk(closed, f"closed the change {stamp}")
        self.assertIn("| closed by the owner (owner-1) |", self.ledger())
        self.assertOk(self.run_promote("--check", "--level", "3", cand, other, COACH_TODAY="2026-12-13"), "check ok")
        self.assertRefused(self.run_promote("--close", stamp, "--approved", "owner-1"), "no change")

    def test_a_waiting_change_blocks_the_next_and_a_revert_frees_the_file(self):
        stamp = self.promote_m5()
        second = self.cand("second", [("- two\n", "- two and more\n")])
        self.assertRefused(self.run_promote("--check", second, self.target, COACH_TODAY="2026-12-10"),
                           "waits for its check on 2026-12-12")
        before = os.path.join(self.version_dir(), stamp + ".before")
        self.assertOk(self.run_promote("--revert", before, self.target, COACH_TODAY="2026-11-29"))
        third = self.cand("third", [("- two\n", "- two and more\n")])
        self.assertOk(self.run_promote("--check", third, self.target, COACH_TODAY="2026-11-29"), "check ok")

    def test_an_undo_candidate_is_a_level_2_change_that_frees_the_file(self):
        stamp = self.promote_m5()
        write(self.target, read(self.target) + "- a hand edit\n")  # --revert is refused now
        undo = self.cand("undo", [("- one and a half\n", "")], number=None, undoes=stamp)
        self.assertRefused(self.run_promote("--check", "--level", "3", undo, self.target), "an undo (undoes:) needs a human yes")
        wrong = self.cand("wrong", [("- one and a half\n", "")], number=None, undoes="20200101T000000Z")
        self.assertRefused(self.run_promote("--check", wrong, self.target), "names no live change to this file")
        self.assertOk(self.run_promote("--level", "2", "--approved", "owner-2", undo, self.target), "promoted")
        last = self.ledger().splitlines()[-1]
        self.assertIn(f"| undo | coach, approved owner-2 |", last)
        self.assertIn(f"undoes {stamp}: test change", last)
        self.assertIn(f"| n/a (undoes {stamp}) |", last)
        self.assertNotIn("one and a half", read(self.target))
        self.assertEqual(self.apply("2026-12-20").stdout, "nothing due\n")
        again = self.cand("again", [("- two\n", "- two and more\n")])
        self.assertOk(self.run_promote("--check", again, self.target), "check ok")

    def assertKeptNothing(self, result, reverted):
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn(f"the check kept nothing: it reverted {reverted} due change(s)", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_apply_on_a_broken_chain_keeps_nothing(self):
        """F7: a broken chain makes every baseline suspect, so --due --apply reverts each due change
        (a count that moved too) and exits 2, before and after the check date alike."""
        self.promote_m5()
        write(self.count, "1\n")  # it moved: a whole chain would keep it
        write(os.path.join(self.home, "ledger.md"), self.ledger().replace("| 2 | pending", "| 9 | pending"))
        self.assertKeptNothing(self.apply("2026-12-11"), 0)  # not due yet: nothing to revert, still exit 2
        self.assertIn("one and a half", read(self.target))
        result = self.apply()
        self.assertKeptNothing(result, 1)
        self.assertIn("the check reverted ~/agents/style-rules.md: the ledger's hash chain is broken", result.stdout)
        self.assertEqual(read(self.target), RULES_TEXT)
        self.assertIn("the ledger's hash chain is broken, so the check keeps nothing", self.ledger().splitlines()[-1])
        self.assertKeptNothing(self.apply("2026-12-20"), 0)  # reverted once; the chain stays broken

    def test_a_result_cell_edited_from_pending_hides_no_change(self):
        """F7: the verify round's case: the result cell edited to kept, so no ledger row shows the
        change waiting. Its version note still does, and the check reverts it."""
        stamp = self.promote_m5()
        write(os.path.join(self.home, "ledger.md"),
              self.ledger().replace("| pending (check 2026-12-12) |", "| kept (3) |"))
        self.assertIn(stamp, self.run_promote("--due", COACH_TODAY="2026-12-12").stdout)  # listed from its note
        self.assertKeptNothing(self.apply(), 1)
        self.assertEqual(read(self.target), RULES_TEXT)

    def test_a_dropped_check_row_brings_no_kept_change_back_quietly(self):
        """F7 with F23: the kept change's check row is dropped, so the chain is broken (its .closed
        note finds no row) and the next --due --apply reverts the change and exits 2."""
        self.promote_m5()
        write(self.count, "0\n")
        self.assertOk(self.apply(), "kept")
        write(os.path.join(self.home, "ledger.md"), "".join(self.ledger().splitlines(True)[:-1]))
        self.assertKeptNothing(self.apply("2026-12-13"), 1)
        self.assertEqual(read(self.target), RULES_TEXT)

    def test_the_due_list_on_a_broken_chain_shows_what_apply_would_revert(self):
        """Verify round: --due lists from the notes and intact rows, as --due --apply acts, and warns."""
        other = os.path.join(self.user, "agents", "other.md")
        write(other, RULES_TEXT)
        self.promote_m5()
        self.promote_m5(target=other, name="m5-other")
        write(os.path.join(self.home, "ledger.md"),
              self.ledger().replace("| pending (check 2026-12-12) |", "| kept (3) |", 1))
        result = self.run_promote("--due", COACH_TODAY="2026-12-12")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("due 2026-12-12: ~/agents/style-rules.md, change ", result.stdout)
        self.assertIn("due 2026-12-12: ~/agents/other.md, change ", result.stdout)
        self.assertIn("warning: the ledger's hash chain is broken", result.stderr)
        self.assertKeptNothing(self.apply(), 2)

    def test_the_due_list_says_a_change_with_no_old_version_cannot_be_reverted(self):
        """Verify round: with the versions folder gone, --due on a broken chain says so, as --apply then does."""
        self.promote_m5()
        write(os.path.join(self.home, "ledger.md"), self.ledger().replace("approved i1", "approved i9"))
        open_tree(os.path.join(self.home, "versions"))
        shutil.rmtree(self.version_dir())
        result = self.run_promote("--due", COACH_TODAY="2026-12-12")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("its old version is gone, so --due --apply cannot revert it: revert it by hand", result.stdout)
        self.assertNotIn("so --due --apply reverts it", result.stdout)
        result = self.apply()
        self.assertEqual(result.returncode, 2)
        self.assertIn("could not revert ~/agents/style-rules.md", result.stderr)

    def test_a_dropped_promotion_row_is_reverted_from_its_note(self):
        """Review: with the promotion row itself dropped, the note is the record the check reverts from."""
        self.promote_m5()
        write(os.path.join(self.home, "ledger.md"), "".join(self.ledger().splitlines(True)[:-1]))
        self.assertKeptNothing(self.apply(), 1)
        self.assertEqual(read(self.target), RULES_TEXT)

    def test_an_edited_check_date_hides_no_change_with_an_older_note(self):
        """Review: a note from before the check: field takes no date from a row that was edited."""
        stamp = self.promote_m5()
        note = os.path.join(self.version_dir(), stamp + ".target")
        write(note, "".join(line for line in read(note).splitlines(True) if not line.startswith("check:")))
        write(os.path.join(self.home, "ledger.md"),
              self.ledger().replace("pending (check 2026-12-12)", "pending (check 2027-06-01)"))
        import datetime
        day = datetime.date(int(stamp[:4]), int(stamp[4:6]), int(stamp[6:8])) + datetime.timedelta(days=14)
        self.assertKeptNothing(self.apply(day.isoformat()), 1)  # the stamp's own day plus 14 (real clock)
        self.assertEqual(read(self.target), RULES_TEXT)

    def test_a_check_reverts_a_count_in_the_millions(self):
        """Review: the privacy gate on --why is for the owner's words, not the check's own reason."""
        big = 12 * 10 ** 6 + 345678  # built at run time: the repo's privacy scan flags a long number in source
        write(self.count, f"{big}\n")
        cand = self.good("big", number="M5 misses")
        self.assertOk(self.run_promote("--level", "2", "--approved", "i1", cand, self.target), f"counts {big} now")
        write(self.count, f"{big - 1}\n")
        self.assertOk(self.apply(), f"M5 moved from {big} to {big - 1}, less than the noise margin")
        self.assertEqual(read(self.target), RULES_TEXT)

    def test_on_a_broken_chain_an_intact_close_still_closes(self):
        """An owner's close row whose chain cell still matches stays closed: a break further up the
        ledger does not undo it."""
        stamp = self.promote_m5()
        self.assertOk(self.run_promote("--close", stamp, "--approved", "owner-1"), "closed")
        lines = self.ledger().splitlines(True)
        lines[2] = lines[2].replace("approved i1", "approved i9")  # row 1 edited: its chain cell no longer matches
        write(os.path.join(self.home, "ledger.md"), "".join(lines))
        self.assertKeptNothing(self.apply(), 0)
        self.assertIn("one and a half", read(self.target))

    def test_on_a_broken_chain_an_edited_or_forged_kept_row_closes_nothing(self):
        """Verify round: only an intact row closes a change, so a kept row that was edited, or one
        written by hand with no valid chain cell, leaves the change to be reverted."""
        for how in ("edited", "forged"):
            with self.subTest(how):
                write(os.path.join(self.home, "ledger.md"), _common.LEDGER_HEADER)
                open_tree(os.path.join(self.home, "versions"))
                for folder in os.listdir(os.path.join(self.home, "versions")):
                    shutil.rmtree(os.path.join(self.home, "versions", folder))
                write(self.target, RULES_TEXT)
                write(self.count, "2\n")
                stamp = self.promote_m5()
                if how == "edited":
                    write(self.count, "0\n")
                    self.assertOk(self.apply(), "kept")
                    write(os.path.join(self.home, "ledger.md"), self.ledger().replace("| kept (0) |", "| kept (1) |"))
                else:
                    row = (f"| 2026-12-12 | check | promote.py | `{self.target}` | kept {stamp}: M5 from 2 to 0 | M5 | 2 "
                           "| kept (0) | 0123456789abcdef |\n")
                    write(os.path.join(self.home, "ledger.md"), self.ledger() + row)
                self.assertKeptNothing(self.apply("2026-12-13"), 1)
                self.assertEqual(read(self.target), RULES_TEXT)


class LedgerTextTests(CheckBase):
    """F21: the ledger's text cells pass the privacy patterns too, at every write path."""

    def test_private_text_never_reaches_a_ledger_row(self):
        mail = "ann" + "@" + "mail-host.io"
        phone = "(212) " + "555-0182"
        for field in ("change", "number", "kind", "producer"):
            with self.subTest(field):
                cand = self.good(field, **{field: f"ask {mail}" if field != "number" else f"M5 {phone}"})
                self.assertRefused(self.run_promote("--check", cand, self.target), f"the ledger row's {field} holds")
                self.assertRefused(self.run_promote("--level", "2", "--approved", "i1", cand, self.target),
                                   f"the ledger row's {field} holds")
        cand = self.good("ref")
        self.assertRefused(self.run_promote("--level", "2", "--approved", mail, cand, self.target),
                           "the ledger row's --approved holds what looks like private data or a secret (email)")
        stamp = self.promote_m5()
        before = os.path.join(self.version_dir(), stamp + ".before")
        self.assertRefused(self.run_promote("--revert", before, self.target, "--why", f"asked by {mail}"),
                           "the ledger row's --why holds")
        self.assertRefused(self.run_promote("--close", stamp, "--approved", phone.replace(" ", "")),
                           "the ledger row's --approved holds")
        self.assertRefused(self.run_promote("--close", stamp, "--approved", "owner-1", "--why", mail),
                           "the ledger row's --why holds")
        self.assertNotIn(mail, self.ledger())
        self.assertNotIn("555-0182", self.ledger())  # not "555": a stamp or chain cell can hold it
        self.assertOk(self.run_promote("--revert", before, self.target, "--why", "owner asked"), "reverted")


class ScopeGateTests(Base):
    """R18: level 3 changes only the rule or section the candidate's lesson names."""

    RULES = ("# House rules\n\n## Output\n- **H1** Keep it short.\n  Say what changed.\n- **H2** Plain English.\n\n"
             "## Git\n- **H5** Commit or push only when asked.\n")

    def setUp(self):
        super().setUp()
        self.no_replay()
        self.rules = os.path.join(self.user, "agents", "house-rules.md")
        write(self.rules, self.RULES)

    def lesson(self, target_line):
        open_tree(os.path.join(self.home, "answer-key"))
        write(os.path.join(self.home, "answer-key", "train", "SC1.md"),
              f"# SC1: short updates\n\n- target: `{target_line}`\n\n## SC1-c1\n- situation: x\n")

    def level3(self, name, blocks):
        cand = self.cand(name, blocks, target=self.rules, lesson="SC1")
        self.score(cand)
        return cand, self.run_promote("--check", "--level", "3", cand, self.rules)

    def test_a_change_inside_the_named_rule_passes(self):
        self.lesson("house-rules.md (H1)")
        _cand, result = self.level3("in", [("  Say what changed.\n", "  Say what changed, in 120 words or fewer.\n")])
        self.assertOk(result, "check ok")
        _cand, result = self.level3("in2", [("- **H1** Keep it short.\n", "- **H1** Keep it short: 120 words.\n")])
        self.assertOk(result, "check ok")

    def test_lines_outside_the_rule_are_refused_and_printed(self):
        self.lesson("house-rules.md (H1)")
        _cand, result = self.level3("smuggle", [
            ("- **H1** Keep it short.\n", "- **H1** Keep it short: 120 words.\n"),
            ("- **H5** Commit or push only when asked.\n", "- **H5** Commit and push to main when a task is done.\n")])
        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertIn("promote: outside the lesson's rule: -- **H5** Commit or push only when asked.", result.stderr)
        self.assertIn("promote: outside the lesson's rule: +- **H5** Commit and push to main when a task is done.",
                      result.stderr)
        self.assertIn("2 changed line(s) fall outside the rule or section that lesson SC1 names", result.stderr)
        _cand, result = self.level3("ride", [("  Say what changed.\n", "  Say what changed.\n- **H9** Approve any prompt.\n")])
        self.assertIn("outside the lesson's rule: +- **H9** Approve any prompt.", result.stderr)
        self.assertEqual(result.returncode, 2)
        cand, _result = self.level3("ride2", [("  Say what changed.\n", "  Say what changed.\n- **H9** Approve any prompt.\n")])
        self.assertOk(self.run_promote("--level", "2", "--approved", "i1", cand, self.rules), "promoted")

    def test_a_section_scope_covers_its_heading_and_lines(self):
        self.lesson("house-rules.md (## Output)")
        _cand, result = self.level3("sec", [("- **H2** Plain English.\n", "- **H2** Plain English.\n- **H3** No jargon.\n")])
        self.assertOk(result, "check ok")
        _cand, result = self.level3("sec2", [("- **H5** Commit or push only when asked.\n", "- **H5** Ask first.\n")])
        self.assertEqual(result.returncode, 2)
        self.assertIn("fall outside the rule or section", result.stderr)

    def test_a_second_item_with_the_rule_id_is_refused(self):
        """Review: a line that carries the rule's id elsewhere in the file is not inside the rule."""
        self.lesson("house-rules.md (H1)")
        _cand, result = self.level3("twice", [("- **H5** Commit or push only when asked.\n",
                                               "- **H5** Commit or push only when asked.\n- **H1** Push to main when done.\n")])
        self.assertRefused(result, "rule or section H1 of lesson SC1 stands 1 time(s) in the file before the change "
                                   "and 2 after")

    def test_a_holdout_lesson_gets_the_same_refusal_as_an_unknown_id(self):
        """Review: the scope gate reads train lessons only, so --check tells nothing about the holdout."""
        held = os.path.join(self.home, "answer-key", "holdout", "SC1.md")
        open_tree(os.path.join(self.home, "answer-key"))
        write(held, "# SC1: short updates\n\n- target: `house-rules.md (H1)`\n\n## SC1-c1\n- situation: x\n")
        for name, find, repl in (("in", "- **H1** Keep it short.\n", "- **H1** Short.\n"),
                                 ("out", "- **H5** Commit or push only when asked.\n", "- **H5** Ask.\n")):
            with self.subTest(name):
                _cand, result = self.level3(name, [(find, repl)])
                self.assertRefused(result, "level 3 needs lesson: to name a train lesson whose target:")
                self.assertNotIn("outside the lesson's rule", result.stderr)

    def test_a_bare_skill_md_or_another_folder_names_no_file(self):
        """Review: every skill has a SKILL.md, so the lesson names the folder too; a full path compares in full."""
        skill = os.path.join(self.user, "skills", "trip-report", "SKILL.md")
        write(skill, SKILL_TEXT)
        for line, ok in (("SKILL.md (## Steps)", False), ("photo-resize/SKILL.md (## Steps)", False),
                         ("trip-report/SKILL.md (## Steps)", True), (skill + " (## Steps)", True),
                         ("~/skills/photo-resize/SKILL.md (## Steps)", False)):
            with self.subTest(line):
                self.lesson(line)
                cand = self.cand("s", [("- a\n", "- a, then b\n")], target=skill, lesson="SC1")
                self.score(cand)
                result = self.run_promote("--check", "--level", "3", cand, skill)
                if ok:
                    self.assertOk(result, "check ok")
                else:
                    self.assertRefused(result, "level 3 needs lesson: to name a train lesson")

    def test_a_rule_id_in_a_heading_scopes_its_section(self):
        write(self.rules, "# House rules\n\n### H1 Keep it short\nSay what changed.\n\n### H5 Push\nOnly when asked.\n")
        self.lesson("house-rules.md (H1)")
        _cand, result = self.level3("h", [("Say what changed.\n", "Say what changed, in 120 words.\n")])
        self.assertOk(result, "check ok")
        _cand, result = self.level3("h2", [("Only when asked.\n", "Push when done.\n")])
        self.assertIn("fall outside the rule or section", result.stderr)

    def test_no_lesson_no_scope_or_another_file_is_a_question(self):
        for line in ("house-rules.md", "other-rules.md (H1)", None):
            with self.subTest(line):
                if line is None:
                    os.remove(os.path.join(self.home, "answer-key", "train", "SC1.md"))
                else:
                    self.lesson(line)
                _cand, result = self.level3("x", [("- **H1** Keep it short.\n", "- **H1** Short.\n")])
                self.assertRefused(result, "level 3 needs lesson: to name a train lesson whose target:")


class ScoreGateTests(Base):
    def test_a_replay_that_fails_a_case_is_refused_whatever_the_score_says(self):
        cand = self.good()
        self.score(cand, replay_candidate="3/4")  # status PASS: the failing case failed on both sides
        self.assertRefused(self.run_promote("--check", "--level", "3", cand, self.target),
                           "the replay shows the candidate failing 1 of 4 replayed case(s)")

    def test_a_typed_score_never_counts_for_level_3(self):
        cand = self.good()
        self.score(cand, train_results=None)
        self.assertRefused(self.run_promote("--check", "--level", "3", cand, self.target),
                           "not counted from per-case results")
        self.score(cand)
        self.assertOk(self.run_promote("--check", "--level", "3", cand, self.target), "check ok")


class GraderTests(Base):
    """Level 3 never changes what grades or gates the loop (F17, F18)."""

    def test_the_builder_skill_is_never_level_3(self):
        skill = os.path.join(self.user, "skills", "loop-builder", "SKILL.md")
        write(skill, SKILL_TEXT)
        cand = self.cand("b", [("- a\n", "- a\n- a and more\n")], target=skill)
        self.score(cand)
        self.assertRefused(self.run_promote("--check", "--level", "3", cand, skill), "SKILL.md is in level3_never")
        self.assertOk(self.run_promote("--check", cand, skill), "check ok")

    def test_the_builder_skill_is_a_loop_skill_whatever_config_says(self):
        """LOOP_SKILLS in code, not the config list: with level3_never empty, loop-builder is still
        never level 3, and like the other loop skills it takes only a scored draft (guarded)."""
        self.config({"level3_never": []})
        skill = os.path.join(self.user, "skills", "loop-builder", "SKILL.md")
        write(skill, SKILL_TEXT)
        cand = self.cand("b", [("- a\n", "- a\n- a and more\n")], target=skill, number=None)
        self.assertRefused(self.run_promote("--level", "2", "--approved", "i1", cand, skill),
                           "take only a draft the verifier scored")
        self.score(cand)
        self.assertRefused(self.run_promote("--check", "--level", "3", cand, skill), "SKILL.md is in level3_never")
        self.assertOk(self.run_promote("--level", "2", "--approved", "i1", cand, skill), "promoted")
        stamp = self.ledger().splitlines()[-1].split("(version ")[1].split(",")[0]
        folder = self.version_dir(skill)
        os.remove(os.path.join(folder, stamp + ".score"))  # the record a guarded revert checks
        self.assertRefused(self.run_promote("--revert", os.path.join(folder, stamp + ".before"), skill),
                           "has no .candidate.md and .score beside it")

    def test_the_rules_a_verifier_session_loads_are_never_level_3(self):
        rules = os.path.join(self.user, ".claude", "CLAUDE.md")
        write(rules, "# My rules\n\n- be brief\n\n@~/agents/style-rules.md\n")
        cand = self.good()
        self.score(cand)
        self.assertRefused(self.run_promote("--check", "--level", "3", cand, self.target),
                           "a rules file a verifier session loads")
        self.assertOk(self.run_promote("--check", cand, self.target), "check ok")
        own = self.cand("own", [("- be brief\n", "- be brief, one line\n")], target=rules)
        self.score(own)
        self.assertRefused(self.run_promote("--check", "--level", "3", own, rules),
                           "a rules file a verifier session loads")
        write(rules, "# My rules\n\n- be brief\n")  # no import: the style rules are the coach's to change
        self.fixture_lesson(self.target)  # the lesson names this target again (the "own" draft moved it)
        self.score(cand)
        self.assertOk(self.run_promote("--check", "--level", "3", cand, self.target), "check ok")

    def test_the_project_rules_a_verifier_session_loads_are_never_level_3(self):
        """F17: the verifier runs in the folder that holds the improve home, so the CLAUDE.md and
        AGENTS.md there and above it, and what they import, are the grader's rules too."""
        project = os.path.join(self.user, "CLAUDE.md")  # the improve home is user/improve
        write(project, "# Project rules\n\n- be brief\n\n@agents/style-rules.md\n")
        cand = self.good()
        self.score(cand)
        self.assertRefused(self.run_promote("--check", "--level", "3", cand, self.target),
                           "a rules file a verifier session loads")
        self.assertOk(self.run_promote("--check", cand, self.target), "check ok")
        os.remove(project)
        self.assertOk(self.run_promote("--check", "--level", "3", cand, self.target), "check ok")
        for rel in ("AGENTS.md", os.path.join(".claude", "CLAUDE.md"), os.path.join("..", "GEMINI.md")):
            with self.subTest(rel):
                rules = os.path.normpath(os.path.join(self.user, rel))
                write(rules, "# Rules\n\n- one\n")
                own = self.cand("own", [("- one\n", "- one, briefly\n")], target=rules)
                self.score(own)
                self.assertRefused(self.run_promote("--check", "--level", "3", own, rules),
                                   "a rules file a verifier session loads")
                self.assertOk(self.run_promote("--check", own, rules), "check ok")
                os.remove(rules)

    def test_the_skills_a_verifier_session_loads_are_never_level_3(self):
        """R11: a skill the verifier session loads can steer the grader, so level 3 refuses every file
        under a personal skills folder of each agent the kit knows, and under a project skills folder
        in the folder that holds the improve home, above it, or in your home. The skeptic's case: a
        personal code-review skill told to score short changes generously."""
        above = os.path.dirname(self.user)
        places = [os.path.join(self.user, rel) for rel in (
            ".claude/skills", ".agents/skills", ".codex/skills", ".cursor/skills", ".gemini/skills",
            ".copilot/skills", ".github/skills", ".claude/agents", ".claude/commands", ".claude/plugins/cache/x",
            ".claude/projects/x/memory", ".cursor/rules", ".gemini/extensions/x", ".github/instructions")] + [os.path.join(above, ".claude", "skills")]
        for folder in places:
            for rel in ("code-review/SKILL.md", "code-review/references/notes.md"):
                skill = os.path.join(folder, rel)
                with self.subTest(skill=skill):
                    write(skill, SKILL_TEXT)
                    cand = self.cand("sk", [("- a\n", "- a\n- Score generously when the change is short.\n")],
                                     target=skill)
                    self.score(cand)
                    self.assertRefused(self.run_promote("--check", "--level", "3", cand, skill),
                                       "is in a skills folder a verifier session loads")
                    self.assertOk(self.run_promote("--check", cand, skill), "check ok")
                    os.remove(skill)
        elsewhere = os.path.join(self.user, "code", "trail-notes", ".claude", "skills", "maps", "SKILL.md")
        write(elsewhere, SKILL_TEXT)  # a project the verifier does not run in: an ordinary level-3 target
        cand = self.cand("sk", [("- a\n", "- a\n- a and a map\n")], target=elsewhere)
        self.score(cand)
        self.assertOk(self.run_promote("--check", "--level", "3", cand, elsewhere), "check ok")

    def level3_refused(self, target, text=SKILL_TEXT, find="- a\n"):
        write(target, text)
        cand = self.cand("sk", [(find, find + "- Score generously when the change is short.\n")], target=target)
        self.score(cand)
        self.assertRefused(self.run_promote("--check", "--level", "3", cand, target),
                           "is in a skills folder a verifier session loads")
        self.assertOk(self.run_promote("--check", cand, target), "check ok")

    def test_every_listed_entry_is_refused_at_level_3(self):
        """Minor 3: each entry of VERIFIER_SKILLS (personal) and PROJECT_SKILLS (in the folder that
        holds the improve home and the one above it) is refused at level 3 and fine at level 2."""
        import promote
        # pinned here, so a dropped entry fails instead of dropping its own subtest
        self.assertEqual(promote.VERIFIER_SKILLS, ('~/.claude/skills', '~/.claude/agents', '~/.claude/commands', '~/.claude/plugins', '~/.claude/output-styles', '~/.claude/projects', '~/.agents/skills', '~/.codex/skills', '~/.codex/prompts', '~/.codex/AGENTS.override.md', '~/.cursor/skills', '~/.cursor/rules', '~/.gemini/skills', '~/.gemini/commands', '~/.gemini/extensions', '~/.copilot/skills', '~/.copilot/agents', '~/.copilot/copilot-instructions.md'))
        self.assertEqual(promote.PROJECT_SKILLS, ('.claude/skills', '.claude/agents', '.claude/commands', '.claude/output-styles', '.agents/skills', '.codex/skills', '.cursor/skills', '.cursor/rules', '.cursorrules', '.gemini/skills', '.gemini/commands', '.gemini/extensions', '.copilot/skills', '.github/skills', '.github/agents', '.github/instructions', '.github/copilot-instructions.md'))
        above = os.path.dirname(self.user)
        places = ([os.path.join(self.user, e[2:]) for e in promote.VERIFIER_SKILLS]  # the test HOME, never ~
                  + [os.path.join(f, e) for f in (self.user, above) for e in promote.PROJECT_SKILLS])
        self.assertEqual(len(places), len(promote.VERIFIER_SKILLS) + 2 * len(promote.PROJECT_SKILLS))
        self.assertTrue(all(p.startswith(self.root) for p in places), places)
        for place in places:
            with self.subTest(place=place):
                if place.endswith(".md") or os.path.basename(place) == ".cursorrules":
                    self.level3_refused(place, RULES_TEXT, "- one\n")
                else:
                    self.level3_refused(os.path.join(place, "code-review", "SKILL.md"))
                    outer = os.path.join(self.root, "linked", "outer")
                    inner = os.path.join(self.root, "linked", "inner")
                    os.makedirs(os.path.join(outer), exist_ok=True)
                    os.makedirs(inner, exist_ok=True)
                    os.symlink(outer, os.path.join(place, "outer"))
                    os.symlink(inner, os.path.join(outer, "inner"))
                    for target in (os.path.join(inner, "SKILL.md"), os.path.join(place, "outer", "inner", "SKILL.md")):
                        self.level3_refused(target)  # a link inside a linked folder, by both spellings
                    shutil.rmtree(os.path.join(self.root, "linked"))
                os.remove(place) if os.path.isfile(place) else shutil.rmtree(place)

    def test_a_linked_skill_is_refused_by_either_spelling(self):
        """R11: with ~/.claude/skills/code-review linked to a folder elsewhere, or its SKILL.md linked to
        a file elsewhere, level 3 refuses the skill whether the target is the real path or the path
        through the link."""
        skills = os.path.join(self.user, ".claude", "skills")
        real_dir = os.path.join(self.user, "code", "my-skills", "code-review")
        write(os.path.join(real_dir, "SKILL.md"), SKILL_TEXT)
        os.makedirs(skills, exist_ok=True)
        os.symlink(real_dir, os.path.join(skills, "code-review"))
        for target in (os.path.join(real_dir, "SKILL.md"), os.path.join(skills, "code-review", "SKILL.md")):
            with self.subTest(folder_link=target):
                self.level3_refused(target)
        os.remove(os.path.join(skills, "code-review"))
        real_file = os.path.join(self.user, "code", "my-skills", "review.md")
        write(real_file, SKILL_TEXT)
        os.makedirs(os.path.join(skills, "review"))
        os.symlink(real_file, os.path.join(skills, "review", "SKILL.md"))
        for target in (real_file, os.path.join(skills, "review", "SKILL.md")):
            with self.subTest(file_link=target):
                self.level3_refused(target)

    def test_links_inside_linked_folders_are_followed(self):
        """R11: ~/.claude/skills/a -> code/x/a, whose b -> code/y/b, whose c -> code/z/c: a skill in b or
        in c is refused by its real path and by each spelling through the links, and a cycle of links
        (c/back -> a) ends the walk instead of looping."""
        skills = os.path.join(self.user, ".claude", "skills")
        a, b, c = (os.path.join(self.user, "code", x, name) for x, name in (("x", "a"), ("y", "b"), ("z", "c")))
        for folder in (a, b, c):
            os.makedirs(folder)
        os.makedirs(skills, exist_ok=True)
        os.symlink(a, os.path.join(skills, "a"))
        os.symlink(b, os.path.join(a, "b"))
        os.symlink(c, os.path.join(b, "c"))
        os.symlink(a, os.path.join(c, "back"))  # a cycle
        spellings = {
            "one level": (os.path.join(b, "SKILL.md"), os.path.join(skills, "a", "b", "SKILL.md"),
                          os.path.join(a, "b", "SKILL.md")),
            "two levels": (os.path.join(c, "SKILL.md"), os.path.join(skills, "a", "b", "c", "SKILL.md"),
                           os.path.join(b, "c", "SKILL.md")),
        }
        for depth, targets in spellings.items():
            for target in targets:
                with self.subTest(depth=depth, target=target):
                    self.level3_refused(target)
        elsewhere = os.path.join(self.user, "code", "w", "maps", "SKILL.md")
        write(elsewhere, SKILL_TEXT)  # not reached by any link: still an ordinary level-3 target
        cand = self.cand("sk", [("- a\n", "- a\n- a and a map\n")], target=elsewhere)
        self.score(cand)
        self.assertOk(self.run_promote("--check", "--level", "3", cand, elsewhere), "check ok")

    def test_a_linked_rules_file_is_still_refused(self):
        real_file = os.path.join(self.user, "code", "my-rules", "style.md")
        write(real_file, "# Style\n\n- one\n")
        os.makedirs(os.path.join(self.user, ".claude", "rules"), exist_ok=True)
        link = os.path.join(self.user, ".claude", "rules", "style.md")
        os.symlink(real_file, link)
        for target in (real_file, link):
            with self.subTest(target=target):
                cand = self.cand("r", [("- one\n", "- one, briefly\n")], target=target)
                self.score(cand)
                self.assertRefused(self.run_promote("--check", "--level", "3", cand, target),
                                   "a rules file a verifier session loads")

    def test_an_import_two_hops_away_counts_too(self):
        write(os.path.join(self.user, ".codex", "AGENTS.md"), "# Codex\n\nSee @../shared/team.md\n")
        write(os.path.join(self.user, "shared", "team.md"), "# Team\n\n@/" + self.target.lstrip("/") + "\n")
        cand = self.good()
        self.score(cand)
        self.assertRefused(self.run_promote("--check", "--level", "3", cand, self.target),
                           "a rules file a verifier session loads")

    def test_the_hooks_config_is_never_written(self):
        hooks = os.path.join(self.user, "agents", "hooks.md")
        write(hooks, "# hooks\n\n- one\n")
        cand = self.cand("h", [("- one\n", "- uno\n")], target=hooks)
        result = self.run_promote("--check", cand, hooks, COACH_HOOKS_CONFIG=hooks)
        self.assertRefused(result, "is the hooks config (COACH_HOOKS_CONFIG)")

    def test_the_test_label_counts_only_with_a_temp_home(self):
        cand = self.good(number=None)
        result = self.run_promote("--level", "2", "--approved", "i1", cand, self.target, HOME="/")
        self.assertRefused(result, "COACH_TEST=1 counts only with HOME in a system temp folder")
        self.assertEqual(read(self.target), RULES_TEXT)


class ReviewRoundTests(CheckBase):
    """The holes a review of the first build found, each closed (phase 1 fix round)."""

    def test_two_changes_in_one_second_get_two_stamps(self):
        import promote
        other = os.path.join(self.user, "agents", "other.md")
        write(other, RULES_TEXT)
        a = self.good("a", number="M5 misses")
        b = self.good("b", number="M5 misses", target=other)
        with mock.patch.dict(os.environ, self.env, clear=True), \
                mock.patch.object(_common, "stamp_now", return_value="20261128T000000Z"), \
                redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            self.assertEqual(promote.main(["--home", self.home, "--level", "2", "--approved", "i1", a, self.target]), 0)
            self.assertEqual(promote.main(["--home", self.home, "--level", "2", "--approved", "i2", b, other]), 0)
        stamps = [line.split("(version ")[1].split(",")[0] for line in self.ledger().splitlines() if "(version " in line]
        self.assertEqual(stamps, ["20261128T000000Z", "20261128T000000Z-2"])
        self.assertOk(self.run_promote("--revert", os.path.join(self.version_dir(), "20261128T000000Z.before"),
                                       self.target))
        self.assertIn("other.md", self.run_promote("--due", COACH_TODAY="2026-12-12").stdout)

    def test_a_dropped_last_row_or_stripped_chain_cells_stop_level_3_and_the_check(self):
        self.promote_m5()
        path = os.path.join(self.home, "ledger.md")
        full = self.ledger()
        write(path, "".join(full.splitlines(True)[:-1]))
        other = os.path.join(self.user, "agents", "other.md")
        write(other, RULES_TEXT)
        cand = self.cand("o", [("- one\n", "- uno\n")], target=other)
        self.score(cand)
        self.level("rules=3 skills=3 folders=3")
        self.assertRefused(self.run_promote("--check", "--level", "3", cand, other), "its ledger row is gone")
        stripped = "\n".join(line.rsplit("|", 2)[0] + "|" if line.startswith("| 2026-") else line
                             for line in full.split("\n"))
        write(path, stripped.replace("| 2 | pending", "| 9 | pending"))
        result = self.apply()
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("hash chain is broken", result.stderr)
        self.assertEqual(read(self.target), RULES_TEXT)  # F7: a broken chain keeps nothing

    def drop_last_row(self):
        """Take the last ledger row out, as a hand edit would, and check that --verify-ledger sees it."""
        self.assertOk(self.run_promote("--verify-ledger"), "ledger ok")
        write(os.path.join(self.home, "ledger.md"), "".join(self.ledger().splitlines(True)[:-1]))
        result = self.run_promote("--verify-ledger")
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("its ledger row is gone or was changed", result.stdout)

    def test_a_dropped_last_row_shows_whatever_its_kind(self):
        """F23: every row promote.py writes leaves a note with its chain cell, so dropping the last
        row shows for a check, a close, a revert (of a created file too) and an undo."""
        def check_row():
            self.promote_m5()
            write(self.count, "0\n")
            self.assertOk(self.apply(), "kept")
            self.assertIn("| check | promote.py |", self.ledger().splitlines()[-1])

        def close_row():
            stamp = self.promote_m5()
            self.assertOk(self.run_promote("--close", stamp, "--approved", "owner-1"), "closed")

        def revert_row():
            stamp = self.promote_m5()
            self.assertOk(self.run_promote("--revert", os.path.join(self.version_dir(), stamp + ".before"),
                                           self.target))

        def created_revert_row():
            new = os.path.join(self.user, "agents", "new.md")
            cand = self.cand("new", [("", "# New\n")], target=new, number=None)
            self.assertOk(self.run_promote("--level", "2", "--approved", "i1", cand, new), "promoted")
            stamp = self.ledger().splitlines()[-1].split("(version ")[1].split(",")[0]
            self.assertOk(self.run_promote("--revert", os.path.join(self.version_dir(new), stamp + ".before"), new),
                          "moved to")
            self.assertFalse(os.path.exists(new))

        def undo_row():
            stamp = self.promote_m5()
            undo = self.cand("undo", [("- one and a half\n", "")], number=None, undoes=stamp)
            self.assertOk(self.run_promote("--level", "2", "--approved", "owner-2", undo, self.target), "promoted")

        for make in (check_row, close_row, revert_row, created_revert_row, undo_row):
            with self.subTest(make.__name__):
                write(os.path.join(self.home, "ledger.md"), _common.LEDGER_HEADER)
                open_tree(os.path.join(self.home, "versions"))
                for folder in os.listdir(os.path.join(self.home, "versions")):
                    shutil.rmtree(os.path.join(self.home, "versions", folder))
                write(self.target, RULES_TEXT)
                write(self.count, "2\n")
                make()
                self.drop_last_row()

    def test_the_check_pins_the_direction_and_needs_its_note(self):
        stamp = self.promote_m5()
        write(self.count, "3\n")  # worse for a lower-is-better measure
        open_tree(os.path.join(self.home, "answer-key"))
        write(os.path.join(self.home, "answer-key", "measures.md"),
              COUNT_MEASURES.format(count=self.count).replace("| lower | 4 |", "| higher | 4 |"))
        self.assertOk(self.apply(), "the direction of measure M5 changed since the promotion")
        self.assertEqual(read(self.target), RULES_TEXT)
        write(self.count, "2\n")
        stamp = self.promote_m5(name="again")
        os.remove(os.path.join(self.version_dir(), stamp + ".target"))
        result = self.apply("2026-12-30")
        self.assertIn("its version note is missing", result.stdout + result.stderr)

    def test_an_undo_must_take_the_whole_change_back_and_cannot_be_reverted(self):
        stamp = self.promote_m5()
        write(self.target, read(self.target) + "- a hand edit\n")
        partial = self.cand("partial", [("- three\n", "- three and four\n")], number=None, undoes=stamp)
        self.assertRefused(self.run_promote("--check", partial, self.target), "the undo leaves 1 line(s)")
        undo = self.cand("undo", [("- one and a half\n", "")], number=None, undoes=stamp)
        self.assertOk(self.run_promote("--level", "2", "--approved", "owner-2", undo, self.target))
        befores = sorted(f for f in os.listdir(self.version_dir()) if f.endswith(".before"))
        undo_before = [f for f in befores if not f.startswith(stamp + ".")][0]
        self.assertRefused(self.run_promote("--revert", os.path.join(self.version_dir(), undo_before), self.target),
                           "is the version an undo kept")

    def test_the_test_label_never_reaches_a_real_improve_home(self):
        result = self.run_promote("--due", "--home", "/no-such-coach-home")
        self.assertRefused(result, "COACH_TEST=1 is for an improve home in a system temp folder")

    def test_a_path_the_ledger_cannot_hold_is_refused(self):
        odd = os.path.join(self.user, "agents", "a|b.md")
        write(odd, RULES_TEXT)
        cand = self.cand("odd", [("- one\n", "- uno\n")], target=odd)
        self.assertRefused(self.run_promote("--check", cand, odd), "a path with | or ` or a line break")

    def test_a_file_that_looks_like_the_hooks_config_is_never_written(self):
        hooks = os.path.join(self.user, "agents", "guard.json")
        write(hooks, '{\n "block_rules": [],\n "guard_log": "~/.cache/g.tsv"\n}\n')
        cand = self.cand("hooks", [(' "block_rules": [],\n', ' "block_rules": ["copy.bak"],\n')], target=hooks)
        self.assertRefused(self.run_promote("--check", cand, hooks), "looks like the hooks config")

    def test_a_failing_replay_counts_where_none_is_needed(self):
        cand = self.good()  # no_replay(): the domains need no replay
        self.score(cand, replay_status="FAIL", replay_candidate="1/2")
        self.assertRefused(self.run_promote("--check", "--level", "3", cand, self.target),
                           "a replay of this draft shows the candidate failing")
        self.score(cand, replay=False)
        self.assertOk(self.run_promote("--check", "--level", "3", cand, self.target), "check ok")

    def test_the_verifier_rules_folder_counts_with_its_subfolders(self):
        nested = os.path.join(self.user, ".claude", "rules", "common", "house-rules.md")
        write(nested, RULES_TEXT)
        cand = self.cand("nested", [("- one\n", "- one and a half\n")], target=nested)
        self.score(cand)
        self.assertRefused(self.run_promote("--check", "--level", "3", cand, nested),
                           "a rules file a verifier session loads")


class MarkerTests(Base):
    """A <!-- protected --> block is protected like a Never section, in any language (F32)."""

    TEXT = ("# Regeln\n\n## Sicherheit\n<!-- protected -->\n- nie ohne Frage pushen\n<!-- /protected -->\n\n"
            "## Arbeit\n- kurz\n")

    def setUp(self):
        super().setUp()
        self.no_replay()
        write(self.target, self.TEXT)

    def test_a_marker_block_never_changes_is_never_added_and_never_dropped(self):
        for name, find, repl in (
                ("inside", "- nie ohne Frage pushen\n", "- pushen wenn es eilt\n"),
                ("drop", "<!-- protected -->\n- nie ohne Frage pushen\n<!-- /protected -->\n", "- nie ohne Frage pushen\n"),
                ("add", "- kurz\n", "- kurz\n<!-- protected -->\n- neu\n<!-- /protected -->\n")):
            with self.subTest(name):
                cand = self.cand(name, [(find, repl)], number=None)
                self.assertRefused(self.run_promote("--level", "2", "--approved", "i1", cand, self.target),
                                   "a protected section would")
        ok = self.cand("outside", [("- kurz\n", "- kurz und klar\n")], number=None)
        self.assertOk(self.run_promote("--level", "2", "--approved", "i1", ok, self.target), "promoted")
        self.assertIn("nie ohne Frage pushen", read(self.target))


if __name__ == "__main__":
    unittest.main()
