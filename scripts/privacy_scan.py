#!/usr/bin/env python3
r"""Scan files, file names and git history for text that must not be shared.

Usage:
  privacy_scan.py [PATH ...] [--deny-file FILE] [--allow-file FILE]
                  [--history] [--allow-noreply]

  PATH             files or folders to scan (default: the repo this script is in).
                   Skipped: .git, files git ignores, and __pycache__ folders and
                   .DS_Store files that git does not track. A tracked one is
                   scanned like any file (a binary file is a hit).
  --history        also scan every commit on every ref (git log -p --all --cc):
                   added lines, new file names, binary files, commit messages,
                   author and committer names and emails, tag messages, ref names.
  --deny-file FILE your private word list. It is never committed: the scan refuses
                   a deny file inside a scanned folder (with --history: inside the
                   repo). One entry per line, lines starting with # are comments:
                     re:<regex>  a Python regular expression
                     =<word>     a case-sensitive whole word
                     <words>     a case-insensitive whole word or phrase; hyphen,
                                 underscore and space are interchangeable
  --allow-file FILE exceptions, one per line: path:line:literal. The path is
                   relative to the repo root (or the scanned folder outside git).
                   History hits match on path and literal, any line. Keep it tiny.
  --allow-noreply  allow GitHub's own addresses in history author, committer and
                   tagger fields and in "...-by:" trailer lines of commit and tag
                   messages: ID+name or ID+name[bot] at users.noreply.github.com,
                   and the support address at github.com that bot commits sign off with.

Built-in checks: emails (except example.com, example.org, example.net,
noreply@github.com, git@github.com); IPv4 addresses outside the documentation
ranges (127.0.0.1 and 0.0.0.0 are fine); AWS, GitHub, Slack, OpenAI, Anthropic
and Google keys; JSON web tokens; PEM private key headers; password, secret,
token and api_key assignments with a value; 12-digit account numbers; numbers of
7 or more digits (dates and date-times excepted, and a trailing period or comma
does not hide one); home folders (/Users/<name>, /home/<name>, C:\Users\<name>);
s3:// buckets other than s3://example-bucket; AWS ARNs; binary files (they
cannot be checked).

Output: one line per hit, "path:line: kind: <masked>", showing only the first
2 characters of the match. Line 0 means the file or folder name, or the whole file.
History hits name "<commit>:<path>:<line>" (a git object name you can show) or
"<commit> (author)", "(committer)", "(message)". The last line is
"privacy-scan: N hit(s) in <paths>", plus "(clean)" at 0.
Exit 0 clean, 1 hits, 2 error.
"""
import argparse
import os
import re
import stat
import subprocess
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))

import _patterns  # noqa: E402  the patterns every write path shares

NAME = "privacy-scan"
KIT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
SKIP = ".git"  # the repo's own folder, or a worktree's .git file
JUNK_DIRS = {"__pycache__"}  # caches and Finder files: skipped unless git tracks them
JUNK_FILES = {".DS_Store"}
TRAILER = re.compile(r"\s*[A-Za-z][A-Za-z0-9-]*-by:\s", re.I)  # Signed-off-by:, Co-authored-by: and the like
HUNK = re.compile(r"(@{2,}) (?:-\d+(?:,\d+)? )+\+(\d+)(?:,\d+)? @{2,}")


def die(msg):
    print(f"{NAME}: {msg}", file=sys.stderr)
    sys.exit(2)


def load_deny(path):
    try:
        return _patterns.load_deny(path)
    except _patterns.DenyFileError as e:
        die(str(e))


def load_allow(path):
    """Return [(path, line, literal, line in the allow file)]."""
    try:
        with open(path, encoding="utf-8") as f:
            lines = f.read().split("\n")
    except (OSError, UnicodeDecodeError) as e:
        die(f"cannot read the allow file: {e.__class__.__name__}")
    out = []
    for n, raw in enumerate(lines, 1):
        raw = raw.rstrip("\r")
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        parts = raw.split(":", 2)
        if len(parts) != 3 or not parts[1].isdigit() or not parts[0] or not parts[2]:
            die(f"allow file line {n}: expected path:line:literal")
        out.append((os.path.normpath(parts[0]), int(parts[1]), parts[2], n))
    return out


