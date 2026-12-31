#!/usr/bin/env python3
"""Check skill folders against the Agent Skills spec.

Usage:
  validate_skills.py [DIR]

DIR is a folder of skills (each child folder with a SKILL.md is one skill)
or a single skill folder. Default: the skills/ folder of this repo.

Checks for every SKILL.md:
  - YAML frontmatter between --- lines at the very top, LF line endings,
    block style only (no [..] or {..}), values with ': ' or ' #' quoted
  - name: 1 to 64 chars of a-z, 0-9 and single hyphens, no leading or
    trailing hyphen, equal to the folder name, no "claude" or "anthropic"
  - description: 1 to 1024 chars, no angle brackets
  - only the keys name, description, license, compatibility, metadata and
    allowed-tools; compatibility at most 500 chars; metadata a map of
    strings; allowed-tools one space-separated string
  - body under 500 lines
  - every relative link, and every references/..., scripts/... or
    assets/... path named in the body, exists inside the skill folder
  - evals/evals.json, when present: valid JSON, skill_name equal to name,
    at least 3 cases, each with an id, a prompt and an expected_output
  - references/*.md files over 100 lines have a table of contents

Output: one "path: problem" line per problem, then a summary line.
Exit codes: 0 no problems, 1 problems found, 2 usage error, 3 no skills found.

Example:
  python3 scripts/validate_skills.py skills
"""

import argparse
import json
import os
import re
import sys

PROG = "validate_skills"
ALLOWED_KEYS = ("name", "description", "license", "compatibility", "metadata", "allowed-tools")
NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
RESERVED_WORDS = ("claude", "anthropic")
MAX_NAME = 64
MAX_DESCRIPTION = 1024
MAX_COMPATIBILITY = 500
MAX_BODY_LINES = 500          # the body must be under this many lines
MIN_EVALS = 3
TOC_AFTER_LINES = 100         # reference files longer than this need a table of contents
TOC_RE = re.compile(r"(?im)^#{1,6}\s+(table of\s+)?contents\b")
TOC_SEARCH_LINES = 40

KEY_RE = re.compile(r"^([A-Za-z0-9_-]+):(?:[ \t]+(.*))?$")
MAP_ITEM_RE = re.compile(r"^[ \t]+([A-Za-z0-9_.-]+):(?:[ \t]+(.*))?$")
LIST_ITEM_RE = re.compile(r"^[ \t]+-(?:[ \t]+(.*))?$")
BLOCK_SCALARS = (">", ">-", ">+", "|", "|-", "|+")
PLAIN_START_BAD = tuple("&*!%@`|>")
LINK_RE = re.compile(r"!?\[[^\]\n]*\]\(([^)\s]+)(?:[ \t]+\"[^\"]*\")?\)")
SCHEME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")
PATH_RE = re.compile(r"(?<![\w./$~{}@%-])((?:references|scripts|assets)/[A-Za-z0-9_./-]*[A-Za-z0-9_-])")
FENCE_RE = re.compile(r"^[ \t]*(```|~~~)")


class Report:
    """Collects (path, problem) pairs in order, without duplicates."""

    def __init__(self):
        self.items = []
        self._seen = set()

    def add(self, path, problem):
        key = (path, problem)
        if key not in self._seen:
            self._seen.add(key)
            self.items.append(key)


def split_frontmatter(text):
    """Return (frontmatter lines, body text, problem or None)."""
    lines = text.split("\n")
    if lines[0] != "---":
        return None, text, "no frontmatter: the first line must be ---"
    for i in range(1, len(lines)):
        if lines[i] == "---":
            return lines[1:i], "\n".join(lines[i + 1:]), None
    return None, text, "frontmatter is not closed with a --- line"


def parse_scalar(raw, lineno, problems):
    """Parse a one-line YAML scalar the way strict parsers read it."""
    if raw.startswith('"'):
        if len(raw) < 2 or not raw.endswith('"') or raw.endswith('\\"'):
            problems.append("line %d: unclosed double quote" % lineno)
            return raw.strip('"')
        return raw[1:-1].replace('\\"', '"').replace("\\\\", "\\")
    if raw.startswith("'"):
        if len(raw) < 2 or not raw.endswith("'"):
            problems.append("line %d: unclosed single quote" % lineno)
            return raw.strip("'")
        return raw[1:-1].replace("''", "'")
    if raw.startswith("[") or raw.startswith("{"):
        problems.append("line %d: use block style, not flow style ([...] or {...})" % lineno)
        return raw
    if raw.startswith(PLAIN_START_BAD):
        problems.append("line %d: quote this value (it starts with %r)" % (lineno, raw[0]))
    if ": " in raw or raw.endswith(":"):
        problems.append("line %d: quote this value, it contains a colon and a space" % lineno)
    if " #" in raw:
        problems.append("line %d: quote this value, ' #' starts a YAML comment" % lineno)
    return raw


