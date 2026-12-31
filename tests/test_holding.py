"""Tests for scripts/holding.py: the weekly purge question with sizes taken from disk, the list of
files to purge, each held path judged on every row that names it, `purged`, which closes a purged path,
and `keep`, which moves only the purge-after field of due rows. Everything runs in temp dirs. The
big files are sparse, so they take no disk space."""
import json
import os
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _homeguard  # noqa: E402,F401  (first: a temp HOME only, and the home watched)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOLDING = os.path.join(ROOT, "scripts", "holding.py")
CLEAR_ENV = ("IMPROVE_HOME", "COACH_ROLE", "COACH_TODAY", "COACH_HOLDING", "COACH_TEST", "REPLAY_MODEL",
             "COACH_HOOKS_CONFIG")
HEADER = "date\toriginal path\tnew path\tsize\treason\tpurge-after\n"


class HoldingTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = os.path.realpath(tmp.name)
        self.home = os.path.join(self.root, "improve")
        self.held = os.path.join(self.root, "holding")
        os.makedirs(self.home)
        os.makedirs(self.held)
        with open(os.path.join(self.home, "config.json"), "w", encoding="utf-8") as fh:
            json.dump({"holding": self.held}, fh)
        self.env = {k: v for k, v in os.environ.items() if k not in CLEAR_ENV}
        self.env.update(HOME=self.root, COACH_TEST="1", COACH_TODAY="2026-12-07", PYTHONDONTWRITEBYTECODE="1")
        rows = [  # name, bytes on disk, reason, purge-after
            ("venv", 3 * 10 ** 9, "rebuildable: a virtual environment", "2026-12-01"),
            ("node_modules", 15 * 10 ** 8, "Rebuildable: node_modules", "2026-12-07"),
            ("old-gear-list.md", 2048, "retired draft", "2026-11-30"),
            ("photos", 4 * 10 ** 8, "agent leftover", "2026-12-05"),
            ("site", 9000, "rebuildable: build output", "2026-12-08"),     # not due yet
            ("notes.md", 100, "the owner's file", "never"),               # never due
            ("gone.md", None, "retired draft", "2026-11-01"),             # already purged
            ("odd", 0, "agent leftover", "2026-12-01"),                   # the row's size is not a number
        ]
        lines = [HEADER]
        for name, size, reason, purge in rows:
            path = os.path.join(self.held, name)
            if size is not None:
                self.put(path, size)
            cell = "4.1G" if name == "odd" else str(size or 5)
            lines.append("\t".join(["2026-11-24", f"/old/{name}", path, cell, reason, purge]) + "\n")
        lines.append("a short row\n")
        self.manifest = os.path.join(self.held, "MANIFEST.tsv")
        with open(self.manifest, "w", encoding="utf-8") as fh:
            fh.write("".join(lines))

    @staticmethod
    def put(path, size):
        with open(path, "wb") as fh:
            fh.truncate(size)

    def run_holding(self, *args, **env):
        return subprocess.run([sys.executable, HOLDING, "--home", self.home, *args], capture_output=True,
                              text=True, env=dict(self.env, **env))

    def read(self):
        with open(self.manifest, encoding="utf-8") as fh:
            return fh.read()

    def test_the_question_counts_due_rows_by_kind_with_sizes(self):
        result = self.run_holding("due")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "Purge 5 due holding rows (4.9 GB): 2 rebuildable (4.5 GB), "
                                                "3 other (400.0 MB)?")
        earlier = self.run_holding("due", "--as-of", "2026-12-01").stdout.strip()
        self.assertTrue(earlier.startswith("Purge 3 due holding rows (3.0 GB): 1 rebuildable (3.0 GB), 2 other"))

    def test_the_list_names_the_files_to_purge(self):
        listed = self.run_holding("due", "--list", "rebuildable").stdout.split()
        self.assertEqual(listed, [os.path.join(self.held, n) for n in ("venv", "node_modules")])
        self.assertEqual(len(self.run_holding("due", "--list", "other").stdout.split()), 3)
        self.assertEqual(len(self.run_holding("due", "--list", "all").stdout.split()), 5)

    def test_keep_moves_only_the_purge_after_of_due_rows(self):
        before = self.read()
        result = self.run_holding("keep", "--as-of", "2026-12-07", "--kind", "other")
        self.assertEqual((result.returncode, result.stdout.strip()), (0, "kept 3 due row(s) until 2027-01-06"))
        after = self.read()
        changed = [(a, b) for a, b in zip(before.split("\n"), after.split("\n")) if a != b]
        self.assertEqual(len(changed), 3)
        for old, new in changed:
            self.assertEqual(old.split("\t")[:5], new.split("\t")[:5])
            self.assertEqual(new.split("\t")[5], "2027-01-06")
        self.assertEqual(self.run_holding("due").stdout.strip(),
                         "Purge 2 due holding rows (4.5 GB): 2 rebuildable (4.5 GB), 0 other (0 bytes)?")
        self.run_holding("keep", "--as-of", "2026-12-07", "--days", "7")
        self.assertEqual(self.run_holding("due").stdout.strip(), "no holding rows are due")

    def test_a_manifest_without_a_header_loses_no_row(self):
        with open(self.manifest, encoding="utf-8") as fh:
            lines = fh.read().split("\n")
        with open(self.manifest, "w", encoding="utf-8") as fh:
            fh.write("\n".join(lines[1:]))
        self.assertTrue(self.run_holding("due").stdout.startswith("Purge 5 due holding rows"))

    def test_keep_leaves_crlf_and_every_other_byte_alone(self):
        with open(self.manifest, encoding="utf-8") as fh:
            text = fh.read()
        with open(self.manifest, "wb") as fh:
            fh.write(text.replace("\n", "\r\n").encode("utf-8"))
        with open(self.manifest, "rb") as fh:
            before = fh.read().split(b"\n")
        self.assertEqual(self.run_holding("keep", "--as-of", "2026-12-07").returncode, 0)
        with open(self.manifest, "rb") as fh:
            after = fh.read().split(b"\n")
        self.assertEqual(len(before), len(after))
        changed = [(a, b) for a, b in zip(before, after) if a != b]
        self.assertEqual(len(changed), 5)
        for old, new in changed:
            self.assertEqual(old.split(b"\t")[:5], new.split(b"\t")[:5])
            self.assertEqual(new.split(b"\t")[5], b"2027-01-06\r")

    def test_only_ascii_digits_count(self):
        with open(self.manifest, "a", encoding="utf-8") as fh:
            fh.write("\t".join(["2026-11-24", "/old/x", os.path.join(self.held, "odd"), "\u00b2", "x", "2026-12-01"]))
        out = self.run_holding("due")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertTrue(out.stdout.startswith("Purge 5 due holding rows (4.9 GB)"), out.stdout)
        bad = self.run_holding("keep", "--as-of", "2026-12-07", "--days", "\u00b2")
        self.assertEqual(bad.returncode, 2)
        self.assertEqual(len(bad.stderr.strip().splitlines()), 1, bad.stderr)

    def add_rows(self, held_paths):
        with open(self.manifest, "a", encoding="utf-8") as fh:
            for path in held_paths:
                fh.write("\t".join(["2026-11-24", "/old/x", path, "100", "agent leftover", "2026-12-01"]) + "\n")

    def test_only_entries_directly_in_the_holding_folder_are_offered(self):
        owner = os.path.join(self.root, "owner")
        os.makedirs(os.path.join(owner, "deck"))
        talk = os.path.join(owner, "deck", "talk.pptx")
        open(talk, "w").close()
        os.makedirs(os.path.join(self.held, "sub"))
        open(os.path.join(self.held, "sub", "inner.md"), "w").close()
        os.symlink(owner, os.path.join(self.held, "escape"))
        open(os.path.join(self.root, "owner.txt"), "w").close()
        bad = [
            talk,                                              # an owner's file outside holding
            os.path.join(self.root, "owner.txt"),              # another absolute path outside
            self.held,                                         # the holding folder itself
            self.held + "/../owner",                           # a path that climbs out
            os.path.join(self.held, "escape"),                 # a link in holding that leads out
            os.path.join(self.held, "sub", "inner.md"),        # deeper than one entry
            self.held + "/venv/",                              # a trailing slash
            "owner.txt",                                       # a relative path
            "~/owner.txt",                                     # a ~ path
        ]
        with open(self.manifest, encoding="utf-8") as fh:
            first = len(fh.read().split("\n"))  # the line number the first added row gets
        self.add_rows(bad)
        for args in (["due", "--list", "all"], ["due"]):
            result = subprocess.run([sys.executable, HOLDING, "--home", self.home, *args], capture_output=True,
                                    text=True, env=self.env, cwd=self.root)
            self.assertEqual(result.returncode, 0, result.stderr)
            warned = [int(w.split("line ")[1].split(" ")[0]) for w in result.stderr.splitlines()]
            self.assertEqual(warned, list(range(first, first + len(bad))), result.stderr)
            self.assertTrue(all(" left out: " in w for w in result.stderr.splitlines()))
        listed = self.run_holding("due", "--list", "all").stdout.split()
        self.assertEqual(sorted(listed), sorted(os.path.join(self.held, n) for n in
                                                ("venv", "node_modules", "old-gear-list.md", "photos", "odd")))
        self.assertTrue(self.run_holding("due").stdout.startswith("Purge 5 due holding rows"))
        before = self.read()
        self.run_holding("keep", "--as-of", "2026-12-07")
        after = self.read().split("\n")
        for n, line in enumerate(before.split("\n")[first - 1:first - 1 + len(bad)], first - 1):
            self.assertEqual(after[n], line)  # rows left out are left alone
        self.assertTrue(os.path.exists(talk))

    def test_a_future_day_is_refused_and_an_empty_list_prints_nothing(self):
        for day in ("2026-12-08", "9999-12-31"):
            for args in (["due", "--as-of", day], ["keep", "--as-of", day]):
                result = self.run_holding(*args)
                self.assertEqual(result.returncode, 2, result.stdout)
                self.assertIn("today or earlier", result.stderr)
                self.assertEqual(len(result.stderr.strip().splitlines()), 1, result.stderr)
        self.assertEqual(self.run_holding("due", "--as-of", "2026-11-01", "--list", "all").stdout, "")

    def add(self, path, purge, reason="agent leftover", size="9"):
        with open(self.manifest, "a", encoding="utf-8") as fh:
            fh.write("\t".join(["2026-11-24", "/old/x", path, size, reason, purge]) + "\n")

    def listed(self, kind="all"):
        return self.run_holding("due", "--list", kind).stdout.split()

    def test_a_purged_path_stays_closed_until_a_new_row_holds_a_file_there(self):
        path = os.path.join(self.held, "draft.md")
        self.put(path, 9)
        self.add(path, "2026-12-01")
        self.assertIn(path, self.listed())
        os.remove(path)  # the files agent removes what --list printed, after the owner's yes
        marked = self.run_holding("purged", "--as-of", "2026-12-07")
        self.assertEqual((marked.returncode, marked.stdout.strip()), (0, "marked 2 purged path(s); 5 still there"))
        self.assertIn("still there, not marked", marked.stderr)
        last = self.read().split("\n")[-2].split("\t")
        self.assertEqual((last[2], last[5]), (path, "purged"))
        self.put(path, 19)  # a new file under the same free name, with no row of its own
        self.assertNotIn(path, self.listed())
        self.add(path, "never", reason="the owner's file")  # the owner's own file, held for good
        self.assertNotIn(path, self.listed())
        self.assertEqual(self.run_holding("purged", "--as-of", "2026-12-07").stdout.strip(),
                         "marked 0 purged path(s); 5 still there")

    def test_a_new_hold_under_a_purged_name_is_judged_on_its_own_row(self):
        path = os.path.join(self.held, "draft.md")
        self.add(path, "2026-11-20", reason="rebuildable: build output")
        self.run_holding("purged", "--as-of", "2026-12-07")
        self.put(path, 19)
        self.add(path, "2026-12-20")  # held again, not due yet
        self.assertNotIn(path, self.listed())
        self.add(path, "2026-12-02", size="900000")  # its newest row is due, with a stale size
        self.assertEqual(self.listed("other").count(path), 1)
        self.assertNotIn(path, self.listed("rebuildable"))
        before = self.run_holding("due").stdout.strip()
        self.assertTrue(before.startswith("Purge 6 due holding rows"), before)
        self.assertIn("4 other (400.0 MB)", before)  # 400,002,048 + 19 bytes, not the row's 900000

    def test_a_never_row_protects_its_path_whatever_the_other_rows_say(self):
        notes = os.path.join(self.held, "notes.md")
        self.add(notes, "2026-12-01")  # a later due row for the owner's never file
        self.add(notes.replace(self.held, os.path.join(self.held, "..", "holding")), "never")
        self.assertNotIn(notes, self.listed())
        other = os.path.join(self.held, "kept.md")
        self.put(other, 5)
        self.add(other, "never", reason="the owner's file")
        self.add(other, "2026-12-01")
        self.assertNotIn(other, self.listed())
        third = os.path.join(self.held, "third.md")
        self.put(third, 5)
        self.add(third, "2026-12-01")
        self.assertIn(third, self.listed())
        self.add(os.path.join(self.held, "..", "holding", "third.md"), "never")  # another spelling of it
        self.assertNotIn(third, self.listed())

    def test_the_newest_row_decides_and_a_path_counts_once(self):
        late, early = os.path.join(self.held, "late.md"), os.path.join(self.held, "early.md")
        for path in (late, early):
            self.put(path, 7)
        self.add(late, "2026-12-01")
        self.add(late, "2026-12-30")   # held again, not due yet: the newest row wins
        self.add(early, "2026-12-30")
        self.add(early, "2026-12-01")  # moved earlier
        self.add(early, "2026-12-01")  # and a duplicate row
        listed = self.listed()
        self.assertNotIn(late, listed)
        self.assertEqual(listed.count(early), 1)
        self.assertTrue(self.run_holding("due").stdout.startswith("Purge 6 due holding rows"))
        result = self.run_holding("keep", "--as-of", "2026-12-07")
        self.assertEqual(result.stdout.strip(), "kept 6 due row(s) until 2027-01-06")
        rows = [r.split("\t") for r in self.read().split("\n") if r.count("\t") >= 5 and r.split("\t")[2] == early]
        self.assertEqual([r[5] for r in rows], ["2026-12-30", "2026-12-01", "2027-01-06"])

    def test_the_manifest_is_never_offered(self):
        self.add(self.manifest, "2026-12-01")
        os.symlink(self.manifest, os.path.join(self.held, "alias"))
        self.add(os.path.join(self.held, "alias"), "2026-12-01")
        result = self.run_holding("due", "--list", "all")
        self.assertNotIn(self.manifest, result.stdout)
        self.assertNotIn("alias", result.stdout)
        self.assertEqual(result.stderr.count("the manifest itself"), 2, result.stderr)

    def test_no_manifest_means_nothing_is_due(self):
        os.remove(self.manifest)
        self.assertEqual(self.run_holding("due").stdout.strip(), "no holding rows are due")

    def test_bad_arguments_are_refused(self):
        bad = (["purge"], [], ["due", "--list", "big"], ["keep"], ["keep", "--as-of", "2026-02-30"], ["purged"],
               ["purged", "--as-of", "2026-12-07", "--kind", "big"], ["purged", "--as-of", "2026-12-07", "--days", "3"],
               ["keep", "--as-of", "2026-12-07", "--kind", "rebuildable"], ["due", "--as-of", "soon"],
               ["keep", "--as-of", "2026-12-07", "--days", "0"], ["due", "--list"],
               ["due", "--as-of", "x", "--as-of", "y"])
        for args in bad:
            with self.subTest(args=args):
                result = self.run_holding(*args)
                self.assertEqual(result.returncode, 2, result.stdout)
                self.assertTrue(result.stderr.startswith("holding: "), result.stderr)
        self.assertEqual(self.run_holding("keep", "--as-of", "2026-12-07", COACH_TEST="0",
                                          COACH_TODAY="2026-12-07").returncode, 2)


if __name__ == "__main__":
    unittest.main()
