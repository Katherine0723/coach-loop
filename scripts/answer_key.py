#!/usr/bin/env python3
"""Add lessons to the answer key, split between train/ and holdout/, and count them.

Usage:
    answer_key.py add <lesson.md>... [--holdout-share 0.3] [--seed S] [--home DIR]
    answer_key.py remove <lesson id> [--home DIR]
    answer_key.py stats [--home DIR]

add copies each lesson file into answer-key/train/ or answer-key/holdout/ as <lesson id>.md.
The lessons are taken in sha256 order of "<seed>:<lesson id>"; each goes to holdout/ when that
brings the whole key's holdout share of cases closer to --holdout-share (default 0.3), else to
train/. The seed is random unless --seed gives one, and it is never stored or printed, so nobody
can recompute the split later. add prints totals only ("added 3 lessons: 2 train, 1 holdout"),
never a lesson id, not even in a refusal. A batch of fewer than 3 lessons gets a warning on
stderr: whoever knows its lesson ids can tell the split from the totals or from train/.

It refuses the whole batch when an id is already in the key (either split; ids compare without
case, so L01 and l01 are the same id), two lessons share an id, a lesson has no case, a lesson
holds what looks like private data or a secret (the patterns of privacy_scan.py, and the words
of config deny_file), or a lesson is still the template (its
how-to comment, or a situation line from a templates/ example). Copied files are created new
(never over an existing file) and read-only, and the read_only paths are locked again.

After add, move the source lesson files where the coach cannot read them.

remove takes a lesson out of the key, for example one that holds private data. It moves the
lesson file and every version of it promote.py kept to the holding folder (config holding) at mode
400, each with a MANIFEST.tsv row whose original path is answer-key/<id>.md (never its split) and
whose purge-after is today, so the next purge question offers it. It prints counts only, never
the split, and warns that stats run before and after it give the split away to whoever saw both.
The coach can still tell the split of an id it knew from whether it was in train/.

stats prints counts only: lessons and cases per split, and the holdout share of cases.
Exit codes: 0 ok, 2 refused or usage error.
"""
import errno
import glob
import hashlib
import os
import secrets
import stat
import sys
from typing import Dict, List, Optional, Set, Tuple

sys.dont_write_bytecode = True
SCRIPT_DIR = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, SCRIPT_DIR)

import _common as c  # noqa: E402

SCRIPT = "answer_key"
SPLITS = ("train", "holdout")
DEFAULT_SHARE = 0.3
SMALL_BATCH = 3
TEMPLATES = os.path.join(os.path.dirname(SCRIPT_DIR), "templates")
EXAMPLE_FILES = ("answer-key-case.md", "replay-case.md", "answer-key-README.md")
TEMPLATE_MARK = "This comment is not part of the format"
USAGE = "usage: answer_key.py add <lesson.md>... [--holdout-share 0.3] [--seed S] | remove <lesson id> | stats"


class Lesson:
    def __init__(self, source: str, lid: str, cases: List[str], text: str) -> None:
        self.source = source
        self.lid = lid
        self.cases = cases
        self.text = text


def plural(n: int, word: str) -> str:
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


def fold(name: str) -> str:
    return c.ident(name)


def split_files(home: str, split: str) -> List[str]:
    return sorted(glob.glob(os.path.join(home, "answer-key", split, "*.md")))


def key_contents(home: str) -> Dict[str, Tuple[int, int, Set[str], Set[str]]]:
    """Per split: (lessons, cases, lesson ids, case ids); the ids casefolded."""
    out = {}
    for split in SPLITS:
        files = split_files(home, split)
        ids, cases = set(), set()
        count = 0
        for path in files:
            ids.add(fold(os.path.basename(path)[: -len(".md")]))
            found = c.case_ids(c.read_text(path))
            cases.update(fold(x) for x in found)
            count += len(found)
        out[split] = (len(files), count, ids, cases)
    return out