def parse_block_scalar(style, block_lines):
    """Join the lines of a > or | block the way YAML does (enough for checks)."""
    texts = [ln for ln in block_lines]
    indents = [len(ln) - len(ln.lstrip(" \t")) for ln in texts if ln.strip()]
    cut = min(indents) if indents else 0
    texts = [ln[cut:] if ln.strip() else "" for ln in texts]
    while texts and not texts[-1]:
        texts.pop()
    if style.startswith("|"):
        return "\n".join(texts)
    paragraphs, current = [], []
    for ln in texts:
        if ln:
            current.append(ln.strip())
        else:
            paragraphs.append(" ".join(current))
            current = []
    paragraphs.append(" ".join(current))
    return "\n".join(p for p in paragraphs if p)


def parse_frontmatter(fm_lines):
    """Parse the small YAML subset skills use. Return (dict, problems)."""
    data, problems = {}, []
    i, n = 0, len(fm_lines)
    while i < n:
        line = fm_lines[i]
        lineno = i + 2  # line 1 of the file is the opening ---
        if "---" in line:
            problems.append("line %d: '---' inside the frontmatter breaks some parsers" % lineno)
        if not line.strip() or line.lstrip().startswith("#"):
            i += 1
            continue
        if line[0] in " \t":
            problems.append("line %d: unexpected indented line" % lineno)
            i += 1
            continue
        m = KEY_RE.match(line)
        if not m:
            problems.append("line %d: cannot parse %r (expected 'key: value')" % (lineno, line[:40]))
            i += 1
            continue
        key, raw = m.group(1), (m.group(2) or "").strip()
        if key in data:
            problems.append("line %d: duplicate key %r" % (lineno, key))
        i += 1
        block = []
        while i < n and (not fm_lines[i].strip() or fm_lines[i][0] in " \t"):
            block.append(fm_lines[i])
            i += 1
        if raw in BLOCK_SCALARS:
            data[key] = parse_block_scalar(raw, block)
        elif raw:
            if any(b.strip() for b in block):
                problems.append("line %d: indented lines after a one-line value" % lineno)
            data[key] = parse_scalar(raw, lineno, problems)
        else:
            data[key] = parse_nested(block, lineno, problems)
    return data, problems


def parse_nested(block, lineno, problems):
    """Parse an indented map or list under 'key:'. Empty means ''."""
    items = [b for b in block if b.strip() and not b.lstrip().startswith("#")]
    if not items:
        return ""
    if LIST_ITEM_RE.match(items[0]):
        out = []
        for b in items:
            m = LIST_ITEM_RE.match(b)
            if not m:
                problems.append("line %d: mixed list and map under one key" % lineno)
                return out
            out.append(parse_scalar((m.group(1) or "").strip(), lineno, problems))
        return out
    out = {}
    for b in items:
        m = MAP_ITEM_RE.match(b)
        if not m:
            problems.append("line %d: cannot parse nested line %r" % (lineno, b.strip()[:40]))
            continue
        value = (m.group(2) or "").strip()
        if not value:
            problems.append("line %d: nested value for %r must be a string" % (lineno, m.group(1)))
        out[m.group(1)] = parse_scalar(value, lineno, problems)
    return out


def check_name(name, folder, problems):
    if not isinstance(name, str) or not name:
        problems.append("name is missing or empty")
        return
    if len(name) > MAX_NAME:
        problems.append("name is %d chars (limit %d)" % (len(name), MAX_NAME))
    if not NAME_RE.match(name):
        problems.append("name %r must be lower-case letters, digits and single hyphens, "
                        "with no hyphen at either end" % name)
    for word in RESERVED_WORDS:
        if word in name:
            problems.append("name %r contains the reserved word %r" % (name, word))
    if name != folder:
        problems.append("name %r does not match the folder name %r" % (name, folder))


