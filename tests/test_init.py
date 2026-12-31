"""Tests for scripts/init.py, the machine-read templates it copies, and the pure _common helpers
the scripts share (paths, slugs, LEVEL, config, measures, candidate parsing)."""
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import unicodedata
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _homeguard  # noqa: E402,F401  (first: a temp HOME only, and the home watched)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
TEMPLATES = os.path.join(ROOT, "templates")
INIT = os.path.join(SCRIPTS, "init.py")
sys.dont_write_bytecode = True
sys.path.insert(0, SCRIPTS)

import _common  # noqa: E402

CLEAR_ENV = ("IMPROVE_HOME", "COACH_ROLE", "COACH_TODAY", "COACH_HOLDING", "COACH_TEST", "REPLAY_MODEL",
             "COACH_HOOKS_CONFIG")
FOLDERS = ("answer-key/train", "answer-key/holdout", "candidates", "versions", "rejected", "inbox", "replays")
COPIES = (
    ("LEVEL", "LEVEL"),
    ("config.json", "config.json"),
    ("ledger.md", "ledger.md"),
    ("answer-key/README.md", "answer-key-README.md"),
    ("answer-key/measures.md", "measures.md"),
    ("correction-phrases.tsv", "correction-phrases.tsv"),
)


def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


class InitTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = os.path.realpath(tmp.name)
        self.home = os.path.join(self.root, "improve")
        self.env = {k: v for k, v in os.environ.items() if k not in CLEAR_ENV}
        self.env.update(HOME=os.path.join(self.root, "user"), PYTHONDONTWRITEBYTECODE="1")

    def run_init(self, *args, script=INIT, cwd=None, **env):
        return subprocess.run([sys.executable, script] + list(args), capture_output=True, text=True,
                              env=dict(self.env, **env), cwd=cwd or self.root)

    def test_creates_the_tree(self):
        result = self.run_init("--home", self.home)
        self.assertEqual(result.returncode, 0, result.stderr)
        lines = result.stdout.splitlines()
        self.assertTrue(all(line.startswith("created ") for line in lines), lines)
        self.assertIn(f"created {self.home}/", lines)
        for folder in FOLDERS:
            path = os.path.join(self.home, folder)
            self.assertIn(f"created {path}/", lines)
            self.assertEqual(os.listdir(path), [".gitkeep"])
        for rel, name in COPIES:
            path = os.path.join(self.home, rel)
            self.assertIn(f"created {path}", lines)
            self.assertEqual(read(path), read(os.path.join(TEMPLATES, name)))
        skip = os.path.join(self.home, "skip-sessions.txt")
        self.assertEqual(read(skip), _common.SKIP_HEADER)
        self.assertEqual(stat.S_IMODE(os.stat(self.home).st_mode), 0o700)
        self.assertEqual(read(os.path.join(self.home, "ledger.md")), _common.LEDGER_HEADER)
        cfg = _common.load_config(self.home)
        for domain in ("rules", "skills", "folders"):
            self.assertEqual(_common.level_of(self.home, domain), 2)
        self.assertEqual(cfg["replay"]["model"], "")
        self.assertIn(f"next: export IMPROVE_HOME={self.home} ", result.stderr)  # F41: what to do next

    def test_running_again_keeps_everything(self):
        self.assertEqual(self.run_init("--home", self.home).returncode, 0)
        level = os.path.join(self.home, "LEVEL")
        with open(level, "w", encoding="utf-8") as fh:
            fh.write("rules=0 skills=0 folders=0\n")
        with open(os.path.join(self.home, "candidates", "a.candidate.md"), "w", encoding="utf-8") as fh:
            fh.write("draft\n")
        result = self.run_init("--home", self.home)
        self.assertEqual(result.returncode, 0, result.stderr)
        lines = result.stdout.splitlines()
        self.assertTrue(lines and all(line.startswith("kept ") for line in lines), lines)
        self.assertEqual(len(lines), 1 + len(FOLDERS) + len(COPIES) + 1)
        self.assertEqual(read(level), "rules=0 skills=0 folders=0\n")
        self.assertTrue(os.path.exists(os.path.join(self.home, "candidates", "a.candidate.md")))

    def test_a_kept_home_gains_missing_parts(self):
        os.makedirs(os.path.join(self.home, "candidates"))
        result = self.run_init("--home", self.home)
        self.assertIn(f"kept {self.home}/", result.stdout)
        self.assertIn(f"kept {os.path.join(self.home, 'candidates')}/", result.stdout)
        self.assertIn(f"created {os.path.join(self.home, 'LEVEL')}", result.stdout)

    def test_home_precedence(self):
        env_home = os.path.join(self.root, "from-env")
        flag_home = os.path.join(self.root, "from-flag")
        self.assertEqual(self.run_init(IMPROVE_HOME=env_home).returncode, 0)
        self.assertTrue(os.path.isfile(os.path.join(env_home, "LEVEL")))
        self.assertEqual(self.run_init("--home", flag_home, IMPROVE_HOME=env_home).returncode, 0)
        self.assertTrue(os.path.isfile(os.path.join(flag_home, "LEVEL")))
        work = os.path.join(self.root, "work")
        os.makedirs(work)
        self.assertEqual(self.run_init(cwd=work).returncode, 0)
        self.assertTrue(os.path.isfile(os.path.join(work, "improve", "LEVEL")))

    def test_a_bad_kept_config_is_reported(self):
        self.run_init("--home", self.home)
        with open(os.path.join(self.home, "config.json"), "w", encoding="utf-8") as fh:
            json.dump({"max_changed_line": 5}, fh)
        result = self.run_init("--home", self.home)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stderr, "init: config.json: unknown key 'max_changed_line'\n")

    def test_a_dangling_kept_config_is_reported(self):
        self.run_init("--home", self.home)
        path = os.path.join(self.home, "config.json")
        os.remove(path)
        os.symlink(os.path.join(self.root, "gone.json"), path)
        result = self.run_init("--home", self.home)
        self.assertEqual(result.returncode, 2)
        self.assertIn("init: config.json: it is a link to a file that does not exist", result.stderr)
        self.assertNotIn("point it at", result.stderr)  # promote.py takes no linked config.json

    def test_a_fresh_home_has_real_control_files_and_a_link_is_named(self):
        self.assertEqual(self.run_init("--home", self.home).returncode, 0)
        _common.refuse_linked_controls(self.home)  # what init writes passes as it is
        for name in _common.CONTROL_FILES:
            path = os.path.join(self.home, name)
            kept = os.path.join(self.root, "kept-" + name)
            os.replace(path, kept)
            os.symlink(kept, path)
            with self.assertRaises(_common.CoachError) as caught:
                _common.refuse_linked_controls(self.home)
            self.assertIn(f"{name} in the improve home is a symlink", str(caught.exception))
            self.assertIn("replace the link with the real file", str(caught.exception))
            os.remove(path)
            os.replace(kept, path)
        _common.refuse_linked_controls(self.home)

    def test_refusals(self):
        path = os.path.join(self.root, "a-file")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("x")
        result = self.run_init("--home", path)
        self.assertEqual(result.returncode, 2)
        self.assertIn("is not a folder", result.stderr)
        result = self.run_init("--force")
        self.assertEqual(result.returncode, 2)
        self.assertTrue(result.stderr.startswith("init: unknown argument --force"))
        result = self.run_init("--home")
        self.assertEqual((result.returncode, result.stderr), (2, "init: --home needs a value\n"))

    def test_missing_template(self):
        kit = os.path.join(self.root, "kit", "scripts")
        os.makedirs(kit)
        for name in ("init.py", "_common.py", "_patterns.py"):
            shutil.copy(os.path.join(SCRIPTS, name), kit)
        result = self.run_init("--home", self.home, script=os.path.join(kit, "init.py"))
        self.assertEqual(result.returncode, 2)
        self.assertIn("init: missing template", result.stderr)
        self.assertFalse(os.path.exists(self.home))


