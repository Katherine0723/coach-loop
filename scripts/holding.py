#!/usr/bin/env python3
"""The weekly purge question: which held files are due, and how big. It deletes nothing.

Usage:
    holding.py due [--as-of DAY] [--list all|rebuildable|other]
        Prints the question with sizes, for example
            Purge 12 due holding rows (3.4 GB): 5 rebuildable (2.9 GB), 7 other (500.0 MB)?
        or "no holding rows are due". With --list it prints each due held path of that kind
        instead, one per line: the only paths to remove, once the owner said yes.
    holding.py purged --as-of DAY [--kind all|rebuildable|other]
        Run it after removing what `due --as-of DAY --list <kind>` printed. It appends one
        "purged" row for each of those paths that is gone, so no file that turns up there later
        is offered on an old row. A path still there is named and left alone.
    holding.py keep --as-of DAY [--kind all|other] [--days 30]
        Sets the purge-after of the due paths to DAY plus --days: the answer "Keep 30 more days"
        (--kind all), or the rest after "Rebuildable only" (--kind other). It changes field 6 of
        each path's newest row and nothing else.
DAY is YYYY-MM-DD, today or earlier; `due` takes today when it is left out.

Which paths are due. Rows are grouped by held path (field 3), and the newest row of a path, the
last one in the file, decides: the path is due when that row's purge-after (field 6) is on or
before DAY, no row for the path says "never", and something is still there. A "purged" row closes
the path until a newer row holds a file there again. A held path can be due only when it is
absolute, written with no . or .. parts, an entry directly in the holding folder that resolves
(links followed) strictly inside it, and not MANIFEST.tsv or one of its temp files. Any other row
that would be due is left out, with a warning on stderr naming its MANIFEST.tsv line, so an
owner's file, the holding folder itself or a path that leaves it is never offered.

The size shown is what the file, or everything in the folder, holds on disk now, never the row's
size: the row may describe an earlier file that held the same name.

A path is rebuildable when its newest row's reason (field 5) starts with "rebuildable": a virtual
environment, node_modules, build output, anything a single command regenerates from the sources
still there. Hold such files with that reason and a purge-after 7 days out; other agent leftovers
get 30 days, the owner's own files "never".

Every form takes --home DIR (else env IMPROVE_HOME, else ./improve) for config "holding". Env
COACH_TODAY and COACH_HOLDING are for tests (with COACH_TEST=1).

Exit codes: 0 ok, 2 refused or usage error.
"""
import datetime
import os
import re
import stat
import sys
from typing import Dict, Iterator, List, Optional, Tuple

sys.dont_write_bytecode = True
SCRIPT_DIR = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, SCRIPT_DIR)

import _common as c  # noqa: E402
import promote  # noqa: E402  holding_dir: the same folder promote.py --revert holds files in

SCRIPT = "holding"
KINDS = ("all", "rebuildable", "other")
NUMBER_RE = re.compile(r"[0-9]+")
MANIFEST = "MANIFEST.tsv"
PURGED = "purged"
USAGE = ("usage: holding.py due [--as-of YYYY-MM-DD] [--list all|rebuildable|other]"
         " | purged --as-of YYYY-MM-DD [--kind all|rebuildable|other]"
         " | keep --as-of YYYY-MM-DD [--kind all|other] [--days N]")
FLAGS = {"due": ("--as-of", "--list"), "purged": ("--as-of", "--kind"), "keep": ("--as-of", "--kind", "--days")}
Row = Tuple[int, List[str]]


def parse(argv: List[str]) -> Tuple[Optional[str], str, Dict[str, str]]:
    """(--home, the command, its flags)."""
    args, home, flags = list(argv), None, {}
    if any(a in ("-h", "--help") for a in args):
        print(__doc__)
        sys.exit(0)
    while args and args[0].startswith("--"):
        if args[0] != "--home" or len(args) < 2:
            raise c.CoachError(USAGE)
        home = args[1]
        del args[:2]
    if not args or args[0] not in FLAGS:
        raise c.CoachError(USAGE)
    command, rest = args[0], args[1:]
    while rest:
        if rest[0] not in FLAGS[command] + ("--home",) or len(rest) < 2 or rest[0] in flags:
            raise c.CoachError(USAGE)
        flags[rest[0]], rest = rest[1], rest[2:]
    home = flags.pop("--home", home)
    return home, command, flags