def check_fields(data, folder, problems):
    for key in data:
        if key not in ALLOWED_KEYS:
            problems.append("unknown frontmatter key %r (allowed: %s)" % (key, ", ".join(ALLOWED_KEYS)))
    check_name(data.get("name"), folder, problems)
    desc = data.get("description")
    if not isinstance(desc, str) or not desc.strip():
        problems.append("description is missing or empty")
    else:
        if len(desc) > MAX_DESCRIPTION:
            problems.append("description is %d chars (limit %d)" % (len(desc), MAX_DESCRIPTION))
        if "<" in desc or ">" in desc:
            problems.append("description must not contain angle brackets")
    if "license" in data and (not isinstance(data["license"], str) or not data["license"].strip()):
        problems.append("license must be a non-empty string")
    if "compatibility" in data:
        comp = data["compatibility"]
        if not isinstance(comp, str) or not comp.strip():
            problems.append("compatibility must be a non-empty string")
        elif len(comp) > MAX_COMPATIBILITY:
            problems.append("compatibility is %d chars (limit %d)" % (len(comp), MAX_COMPATIBILITY))
    if "metadata" in data and not isinstance(data["metadata"], dict):
        problems.append("metadata must be a map of string keys to string values")
    if "allowed-tools" in data and not isinstance(data["allowed-tools"], str):
        problems.append("allowed-tools must be one space-separated string")


def strip_fenced(body):
    """Return the body with fenced code blocks blanked out (line count kept)."""
    out, fence = [], None
    for line in body.split("\n"):
        m = FENCE_RE.match(line)
        if fence is None and m:
            fence = m.group(1)
            out.append("")
        elif fence is not None:
            if line.strip().startswith(fence):
                fence = None
            out.append("")
        else:
            out.append(line)
    return "\n".join(out)


def inside(skill_dir, target):
    full = os.path.normpath(os.path.join(skill_dir, target))
    return full, (full == skill_dir or full.startswith(skill_dir + os.sep))


def check_body(body, skill_dir, problems):
    count = len(body.splitlines())
    if count >= MAX_BODY_LINES:
        problems.append("body has %d lines (keep it under %d)" % (count, MAX_BODY_LINES))
    for m in LINK_RE.finditer(strip_fenced(body)):
        target = m.group(1)
        if target.startswith("#") or SCHEME_RE.match(target):
            continue
        target = target.split("#", 1)[0].split("?", 1)[0]
        if not target:
            continue
        if target.startswith("/") or target.startswith("~"):
            problems.append("link is not relative to the skill folder: %s" % target)
            continue
        full, ok = inside(skill_dir, target)
        if not ok:
            problems.append("link leaves the skill folder: %s" % target)
        elif not os.path.exists(full):
            problems.append("missing file: %s" % target)
    for m in PATH_RE.finditer(body):
        target = m.group(1)
        full, ok = inside(skill_dir, target)
        if not ok:
            problems.append("path leaves the skill folder: %s" % target)
        elif not os.path.exists(full):
            problems.append("missing file: %s" % target)


def check_evals(skill_dir, name, report, display):
    path = os.path.join(skill_dir, "evals", "evals.json")
    if not os.path.isfile(path):
        return
    shown = os.path.join(display, "evals", "evals.json")
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError) as exc:
        report.add(shown, "not valid JSON (%s)" % str(exc).splitlines()[0])
        return
    if not isinstance(data, dict):
        report.add(shown, "must be an object with skill_name and evals")
        return
    if data.get("skill_name") != name:
        report.add(shown, "skill_name %r does not match the skill name %r" % (data.get("skill_name"), name))
    cases = data.get("evals")
    if not isinstance(cases, list):
        report.add(shown, "evals must be a list")
        return
    if len(cases) < MIN_EVALS:
        report.add(shown, "has %d case(s), needs at least %d" % (len(cases), MIN_EVALS))
    ids = set()
    for pos, case in enumerate(cases, 1):
        where = "case %d" % pos
        if not isinstance(case, dict):
            report.add(shown, "%s is not an object" % where)
            continue
        cid = case.get("id")
        if not isinstance(cid, int) or isinstance(cid, bool):
            report.add(shown, "%s: id must be an integer" % where)
        elif cid in ids:
            report.add(shown, "%s: duplicate id %d" % (where, cid))
        else:
            ids.add(cid)
        for field in ("prompt", "expected_output"):
            if not isinstance(case.get(field), str) or not case.get(field).strip():
                report.add(shown, "%s: %s must be a non-empty string" % (where, field))
        files = case.get("files", [])
        if not isinstance(files, list) or not all(isinstance(f, str) for f in files):
            report.add(shown, "%s: files must be a list of paths" % where)
        else:
            for f in files:
                full, ok = inside(skill_dir, f)
                if not ok or not os.path.exists(full):
                    report.add(shown, "%s: file not found in the skill folder: %s" % (where, f))
        assertions = case.get("assertions", [])
        if not isinstance(assertions, list) or not all(isinstance(a, str) and a.strip() for a in assertions):
            report.add(shown, "%s: assertions must be a list of non-empty strings" % where)