def example_lines() -> Set[str]:
    """The situation lines of the example lessons in templates/ (Robin's), stripped."""
    lines = set()
    for name in EXAMPLE_FILES:
        try:
            text = c.read_text(os.path.join(TEMPLATES, name))
        except (OSError, c.CoachError):
            continue
        lines.update(x.strip() for x in c.split_lines(text) if x.strip().startswith("- situation:"))
    return lines


def read_lesson(path: str, examples: Set[str]) -> Lesson:
    try:
        text = c.read_text(path)
    except FileNotFoundError:
        raise c.CoachError(f"no lesson file {path}") from None
    if TEMPLATE_MARK in text:
        raise c.CoachError(f"{path}: still holds the template's how-to comment; delete it and write your own lesson")
    if any(line.strip() in examples for line in c.split_lines(text)):
        raise c.CoachError(f"{path}: still the template's example lesson; write one from a real correction")
    lid = c.lesson_id(text)
    if lid is None:
        stem = os.path.basename(path).rsplit(".", 1)[0]
        lid = stem if c.ID_RE.match(stem) else None
    if lid is None:
        raise c.CoachError(f"{path}: no lesson id (a first line like '# L03: <title>')")
    cases = c.case_ids(text)
    if not cases:
        raise c.CoachError(f"{path}: no case (a '## <case id>' heading)")
    return Lesson(path, lid, cases, text)


def choose_splits(lessons: List[Lesson], seed: str, share: float, held_cases: int, total_cases: int) -> Dict[str, str]:
    """lesson id -> split. Deterministic for a seed and a key."""
    want = share * total_cases
    held = held_cases
    order = sorted(lessons, key=lambda les: hashlib.sha256(f"{seed}:{les.lid}".encode("utf-8")).hexdigest())
    out = {}
    for les in order:
        n = len(les.cases)
        if abs(held + n - want) < abs(held - want):
            out[les.lid] = "holdout"
            held += n
        else:
            out[les.lid] = "train"
    return out


def parse_add(args: List[str]) -> Tuple[List[str], float, Optional[str]]:
    files, share, seed = [], DEFAULT_SHARE, None
    rest = list(args)
    while rest:
        arg = rest.pop(0)
        name, eq, inline = arg.partition("=")
        if name in ("--holdout-share", "--seed"):
            if eq:
                value = inline
            elif rest:
                value = rest.pop(0)
            else:
                raise c.CoachError(f"{name} needs a value")
            if name == "--seed":
                if not value.strip():
                    raise c.CoachError("--seed needs a value")
                seed = value.strip()
            else:
                try:
                    share = float(value)
                except ValueError:
                    share = -1.0
                if not 0 <= share < 1:
                    raise c.CoachError("--holdout-share is a number from 0 up to, not including, 1")
        elif arg.startswith("-") and arg != "-":
            raise c.CoachError(f"unknown flag {arg}")
        else:
            files.append(arg)
    if not files:
        raise c.CoachError(USAGE)
    return files, share, seed


def check_batch(lessons: List[Lesson], key: Dict[str, Tuple[int, int, Set[str], Set[str]]]) -> None:
    """Refuse duplicate ids, naming file positions only, never an id."""
    seen: Dict[str, int] = {}
    for number, les in enumerate(lessons, 1):
        for name in [les.lid] + les.cases:
            other = seen.setdefault(fold(name), number)
            if other != number:
                raise c.CoachError(f"lesson files {other} and {number} share an id; every lesson and case id is unique")
        if len({fold(x) for x in les.cases}) != len(les.cases):
            raise c.CoachError(f"lesson file {number} uses one case id twice")
    for les in lessons:
        names = {fold(les.lid)} | {fold(x) for x in les.cases}
        if any(names & (key[s][2] | key[s][3]) for s in SPLITS):
            raise c.CoachError("an id in this batch is already in the key; give the new lessons new ids")