def mask(s):
    keep = min(2, max(0, len(s) - 2))
    return s[:keep] + "*" * max(3, len(s) - keep)


def inside(path, folder):
    return path == folder or path.startswith(folder.rstrip(os.sep) + os.sep)


def git(top, *args):
    cmd = ["git", "-c", "core.quotepath=off", "-c", "diff.noprefix=false",
           "-c", "diff.mnemonicPrefix=false", "-C", top, *args]
    try:
        p = subprocess.run(cmd, capture_output=True)
    except OSError:
        die("git is not installed; --history and .gitignore support need it")
    return p.returncode, p.stdout.decode("utf-8", "replace"), p.stderr.decode("utf-8", "replace")


def git_top(folder):
    """The real path of the git work tree that holds folder, or None."""
    try:
        p = subprocess.run(["git", "-C", folder, "rev-parse", "--show-toplevel"], capture_output=True, text=True)
    except OSError:
        return None
    top = p.stdout.strip()
    return os.path.realpath(top) if p.returncode == 0 and top else None


def git_ignored(top):
    """Repo-relative paths git ignores (folders end with /)."""
    rc, out, _ = git(top, "ls-files", "-z", "--others", "--ignored", "--exclude-standard", "--directory")
    return set(out.split("\0")) - {""} if rc == 0 else set()


def git_tracked(top):
    """Repo-relative paths git tracks, and every folder above them."""
    rc, out, _ = git(top, "ls-files", "-z")
    files = set(out.split("\0")) - {""} if rc == 0 else set()
    folders = set()
    for name in files:
        folder = os.path.dirname(name)
        while folder and folder not in folders:
            folders.add(folder)
            folder = os.path.dirname(folder)
    return files | folders


def junk(rel, tracked):
    """True for a cache or Finder file that git does not track (rel is relative to the repo root)."""
    parts = rel.split(os.sep)
    return (parts[-1] in JUNK_FILES or any(p in JUNK_DIRS for p in parts)) and rel not in tracked


