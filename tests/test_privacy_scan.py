"""Tests for scripts/privacy_scan.py.

Every sample hit is built at run time from pieces (see j()), so this file
passes the scan itself and holds nothing that a push-time secret scanner
would block. Fixtures live in temp folders; HOME points at a temp folder.
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _homeguard  # noqa: E402,F401  (first: a temp HOME only, and the home watched)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "privacy_scan.py")
HIT = re.compile(r"^(.*):(\d+): ([a-z0-9-]+): (.*)$")
HAS_GIT = shutil.which("git") is not None


def j(*parts):
    """Join pieces at run time, so no sample hit is written in this file."""
    return "".join(parts)


EMAIL = j("robin.k", "@", "mail-host", ".io")
IP = ".".join(["10", "20", "30", "40"])
NUMBER = j("765", "4321")
NOREPLY = j("1234", "5678", "+robin", "@", "users.noreply.github.com")
HAN = "\u793a\u4f8b"  # a two-character CJK word

SAMPLES = {
    "email": EMAIL,
    "ipv4": IP,
    "aws-key": j("AK", "IA", "QWERTYUIOPASDFGH"),
    "github-token": j("gh", "p_", "aB3dE5fG7h" * 4),
    "slack-token": j("xo", "xb-", "2468-aB3dE5fG7h"),
    "anthropic-key": j("s", "k-ant-", "api03-", "aB3dE5fG7h" * 3),
    "openai-key": j("s", "k-proj-", "aB3dE5fG7h" * 3),
    "google-key": j("AI", "za", "Sy", "aB3dE5fG7h" * 4),
    "jwt": j("ey", "JhbGciOiJIUzI1NiJ9", ".", "ey", "JzdWIiOiIxMjM0NSJ9", ".", "c2lnbmF0dXJlXzEyMw"),
    "private-key": j("-----BEGIN ", "RSA PRIVATE", " KEY-----"),
    "secret-assignment": j("api", "_key = ", '"', "aB3dE5fG7h", '"'),
    "account-number": j("4321", "8765", "2109"),
    "long-number": NUMBER,
    "home-path": j("/", "Users", "/robin/notes"),
    "s3-bucket": j("s3", "://", "private-bucket/x"),
    "arn": j("ar", "n:aws", ":s3:::private-bucket"),
}

CLEAN_TEXT = "\n".join([
    "Write to robin@example.com or team@mail.example.org; bots use noreply@github.com.",
    "Clone with git@github.com:OWNER/coach-loop.git",
    "Servers 192.0.2.10, 198.51.100.7 and 203.0.113.9; local 127.0.0.1 and 0.0.0.0.",
    "Dates 2026-11-28, 20261128 and 202611281530; pi is 3.14159265; v1.2.3; 999.1.1.1",
    "Hex deadbeef1234567cafe; paths ~/notes, $HOME/notes, /path/to/project, <your-project>",
    "Bucket s3://example-bucket/data",
    "token = os.environ.get('X')",
    "secret = hashlib.sha256(data)",
    "api_key = args.key",
    'password = "<your-password>"',
    "token: ${{ secrets.GITHUB_TOKEN }}",
    "",
])


class ScanCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = os.path.realpath(tmp.name)
        self.tree = self.mkdir("tree")
        home = self.mkdir("home")
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update(
            HOME=home, XDG_CONFIG_HOME=os.path.join(home, ".config"), GIT_CONFIG_NOSYSTEM="1",
            GIT_AUTHOR_NAME="Test Writer", GIT_AUTHOR_EMAIL="writer@example.com",
            GIT_COMMITTER_NAME="Test Writer", GIT_COMMITTER_EMAIL="writer@example.com",
        )

    def mkdir(self, *parts):
        path = os.path.join(self.tmp, *parts)
        os.makedirs(path, exist_ok=True)
        return path

    def write(self, rel, text, base=None):
        path = os.path.join(base or self.tree, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if isinstance(text, bytes):
            with open(path, "wb") as f:
                f.write(text)
        else:
            with open(path, "w", encoding="utf-8") as f:
                f.write(text)
        return path

    def scan(self, *args, cwd=None):
        return subprocess.run([sys.executable, SCRIPT, *args], cwd=cwd or self.tree, env=self.env,
                              capture_output=True, text=True, timeout=120)

    def hits(self, proc):
        out = []
        for line in proc.stdout.splitlines()[:-1]:
            m = HIT.match(line)
            self.assertIsNotNone(m, f"bad output line: {line!r}")
            out.append((m.group(1), int(m.group(2)), m.group(3)))
        return out

    def assert_summary(self, proc, n):
        last = proc.stdout.splitlines()[-1]
        self.assertRegex(last, rf"^privacy-scan: {n} hit\(s\) in \S")
        self.assertEqual(last.endswith(" (clean)"), n == 0)
        self.assertEqual(proc.returncode, 1 if n else 0, proc.stdout + proc.stderr)

    def assert_refused(self, proc):
        self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
        lines = proc.stderr.strip().splitlines()
        self.assertEqual(len(lines), 1, proc.stderr)
        self.assertTrue(lines[0].startswith("privacy-scan: "), proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)


class BuiltInPatterns(ScanCase):
    def test_clean_tree(self):
        self.write("notes.md", CLEAN_TEXT)
        self.write("empty.txt", "")
        proc = self.scan(".")
        self.assertEqual(self.hits(proc), [])
        self.assert_summary(proc, 0)

    def test_every_kind_is_a_hit_and_masked(self):
        for kind, sample in SAMPLES.items():
            self.write(f"{kind}.txt", f"first line\nsee {sample} here\n")
        proc = self.scan(".")
        found = self.hits(proc)
        for kind, sample in SAMPLES.items():
            self.assertIn((f"{kind}.txt", 2, kind), found, proc.stdout)
            self.assertNotIn(sample, proc.stdout)
        for line in proc.stdout.splitlines()[:-1]:
            self.assertRegex(line, r": \S{2}\*{3,}$")
        self.assert_summary(proc, len(found))

    def test_long_number_followed_by_period_or_comma(self):
        self.write("ids.txt", "\n".join([
            f"id {NUMBER}.", f"id {NUMBER}, then more", f"id {NUMBER}", f"({NUMBER},{NUMBER})",
            f"ratio {NUMBER}.5", f"\u7f16\u53f7{NUMBER}\u3002", "",
        ]))
        proc = self.scan(".")
        self.assertEqual([(n, k) for _, n, k in self.hits(proc)],
                         [(1, "long-number"), (2, "long-number"), (3, "long-number"),
                          (4, "long-number"), (4, "long-number"), (5, "long-number"), (6, "long-number")])

    def test_home_paths_on_every_os(self):
        paths = [
            j("/", "Users", "/robin/notes"),
            j("/", "home", "/robin/notes"),
            j("C:", "\\", "Users", "\\", "robin", "\\", "notes"),
            j("C:", "\\\\", "Users", "\\\\", "robin"),
            j("D:", "/", "Users", "/robin"),
        ]
        self.write("paths.txt", "\n".join(f"open {p} now" for p in paths) + "\n")
        proc = self.scan(".")
        self.assertEqual([(n, k) for _, n, k in self.hits(proc)], [(i, "home-path") for i in range(1, 6)])

    def test_email_and_ip_rules(self):
        self.write("a.txt", "\n".join([
            NOREPLY,
            ".".join(["192", "168", "1", "20"]),
            j("robin", "@", "example", ".co"),
            "",
        ]))
        proc = self.scan(".")
        self.assertEqual([(n, k) for _, n, k in self.hits(proc)], [(1, "email"), (2, "ipv4"), (3, "email")])

    def test_binary_files(self):
        self.write("nul.dat", b"text\x00more")
        self.write("latin.txt", b"caf\xe9")
        proc = self.scan(".")
        self.assertEqual(sorted(self.hits(proc)), [("latin.txt", 0, "binary-file"), ("nul.dat", 0, "binary-file")])
        self.assertIn("cannot be checked", proc.stdout)

    def test_file_and_folder_names(self):
        folder = j("robin", "@", "mail-host", ".io")
        self.write(os.path.join(folder, "x.md"), "fine\n")
        self.write(os.path.join(folder, "y.md"), "fine\n")
        self.write(IP + ".log", "fine\n")
        proc = self.scan(".")
        self.assertEqual(sorted(self.hits(proc)), sorted([(folder, 0, "email"), (IP + ".log", 0, "ipv4")]))

    def test_skips_git_caches_and_finder_files(self):
        self.write(os.path.join(".git", "config"), f"url = {IP}\n")
        self.write(os.path.join("__pycache__", "x.pyc"), b"\x00\x01")
        self.write(".DS_Store", b"\x00\x01")
        self.write("ok.md", "fine\n")
        proc = self.scan(".")
        self.assert_summary(proc, 0)

    @unittest.skipUnless(hasattr(os, "symlink"), "no symlinks")
    def test_symlink_is_scanned_as_its_target(self):
        os.symlink(j("/", "Users", "/robin/secret-notes"), os.path.join(self.tree, "link"))
        proc = self.scan(".")
        self.assertEqual(self.hits(proc), [("link", 1, "home-path")])

    def test_single_file_argument(self):
        path = self.write("one.txt", f"x {EMAIL}\n")
        proc = self.scan(path, cwd=self.tmp)
        self.assertEqual([(n, k) for _, n, k in self.hits(proc)], [(1, "email")])


class DenyFile(ScanCase):
    def deny(self, *entries):
        return self.write("deny.txt", "\n".join(entries) + "\n", base=self.mkdir("private"))

    def test_entry_kinds(self):
        deny = self.deny("# robin", "trail notes", "=Robin", "re:acct-[0-9]{3}", HAN)
        self.write("n.md", "\n".join([
            "Trail-Notes", "trail_notes", "TRAIL NOTES", "trailnotes",
            "mytrail notes", "robin", "Robin", "Robins", "acct-123",
            f"\u8fd9\u662f{HAN}\u6587\u5b57", "",
        ]))
        proc = self.scan(".", "--deny-file", deny)
        self.assertEqual([(n, k) for _, n, k in self.hits(proc)],
                         [(1, "deny"), (2, "deny"), (3, "deny"), (4, "deny"), (7, "deny"), (9, "deny"), (10, "deny")])

    def test_names_and_placeholders(self):
        deny = self.deny("trail notes", "robin")
        self.write("trail-notes-draft.md", "mail robin@example.com\n")
        proc = self.scan(".", "--deny-file", deny)
        self.assertEqual(self.hits(proc), [("trail-notes-draft.md", 0, "deny"), ("trail-notes-draft.md", 1, "deny")])

    def test_deny_file_inside_the_tree_is_refused(self):
        deny = self.write("deny.txt", "robin\n")
        proc = self.scan(".", "--deny-file", deny)
        self.assert_refused(proc)
        self.assertEqual(proc.stdout, "")

    def test_bad_or_missing_deny_file(self):
        self.assert_refused(self.scan(".", "--deny-file", self.deny("re:(")))
        self.assert_refused(self.scan(".", "--deny-file", os.path.join(self.tmp, "nope.txt")))


class AllowFile(ScanCase):
    def test_entry_allows_one_line(self):
        self.write("notes.md", f"intro\nserver {IP}\nagain {IP}\n")
        allow = self.write("allow.txt", f"notes.md:2:{IP}\n", base=self.mkdir("private"))
        proc = self.scan(".", "--allow-file", allow)
        self.assertEqual(self.hits(proc), [("notes.md", 3, "ipv4")])

    def test_allow_file_inside_the_tree_allows_its_own_lines(self):
        self.write("notes.md", f"server {IP}\n")
        allow = self.write(".privacy-allow", f"# documented test server\nnotes.md:1:server {IP}\n")
        proc = self.scan(".", "--allow-file", allow)
        self.assert_summary(proc, 0)

    def test_malformed_allow_file(self):
        allow = self.write("allow.txt", "notes.md:two:x\n", base=self.mkdir("private"))
        self.assert_refused(self.scan(".", "--allow-file", allow))


@unittest.skipUnless(HAS_GIT, "git is not installed")
class History(ScanCase):
    def setUp(self):
        super().setUp()
        self.git("init", "-q")
        self.git("config", "commit.gpgsign", "false")
        self.git("config", "tag.gpgsign", "false")

    def git(self, *args, check=True, **env):
        proc = subprocess.run(["git", "-C", self.tree, *args], env=dict(self.env, **env),
                              capture_output=True, text=True, timeout=60)
        if check and proc.returncode != 0:
            self.fail(f"git {' '.join(args)}: {proc.stderr}")
        return proc

    def commit(self, message, **env):
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", message, **env)

    def test_removed_text_is_found_only_with_history(self):
        self.write("notes.md", f"intro\nserver {IP}\n")
        self.commit("add notes")
        self.write("notes.md", "intro\n")
        self.commit("remove the server line")
        self.assert_summary(self.scan("."), 0)
        proc = self.scan("--history", ".")
        found = self.hits(proc)
        self.assertEqual(len(found), 1, proc.stdout)
        where, line, kind = found[0]
        self.assertRegex(where, r"^[0-9a-f]{4,}:notes\.md$")
        self.assertEqual((line, kind), (2, "ipv4"))
        self.assertNotIn(IP, proc.stdout)

    def test_messages_authors_and_committers(self):
        self.write("a.md", "fine\n")
        self.commit(f"subject\n\nreported by {EMAIL}")
        self.commit("by someone", GIT_AUTHOR_EMAIL=j("ro", "bin", "@", "mail-host", ".io"))
        proc = self.scan("--history", ".")
        found = sorted((w.split(" ", 1)[1], n, k) for w, n, k in self.hits(proc))
        self.assertEqual(found, [("(author)", 0, "email"), ("(message)", 3, "email")])

    def test_noreply_addresses_need_the_flag(self):
        self.write("a.md", "fine\n")
        self.commit("web edit", GIT_AUTHOR_EMAIL=NOREPLY, GIT_COMMITTER_EMAIL=NOREPLY)
        self.commit("merged on the site", GIT_COMMITTER_NAME="GitHub", GIT_COMMITTER_EMAIL="noreply@github.com")
        proc = self.scan("--history", ".")
        self.assertEqual(sorted(w.split(" ", 1)[1] for w, _, _ in self.hits(proc)), ["(author)", "(committer)"])
        self.assert_summary(self.scan("--history", "--allow-noreply", "."), 0)

    def test_bot_noreply_and_support_address_need_the_flag(self):
        bot = j("4969", "9333", "+trail-bot[bot]", "@", "users.noreply.github.com")
        support = j("support", "@", "github.com")
        self.write("a.md", "fine\n")
        self.commit(f"bump the action\n\nSigned-off-by: trail-bot[bot] <{support}>\n"
                    f"Co-authored-by: trail-bot[bot] <{bot}>", GIT_AUTHOR_NAME="trail-bot[bot]", GIT_AUTHOR_EMAIL=bot)
        proc = self.scan("--history", ".")
        found = sorted((w.split(" ", 1)[1], n, k) for w, n, k in self.hits(proc))
        # the whole bot address is one email hit; its ID is never reported as a long number
        self.assertEqual(found, [("(author)", 0, "email"), ("(message)", 3, "email"), ("(message)", 4, "email")])
        self.assert_summary(self.scan("--history", "--allow-noreply", "."), 0)
        self.commit(f"note\n\nask {support} or {bot} for help")  # not a trailer line: still hits
        proc = self.scan("--history", "--allow-noreply", ".")
        found = [(w.split(" ", 1)[1], n, k) for w, n, k in self.hits(proc)]
        self.assertEqual(found, [("(message)", 3, "email")] * 2)

    def test_author_name_and_deny_file_in_the_repo(self):
        self.write("a.md", "fine\n")
        self.commit("first", GIT_AUTHOR_NAME="Robin")
        deny = self.write("deny.txt", "=Robin\n", base=self.mkdir("private"))
        proc = self.scan("--history", "--deny-file", deny, ".")
        self.assertEqual([(w.split(" ", 1)[1], k) for w, _, k in self.hits(proc)], [("(author)", "deny")])
        inner = self.write("deny.txt", "=Robin\n", base=self.mkdir("tree", "private"))
        self.write("sub/b.md", "fine\n")
        self.assert_refused(self.scan("--history", "--deny-file", inner, "sub"))

    def test_deleted_file_names_and_binaries(self):
        self.write(IP + ".log", "fine\n")
        self.write("pic.dat", b"\x00\x01\x02")
        self.commit("add")
        os.remove(os.path.join(self.tree, IP + ".log"))
        os.remove(os.path.join(self.tree, "pic.dat"))
        self.commit("remove")
        self.assert_summary(self.scan("."), 0)
        found = sorted((w.split(":", 1)[1], n, k) for w, n, k in self.hits(self.scan("--history", ".")))
        self.assertEqual(found, [(IP + ".log", 0, "ipv4"), ("pic.dat", 0, "binary-file")])

    def test_merge_resolution_is_scanned(self):
        self.write("f.md", "a\nbase\n")
        self.commit("base")
        self.git("checkout", "-q", "-b", "side")
        self.write("f.md", "a\nside\n")
        self.commit("side")
        self.git("checkout", "-q", "-")
        self.write("f.md", "a\nmain\n")
        self.commit("main")
        self.git("merge", "-q", "side", check=False)
        self.write("f.md", f"a\nresolved {NUMBER}\n")
        self.commit("merge side")
        self.write("f.md", "a\nclean\n")
        self.commit("tidy")
        found = self.hits(self.scan("--history", "."))
        self.assertEqual([(w.split(":", 1)[1], n, k) for w, n, k in found], [("f.md", 2, "long-number")])

    def test_tag_messages_and_ref_names(self):
        self.write("a.md", "fine\n")
        self.commit("first")
        self.git("tag", "-a", "v0.1.0", "-m", f"release\n\nthanks {EMAIL}")
        self.git("branch", j("fix-", NUMBER))
        found = sorted((w.split(" ", 1)[1], k) for w, _, k in self.hits(self.scan("--history", ".")))
        self.assertEqual(found, [("(ref name)", "long-number"), ("(tag message)", "email")])

    def test_allow_entry_covers_history(self):
        self.write("notes.md", f"intro\nserver {IP}\n")
        self.commit("add notes")
        allow = self.write("allow.txt", f"notes.md:2:{IP}\n", base=self.mkdir("private"))
        self.assert_summary(self.scan("--history", "--allow-file", allow, "."), 0)

    def test_subfolder_history_is_limited_to_it(self):
        self.write("a/x.md", f"server {IP}\n")
        self.write("b/y.md", "fine\n")
        self.commit("add")
        self.write("a/x.md", "fine\n")
        self.commit("clean a")
        self.assert_summary(self.scan("--history", "b"), 0)
        self.assert_summary(self.scan("--history", "a"), 1)

    def test_gitignored_files_are_skipped(self):
        self.write(".gitignore", "local.env\nbuild/\n")
        self.write("local.env", f"host={IP}\n")
        self.write("build/out.bin", b"\x00")
        self.write("draft.md", f"host {IP}\n")
        found = self.hits(self.scan("."))
        self.assertEqual(found, [("draft.md", 1, "ipv4")])

    def test_tracked_caches_and_finder_files_are_hits(self):
        # a committed .pyc keeps its absolute source path and a .DS_Store keeps folder names
        self.write(".gitignore", "__pycache__/\n.DS_Store\n")
        pyc = b"\x00" + j("/", "Users", "/robin").encode()
        self.write(os.path.join("scripts", "__pycache__", "a.cpython-39.pyc"), pyc)
        self.write(os.path.join("docs", ".DS_Store"), b"\x00\x00Bud1")
        self.git("add", ".gitignore")
        self.git("add", "-f", os.path.join("scripts", "__pycache__", "a.cpython-39.pyc"),
                 os.path.join("docs", ".DS_Store"))
        self.commit("add")
        self.write(os.path.join("scripts", "__pycache__", "b.cpython-39.pyc"), b"\x00")  # untracked: skipped
        self.write(os.path.join("lib", "__pycache__", "c.pyc"), b"\x00")
        self.write(".DS_Store", b"\x00")
        found = sorted(self.hits(self.scan(".")))
        self.assertEqual(found, [(os.path.join("docs", ".DS_Store"), 0, "binary-file"),
                                 (os.path.join("scripts", "__pycache__", "a.cpython-39.pyc"), 0, "binary-file")])

    def test_history_needs_a_repo(self):
        other = self.mkdir("plain")
        self.write("a.md", "fine\n", base=other)
        self.assert_refused(self.scan("--history", other, cwd=self.tmp))


class Cli(ScanCase):
    def test_usage_errors(self):
        self.assert_refused(self.scan("--nope"))
        self.assert_refused(self.scan(os.path.join(self.tmp, "missing")))

    def test_default_path_is_the_kit(self):
        kit = self.mkdir("kit", "scripts")
        shutil.copy(SCRIPT, kit)
        shutil.copy(os.path.join(ROOT, "scripts", "_patterns.py"), kit)
        self.write("notes.txt", f"server {IP}\n", base=os.path.dirname(kit))
        proc = subprocess.run([sys.executable, os.path.join(kit, "privacy_scan.py")], cwd=self.tmp,
                              env=self.env, capture_output=True, text=True, timeout=60)
        found = self.hits(proc)
        self.assertEqual(len(found), 1, proc.stdout)
        self.assertTrue(found[0][0].endswith("notes.txt"))

    def test_own_files_pass_the_scan(self):
        own = [os.path.relpath(p, ROOT) for p in
               (SCRIPT, os.path.abspath(__file__), os.path.join(ROOT, ".github", "workflows", "ci.yml"))
               if os.path.exists(p)]
        proc = self.scan(*own, cwd=ROOT)
        self.assert_summary(proc, 0)


if __name__ == "__main__":
    unittest.main()