def create_new(path: str, text: str) -> None:
    """Create a read-only file that must not exist yet (O_EXCL), through a read-only folder."""
    folder = os.path.dirname(path)
    c.make_dirs(folder)
    with c.writable(folder):
        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o444)
        except FileExistsError:
            raise c.CoachError("an id in this batch is already in the key; give the new lessons new ids") from None
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(text.encode("utf-8"))
            os.chmod(path, 0o444)
        except BaseException:
            os.unlink(path)
            raise


def cmd_add(cfg: Dict, home: str, args: List[str]) -> int:
    files, share, seed = parse_add(args)
    seed = seed or secrets.token_hex(16)
    examples = example_lines()
    lessons = [read_lesson(p, examples) for p in files]
    for les in lessons:
        kind = c.private_kind(cfg, les.text)
        if kind:
            raise c.CoachError(c.private_refusal(kind, f"{les.source}:", "take it out"))
    key = key_contents(home)
    check_batch(lessons, key)
    existing = key["train"][1] + key["holdout"][1]
    batch = sum(len(les.cases) for les in lessons)
    chosen = choose_splits(lessons, seed, share, key["holdout"][1], existing + batch)
    made: List[str] = []
    try:
        for les in lessons:
            dest = os.path.join(home, "answer-key", chosen[les.lid], les.lid + ".md")
            create_new(dest, les.text)
            made.append(dest)
    except (OSError, c.CoachError) as err:
        for path in made:  # all or nothing: take back the copies this batch made
            c.remove_file(path)
        if isinstance(err, OSError) and err.errno == errno.EEXIST:
            raise c.CoachError("an id in this batch is already in the key; give the new lessons new ids") from None
        raise
    c.lock_read_only(cfg, home)
    held = sum(1 for split in chosen.values() if split == "holdout")
    print(f"added {plural(len(lessons), 'lesson')}: {len(lessons) - held} train, {held} holdout")
    if len(lessons) < SMALL_BATCH:
        print(f"{SCRIPT}: warning: a batch of fewer than {SMALL_BATCH} lessons gives the split away to anyone "
              "who knows its lesson ids; add lessons in batches of 3 or more", file=sys.stderr)
    return 0


def cmd_remove(cfg: Dict, home: str, args: List[str]) -> int:
    if len(args) != 1 or not c.ID_RE.match(args[0]):
        raise c.CoachError(USAGE)
    lid = args[0]
    found = [p for split in SPLITS for p in split_files(home, split)
             if fold(os.path.basename(p)[: -len(".md")]) == fold(lid)]
    if not found:
        raise c.CoachError("no lesson with that id in the key")
    path = os.path.join(os.path.realpath(os.path.dirname(found[0])), os.path.basename(found[0]))
    if os.path.islink(path) or not stat.S_ISREG(os.lstat(path).st_mode):
        raise c.CoachError("that lesson is not a plain file in the key (a link?); take it out by hand")
    import promote  # holding_dir and versions_dir: the same folders promote.py uses
    holding, day = promote.holding_dir(cfg, home), c.today().isoformat()
    folder = promote.versions_dir(home, path)
    kept = [os.path.join(folder, n) for n in sorted(os.listdir(folder))] if os.path.isdir(folder) else []
    kept = [k for k in kept if not os.path.islink(k) and os.path.isfile(k)]
    original = os.path.join(home, "answer-key", f"{lid}.md")
    moves = [(path, f"{lid}.md.{c.stamp_now()}", original)]
    moves += [(k, f"{lid}.md.version-{os.path.basename(k)}", original + " (a kept version)") for k in kept]
    c.make_dirs(holding, unlock=False)
    if not os.access(holding, os.W_OK | os.X_OK):
        raise c.CoachError(f"the holding folder {c.display(holding)} is read-only; nothing was moved")
    with c.folder_lock(holding):  # homes share the holding folder and its MANIFEST.tsv
        hold_all(holding, moves, day)
    c.lock_read_only(cfg, home)
    print(f"removed 1 lesson and {plural(len(kept), 'kept version')} to the holding folder; "
          "the next purge question offers them")
    print(f"{SCRIPT}: warning: answer_key.py stats run before and after a remove differ in the split this lesson "
          "was in, so whoever saw both knows it; keep stats output away from the coach", file=sys.stderr)
    return 0