class Scan:
    def __init__(self, deny, allow, allow_real, allow_noreply):
        self.deny, self.allow, self.allow_real = deny, allow, allow_real
        self.allow_noreply = allow_noreply
        self.hits = 0

    # ---- matching
    def find(self, text, author=False):
        """Return [(kind, matched text)] for one line."""
        return _patterns.hits(text, self.deny, noreply_ok=author and self.allow_noreply)

    def allowed(self, base, rel, lineno, hit, line):
        """lineno None means any line (history)."""
        if base and self.allow_real and os.path.realpath(os.path.join(base, rel)) == self.allow_real:
            if any(hit in lit for _, _, lit, own in self.allow if lineno is None or own == lineno):
                return True
        rel = os.path.normpath(rel)
        return any(p == rel and (lineno is None or n == lineno) and lit in line and hit in lit
                   for p, n, lit, _ in self.allow)

    # ---- reporting
    def report(self, where, lineno, kind, s):
        self.hits += 1
        shown = "(cannot be checked; remove it or share it another way)" if s is None else mask(s)
        print(f"{where}:{lineno}: {kind}: {shown}")

    def check(self, where, lineno, text, base=None, rel=None, any_line=False, author=False):
        for kind, s in self.find(text, author):
            if rel is not None and self.allowed(base, rel, None if any_line else lineno, s, text):
                continue
            self.report(where, lineno, kind, s)

    # ---- files
    def scan_file(self, path, display, name, base, rel):
        self.check(display, 0, name, base, rel)
        try:
            st = os.lstat(path)
            if stat.S_ISLNK(st.st_mode):
                text = os.readlink(path)  # git stores a link as its target text
            elif not stat.S_ISREG(st.st_mode):
                return  # sockets, pipes, devices: git never tracks them
            else:
                with open(path, "rb") as f:
                    data = f.read()
                text = None if b"\0" in data else data.decode("utf-8")
        except UnicodeDecodeError:
            text = None
        except OSError:
            self.report(display, 0, "unreadable", None)
            return
        if text is None:
            self.report(display, 0, "binary-file", None)
            return
        for n, line in enumerate(text.split("\n"), 1):
            self.check(display, n, line.rstrip("\r"), base, rel)

    def scan_path(self, arg):
        real = os.path.realpath(os.path.expanduser(arg))
        if not os.path.lexists(real):
            die(f"no such file or folder: {arg}")
        folder = real if os.path.isdir(real) else os.path.dirname(real)
        top = git_top(folder)
        base = top or folder
        if not os.path.isdir(real):
            self.scan_file(real, os.path.normpath(arg), os.path.basename(real), base, os.path.relpath(real, base))
            return
        ignored = git_ignored(top) if top else set()
        tracked = git_tracked(top) if top else set()

        def onerror(e):
            self.report(os.path.normpath(os.path.join(arg, os.path.relpath(e.filename, real))), 0, "unreadable", None)

        for dirpath, dirs, files in os.walk(real, onerror=onerror):
            entries = []
            for d in sorted(dirs):
                full = os.path.join(dirpath, d)
                rel = os.path.relpath(full, base)
                if os.path.islink(full):
                    entries.append(d)  # scanned as a link, never followed
                elif d != SKIP and not junk(rel, tracked) and rel + "/" not in ignored:
                    shown = os.path.normpath(os.path.join(arg, os.path.relpath(full, real)))
                    self.check(shown, 0, d, base, os.path.relpath(full, base))  # a folder name, once
                    continue
                dirs.remove(d)
            dirs.sort()
            entries += [f for f in files if f != SKIP]
            for name in sorted(entries):
                full = os.path.join(dirpath, name)
                rel_base = os.path.relpath(full, base)
                if rel_base in ignored or junk(rel_base, tracked):
                    continue
                shown = os.path.normpath(os.path.join(arg, os.path.relpath(full, real)))
                self.scan_file(full, shown, name, base, rel_base)

    # ---- history
    def scan_history(self, top, specs):
        pathspec = ["--", *specs] if specs else []
        self.scan_commits(top, pathspec)
        self.scan_patches(top, pathspec)
        self.scan_refs(top)

    def scan_commits(self, top, pathspec):
        rc, out, err = git(top, "log", "--all", "--no-show-signature",
                           "--format=%h%x1f%an%x1f%ae%x1f%cn%x1f%ce%x1f%B%x1e", *pathspec)
        if rc != 0:
            die(f"git log failed in {top}: {err.strip().splitlines()[-1] if err.strip() else rc}")
        for record in out.split("\x1e"):
            fields = record.lstrip("\n").split("\x1f", 5)
            if len(fields) != 6:
                continue
            sha, an, ae, cn, ce, body = fields
            for role, name, mail in (("author", an, ae), ("committer", cn, ce)):
                self.check(f"{sha} ({role})", 0, f"{name} <{mail}>", author=True)
            for n, line in enumerate(body.rstrip("\n").split("\n"), 1):
                self.check(f"{sha} (message)", n, line, author=bool(TRAILER.match(line)))

    def scan_patches(self, top, pathspec):
        rc, out, err = git(top, "log", "--all", "-p", "--cc", "--no-color", "--no-ext-diff",
                           "--no-textconv", "--no-show-signature", "--format=%x00%h", *pathspec)
        if rc != 0:
            die(f"git log -p failed in {top}: {err.strip().splitlines()[-1] if err.strip() else rc}")
        sha = path = new_name = None
        cols, lineno, in_hunk = 1, 0, False

        def flush():
            if new_name:
                self.check(f"{sha}:{new_name}", 0, new_name, top, new_name, any_line=True)

        for raw in out.split("\n"):
            if raw.startswith(("\0", "diff --")):
                flush()
                in_hunk, new_name = False, None
                if raw.startswith("\0"):
                    sha, path = raw[1:].strip(), None
                elif raw.startswith("diff --git "):
                    rest = raw[len("diff --git "):]
                    half = (len(rest) - 1) // 2
                    path = rest[2:half] if rest[:half][2:] == rest[half + 3:] else rest
                else:  # diff --cc <path> or diff --combined <path>
                    path = raw.split(" ", 2)[2]
                continue
            if not in_hunk:
                m = HUNK.match(raw)
                if m:
                    flush()
                    new_name, in_hunk = None, True
                    cols, lineno = len(m.group(1)) - 1, int(m.group(2))
                elif raw.startswith("new file mode"):
                    new_name = path
                elif raw.startswith("+++ ") and raw != "+++ /dev/null":
                    path = (raw[6:] if raw.startswith("+++ b/") else raw[4:]).rstrip("\t")
                    new_name = path if new_name else None
                elif raw.startswith(("rename to ", "copy to ")):
                    path = new_name = raw.split(" ", 2)[2]
                elif raw.startswith("Binary files ") and not raw.endswith(" and /dev/null differ"):
                    flush()
                    new_name = None
                    self.report(f"{sha}:{path}", 0, "binary-file", None)
                continue
            prefix = raw[:cols]
            if raw.startswith("\\") or "-" in prefix:
                continue  # "\ No newline at end of file", or a removed line
            if "+" in prefix:
                self.check(f"{sha}:{path}", lineno, raw[cols:], top, path, any_line=True)
            lineno += 1
        flush()

    def scan_refs(self, top):
        fmt = "%(objecttype)%1f%(refname)%1f%(taggername) %(taggeremail)%1f%(contents:subject)%0a%(contents:body)%1e"
        rc, out, err = git(top, "for-each-ref", f"--format={fmt}")
        if rc != 0:
            die(f"git for-each-ref failed in {top}: {err.strip().splitlines()[-1] if err.strip() else rc}")
        for record in out.split("\x1e"):
            fields = record.lstrip("\n").split("\x1f", 3)
            if len(fields) != 4:
                continue
            kind, ref, tagger, body = fields
            self.check(f"{ref} (ref name)", 0, ref)
            if kind == "tag":
                self.check(f"{ref} (tagger)", 0, tagger, author=True)
                for n, line in enumerate(body.rstrip("\n").split("\n"), 1):
                    self.check(f"{ref} (tag message)", n, line, author=bool(TRAILER.match(line)))


