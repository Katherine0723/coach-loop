#!/usr/bin/env python3
"""Make the publish edits in a copy of this repo. This is the one place they live,
so a release build and the tests make exactly the same edits.

Usage:
  publish_edits.py --owner LOGIN --date YYYY-MM-DD [ROOT]

In ROOT (default: the current folder):
  - the placeholder owner (OWNER and a slash) becomes LOGIN and a slash in every
    UTF-8 text file outside tests/ and .git/; links are not followed
  - README.md loses its placeholder note line, and one blank line with it when
    the note stands between two, so no double blank line is left
  - CHANGELOG.md's heading for the version in .claude-plugin/plugin.json says
    DATE in place of "unreleased" (or an earlier date)

LOGIN must be a GitHub login: 1 to 39 letters, digits and single hyphens, not
starting or ending with a hyphen. Run it on a fresh copy, never on your clone.
Nothing is written unless every edit can be made.

Output: one line per edit, then the files and lines changed.
Exit codes: 0 done, 1 ROOT is not a copy of this repo, 2 usage error.

Example:
  python3 scripts/publish_edits.py --owner Example-Org --date 2026-03-02 /tmp/coach-loop
"""
import argparse
import datetime
import json
import os
import re
import sys

PLACEHOLDER = "OWNER" + "/"  # split, so this file holds no placeholder to replace
NOTE = "is a placeholder for the account that hosts the repository"
# 1 to 39 characters; letters and digits, with single hyphens only between them
LOGIN = r"(?=[A-Za-z0-9-]{1,39}(?![A-Za-z0-9-]))[A-Za-z0-9](?:-?[A-Za-z0-9])*(?![A-Za-z0-9-])"
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
SKIP_DIRS = (".git", "__pycache__")
PLUGIN = os.path.join(".claude-plugin", "plugin.json")


class Refused(Exception):
    """ROOT is not a copy of this repo; nothing was written."""


def login_arg(value):
    if not re.fullmatch(LOGIN, value):
        raise argparse.ArgumentTypeError(
            f"not a GitHub login: {value!r} (1 to 39 letters, digits and single hyphens, "
            "not starting or ending with a hyphen)")
    return value


def date_arg(value):
    try:
        if not DATE.fullmatch(value):
            raise ValueError
        datetime.datetime.strptime(value, "%Y-%m-%d")
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a YYYY-MM-DD date: {value!r}") from None
    return value


def text_files(root):
    """(path relative to root, text) for every regular UTF-8 file outside tests/, .git and caches."""
    for folder, dirs, names in os.walk(root):
        top = os.path.relpath(folder, root) == "."
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not (top and d == "tests"))
        for name in sorted(names):
            full = os.path.join(folder, name)
            if os.path.islink(full) or not os.path.isfile(full):
                continue
            with open(full, "rb") as fh:
                data = fh.read()
            try:
                yield os.path.relpath(full, root), data.decode("utf-8")
            except UnicodeDecodeError:  # a binary file is not text, and publishing never edits one
                continue


def drop_note(text):
    """text without the placeholder note lines, and the number of lines removed. The blank line
    after a note goes too when there is one before it, so the paragraphs stay one blank apart."""
    lines = text.splitlines(True)
    kept = []
    for i, line in enumerate(lines):
        if NOTE in line:
            continue
        after_note = i > 0 and NOTE in lines[i - 1]
        if after_note and not line.strip() and kept and not kept[-1].strip():
            continue
        kept.append(line)
    return "".join(kept), len(lines) - len(kept)


def date_heading(text, version, date):
    """text with the CHANGELOG heading for version dated, and the old and new heading."""
    heading = re.compile(r"^## \[" + re.escape(version) + r"\][^\r\n]*", re.M)
    found = heading.findall(text)
    if len(found) != 1:
        raise Refused(f"CHANGELOG.md has {len(found)} '## [{version}]' headings, not 1")
    new = f"## [{version}] - {date}"
    return heading.sub(lambda _: new, text), found[0], new


def plugin_version(root):
    try:
        with open(os.path.join(root, PLUGIN), encoding="utf-8") as fh:
            version = json.load(fh).get("version")
    except (OSError, ValueError, AttributeError) as err:
        raise Refused(f"cannot read the version from {PLUGIN}: {err}") from None
    if not isinstance(version, str) or not re.fullmatch(r"\d+\.\d+\.\d+\S*", version):
        raise Refused(f"{PLUGIN} has no version like 1.2.3")
    return version


def plan(root, owner, date):
    """{relative path: new text} for every file that changes, and the report lines."""
    files = dict(text_files(root))
    for rel in ("README.md", "CHANGELOG.md"):
        if rel not in files:
            raise Refused(f"no {rel} in {root}")
    version = plugin_version(root)
    new, report, lines = {}, [], 0

    owner_lines = 0
    for rel, text in files.items():
        if PLACEHOLDER in text:
            owner_lines += sum(PLACEHOLDER in line for line in text.splitlines())
            new[rel] = text.replace(PLACEHOLDER, owner + "/")
    report.append(f"{PLACEHOLDER} -> {owner}/: {owner_lines} lines in {len(new)} files")
    lines += owner_lines

    readme, dropped = drop_note(new.get("README.md", files["README.md"]))
    if dropped:
        new["README.md"] = readme
        report.append(f"README.md: placeholder note removed ({dropped} lines)")
    else:
        report.append("README.md: no placeholder note")
    lines += dropped

    changelog, old, heading = date_heading(new.get("CHANGELOG.md", files["CHANGELOG.md"]), version, date)
    if old != heading:
        new["CHANGELOG.md"] = changelog
        report.append(f"CHANGELOG.md: '{old}' -> '{heading}'")
        lines += 1
    else:
        report.append(f"CHANGELOG.md: '{heading}' already")

    report.append(f"changed {len(new)} files, {lines} lines")
    return new, report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--owner", required=True, type=login_arg, help="the GitHub login that hosts the repo")
    parser.add_argument("--date", required=True, type=date_arg, help="the release date, YYYY-MM-DD")
    parser.add_argument("root", nargs="?", default=".", help="the copy to edit (default: the current folder)")
    args = parser.parse_args(argv)
    if not os.path.isdir(args.root):
        parser.error(f"not a folder: {args.root}")
    try:
        new, report = plan(args.root, args.owner, args.date)
    except Refused as err:
        print(f"publish_edits: {err}; nothing written", file=sys.stderr)
        return 1
    for rel, text in sorted(new.items()):
        with open(os.path.join(args.root, rel), "wb") as fh:  # in place, so the file mode stays
            fh.write(text.encode("utf-8"))
    print("\n".join(report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