def hold_all(holding: str, moves: List[Tuple[str, str, str]], day: str) -> None:
    """Move each (source, name, original path) into the holding folder at mode 400, with one
    MANIFEST.tsv row each. The new MANIFEST is staged before the first move, so a folder that
    cannot take it stops the run with nothing moved; a move that fails puts back the ones done."""
    manifest = os.path.join(holding, "MANIFEST.tsv")
    text = c.read_text(manifest) if os.path.isfile(manifest) else c.MANIFEST_HEADER
    if text and not text.endswith("\n"):
        text += "\n"
    pairs, taken = [], set()
    for src, name, original in moves:
        dest = c.unique_path(os.path.join(holding, name), "")
        while dest in taken:
            dest = c.unique_path(dest + "-x", "")
        taken.add(dest)
        row = [day, original, dest, str(os.path.getsize(src)), "removed from the answer key (private data or retired)", day]
        text += "\t".join(x.replace("\t", " ").replace("\n", " ") for x in row) + "\n"
        pairs.append((src, dest))
    staged = c.stage_bytes(manifest, text.encode("utf-8"), unlock=False)
    done: List[Tuple[str, str]] = []
    try:
        for src, dest in pairs:
            c.move_file(src, dest)
            done.append((src, dest))
            os.chmod(dest, 0o400)
        c.commit_staged(staged, manifest, unlock=False)
    except BaseException:
        for src, dest in reversed(done):
            os.chmod(dest, 0o600)
            c.move_file(dest, src)
        c.remove_file(staged, unlock=False)
        raise


def cmd_stats(cfg: Dict, home: str, args: List[str]) -> int:
    if args:
        raise c.CoachError(USAGE)
    key = key_contents(home)
    for split in SPLITS:
        lessons, cases = key[split][0], key[split][1]
        print(f"{split}: {plural(lessons, 'lesson')}, {plural(cases, 'case')}")
    total = key["train"][1] + key["holdout"][1]
    if total:
        print(f"holdout share: {round(100 * key['holdout'][1] / total)}% of cases")
    else:
        print("holdout share: 0% of cases (no cases yet)")
    return 0


def run(argv: List[str]) -> int:
    args, home_arg = [], None
    rest = list(argv)
    while rest:
        arg = rest.pop(0)
        if arg in ("-h", "--help"):
            print(__doc__)
            return 0
        if arg == "--home":
            if not rest:
                raise c.CoachError("--home needs a value")
            home_arg = rest.pop(0)
        elif arg.startswith("--home="):
            home_arg = arg.split("=", 1)[1]
        else:
            args.append(arg)
    if not args or args[0] not in ("add", "remove", "stats"):
        raise c.CoachError(USAGE)
    home = c.improve_home(home_arg)
    c.refuse_test_home(home)
    if not os.path.isdir(os.path.join(home, "answer-key")):
        raise c.no_home(home, home_arg, "answer key")
    cfg = c.load_config(home)
    if args[0] in ("add", "remove"):
        c.refuse_test_env()
        with c.home_lock(home):  # one writing run at a time, like promote.py
            return (cmd_add if args[0] == "add" else cmd_remove)(cfg, home, args[1:])
    return cmd_stats(cfg, home, args[1:])


def main(argv: Optional[List[str]] = None) -> int:
    try:
        return run(sys.argv[1:] if argv is None else argv)
    except c.CoachError as err:
        return c.fail(SCRIPT, str(err), err.code)
    except OSError as err:
        return c.fail(SCRIPT, c.os_error_text(err))


if __name__ == "__main__":
    sys.exit(main())