class Parser(argparse.ArgumentParser):
    def error(self, message):
        die(message)


def main():
    ap = Parser(prog="privacy_scan.py", usage=argparse.SUPPRESS, description=__doc__,
                formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("paths", nargs="*", metavar="PATH")
    ap.add_argument("--deny-file")
    ap.add_argument("--allow-file")
    ap.add_argument("--history", action="store_true")
    ap.add_argument("--allow-noreply", action="store_true")
    args = ap.parse_args()

    paths = args.paths or [KIT]
    roots = []
    for p in paths:
        real = os.path.realpath(os.path.expanduser(p))
        if not os.path.lexists(real):
            die(f"no such file or folder: {p}")
        roots.append(real)
    tops = {}
    if args.history:
        for real in roots:
            top = git_top(real if os.path.isdir(real) else os.path.dirname(real))
            if not top:
                die(f"--history needs a git repository: {real}")
            spec = os.path.relpath(real, top)
            tops.setdefault(top, set()).add(None if spec == "." else spec)

    deny = []
    if args.deny_file:
        given = os.path.expanduser(args.deny_file)
        for place in {os.path.abspath(given), os.path.realpath(given)}:
            for folder in roots + list(tops):
                if inside(place, folder):
                    die("the deny file is inside the scanned tree; keep it outside so it is never committed")
        deny = load_deny(given)
    allow, allow_real = [], None
    if args.allow_file:
        allow = load_allow(os.path.expanduser(args.allow_file))
        allow_real = os.path.realpath(os.path.expanduser(args.allow_file))

    scan = Scan(deny, allow, allow_real, args.allow_noreply)
    for p in paths:
        scan.scan_path(p)
    for top, specs in tops.items():
        scan.scan_history(top, [] if None in specs else sorted(specs))
    print(f"{NAME}: {scan.hits} hit(s) in {' '.join(paths)}" + ("" if scan.hits else " (clean)"))
    sys.exit(1 if scan.hits else 0)


if __name__ == "__main__":
    main()