class TemplateTests(unittest.TestCase):
    def test_config_template_is_the_defaults(self):
        with open(os.path.join(TEMPLATES, "config.json"), encoding="utf-8") as fh:
            self.assertEqual(json.load(fh), _common.DEFAULTS)

    def test_level_and_ledger_templates(self):
        self.assertEqual(read(os.path.join(TEMPLATES, "LEVEL")), "rules=2 skills=2 folders=2\n")
        self.assertEqual(read(os.path.join(TEMPLATES, "ledger.md")), _common.LEDGER_HEADER)

    def test_readme_template_names_the_folders(self):
        text = read(os.path.join(TEMPLATES, "answer-key-README.md"))
        for word in ("train/", "holdout/", "measures.md", "answer_key.py add", "verify.py holdout", "candidate_sha256",
                     "--backing", "--taste", "replay_runs", "promote.py --due"):
            self.assertIn(word, text)

    def test_measures_template_has_no_rows_and_documents_the_columns(self):
        text = read(os.path.join(TEMPLATES, "measures.md"))
        self.assertIn("| id | counts | command | direction | baseline |", text)
        with tempfile.TemporaryDirectory() as tmp:
            write(os.path.join(tmp, "answer-key", "measures.md"), text)
            self.assertEqual(_common.read_measures(tmp), {})  # the how-to table and the example are not rows
            write(os.path.join(tmp, "answer-key", "measures.md"), text.replace(
                "|---|---|---|---|---|\n",
                "|---|---|---|---|---|\n| M01 | long updates | `grep -c x a.md \\| wc -l` | lower | 9 |\n", 1))
            rows = _common.read_measures(tmp)
            self.assertEqual(list(rows), ["m01"])
            self.assertEqual(rows["m01"]["command"], "`grep -c x a.md | wc -l`")
            self.assertIsNone(_common.measure_problem(rows["m01"]))