def check_references(skill_dir, report, display):
    ref_dir = os.path.join(skill_dir, "references")
    if not os.path.isdir(ref_dir):
        return
    for entry in sorted(os.listdir(ref_dir)):
        if not entry.endswith(".md"):
            continue
        path = os.path.join(ref_dir, entry)
        try:
            with open(path, encoding="utf-8") as fh:
                lines = fh.read().splitlines()
        except (OSError, UnicodeDecodeError):
            report.add(os.path.join(display, "references", entry), "cannot read as UTF-8 text")
            continue
        if len(lines) > TOC_AFTER_LINES and not TOC_RE.search("\n".join(lines[:TOC_SEARCH_LINES])):
            report.add(os.path.join(display, "references", entry),
                       "%d lines and no table of contents (add a '## Contents' heading near the top)" % len(lines))


def check_skill(skill_dir, folder, display, report):
    """Check one skill folder. skill_dir is real, display is what we print."""
    shown = os.path.join(display, "SKILL.md")
    try:
        with open(os.path.join(skill_dir, "SKILL.md"), "rb") as fh:
            raw = fh.read()
    except OSError as exc:
        report.add(shown, "cannot read (%s)" % exc.strerror)
        return
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        report.add(shown, "not UTF-8 text")
        return
    problems = []
    if text.startswith("\ufeff"):
        problems.append("remove the byte order mark at the start")
        text = text[1:]
    if "\r" in text:
        problems.append("use LF line endings, not CRLF")
        text = text.replace("\r\n", "\n").replace("\r", "\n")
    fm_lines, body, problem = split_frontmatter(text)
    if problem:
        problems.append(problem)
        data = {}
    else:
        data, parse_problems = parse_frontmatter(fm_lines)
        problems.extend(parse_problems)
        check_fields(data, folder, problems)
    check_body(body, skill_dir, problems)
    for p in problems:
        report.add(shown, p)
    name = data.get("name") if isinstance(data.get("name"), str) else folder
    check_evals(skill_dir, name, report, display)
    check_references(skill_dir, report, display)


def find_skills(root, display, report):
    """Return [(real dir, folder name, display path)] for the skills under root."""
    entries = os.listdir(root)
    if "SKILL.md" in entries:
        return [(root, os.path.basename(root), display)]
    found = []
    for entry in sorted(entries):
        path = os.path.join(root, entry)
        if entry.startswith(".") or not os.path.isdir(path):
            continue
        shown = os.path.join(display, entry)
        names = os.listdir(path)
        if "SKILL.md" in names:
            found.append((path, entry, shown))
        elif any(n.lower() == "skill.md" for n in names):
            report.add(shown, "name the skill file SKILL.md (upper case)")
        else:
            for dirpath, dirnames, filenames in os.walk(path):
                dirnames[:] = [d for d in dirnames if not d.startswith(".")]
                if "SKILL.md" in filenames:
                    nested = os.path.relpath(os.path.join(dirpath, "SKILL.md"), root)
                    report.add(shown, "skills must be direct children of the folder; found %s"
                               % os.path.join(display, nested))
                    break
    return found


class OneLineParser(argparse.ArgumentParser):
    """Print usage errors as one line, prefixed with the script name."""

    def error(self, message):
        print("%s: %s" % (PROG, message), file=sys.stderr)
        sys.exit(2)


def default_dir():
    here = os.path.dirname(os.path.realpath(os.path.abspath(__file__)))
    return os.path.join(os.path.dirname(here), "skills")


def main(argv=None):
    parser = OneLineParser(
        prog="validate_skills.py",
        description="Check skill folders against the Agent Skills spec.",
        epilog="Exit codes: 0 no problems, 1 problems, 2 usage error, 3 no skills found.")
    parser.add_argument("dir", nargs="?", help="a folder of skills, or one skill folder (default: this repo's skills/)")
    args = parser.parse_args(argv)
    display = args.dir if args.dir else default_dir()
    root = os.path.realpath(os.path.expanduser(display))
    if not os.path.isdir(root):
        print("%s: not a folder: %s" % (PROG, display), file=sys.stderr)
        return 2
    report = Report()
    try:
        skills = find_skills(root, display.rstrip("/") or "/", report)
        for skill_dir, folder, shown in skills:
            check_skill(skill_dir, folder, shown, report)
    except OSError as exc:
        print("%s: cannot read %s (%s)" % (PROG, exc.filename or display, exc.strerror), file=sys.stderr)
        return 2
    for path, problem in report.items:
        print("%s: %s" % (path, problem))
    if not skills and not report.items:
        print("%s: no SKILL.md found in %s" % (PROG, display), file=sys.stderr)
        return 3
    if report.items:
        print("%s: %d problem(s) in %d skill(s) checked" % (PROG, len(report.items), len(skills)))
        return 1
    print("%s: %d skill(s) checked, no problems" % (PROG, len(skills)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