def as_of(value: Optional[str]) -> datetime.date:
    if value is None:
        return c.today()
    if not c.DATE_RE.match(value):
        raise c.CoachError("--as-of is a date, YYYY-MM-DD")
    try:
        day = datetime.date.fromisoformat(value)
    except ValueError:
        raise c.CoachError("--as-of is a real date, YYYY-MM-DD") from None
    if day > c.today():
        raise c.CoachError("--as-of is a day that has come: today or earlier")
    return day


def held_problem(path: str, root: str) -> Optional[str]:
    """Why a held path is not one to purge, or None (see the module docstring)."""
    if not os.path.isabs(path):
        return "its held path is not absolute"
    if os.path.normpath(path) != path:
        return "its held path has . or .. parts, a // or a trailing slash"
    top = os.path.realpath(root)
    if c.ident(os.path.realpath(os.path.dirname(path))) != c.ident(top):
        return "its held path is not directly in the holding folder"
    real = os.path.realpath(path)
    if not c.inside(real, top) or c.ident(real) == c.ident(top):
        return "its held path is a link that leads out of the holding folder"
    name = c.ident(os.path.basename(real))
    if name == c.ident(MANIFEST) or name.startswith(c.ident("." + MANIFEST + ".")):
        return "its held path is the manifest itself"
    return None


def manifest_rows(lines: List[str]) -> Iterator[Row]:
    """(line index, fields) of each row with six fields or more; the header is skipped."""
    for i, line in enumerate(lines):
        cols = line.split("\t")
        if not (i == 0 and line.startswith("date\t")) and len(cols) >= 6:
            yield i, cols


def path_key(path: str) -> Optional[str]:
    """One held path's identity, whatever its spelling; None for a path that is not absolute."""
    full = c.expand_user(path.strip())
    return c.ident(os.path.realpath(full)) if os.path.isabs(full) else None


def purge_day(cols: List[str]) -> Optional[datetime.date]:
    value = cols[5].strip()
    if not c.DATE_RE.match(value):
        return None  # "never", "purged" or anything else is never due
    try:
        return datetime.date.fromisoformat(value)
    except ValueError:
        return None


def due_paths(lines: List[str], day: datetime.date, root: str) -> List[Row]:
    """The newest row of each held path due on `day`, in file order, whether or not something is
    still there; a warning names each row left out (see the module docstring)."""
    newest: Dict[str, Row] = {}
    never = set()
    for i, cols in manifest_rows(lines):
        key = path_key(cols[2])
        if key and cols[5].strip().casefold() == "never":
            never.add(key)  # protects the path whatever the row's spelling
        problem = held_problem(cols[2], root)
        if problem:
            when = purge_day(cols)
            if when and when <= day:
                print(f"{SCRIPT}: {MANIFEST} line {i + 1} left out: {problem}", file=sys.stderr)
        elif key:
            newest[key] = (i, cols)
    due = [(key, row) for key, row in newest.items() if key not in never]
    return sorted(row for key, row in due if (purge_day(row[1]) or datetime.date.max) <= day)


def kind_of(cols: List[str]) -> str:
    return "rebuildable" if cols[4].strip().casefold().startswith("rebuildable") else "other"


def size_now(path: str) -> Optional[int]:
    """Bytes in the file, or in every file below the folder, as they are on disk now (links not
    followed); None when part of it cannot be read."""
    def stop(err: OSError) -> None:
        raise err

    try:
        st = os.lstat(path)
        if not stat.S_ISDIR(st.st_mode):
            return st.st_size
        return sum(os.lstat(os.path.join(top, name)).st_size
                   for top, _dirs, names in os.walk(path, onerror=stop) for name in names)
    except OSError:
        return None


def human(n: int) -> str:
    for unit, scale in (("GB", 10 ** 9), ("MB", 10 ** 6), ("KB", 10 ** 3)):
        if n >= scale:
            return f"{n / scale:.1f} {unit}"
    return f"{n} bytes"