class CommonTests(unittest.TestCase):
    def test_unsafe_pattern(self):
        bad = [
            "connect to " + ".".join(["10", "1", "2", "3"]),
            "host " + ".".join(["172", "16", "0", "9"]) + ".",
            "AKIA" + "Q" * 16,
            "-----BEGIN " + "RSA PRIVATE KEY-----",
            "account " + "123456" + "789012",
            "pass" + "word: " + "hunter2hunter2",
            "api" + "_key = " + "abcdef123456",
            "gh" + "p_" + "a" * 36,
        ]
        good = [
            "connect to 192.0.2.10", "or 198.51.100.7", "or 203.0.113.99.", "localhost 127.0.0.1",
            "version 1.2.3", "date 20261128", "token: <your token>", "password: ask first", "secret: $SECRET_NAME",
        ]
        import _patterns
        for text in bad:
            self.assertIsNotNone(_patterns.first_kind(text), text)
        for text in good:
            self.assertIsNone(_patterns.first_kind(text), text)

    def test_apply_blocks_counts_overlaps_and_keeps_crlf(self):
        with self.assertRaises(_common.CandidateError):
            _common.apply_blocks("aaa", [("aa", "b")])
        self.assertEqual(_common.apply_blocks("", [("", "new\n")]), "new\n")
        self.assertEqual(_common.apply_blocks("a\nb\n", [("a\n", "x\n"), ("b\n", "y\n")]), "x\ny\n")
        self.assertEqual(_common.apply_blocks("a\r\nb\r\n", [("a\n", "x\nz\n")]), "x\r\nz\r\nb\r\n")

    def test_split_lines_only_on_newline(self):
        self.assertEqual(_common.split_lines("a\x1eb\u2028c\x85d\ne\n"), ["a\x1eb\u2028c\x85d", "e"])
        self.assertEqual([x for x, _ in _common.markdown_lines("x\x1c## y\n")], ["x\x1c## y"])

    def test_slug_of_is_readable_unique_and_short(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"HOME": os.path.realpath(tmp),
                                                                               "COACH_TEST": "1"}):
            home = os.path.realpath(tmp)
            slug = _common.slug_of(os.path.join(home, "agents", "House Rules.md"))
            self.assertRegex(slug, r"^agents-house-rules-md-[0-9a-f]{12}$")
            pairs = ((os.path.join(home, "notes", "a-b.md"), os.path.join(home, "notes-a", "b.md")),
                     (os.path.join(home, "agents", "\u89c4\u5219.md"), os.path.join(home, "agents", "\u98ce\u683c.md")),
                     ("/x/" + "a" * 200 + "/p.md", "/y/" + "a" * 200 + "/p.md"))
            for one, two in pairs:
                self.assertNotEqual(_common.slug_of(one), _common.slug_of(two))
            self.assertLessEqual(len(_common.slug_of("/x/" + "a" * 200 + ".md")), 80)
            env = {k: v for k, v in os.environ.items() if k not in CLEAR_ENV}
            env.update(HOME=home, COACH_TEST="1", PYTHONDONTWRITEBYTECODE="1")
            cli = subprocess.run([sys.executable, os.path.join(SCRIPTS, "_common.py"), "--slug", "~/agents/House Rules.md"],
                                 capture_output=True, text=True, env=env)
            self.assertEqual((cli.returncode, cli.stdout), (0, slug + "\n"))

    def test_canonical_and_ident(self):
        nfc = unicodedata.normalize("NFC", "caf\u00e9")
        self.assertEqual(_common.ident(unicodedata.normalize("NFD", nfc) + "/A.md"), nfc + "/a.md")
        with tempfile.TemporaryDirectory() as tmp:
            root = os.path.realpath(tmp)
            write(os.path.join(root, "Agents", "house-rules.md"), "x")
            self.assertEqual(_common.canonical(os.path.join(root, "Agents", "house-rules.md")),
                             os.path.join(root, "Agents", "house-rules.md"))
            self.assertEqual(_common.canonical(os.path.join(root, "Agents", "new", "x.md")),
                             os.path.join(root, "Agents", "new", "x.md"))
            loud = os.path.join(root, "AGENTS", "HOUSE-RULES.md")
            if os.path.exists(loud):  # a case-insensitive disk: the on-disk spelling wins
                self.assertEqual(_common.canonical(loud), os.path.join(root, "Agents", "house-rules.md"))
            self.assertTrue(_common.inside(loud, os.path.join(root, "agents")))

    def test_match_any_and_domain_of(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = os.path.realpath(tmp)
            cfg = _common.load_config(home)
            key = os.path.join(home, "answer-key", "train", "L1.md")
            self.assertTrue(_common.match_any(["{home}/answer-key/*"], key, home))
            self.assertTrue(_common.match_any(["{home}/answer-key"], key, home))
            self.assertFalse(_common.match_any(["{home}/candidates/*"], key, home))
            self.assertEqual(_common.domain_of(cfg, "/p/skills/x/SKILL.md"), ("skills", True))
            self.assertEqual(_common.domain_of(cfg, "/p/layout-rules.md"), ("folders", True))
            for name in ("AGENTS.md", "CLAUDE.md", "house-rules.md", "notes.md", "settings.json"):
                self.assertEqual(_common.domain_of(cfg, "/p/" + name), ("rules", True), name)
            cfg["domains"] = []
            self.assertEqual(_common.domain_of(cfg, "/p/notes.md"), ("rules", True))  # fail closed
            user = _common.user_home()  # ~ is env HOME (writing runs refuse one that is not the login home)
            self.assertTrue(_common.match_any(["~/agents/*.md"], os.path.join(user, "agents", "a.md"), home))

    def test_level_of(self):
        with tempfile.TemporaryDirectory() as home:
            self.assertEqual(_common.level_of(home, "rules"), 2)
            write(os.path.join(home, "LEVEL"), "rules=3 skills=3 folders=0 # note\nrules=1\n")
            self.assertEqual(_common.level_of(home, "rules"), 1)  # the lowest value wins
            self.assertEqual(_common.level_of(home, "folders"), 0)
            self.assertEqual(_common.level_of(home, "blog"), 2)  # a missing domain means 2
            self.assertEqual(_common.level_of(home, "RULES"), 1)
            for bad in ("skills=x", "rules = 0", "rules: 0", "rules=0,skills=0", "rules=4"):
                write(os.path.join(home, "LEVEL"), bad + "\n")
                with self.assertRaises(_common.CoachError):
                    _common.level_of(home, "rules")
            write(os.path.join(home, "LEVEL"), "\ufeffrules=0\n")
            self.assertEqual(_common.level_of(home, "rules"), 0)
            write(os.path.join(home, "LEVEL"), "rulez=0\n")
            with self.assertRaises(_common.CoachError):
                _common.level_of(home, "rules", ["rules", "skills"])

    def test_load_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "config.json")
            cfg = _common.load_config(tmp)
            self.assertEqual((cfg["max_changed_lines"], cfg["replay"]["repeat"], cfg["owners"]), (10, 3, []))
            self.assertEqual(cfg["holding"], "~/.local/share/coach-loop/holding")
            write(path, json.dumps({"replay": {"model": "m"}}))
            cfg = _common.load_config(tmp)
            self.assertEqual((cfg["replay"]["model"], cfg["replay"]["max_cases"]), ("m", 6))
            for bad in ({"typo": 1}, {"replay": {"modle": "m"}}, {"max_changed_lines": "10"},
                        {"protected_headings": "(["}, {"owners": [{"match": "*"}]}, {"domains": [{"name": "a b", "match": []}]},
                        {"owners": [{"match": "team-rules.md", "owner": "the team"}]}, {"level3_never": ["agents/locked.md"]},
                        {"read_only": ["answer-key"]}, {"taste_areas": ["style/*"]}, {"holding": "holding"},
                        {"domains": [{"name": "a", "match": ["SKILL.md"]}]}, {"replay": {"repeat": 0}}):
                write(path, json.dumps(bad))
                with self.assertRaises(_common.ConfigError, msg=bad):
                    _common.load_config(tmp)
            write(path, "{not json")
            with self.assertRaises(_common.ConfigError):
                _common.load_config(tmp)
            os.remove(path)
            write(os.path.join(tmp, "LEVEL"), "rules=2\n")
            with self.assertRaises(_common.ConfigError):  # an initialized home without its config
                _common.load_config(tmp)

    def test_read_score_and_parse_candidate(self):
        with tempfile.TemporaryDirectory() as tmp:
            cand = os.path.join(tmp, "a.candidate.md")
            write(cand, "---\ntarget: ~/x.md\nbacking: inferred   # why\nchange: add a # sign\n---\n"
                        "<<<<<<< FIND\nx\n=======\ny\n>>>>>>> REPLACE\n")
            head, blocks = _common.parse_candidate(cand)
            self.assertEqual(head["backing"], "inferred")
            self.assertEqual(head["change"], "add a # sign")
            self.assertEqual(blocks, [("x\n", "y\n")])
            self.assertEqual(_common.read_score(cand), {})
            write(os.path.join(tmp, "a.score"), "result: PASS  \nlive: 1/2\n")
            self.assertEqual(_common.read_score(cand), {"result": "PASS", "live": "1/2"})

    def test_a_long_run_of_spaces_in_a_header_parses_fast(self):
        with tempfile.TemporaryDirectory() as tmp:
            cand = os.path.join(tmp, "a.candidate.md")
            write(cand, "---\nchange: x" + " " * 40000 + "y\n---\n<<<<<<< FIND\nx\n=======\ny\n>>>>>>> REPLACE\n")
            start = time.monotonic()
            head, _blocks = _common.parse_candidate(cand)
            self.assertLess(time.monotonic() - start, 1.0)
            self.assertTrue(head["change"].endswith("y"))

    def test_test_env_counts_only_with_coach_test(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"COACH_TODAY": "2099-01-01",
                                                                                "HOME": tmp}):
            os.environ.pop("COACH_TEST", None)
            self.assertNotEqual(_common.today().isoformat(), "2099-01-01")
            with self.assertRaises(_common.CoachError):
                _common.refuse_test_env()
            os.environ["COACH_TEST"] = "1"
            self.assertEqual(_common.today().isoformat(), "2099-01-01")
            _common.refuse_test_env()
            os.environ["HOME"] = "/"  # the label never counts for a home outside the temp folders
            self.assertNotEqual(_common.today().isoformat(), "2099-01-01")
            with self.assertRaises(_common.CoachError):
                _common.refuse_test_env()


class SecondRoundTests(unittest.TestCase):
    """Regression tests: home from the user database, firmlinks, the key hash, listed domains."""

    def test_home_is_env_home_and_a_moved_one_is_refused_outside_test_mode(self):
        import pwd
        own = pwd.getpwuid(os.getuid()).pw_dir
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"HOME": os.path.realpath(tmp)}):
            os.environ.pop("COACH_TEST", None)
            self.assertEqual(_common.login_home(), os.path.realpath(tmp))  # one rule: ~ is HOME, as in the hooks
            with self.assertRaises(_common.CoachError) as err:
                _common.refuse_moved_home()
            self.assertIn("not your login home", str(err.exception))
            os.environ["COACH_TEST"] = "1"
            _common.refuse_moved_home()  # the tests' own temp HOME
            self.assertEqual(_common.user_home(), os.path.realpath(tmp))
            os.environ["HOME"] = own
            os.environ.pop("COACH_TEST")
            _common.refuse_moved_home()
            self.assertEqual(_common.real("~/x.md"), os.path.realpath(os.path.join(own, "x.md")))

    @unittest.skipUnless(os.path.isdir(_common.FIRMLINK_ROOT), "macOS firmlinks only")
    def test_canonical_resolves_a_firmlink_spelling(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = os.path.realpath(tmp)
            alt = _common.FIRMLINK_ROOT + root
            if not os.path.exists(alt) or not os.path.samefile(alt, root):
                self.skipTest("the temp folder is not under a firmlink")
            write(os.path.join(root, "a", "AGENTS.md"), "x")
            self.assertEqual(_common.canonical(os.path.join(alt, "a", "AGENTS.md")), os.path.join(root, "a", "AGENTS.md"))
            self.assertEqual(_common.canonical(os.path.join(alt, "a", "new", "x.md")),
                             os.path.join(root, "a", "new", "x.md"))
            self.assertEqual(_common.unfirmlink("/elsewhere/x"), "/elsewhere/x")

    def test_key_sha256_covers_every_case_file_name_and_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            for split in ("train", "holdout"):
                os.makedirs(os.path.join(tmp, "answer-key", split))
            first = _common.key_sha256(tmp)
            write(os.path.join(tmp, "answer-key", "train", "L1.md"), "# L1: a\n\n## L1-c1\n")
            second = _common.key_sha256(tmp)
            write(os.path.join(tmp, "answer-key", "holdout", "H1.md"), "# H1: b\n\n## H1-c1\n")
            third = _common.key_sha256(tmp)
            self.assertEqual(len({first, second, third}), 3)
            os.rename(os.path.join(tmp, "answer-key", "holdout", "H1.md"), os.path.join(tmp, "answer-key", "holdout", "H2.md"))
            self.assertNotEqual(_common.key_sha256(tmp), third)  # names count too
            write(os.path.join(tmp, "answer-key", "measures.md"), "| id |\n")
            write(os.path.join(tmp, "answer-key", "holdout", ".versions", "x.md"), "old")
            fourth = _common.key_sha256(tmp)
            write(os.path.join(tmp, "answer-key", "holdout", ".notes.md"), "hidden")
            self.assertEqual(_common.key_sha256(tmp), fourth)  # hidden files and folders are not cases

    def test_listed_domain_and_the_default_domain(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = _common.load_config(os.path.realpath(tmp))
            self.assertEqual(_common.listed_domain(cfg, "/p/AGENTS.md")["name"], "rules")
            self.assertIsNone(_common.listed_domain(cfg, "/p/.mcp.json"))
            self.assertEqual(_common.domain_of(cfg, "/p/.mcp.json"), ("rules", True))

    def test_max_added_chars_is_a_checked_config_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(_common.load_config(tmp)["max_added_chars"], 2000)
            for bad in ("2000", -1, 1.5):
                write(os.path.join(tmp, "config.json"), json.dumps({"max_added_chars": bad}))
                with self.assertRaises(_common.ConfigError):
                    _common.load_config(tmp)


class ThirdRoundTests(unittest.TestCase):
    """Regression tests: the kernel's name for a path, glob characters in a home, the domain
    folder rule, replay.pass_env and the answer key init.py locks."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(lambda: subprocess.run(["chmod", "-R", "u+w", tmp.name], check=False))
        self.root = os.path.realpath(tmp.name)

    def test_canonical_never_names_a_file_by_another_hard_link(self):
        one, two = os.path.join(self.root, "a", "one.md"), os.path.join(self.root, "b", "two.md")
        write(one, "x")
        os.makedirs(os.path.dirname(two))
        os.link(one, two)
        for _ in range(2):
            self.assertEqual(_common.canonical(two), two)
            self.assertEqual(_common.canonical(one), one)
        getpath = getattr(getattr(_common, "fcntl", None), "F_GETPATH", None)
        if getpath is not None:  # the kernel names such a file by the link looked up last: never asked
            self.assertIsNone(_common._named_part(two, getpath))
            self.assertEqual(_common._named_part(os.path.dirname(two), getpath), os.path.dirname(two))
        with mock.patch.object(_common, "fcntl", None):  # no F_GETPATH: folders are listed instead
            self.assertEqual(_common.canonical(os.path.join(self.root, "a", "new", "x.md")),
                             os.path.join(self.root, "a", "new", "x.md"))
            self.assertEqual(_common.canonical(one), one)

    def test_canonical_names_a_vol_spelling_by_its_real_path(self):
        import fcntl
        if not os.path.isdir("/.vol") or getattr(fcntl, "F_GETPATH", None) is None:
            self.skipTest("macOS /.vol/ and F_GETPATH only")
        path = os.path.join(self.root, "Agents", "AGENTS.md")
        write(path, "x")
        info = os.stat(os.path.dirname(path))
        vol = f"/.vol/{info.st_dev}/{info.st_ino}"
        self.assertEqual(_common.canonical(vol + "/AGENTS.md"), path)
        self.assertEqual(_common.canonical(vol + "/new/x.md"), os.path.join(self.root, "Agents", "new", "x.md"))
        self.assertTrue(_common.volfs(vol))
        self.assertFalse(_common.volfs(self.root))
        self.assertFalse(_common.volfs("/.volume/x"))

    def test_glob_characters_in_a_home_are_plain_characters(self):
        user = os.path.join(self.root, "work [old] ?*", "user")
        home = os.path.join(user, "improve")
        write(os.path.join(home, "answer-key", "train", "L01.md"), "# L01: a\n")
        target = os.path.join(user, "proj", "AGENTS.md")
        with mock.patch.dict(os.environ, {"HOME": user, "COACH_TEST": "1"}):
            self.assertTrue(_common.match_any(["~/proj/*"], target, home))
            self.assertTrue(_common.match_any(["~/proj"], target, home))
            self.assertFalse(_common.match_any(["~/projects/*"], target, home))
            self.assertTrue(_common.match_any(["{home}/answer-key/*"], os.path.join(home, "answer-key", "x.md"), home))
            self.assertFalse(_common.match_any(["~/proj/*"], os.path.join(self.root, "work o", "user", "proj", "a.md"), home))
            self.assertTrue(_common.match_any(["{home}/../proj/*.md"], target, home))
            self.assertEqual(_common.expand_paths(["{home}/answer-key"], home), [os.path.join(home, "answer-key")])
            self.assertEqual(_common.expand_paths(["{home}/answer-key/*"], home), [os.path.join(home, "answer-key", "train")])
            self.assertEqual(_common.expand_path("~/.cache/g.tsv", home), os.path.join(user, ".cache", "g.tsv"))
            _common.lock_read_only(_common.load_config(home), home)
            self.assertFalse(os.stat(os.path.join(home, "answer-key", "train", "L01.md")).st_mode & 0o222)

    def test_a_domain_lists_the_target_path_itself_only(self):
        cfg = _common.load_config(self.root)
        self.assertEqual(_common.listed_domain(cfg, "/p/.claude/rules/AGENTS.md")["name"], "rules")
        self.assertIsNone(_common.listed_domain(cfg, "/p/.claude/rules/AGENTS.md/common.md"))
        self.assertIsNone(_common.listed_domain(cfg, "/p/skills/x/SKILL.md/extra.md"))
        cfg["domains"] = [{"name": "wiki", "match": ["/w"], "replay": False}]
        self.assertIsNone(_common.listed_domain(cfg, "/w/page.md"))
        self.assertTrue(_common.match_any(["/w"], "/w/page.md", None))  # other lists keep the folder rule

    def test_replay_pass_env_is_a_checked_config_key(self):
        self.assertEqual(_common.load_config(self.root)["replay"]["pass_env"], [])
        write(os.path.join(self.root, "config.json"), json.dumps({"replay": {"pass_env": ["MY_LOGIN"]}}))
        self.assertEqual(_common.load_config(self.root)["replay"]["pass_env"], ["MY_LOGIN"])
        shown = subprocess.run([sys.executable, os.path.join(SCRIPTS, "_common.py"), "--home", self.root],
                               capture_output=True, text=True)
        self.assertEqual(shown.returncode, 0, shown.stderr)
        self.assertEqual(json.loads(shown.stdout)["replay"]["pass_env"], ["MY_LOGIN"])
        for bad in ("MY_LOGIN", ["two words"], [1], ["9LIVES"], [""]):
            write(os.path.join(self.root, "config.json"), json.dumps({"replay": {"pass_env": bad}}))
            with self.assertRaises(_common.ConfigError) as err:
                _common.load_config(self.root)
            self.assertIn("replay.pass_env must be a list of environment variable names", str(err.exception))

    @unittest.skipIf(hasattr(os, "geteuid") and os.geteuid() == 0, "root ignores write bits")
    def test_init_locks_the_answer_key_and_the_documented_measures_edit_still_works(self):
        home = os.path.join(self.root, "improve")
        env = {k: v for k, v in os.environ.items() if k not in CLEAR_ENV}
        env.update(HOME=os.path.join(self.root, "user"), PYTHONDONTWRITEBYTECODE="1")
        for _ in range(2):  # a second run keeps the key locked
            result = subprocess.run([sys.executable, INIT, "--home", home], capture_output=True, text=True, env=env)
            self.assertEqual(result.returncode, 0, result.stderr)
            key = os.path.join(home, "answer-key")
            for root, dirs, files in os.walk(key):
                for name in [root] + [os.path.join(root, f) for f in files]:
                    self.assertFalse(os.stat(name).st_mode & 0o222, name)
            for rel in ("LEVEL", "config.json", "ledger.md", "candidates"):
                self.assertTrue(os.stat(os.path.join(home, rel)).st_mode & 0o200, rel)
        text = read(os.path.join(key, "measures.md"))
        for step in text.splitlines():
            step = step.strip()
            if step.startswith("chmod u+w"):
                subprocess.run(step.split(), cwd=home, check=True)
        fd, new = tempfile.mkstemp(dir=key)  # an editor that writes a new file, then renames it
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text.replace("|---|---|---|---|---|\n", "|---|---|---|---|---|\n| M01 | a | `echo 1` | lower | 1 |\n", 1))
        os.replace(new, os.path.join(key, "measures.md"))
        for step in text.splitlines():
            step = step.strip()
            if step.startswith("chmod a-w"):
                subprocess.run(step.split(), cwd=home, check=True)
        self.assertIn("m01", _common.read_measures(home))
        self.assertFalse(os.stat(key).st_mode & 0o222)
        self.assertFalse(os.stat(os.path.join(key, "measures.md")).st_mode & 0o222)


class MeasuresEditTests(unittest.TestCase):
    @unittest.skipIf(hasattr(os, "geteuid") and os.geteuid() == 0, "root ignores write bits")
    def test_the_documented_steps_allow_an_editor_that_renames(self):
        text = read(os.path.join(TEMPLATES, "measures.md"))
        unlock, lock = "chmod u+w answer-key answer-key/measures.md", "chmod a-w answer-key answer-key/measures.md"
        self.assertIn(unlock, text)
        self.assertIn(lock, text)
        with tempfile.TemporaryDirectory() as tmp:
            key = os.path.join(tmp, "answer-key")
            write(os.path.join(key, "measures.md"), text)
            _common.lock_tree(key)

            def save():  # what sed -i and many editors do: write a new file, then rename it over the old one
                fd, new = tempfile.mkstemp(dir=key)
                with os.fdopen(fd, "w", encoding="utf-8") as fh:
                    fh.write(text.replace("|---|---|---|---|---|\n", "|---|---|---|---|---|\n| M01 | a | `echo 1` | lower | 1 |\n", 1))
                os.replace(new, os.path.join(key, "measures.md"))

            subprocess.run(["chmod", "u+w", os.path.join(key, "measures.md")], check=True)
            with self.assertRaises(PermissionError):  # the old advice: the file alone is not enough
                save()
            for step in (unlock, lock):
                if step == lock:
                    save()
                subprocess.run(step.split(), cwd=tmp, check=True)
            self.assertIn("m01", _common.read_measures(tmp))
            self.assertFalse(os.stat(key).st_mode & 0o222)
            os.chmod(key, 0o700)


if __name__ == "__main__":
    unittest.main()