def question(rows: List[Row]) -> str:
    if not rows:
        return "no holding rows are due"
    sizes = {"rebuildable": [0, 0], "other": [0, 0]}
    unknown = 0
    for _i, cols in rows:
        part, size = sizes[kind_of(cols)], size_now(cols[2])
        part[0] += 1
        part[1] += size or 0
        unknown += size is None
    (a, y), (b, z) = sizes["rebuildable"], sizes["other"]
    line = f"Purge {a + b} due holding rows ({human(y + z)}): {a} rebuildable ({human(y)}), {b} other ({human(z)})?"
    return line + (f" ({unknown} could not be measured)" if unknown else "")


def run(argv: List[str]) -> int:
    home_arg, command, flags = parse(argv)
    home = c.improve_home(home_arg)
    c.refuse_test_home(home)
    if command == "due" or not os.path.isdir(home):
        return answer(home, command, flags)
    with c.home_lock(home):  # MANIFEST.tsv is read, changed and written back: one run at a time
        holding = promote.holding_dir(c.load_config(home), home)
        if not os.path.isdir(holding):
            return answer(home, command, flags)
        with c.folder_lock(holding):  # and other homes share the holding folder
            return answer(home, command, flags)


def answer(home: str, command: str, flags: Dict[str, str]) -> int:
    cfg = c.load_config(home)
    root = promote.holding_dir(cfg, home)
    manifest = os.path.join(root, MANIFEST)
    if command != "due" and "--as-of" not in flags:
        raise c.CoachError(f"{command} needs --as-of, the day of the question the owner answered")
    day = as_of(flags.get("--as-of"))
    kind = flags.get("--list" if command == "due" else "--kind", "all")
    if kind not in (("all", "other") if command == "keep" else KINDS):
        raise c.CoachError(USAGE)
    days = flags.get("--days", "30")
    if not NUMBER_RE.fullmatch(days) or not 1 <= int(days) <= 365:
        raise c.CoachError("--days is a whole number from 1 to 365")
    text = c.read_raw(manifest)[1] if os.path.isfile(manifest) else c.MANIFEST_HEADER
    lines = text.split("\n")  # line endings as stored: a CRLF row keeps its \r
    rows = [(i, cols) for i, cols in due_paths(lines, day, root) if kind == "all" or kind_of(cols) == kind]
    there = [(i, cols) for i, cols in rows if os.path.lexists(cols[2])]
    if command == "due":
        out = "\n".join(cols[2] for _i, cols in there) if "--list" in flags else question(there)
        if out:
            print(out)
        return 0
    c.refuse_test_env()
    if command == "purged":
        eol = "\r\n" if "\r\n" in text else "\n"
        gone = [cols for i, cols in rows if (i, cols) not in there]
        for _i, cols in there:
            print(f"{SCRIPT}: still there, not marked: {cols[2]}", file=sys.stderr)
        if gone:
            stamp = c.today().isoformat()
            add = "".join("\t".join([stamp, old[1], old[2], "-", "purged after the owner's yes", PURGED]) + eol
                          for old in gone)
            c.write_text(manifest, (text if text.endswith("\n") else text + eol) + add, unlock=False)
        print(f"marked {len(gone)} purged path(s); {len(there)} still there")
        return 0
    later = (day + datetime.timedelta(days=int(days))).isoformat()
    for i, cols in there:
        kept = cols[5][len(cols[5].rstrip()):]  # the \r of a CRLF line, when field 6 is the last
        lines[i] = "\t".join(cols[:5] + [later + kept] + cols[6:])
    if there:
        c.write_text(manifest, "\n".join(lines), unlock=False)
    print(f"kept {len(there)} due row(s) until {later}")
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    try:
        return run(sys.argv[1:] if argv is None else argv)
    except c.CoachError as err:
        return c.fail(SCRIPT, str(err), err.code)
    except OSError as err:
        return c.fail(SCRIPT, c.os_error_text(err))


if __name__ == "__main__":
    sys.exit(main())
