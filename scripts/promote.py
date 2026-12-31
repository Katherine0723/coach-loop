#!/usr/bin/env python3
"""Promote one candidate change into its live target, through hard gates. Only this script
writes live targets and the answer key; the coach only drafts candidates.

Usage:
    promote.py --check [--level 3] <candidate> <target>         gates and a dry run; writes nothing
    promote.py --level 3 <candidate> <target>                    automatic: every gate must pass
    promote.py --level 2 --approved <ref> <candidate> <target>   after a human yes (<ref>: an issue,
                                                                 item or message id)
    promote.py --revert <versions/<slug>/<stamp>.before> <target> [--why "<reason>"]
    promote.py --due                                             ledger rows whose check date has come

Every form takes --home DIR (else env IMPROVE_HOME, else ./improve). Flags may come before or
after the paths.

Gates, in order (a refusal exits 2 with one reason line):
    1 the control surface and owners (every level): nothing inside the improve home except
      answer-key/, nothing inside any other improve home (a folder above the target with an
      answer-key/ folder and a regular LEVEL, ledger.md or config.json file, or with a ledger.md
      whose first line is the ledger header), nothing inside this kit, no agent settings file, no
      file config "owners" names, no /.vol/ path, and outside the answer key no target that is
      read-only or whose nearest existing folder is (only the improve home and the answer key
      are unlocked for a write)
    2 target and base_sha256, and for the answer key and the loop skills a verifier score
      pinned to the draft   3 each FIND matches once   4 protected sections, none changed,
      dropped or added (not for the answer key)   5 no unsafe added text   6 caps
    7 one change per file per window
    8 domain   9 LEVEL, and with --approved equal to config "path_fix_approval" (the owner's
      standing yes) only an answer-key case in train/ or holdout/ and a path-only change
    10 level-3 only: a target a configured domain's match list names itself (default_domain is
       level 2 at most), new files, frontmatter (any file that starts with a --- block), headings,
       the answer key, level3_never with the loop-verifier, loop-coach and loop-builder skills
       always added (LOOP_SKILLS), the rules files a verifier session loads and what they import
       (VERIFIER_RULES in the user's home, PROJECT_RULES in the folder that holds the improve home
       and every folder above it), the skills and other instruction folders a verifier session loads
       (VERIFIER_SKILLS, PROJECT_SKILLS), the fixed list of files that run code or grant access (LEVEL3_NEVER),
       changed lines and added characters (max_added_chars), the scope (every changed line inside
       the rule or section the target: line of the candidate's lesson names), a number from
       answer-key/measures.md, the verifier's score for this exact draft on the answer key as it
       is now (key_sha256; backing and taste from that score, never from the candidate), and a
       replay PASS of max(3, replay.repeat) runs a side (3 is LEVEL3_MIN_RUNS, fixed in code)
       where the domain needs one, and an effect on the lesson's own cases (effect_gate).

Paths compare by their canonical spelling (on macOS the kernel names the path, so firmlink and
/.vol/ spellings resolve) or by file identity, and the gate-1 check of the improve home and the
kit also walks the target's folders by inode. The user's home for ~ comes from the user
database, never from env HOME (unless COACH_TEST=1), and ledger rows hold absolute paths.

A promotion keeps the old bytes as versions/<slug>/<stamp>.before with a <stamp>.target note of
whose version it is, the sha256 of the bytes it wrote (after_sha256), and its stamp and the
sha256 of the .before (before_sha256; a holdout file's versions stay inside the holdout, in
holdout/.versions/), moves the candidate and its score next to it, appends a ledger row whose
change ends in "(version <stamp>, before_sha256 <sha>)" and re-locks the read_only paths. The
versions and the ledger row are made ready before the target is written; if any step fails,
the target is put back. A revert never deletes: a file the promotion created moves to the holding folder (config
"holding") with a MANIFEST.tsv row, and the reverted change's pending row becomes "reverted
<date>". A revert refuses when the target changed since the promotion (its sha256 is not
after_sha256): draft a reverse candidate or ask the owner. It puts back only a version a
promotion kept: the .before must match its note's stamp and before_sha256, and a ledger row that
a promotion wrote (not a revert) must name both, so a .before that no promotion row names, or a
revert's own, is refused at every level. For the answer key and the loop skills the revert also
needs the promotion's <stamp>.candidate.md and <stamp>.score beside the .before: the score's
candidate_sha256 is that candidate's, and the candidate names this file, was drafted on the
.before (base_sha256) and rebuilds after_sha256 from it. The ledger, versions/ and scores are
files the same user can write, so these checks raise the bar; they are no lock. It also refuses
to change a protected section (outside the answer key)
or to put back unsafe text (gates 4 and 5). Env COACH_TODAY and COACH_HOLDING are
for tests (with COACH_TEST=1); a writing run refuses them otherwise.
"""
import datetime
import difflib
import glob
import hashlib
import json
import os
import re
import stat
import sys
from typing import Dict, List, Optional, Set, Tuple

sys.dont_write_bytecode = True
SCRIPT_DIR = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, SCRIPT_DIR)

import _common as c  # noqa: E402

SCRIPT = "promote"
KIT = os.path.dirname(SCRIPT_DIR)
EXPLICIT = ("explicit-once", "explicit-repeated")
# Agent settings files: they hold permissions, hooks and tool access, so no promotion writes them.
SETTINGS = ("*/.claude/settings*.json", "*/.claude.json", "*/.codex/config.toml", "*/.gemini/settings.json")
# Files that run code or grant access: never at level 3, whatever config says (level 2 still can).
LEVEL3_NEVER = (
    "*/.mcp.json", "*/.git/*", "*/.ssh/*", "*/.claude/hooks/*",
    "*/.bashrc", "*/.zshrc", "*/.profile", "*/.bash_profile", "*/.zprofile",
    "*/.bash_login", "*/.zshenv", "*/.zlogin",
)
# The loop's own skills: never at level 3, added to config level3_never (an owner's list never drops them).
# loop-builder is one: it decides when a task counts as done and writes the task log the report counts.
LOOP_SKILLS = ("*/skills/loop-verifier/*", "*/skills/loop-coach/*", "*/skills/loop-builder/*")
# The rules files a verifier session loads from your home, for each agent the kit knows, and every
# file they import (@path, up to IMPORT_DEPTH hops): they steer the grader, so never at level 3.
VERIFIER_RULES = ("~/.claude/CLAUDE.md", "~/.claude/rules/*", "~/.codex/AGENTS.md", "~/.gemini/GEMINI.md")
# The project rules files a verifier session loads from the folder it runs in and every folder above
# it. The verifier runs in the project that holds the improve home (README step 1 installs the skills
# there), so these count in that folder, every folder above it, and the user's home.
PROJECT_RULES = ("CLAUDE.md", "CLAUDE.local.md", ".claude/CLAUDE.md", ".claude/rules", "AGENTS.md",
                 "AGENTS.override.md", "GEMINI.md")
# The skills, subagents, commands, plugins and other instruction folders and files a verifier session
# loads, for each agent the kit knows: personal ones in your home, and project ones in the folder that
# holds the improve home, every folder above it and your home. They can steer the grader while it
# scores, so no file under them is a level-3 target. ~/.claude/projects holds Claude Code's memory files.
VERIFIER_SKILLS = ("~/.claude/skills", "~/.claude/agents", "~/.claude/commands", "~/.claude/plugins",
                   "~/.claude/output-styles", "~/.claude/projects", "~/.agents/skills", "~/.codex/skills", "~/.codex/prompts",
                   "~/.codex/AGENTS.override.md", "~/.cursor/skills", "~/.cursor/rules", "~/.gemini/skills",
                   "~/.gemini/commands", "~/.gemini/extensions", "~/.copilot/skills", "~/.copilot/agents",
                   "~/.copilot/copilot-instructions.md")
PROJECT_SKILLS = (".claude/skills", ".claude/agents", ".claude/commands", ".claude/output-styles",
                  ".agents/skills", ".codex/skills", ".cursor/skills", ".cursor/rules", ".cursorrules",
                  ".gemini/skills", ".gemini/commands", ".gemini/extensions", ".copilot/skills",
                  ".github/skills", ".github/agents", ".github/instructions", ".github/copilot-instructions.md")
IMPORT_RE = re.compile(r"(?:^|\s)@((?:~/|/|\.\.?/)?[^\s`'\"<>()\[\]]+)")
IMPORT_DEPTH = 5
# Beside an answer-key/ folder, any of these (a regular file or a symlink) marks an improve
# home, whichever --home a run names (see is_improve_home).
HOME_MARKERS = ("LEVEL", "ledger.md", "config.json")
FRONTMATTER_RE = re.compile(r"\A\ufeff?---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)", re.S)
PENDING_RE = re.compile(r"^pending \(check (\d{4}-\d\d-\d\d)\)$")
STAMP_TEXT = r"\d{8}T\d{6}Z(?:-\d+)?"
STAMP_RE = re.compile(rf"^{STAMP_TEXT}$")
# Rows only promote.py writes, each closing one earlier change by its version stamp: a revert, a
# 14-day check that kept it, the owner's close, and an undo candidate (level 2). A candidate never
# has one of these kinds, so no drafted text can close a change.
CLOSE_KINDS = ("revert", "check", "close", "undo")
CLOSES_RE = re.compile(rf"^(?:reverted to|kept|closed|undoes) ({STAMP_TEXT})(?![0-9A-Za-z-])")
# The end of a promotion row's change cell: the version it kept, so only that one can be put back.
VERSION_RE = re.compile(r"\(version ([0-9A-Za-z-]+), before_sha256 ([0-9a-f]{64})\)$")
# <stamp>.closed beside a change's .before: the chain cell of the check or close row that closed it.
CLOSED_SUFFIX = ".closed"
USAGE = (
    "usage: promote.py [--check | --level 3 | --level 2 --approved <ref>] <candidate> <target>"
    " | --revert <stamp>.before <target> [--why <reason>] | --due [--apply]"
    " | --close <stamp> --approved <ref> [--why <reason>] | --verify-ledger"
)


class Refusal(c.CoachError):
    """A gate refused the change."""


class Options:
    def __init__(self) -> None:
        self.check = False
        self.revert = False
        self.due = False
        self.apply = False
        self.verify_ledger = False
        self.close: Optional[str] = None
        self.level: Optional[int] = None
        self.approved: Optional[str] = None
        self.why = ""
        self.home: Optional[str] = None
        self.paths: List[str] = []


def parse_args(argv: List[str]) -> Options:
    opts = Options()
    args = list(argv)
    while args:
        arg = args.pop(0)
        if arg in ("-h", "--help"):
            print(__doc__)
            sys.exit(0)
        name, eq, inline = arg.partition("=")
        if name in ("--level", "--approved", "--why", "--home", "--close"):
            if eq:
                value = inline
            elif args:
                value = args.pop(0)
            else:
                raise c.CoachError(f"{name} needs a value")
            if name == "--level":
                if value not in ("2", "3"):
                    raise c.CoachError("--level is 2 or 3")
                opts.level = int(value)
            elif name == "--approved":
                if not value.strip():
                    raise c.CoachError("--approved needs a reference (an issue, item or message id)")
                opts.approved = value.strip()
            elif name == "--why":
                opts.why = value.strip()
            elif name == "--close":
                if not STAMP_RE.match(value.strip()):
                    raise c.CoachError("--close takes the version stamp of a change, such as 20261203T061139Z")
                opts.close = value.strip()
            else:
                opts.home = value
        elif arg in ("--check", "--revert", "--due", "--apply", "--verify-ledger"):
            setattr(opts, arg[2:].replace("-", "_"), True)
        elif arg.startswith("-") and arg != "-":
            raise c.CoachError(f"unknown flag {arg}")
        else:
            opts.paths.append(arg)
    alone = opts.paths or opts.check or opts.revert or opts.level is not None
    if opts.apply and not opts.due:
        raise c.CoachError("--apply goes with --due")
    if opts.due or opts.verify_ledger:
        if alone or opts.approved or opts.why or opts.close or (opts.due and opts.verify_ledger):
            raise c.CoachError("--due takes only --home and --apply; --verify-ledger takes only --home")
        return opts
    if opts.close:
        if alone or not opts.approved:
            raise c.CoachError("--close <stamp> takes --approved <ref> (the owner's yes) and maybe --why, no paths")
        return opts
    if len(opts.paths) != 2:
        raise c.CoachError(USAGE)
    if opts.check and opts.revert:
        raise c.CoachError("--check and --revert do not go together")
    if opts.revert and (opts.level is not None or opts.approved):
        raise c.CoachError("--revert takes no --level or --approved")
    if opts.why and not opts.revert:
        raise c.CoachError("--why goes with --revert")
    if opts.approved and opts.level == 3:
        raise c.CoachError("--approved goes with --level 2; level 3 is automatic")
    if not opts.check and not opts.revert and opts.level is None:
        raise c.CoachError("say --level 3, or --level 2 --approved <ref>")
    return opts


# ----- text helpers -------------------------------------------------------------------------------

def read_target(path: str) -> Tuple[bytes, str]:
    """(bytes, text) of the target as stored; empty for a file that does not exist yet."""
    if os.path.isdir(path):
        raise Refusal(f"{c.display(path)} is a folder, not a file")
    if os.path.lexists(path) and not os.path.isfile(path):
        raise Refusal(f"{c.display(path)} is not a regular file")
    return c.read_raw(path) if os.path.isfile(path) else (b"", "")


PROTECT_OPEN = re.compile(r"^\s*<!--\s*protected\s*-->\s*$", re.I)
PROTECT_CLOSE = re.compile(r"^\s*<!--\s*/protected\s*-->\s*$", re.I)


def protected_sections(text: str, pattern: "re.Pattern[str]") -> Dict[str, List[str]]:
    """Each protected heading with its lines, up to the next heading of the same or a higher level,
    and each block between a <!-- protected --> line and the next <!-- /protected --> line (or the
    end of the file), named by its place: in any language, and whatever the headings say."""
    out: Dict[str, List[str]] = {}
    current, current_level, block, blocks = None, 0, None, 0
    for line, level in c.markdown_lines(text):
        if level and current is not None and level <= current_level:
            current = None
        if level and current is None and pattern.search(line):
            current, current_level = line.strip(), level
        if current is not None:
            out.setdefault(current, []).append(line)
        if block is None and PROTECT_OPEN.match(line):
            blocks += 1
            block = f"<!-- protected --> block {blocks}"
        if block is not None:
            out.setdefault(block, []).append(line)
            if PROTECT_CLOSE.match(line):
                block = None
    return out


def headings(text: str) -> set:
    return {line.strip() for line, level in c.markdown_lines(text) if level}


def frontmatter(text: str) -> str:
    match = FRONTMATTER_RE.match(text)
    return match.group(1) if match else ""


def diff_lines(old: str, new: str) -> Tuple[List[str], List[str]]:
    """(added lines, removed lines) of a unified diff, lines split on \\n only."""
    added, removed = [], []
    for line in difflib.unified_diff(c.split_lines(old), c.split_lines(new), lineterm="", n=0):
        if line.startswith("+") and not line.startswith("+++"):
            added.append(line[1:])
        elif line.startswith("-") and not line.startswith("---"):
            removed.append(line[1:])
    return added, removed


def fraction(value: str) -> Tuple[int, int]:
    """'n/N' as (n, N); ValueError when malformed."""
    match = re.match(r"^(\d+)/(\d+)$", value.strip())
    if not match:
        raise ValueError(value)
    return int(match.group(1)), int(match.group(2))


def holdout_dir(home: str) -> str:
    return os.path.join(home, "answer-key", "holdout")


def key_dir(home: str) -> str:
    return os.path.join(home, "answer-key")


def existing_ancestors(path: str) -> List[os.stat_result]:
    """The stat of the path (when it exists) and of every existing folder above it, up to /."""
    out, probe = [], path
    while True:
        try:
            out.append(os.stat(probe))
        except OSError:
            pass
        parent = os.path.dirname(probe)
        if parent == probe:
            return out
        probe = parent


def within(path: str, folder: str) -> bool:
    """True when `path` is `folder` or below it, by spelling or by file identity (an existing
    folder above the path is the same inode as `folder`: a firmlink or a bind mount)."""
    if c.inside(path, folder):
        return True
    try:
        want = os.stat(folder)
    except OSError:
        return False
    return any(os.path.samestat(st, want) for st in existing_ancestors(path))


def same_place(a: str, b: str) -> bool:
    """Two canonical paths name one file: same spelling (case and normalization ignored), or
    both exist and are the same file."""
    if c.ident(a) == c.ident(b):
        return True
    try:
        return os.path.samefile(a, b)
    except OSError:
        return False


def versions_dir(home: str, target: str) -> str:
    """versions/<slug>/, except for a holdout file: its old versions stay inside the holdout."""
    held = holdout_dir(home)
    if within(target, held):
        return os.path.join(held, ".versions", c.slug_of(target))
    return os.path.join(home, "versions", c.slug_of(target))


def ledger_target(home: str, target: str) -> str:
    """The target as its ledger row holds it: the absolute path, a holdout file only as its folder."""
    held = holdout_dir(home)
    return held + "/" if within(target, held) else target


def shown(home: str, target: str) -> str:
    """The target as stdout shows it: ~ for the user's home, a holdout file only as its folder."""
    held = holdout_dir(home)
    return c.display(held) + "/" if within(target, held) else c.display(target)


def has_number(head: Dict[str, str]) -> bool:
    return head.get("number", "").strip().lower() not in ("", "-", "none", "n/a")


def is_revert_row(row: Dict[str, object]) -> bool:
    """A row that promote.py --revert wrote (a candidate can never write one)."""
    return str(row["kind"]).casefold() == "revert" and row["by"] == "promote.py"


def row_path(row: Dict[str, object]) -> str:
    """A ledger row's target as a canonical path (older rows may start with ~)."""
    return c.canonical(str(row["target"]).strip("`"))


def same_target(row: Dict[str, object], target: str) -> bool:
    return same_place(row_path(row), target)


def row_kind(row: Dict[str, object]) -> str:
    return str(row["kind"]).strip().casefold()


def closes(row: Dict[str, object]) -> Optional[str]:
    """The version stamp of the earlier change this row closes, or None: a revert, check or close
    row that promote.py wrote, or an undo (a level-2 candidate with undoes:)."""
    kind = row_kind(row)
    if kind not in CLOSE_KINDS or (kind != "undo" and row["by"] != "promote.py"):
        return None
    match = CLOSES_RE.match(str(row["change"]))
    return match.group(1) if match else None


def row_stamp(row: Dict[str, object]) -> Optional[str]:
    """The version stamp a promotion row kept (its change cell ends in "(version <stamp>, ...)")."""
    kind = row_kind(row)
    if kind in CLOSE_KINDS and kind != "undo":
        return None
    match = VERSION_RE.search(str(row["change"]))
    return match.group(1) if match else None


def closed_by(rows: List[Dict[str, object]]) -> Dict[str, Dict[str, object]]:
    """Version stamp -> the first later row that closed that change."""
    out: Dict[str, Dict[str, object]] = {}
    for row in rows:
        stamp = closes(row)
        if stamp:
            out.setdefault(stamp, row)
    return out


def reverted(row: Dict[str, object], closed: Dict[str, Dict[str, object]]) -> bool:
    """True when a promotion row's change was taken back: a revert or an undo closed it (or, in a
    ledger from before the hash chain, its result was rewritten to "reverted <date>")."""
    stamp = row_stamp(row)
    shut = closed.get(stamp) if stamp else None
    return (shut is not None and row_kind(shut) in ("revert", "undo")) or str(row["result"]).startswith("reverted")


def open_checks(rows: List[Dict[str, object]]) -> List[Tuple[Dict[str, object], str, str]]:
    """(row, version stamp, check date) for each promotion still waiting for its check: its result
    is "pending (check <date>)" and no later row closed it."""
    closed = closed_by(rows)
    out = []
    for row in rows:
        stamp = row_stamp(row)
        match = PENDING_RE.match(str(row["result"]))
        if stamp and match and stamp not in closed and not str(row["result"]).startswith("reverted"):
            out.append((row, stamp, match.group(1)))
    return out


def version_notes(home: str, suffixes: Tuple[str, ...] = (".target", CLOSED_SUFFIX)) -> List[Tuple[str, bool]]:
    """(path, in the holdout's versions) of every note under versions/ and the holdout's
    .versions/: the <stamp>.target note of each promotion and revert, and the <stamp>.closed note
    of each check and close row."""
    out = []
    for top, held in ((os.path.join(home, "versions"), False), (os.path.join(holdout_dir(home), ".versions"), True)):
        for suffix in suffixes:
            out += [(note, held) for note in sorted(glob.glob(os.path.join(glob.escape(top), "*", "*" + suffix)))]
    return out


def chain_problems(home: str) -> List[str]:
    """What is wrong with the ledger, or []: a break in its hash chain (c.ledger_chain; with the
    chain column in the header, every row needs a chain cell), or a note that names a ledger chain
    cell no row holds (a row dropped or changed, the last one too). Every row promote.py writes
    leaves one: a promotion's or a revert's .target note, a check's or a close's .closed note. A
    note in the holdout's versions is named only as that, never by its folder."""
    rows = c.ledger_entries(home)
    _last, problems = c.ledger_chain(rows, strict=c.chained_header(home))
    chains = {str(row["chain"]) for row in rows if row["chain"]}
    for note, held in version_notes(home):
        name = "a version note in the holdout's versions" if held else \
            f"versions/{os.path.basename(os.path.dirname(note))}/{os.path.basename(note)}"
        try:
            want = c.fields_of(c.read_text(note)).get("ledger_chain", "")
        except (OSError, c.CoachError):
            problems.append(f"{name} cannot be read")
            continue
        if want and want not in chains:
            problems.append(f"{name}: its ledger row is gone or was changed")
    return problems


def closing_row(cfg: Dict, home: str, target: str, stamp: str, cells: List[str]) -> None:
    """Append a check or close row that closes the change <stamp>, with its <stamp>.closed note
    beside that change's .before: the note names the row's chain cell, so a dropped row shows in
    chain_problems even when it was the last one. The note goes first and is removed again if the
    ledger write fails."""
    text, chain = c.ledger_with(home, cells)
    note = os.path.join(versions_dir(home, target), stamp + CLOSED_SUFFIX)
    c.make_dirs(os.path.dirname(note))
    c.write_text(note, f"closes: {stamp}\nkind: {cells[1]}\nledger_chain: {chain}\n")
    try:
        c.write_text(os.path.join(home, "ledger.md"), text)
    except BaseException:
        c.remove_file(note)
        raise
    finally:
        c.lock_read_only(cfg, home)


def ledger_stamps(home: str) -> set:
    """Every version stamp a ledger row names, as a change it kept or one it closes."""
    rows = c.ledger_entries(home)
    return {s for row in rows for s in (row_stamp(row), closes(row)) if s}


# ----- gates --------------------------------------------------------------------------------------

def regular_file(path: str) -> bool:
    """True for a regular file itself, never a symlink, folder or device."""
    try:
        return stat.S_ISREG(os.lstat(path).st_mode)
    except OSError:
        return False


def scored_draft(candidate: str) -> bool:
    """True when the candidate and its .score are regular files and the score is pinned to it."""
    score = c.score_path(candidate)
    if not (regular_file(candidate) and regular_file(score)):
        return False
    return c.read_score(score).get("candidate_sha256") == c.sha256_file(candidate)


def guarded(home: str, target: str) -> bool:
    """The answer key (holdout and measures.md included) and the installed loop-verifier,
    loop-coach and loop-builder skills (LOOP_SKILLS): a promotion takes only a scored draft, and a
    revert of one also checks the promotion's own candidate and score."""
    return within(target, key_dir(home)) or c.match_any(list(LOOP_SKILLS), target, home)


def starts_as_ledger(path: str) -> bool:
    """True when a regular file (or a link to one) opens with the ledger's header row."""
    if not os.path.isfile(path):
        return False
    want = (c.LEDGER_HEADER.splitlines()[0], c.OLD_LEDGER_HEADER)
    try:
        with open(path, "rb") as fh:
            first = fh.readline(4096)
    except OSError:
        return False
    return first.decode("utf-8", "replace").lstrip("\ufeff").strip() in want


def is_improve_home(folder: str) -> bool:
    """A home is known by its shape, whatever LEVEL says (a missing LEVEL means level 2): an
    answer-key/ folder with LEVEL, ledger.md or config.json next to it as a regular file or a
    symlink, or a ledger.md that opens with the ledger header. A stray level file and a
    config.json in an ordinary project make no home."""
    if os.path.isdir(os.path.join(folder, "answer-key")) and any(
            regular_file(os.path.join(folder, name)) or os.path.islink(os.path.join(folder, name))
            for name in HOME_MARKERS):
        return True
    return starts_as_ledger(os.path.join(folder, "ledger.md"))


def other_home(home: str, target: str) -> Optional[str]:
    """The nearest folder above the target that is an improve home other than `home`, or None."""
    probe = os.path.dirname(target)
    while True:
        if is_improve_home(probe) and not same_place(probe, home):
            return probe
        parent = os.path.dirname(probe)
        if parent == probe:
            return None
        probe = parent


def _raise(err: OSError) -> None:
    raise err


def link_reaching(home: str, target: str) -> Optional[str]:
    """The first symlink inside the home whose destination lies outside it and is the target or
    a folder above it, or None. Each link is resolved, but a linked folder is never walked into,
    so the search stays in the home; a folder it cannot list stops the run."""
    for folder, dirs, files in os.walk(home, onerror=_raise):
        for name in sorted(dirs + files):
            link = os.path.join(folder, name)
            if not os.path.islink(link):
                continue
            dest = c.canonical(link)
            if not within(dest, home) and within(target, dest):
                return link
    return None


def surface_gate(cfg: Dict, home: str, target: str) -> None:
    """The loop never edits its own controls, at any level (fixed here, not in config)."""
    name = os.path.basename(target)
    if any(ch in target for ch in "|`\n\r"):
        raise Refusal(f"{name}: a path with | or ` or a line break cannot be named in a ledger row; "
                      "rename it, or change it by hand")
    if c.volfs(target):
        raise Refusal(f"{target} is a /.vol/ path (a file named by its inode): name the target by its real path")
    found = other_home(home, target)
    if found:
        raise Refusal(
            f"{name} is inside another improve home ({c.display(found)}): promote.py writes only the "
            "answer key of the --home it runs with; the owner edits the rest by hand"
        )
    if within(target, home) and not within(target, key_dir(home)):
        raise Refusal(
            f"{name} is part of the improve home (LEVEL, config, ledger, candidates, scores, versions): "
            "promote.py never writes it; the owner edits it by hand"
        )
    link = None if within(target, home) else link_reaching(home, target)
    if link:
        raise Refusal(
            f"{name} is reached through a link in the improve home ({c.display(link)}): "
            "promote.py never writes through one; remove the link or edit the file by hand"
        )
    if within(target, c.canonical(KIT)):
        raise Refusal(f"{name} is part of the coach-loop kit: promote.py never writes it; change it by hand")
    if c.match_any(list(SETTINGS), target, home):
        raise Refusal(f"{name} is an agent settings file: promote.py never writes it; change it by hand")
    hooks = os.environ.get("COACH_HOOKS_CONFIG", "").strip()
    if hooks and same_place(c.canonical(hooks), target):
        raise Refusal(f"{name} is the hooks config (COACH_HOOKS_CONFIG), which sets the guard: promote.py "
                      "never writes it; change it by hand")
    if c.inside(target, c.expand_path(cfg["guard_log"], home)):
        raise Refusal(f"{name} is the guard log: promote.py never writes it")


def nearest_folder(path: str) -> str:
    """The deepest existing folder above `path`."""
    probe = os.path.dirname(path)
    while not os.path.isdir(probe) and os.path.dirname(probe) != probe:
        probe = os.path.dirname(probe)
    return probe


def unlocked_here(home: str, target: str) -> bool:
    """True for a target in the improve home (only the answer key gets past gate 1): promote.py
    may open a read-only folder there for the write. Anywhere else the owner's write bits hold."""
    return within(target, home)


def read_only_gate(home: str, target: str) -> None:
    """Outside the improve home a read-only target, or a read-only nearest existing folder, is
    the owner's no: refused at every level, never unlocked for the write."""
    if unlocked_here(home, target):
        return
    how = "change it by hand or unlock it"
    if os.path.lexists(target) and not os.access(target, os.W_OK):
        raise Refusal(f"{os.path.basename(target)} is read-only: {how}")
    folder = nearest_folder(target)
    if not os.access(folder, os.W_OK | os.X_OK):
        raise Refusal(f"{c.display(folder)} is read-only: {how}")


def owner_gate(cfg: Dict, home: str, target: str) -> None:
    for own in cfg["owners"]:
        if c.match_any([own["match"]], target, home):
            how = f"; {own['how']}" if own.get("how") else ""
            raise Refusal(f"{os.path.basename(target)} belongs to {own['owner']}{how}")


def verified_score(home: str, candidate: str) -> Dict[str, str]:
    """The verifier's score, checked; refuses unless it is a full PASS for this exact draft on
    the answer key as it is now."""
    score = c.read_score(candidate)
    name = os.path.basename(c.score_path(candidate))
    if not score:
        raise Refusal(f"no verifier score ({name}); have the verifier score this draft (verify.py score)")
    if "result" not in score:
        raise Refusal("the score holds no verifier result yet (only a replay); have the verifier score it")
    try:
        cases = int(score.get("cases", ""))
        failed = int(score.get("failed", ""))
        live_n, live_total = fraction(score.get("live", ""))
        cand_n, cand_total = fraction(score.get("candidate", ""))
    except ValueError:
        raise Refusal(
            f"{name} cannot be read: cases and failed need whole numbers, live and candidate "
            "fractions such as 9/12"
        ) from None
    if cases <= 0 or cand_total <= 0:
        raise Refusal("the verifier scored 0 cases; with an empty answer key every change needs a human yes")
    if score.get("result") != "PASS":
        raise Refusal(f"the verifier result is {score.get('result') or 'empty'}, not PASS")
    if failed != 0:
        raise Refusal(f"the verifier found {failed} failed case(s)")
    if score.get("holdout") != "yes":
        raise Refusal("the score was not made on the full key with the holdout (holdout: yes)")
    if not live_total == cand_total == cases:
        raise Refusal(f"the score is not on the whole key: live {live_n}/{live_total} and candidate "
                      f"{cand_n}/{cand_total} must both be out of its {cases} cases")
    if cand_n < live_n:
        raise Refusal(f"the candidate scores {cand_n}, below the live text's {live_n}")
    if cand_n != cand_total:
        raise Refusal(f"the candidate passes {cand_n} of {cand_total} cases; level 3 needs every case")
    if score.get("candidate_sha256") != c.sha256_file(candidate):
        raise Refusal("the score is for another draft (candidate_sha256 differs); have the verifier score this one")
    if not score.get("train_results") or not score.get("holdout_candidate"):
        raise Refusal("the score was not counted from per-case results (verify.py score --results); "
                      "a typed count never counts for level 3")
    if score.get("key_sha256") != c.key_sha256(home):
        raise Refusal(
            "the answer key changed since this score (key_sha256 differs or is missing); "
            "have the verifier score this draft again on the whole key"
        )
    return score


def verifier_folders(home: str) -> List[str]:
    """The folder that holds the improve home, every folder above it, and the user's home: where a
    verifier session that runs there loads project rules and project skills from."""
    folders, folder = [], os.path.dirname(c.canonical(home))
    while True:
        folders.append(folder)
        parent = os.path.dirname(folder)
        if parent == folder:
            break
        folder = parent
    folders += [] if c.user_home() in folders else [c.user_home()]
    return folders


def project_rules(home: str) -> List[str]:
    """PROJECT_RULES in verifier_folders: the project rules a verifier session that runs there loads."""
    return [os.path.join(f, name) for f in verifier_folders(home) for name in PROJECT_RULES]


def verifier_skills(home: str) -> List[str]:
    """VERIFIER_SKILLS, and PROJECT_SKILLS in verifier_folders: every skills folder (and the other
    instruction folders and files in those lists) a verifier session loads, whether or not it exists yet."""
    listed = ([c.canonical(c.expand_user(path)) for path in VERIFIER_SKILLS]
              + [os.path.join(f, name) for f in verifier_folders(home) for name in PROJECT_SKILLS])
    return listed + linked_targets(listed)


LINK_DEPTH = 8  # links followed inside linked folders, hop by hop, before the walk stops


def linked_targets(folders: List[str]) -> List[str]:
    """The real paths of the listed folders and of every symlink under them, followed into linked
    folders too (a link inside a linked skill folder loads like the rest), up to LINK_DEPTH hops,
    with each real folder walked once so a cycle ends. A target reached through any of those links,
    or spelled by its real path, then still counts as inside."""
    out: List[str] = []
    seen: Set[str] = set()
    todo = [(folder, 0) for folder in folders if os.path.lexists(folder)]
    while todo:
        folder, depth = todo.pop()
        real = os.path.realpath(folder)
        out.append(real)
        if real in seen or not os.path.isdir(real):
            continue
        seen.add(real)
        for root, dirs, names in os.walk(real):
            for name in dirs + names:
                path = os.path.join(root, name)
                if not os.path.islink(path):
                    continue
                target = os.path.realpath(path)
                out.append(target)
                if depth < LINK_DEPTH and os.path.isdir(target) and target not in seen:
                    todo.append((target, depth + 1))
    return out


def verifier_rules(home: str) -> List[str]:
    """The canonical paths of VERIFIER_RULES and project_rules that exist, and of every file they
    import (@path)."""
    seen: List[str] = []
    todo = [(path, 0) for path in c.expand_paths(list(VERIFIER_RULES), home) + project_rules(home)]
    while todo:
        path, depth = todo.pop()
        full = c.canonical(path)
        if os.path.isdir(full):  # ~/.claude/rules/ and its subfolders: Claude Code loads them all
            todo += [(os.path.join(root, n), depth) for root, _dirs, names in os.walk(full)
                     for n in sorted(names) if n.endswith(".md")]
            continue
        if not os.path.isfile(full) or any(same_place(full, done) for done in seen):
            continue
        seen.append(full)
        if depth >= IMPORT_DEPTH:
            continue
        try:
            text = c.read_text(full)
        except (OSError, c.CoachError):
            continue
        for match in IMPORT_RE.finditer(text):
            ref = match.group(1).rstrip(".,;:")
            ref = c.expand_user(ref) if ref.startswith("~/") else ref
            todo.append((ref if os.path.isabs(ref) else os.path.join(os.path.dirname(full), ref), depth + 1))
    return seen


LESSON_TARGET_RE = re.compile(r"^[ \t]*(?:[-*+][ \t]+)?target:[ \t]*(.+?)[ \t]*$", re.M)
SCOPE_RE = re.compile(r"\(([^()]+)\)$")  # the end of a lesson's target line: (H1), (H1, H2) or (## Steps)
RULE_ID_RE = re.compile(r"^[A-Za-z]+[0-9][A-Za-z0-9-]*$")
ITEM_RE = re.compile(r"^[ \t]*(?:[-*+]|\d+[.)])[ \t]+")
SCOPE_REFUSAL = ("level 3 needs lesson: to name a train lesson whose target: line names this file and the rule or "
                 "section it tests, once, such as `house-rules.md (R1)`; without one this needs a human yes (level 2)")


def lesson_target(home: str, lesson: str) -> Optional[str]:
    """The target: line of lesson <id> in train/, or None. Only train lessons count: looking in the
    holdout would let --check tell which file and rule a holdout lesson tests."""
    for path in c.key_files(home, "train"):
        try:
            text = c.read_text(path)
        except (OSError, c.CoachError):
            continue
        if c.ident(c.lesson_id(text) or "") == c.ident(lesson):
            found = LESSON_TARGET_RE.search(text)
            return found.group(1).strip("` ") if found else ""
    return None


def names_target(place: str, target: str) -> bool:
    """True when a lesson's target: place names this file: a path with ~ or / names it in full; a
    relative one by its last parts (`new-post/SKILL.md`); a bare name only when it is not SKILL.md,
    which every skill has."""
    if place.startswith(("~", "/")):
        return same_place(c.canonical(place), target)
    parts = [x.casefold() for x in place.split("/") if x]
    if not parts or parts == ["skill.md"]:
        return False
    return [x.casefold() for x in target.split("/")[-len(parts):]] == parts


def rule_spans(text: str, names: List[str]) -> Dict[str, List[set]]:
    """name -> the line sets (of c.split_lines) of each rule or section with that name: a rule id is
    a list item or a heading that starts with it (**H1** or H1), with its lines (an item up to a blank
    line, the next item or a heading; a heading up to the next heading of the same or a higher
    level); a section is a heading with that text and its lines."""
    lines = list(c.markdown_lines(text))
    out: Dict[str, List[set]] = {name: [] for name in names}
    for i, (line, level) in enumerate(lines):
        for name in names:
            mark = rf"(?:\*\*|__)?{re.escape(name)}(?:\*\*|__)?(?=[\s.:)]|$)"
            item = RULE_ID_RE.match(name) and not level and re.match(ITEM_RE.pattern + mark, line)
            heading = level and (line.lstrip("#").strip().casefold() == name.lstrip("#").strip().casefold()
                                 or (RULE_ID_RE.match(name) and re.match(r"^#+[ \t]+" + mark, line)))
            if not (item or heading):
                continue
            span = {i}
            for j in range(i + 1, len(lines)):
                nxt, nxt_level = lines[j]
                if (item and (not nxt.strip() or nxt_level or ITEM_RE.match(nxt))) or \
                        (heading and nxt_level and nxt_level <= level):
                    break
                span.add(j)
            out[name].append(span)
    return out


def scope_gate(home: str, head: Dict[str, str], target: str, old: str, new: str) -> None:
    """Level 3 changes only the rule or section the candidate's train lesson names on its target:
    line (`house-rules.md (R1)`): each named rule or section stands once in the file before and
    after, every changed old line sits in it before and every changed new line in it after. The
    lines outside print on stderr, one each; anything else makes the change a question (level 2)."""
    lesson = head.get("lesson", "").strip()
    named = lesson_target(home, lesson) if c.ID_RE.match(lesson) else None
    scope = SCOPE_RE.search(named or "")
    names = [n.strip() for n in scope.group(1).split(",") if n.strip()] if scope else []
    place = (named or "")[: scope.start()].strip("` ") if scope else ""
    if not names or not names_target(place, target):
        raise Refusal(SCOPE_REFUSAL)
    spans_before, spans_after = rule_spans(old, names), rule_spans(new, names)
    twice = [n for n in names if len(spans_before[n]) != 1 or len(spans_after[n]) != 1]
    if twice:
        raise Refusal(f"rule or section {twice[0]} of lesson {lesson} stands {len(spans_before[twice[0]])} time(s) in "
                      f"the file before the change and {len(spans_after[twice[0]])} after; level 3 needs it once, "
                      "so this needs a human yes (level 2)")
    inside_before = set().union(*(spans_before[n][0] for n in names))
    inside_after = set().union(*(spans_after[n][0] for n in names))
    before, after = c.split_lines(old), c.split_lines(new)
    outside = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, before, after, autojunk=False).get_opcodes():
        if tag != "equal":
            outside += ["-" + before[i] for i in range(i1, i2) if i not in inside_before]
            outside += ["+" + after[j] for j in range(j1, j2) if j not in inside_after]
    if outside:
        for line in outside:
            print(f"{SCRIPT}: outside the lesson's rule: {line}", file=sys.stderr)
        raise Refusal(f"{len(outside)} changed line(s) fall outside the rule or section that lesson {lesson} "
                      "names (above); level 3 changes only that, so this needs a human yes (level 2)")


def measure_gate(home: str, head: Dict[str, str]) -> None:
    """Level 3 needs a number the 14-day check can count: an id from answer-key/measures.md."""
    mid = c.number_id(head.get("number", "")) if has_number(head) else None
    row = c.read_measures(home).get(c.ident(mid)) if mid else None
    if row is None:
        raise Refusal(
            "level 3 needs number: to start with a measure id from answer-key/measures.md; "
            "without one this needs a human yes (level 2)"
        )
    problem = c.measure_problem(row)
    if problem:
        raise Refusal(f"measure {row['id']} in answer-key/measures.md is not complete ({problem}); fix it first")


def replay_gate(cfg: Dict, candidate: str, domain: str) -> None:
    score = c.read_score(candidate)
    if not score.get("replay_status"):
        raise Refusal(f"the replay has not run; level 3 in the {domain} domain needs a replay PASS (verify.py replay)")
    try:
        passed, total = fraction(score.get("replay_candidate", ""))
    except ValueError:
        passed = total = 0
    if total == 0:
        raise Refusal("the replay ran 0 cases; level 3 needs replay cases for this target")
    if score["replay_status"] != "PASS":
        raise Refusal(f"the replay status is {score['replay_status']}, not PASS")
    if passed != total:
        raise Refusal(f"the replay shows the candidate failing {total - passed} of {total} replayed case(s); "
                      "level 3 needs every case, whatever the typed score says")
    if score.get("replay_sha256") != c.sha256_file(candidate):
        raise Refusal("the replay PASS is for another draft (replay_sha256 differs); replay this exact draft")
    want_runs = max(c.LEVEL3_MIN_RUNS, cfg["replay"]["repeat"])
    runs_text = score.get("replay_runs", "1")
    runs = int(runs_text) if runs_text.isdigit() else 0
    if runs < want_runs:
        raise Refusal(
            f"the replay ran each case {runs} time(s); level 3 needs {want_runs} (at least {c.LEVEL3_MIN_RUNS}, "
            f"or config replay.repeat when higher): verify.py replay --repeat {want_runs}"
        )
    want = cfg["replay"]["model"]
    if not want:
        raise Refusal("config replay.model is empty, so no replay counts for level 3; this needs a human yes")
    got = score.get("replay_model", "")
    if got != want:
        raise Refusal(
            f"the replay ran on {got or 'an unrecorded model'}, not {want} (config replay.model); "
            "it can show on an approval but never counts for level 3"
        )


def replay_line(cfg: Dict, candidate: str) -> str:
    score = c.read_score(candidate)
    status = score.get("replay_status", "")
    if not status:
        return "replay: not run"
    same = "this draft" if score.get("replay_sha256") == c.sha256_file(candidate) else "an older draft"
    model = score.get("replay_model") or "not recorded"
    note = "" if model == cfg["replay"]["model"] else ", not config replay.model: approval only"
    noisy = score.get("replay_noisy", "")
    cases = score.get("replay_noisy_cases", "-")
    if not noisy:
        noisy = "noisy not recorded"
    else:
        noisy = f"{noisy} noisy" + (f" ({cases})" if cases not in ("", "-") else "")
    return (
        f"replay: live {score.get('replay_live', '?')}, candidate {score.get('replay_candidate', '?')}, "
        f"{status} ({same}), model {model}{note}, {score.get('replay_runs', '1')} run(s) per side, {noisy}"
    )


def level3_gates(cfg: Dict, home: str, candidate: str, target: str, head: Dict[str, str],
                 old: str, new: str, changed: int, added_chars: int, domain: str, needs_replay: bool,
                 day: datetime.date) -> None:
    """Gate 10: what only a level-3 promotion must pass."""
    base = os.path.basename(target)
    ledger_gate(home, day)
    if not old:
        raise Refusal("a new file needs a human yes (level 2)")
    if frontmatter(old) != frontmatter(new):
        raise Refusal("a change to a file's frontmatter (the --- block: name, description, tools) needs a human yes (level 2)")
    if headings(old) - headings(new):
        raise Refusal("removing or renaming a heading needs a human yes (level 2)")
    if within(target, key_dir(home)):
        raise Refusal("answer-key files change only with a human yes (level 2)")
    if c.match_any(list(cfg["level3_never"]) + list(LOOP_SKILLS), target, home):
        raise Refusal(f"{base} is in level3_never: it changes only with a human yes (level 2)")
    if any(same_place(target, path) for path in verifier_rules(home)):
        raise Refusal(
            f"{base} is a rules file a verifier session loads (~/.claude/CLAUDE.md, ~/.claude/rules/, "
            "~/.codex/AGENTS.md, ~/.gemini/GEMINI.md, a CLAUDE.md, AGENTS.md or GEMINI.md in the folder that "
            "holds the improve home or above it, or a file one of them imports): it steers the grader, "
            "so it changes only with a human yes (level 2)")
    if any(within(target, folder) or within(os.path.realpath(target), folder) for folder in verifier_skills(home)):
        raise Refusal(
            f"{base} is in a skills folder a verifier session loads (personal skills, subagents, commands or "
            "plugins such as ~/.claude/skills/ or ~/.agents/skills/, or a project's .claude/skills/ in the folder "
            "that holds the improve home or above it): it can steer the grader, so it changes only with a human "
            "yes (level 2)")
    if c.match_any(list(LEVEL3_NEVER), target, home):
        raise Refusal(
            f"{base} can run code or grant access (a shell, git, ssh, hook or MCP file): it changes "
            "only with a human yes (level 2)"
        )
    if c.listed_domain(cfg, target, home) is None:
        raise Refusal(
            f"{base} matches no domain's match list in config.json, so it is in the default domain "
            f"{domain}: level 3 only for a listed target; this needs a human yes (level 2)"
        )
    if changed > cfg["max_changed_lines"]:
        raise Refusal(f"{changed} changed lines; level 3 allows {cfg['max_changed_lines']} or fewer")
    if added_chars > cfg["max_added_chars"]:
        raise Refusal(
            f"the change adds {added_chars} characters; level 3 allows {cfg['max_added_chars']} "
            "or fewer (config max_added_chars)"
        )
    scope_gate(home, head, target, old, new)
    measure_gate(home, head)
    score = verified_score(home, candidate)
    if score.get("backing") not in EXPLICIT:
        raise Refusal(
            "level 3 needs an explicit correction confirmed by the verifier (verify.py score --backing "
            "explicit-once or explicit-repeated); the candidate's own backing line does not count"
        )
    if c.match_any(cfg["taste_areas"], target, home) and score.get("taste") != "mechanical":
        raise Refusal(
            "this target is a taste area: level 3 only when the verifier scores it --taste mechanical; "
            "taste is a human call"
        )
    if needs_replay:
        replay_gate(cfg, candidate, domain)
    elif score.get("replay_sha256") == c.sha256_file(candidate):  # a replay ran anyway: it must agree
        try:
            passed, total = fraction(score.get("replay_candidate", ""))
        except ValueError:
            passed = total = 0
        if score.get("replay_status") in ("FAIL", "ERROR") or passed != total:
            raise Refusal("a replay of this draft shows the candidate failing; level 3 refuses it even where "
                          "the domain needs no replay")
    effect_gate(home, head, candidate, score)


def lesson_cases(home: str, lesson: str) -> List[str]:
    """The case ids (casefolded) of train lesson <id>, or [] when it is not in train/."""
    for path in c.key_files(home, "train"):
        try:
            text = c.read_text(path)
        except (OSError, c.CoachError):
            continue
        if c.ident(c.lesson_id(text) or "") == c.ident(lesson):
            return [c.ident(x) for x in c.case_ids(text)]
    return []


def effect_gate(home: str, head: Dict[str, str], candidate: str, score: Dict[str, str]) -> None:
    """Level 3 needs the change to show an effect on its own lesson, not just no regression: one of
    the lesson's train cases goes from F on the live text to P on the candidate in train_results,
    and, when this draft was replayed, one of them fails on most live runs and passes on most
    candidate runs (the kit's majority rule) in replay_per_case."""
    lesson = head.get("lesson", "").strip()
    cases = set(lesson_cases(home, lesson))
    marks = [entry.split(":") for entry in score.get("train_results", "").split(",")]
    if not any(len(m) == 3 and c.ident(m[0]) in cases and m[1:] == ["F", "P"] for m in marks):
        raise Refusal(f"no train case of lesson {lesson} goes from F on the live text to P on the candidate "
                      "(train_results): the key shows no effect of this change, and level 3 needs one; this "
                      "needs a human yes (level 2)")
    if score.get("replay_sha256") != c.sha256_file(candidate):
        return
    for entry in score.get("replay_per_case", "-").split(","):
        parts = entry.split(":")
        if len(parts) != 3 or c.ident(parts[0]) not in cases:
            continue
        try:
            (live, live_runs), (cand, cand_runs) = fraction(parts[1]), fraction(parts[2])
        except ValueError:
            continue
        if 2 * live <= live_runs and 2 * cand > cand_runs:
            return
    raise Refusal(f"the replay shows no case of lesson {lesson} failing on most live runs and passing on most "
                  "candidate runs (replay_per_case): the replay shows no effect of this change, and level 3 "
                  "needs one; this needs a human yes (level 2)")


GUARD_KEYS = {"holdout_dirs", "block_rules", "guard_log", "role_env", "replay_root", "tmp_ok", "name_ok_roots"}


def guard_config(text: str) -> bool:
    """True for a JSON object that sets one of the guard's own keys: the hooks config, under any name."""
    try:
        data = json.loads(text) if text.strip().startswith("{") else None
    except ValueError:
        return False
    return isinstance(data, dict) and bool(GUARD_KEYS & set(data))


def undo_removes(home: str, target: str, stamp: str, new: str) -> None:
    """An undo must take the whole change back: none of the lines that change added may stay. The
    lines come from that change's kept .before and candidate, rebuilt here, never from the header."""
    folder = versions_dir(home, target)
    try:
        with open(os.path.join(folder, stamp + ".before"), "rb") as fh:
            old = fh.read().decode("utf-8")
        _head, blocks = c.parse_candidate(os.path.join(folder, stamp + c.CANDIDATE_SUFFIX))
        after = c.apply_blocks(old, blocks)
    except (OSError, UnicodeDecodeError, c.CoachError):
        raise Refusal(f"undoes: {stamp} has no kept .before and candidate to check the undo against; "
                      "edit the file back by hand, or close the change (promote.py --close)") from None
    added, _removed = diff_lines(old, after)
    now = set(c.split_lines(new))
    left = [line for line in added if line.strip() and line in now]
    if left:
        raise Refusal(f"the undo leaves {len(left)} line(s) that change {stamp} added; an undo takes the whole "
                      "change back")


def undo_stamp(home: str, head: Dict[str, str], target: str, level: int) -> Optional[str]:
    """The version stamp an undo candidate (undoes: <stamp>) takes back, checked, or None. An undo
    is a human's yes (level 2) and must name a change to this file that is still live."""
    raw = head.get("undoes", "").strip()
    if not raw:
        return None
    if level == 3:
        raise Refusal("an undo (undoes:) needs a human yes (level 2)")
    if not STAMP_RE.match(raw):
        raise Refusal("undoes: names the version stamp of the change it takes back, such as 20261203T061139Z")
    rows = c.ledger_entries(home)
    closed = closed_by(rows)
    if not any(row_stamp(row) == raw and same_target(row, target) and not reverted(row, closed) for row in rows):
        raise Refusal(f"undoes: {raw} names no live change to this file in the ledger")
    return raw


def window_gate(cfg: Dict, home: str, target: str, undoes: Optional[str], day: datetime.date) -> None:
    """Gate 7: one change to a file at a time. A change still waiting for its check blocks the next
    one, so each check measures one change and its revert never meets a later edit; then config
    one_change_per_days counts from the last change. A change that was reverted or undone, and the
    revert, check, close and undo rows themselves, count for neither: an undone file is free again."""
    rows = c.ledger_entries(home)
    closed = closed_by(rows)
    base, days = os.path.basename(target), cfg["one_change_per_days"]
    since = (day - datetime.timedelta(days=days - 1)).isoformat() if days > 0 else None
    for row in rows:
        if closes(row) or is_revert_row(row) or not same_target(row, target) or reverted(row, closed):
            continue
        stamp = row_stamp(row)
        if stamp is not None and stamp == undoes:
            continue
        waiting = PENDING_RE.match(str(row["result"]))
        if waiting and stamp not in closed:
            raise Refusal(
                f"{base} has a change from {row['date']} that waits for its check on {waiting.group(1)}: "
                f"let the check run (promote.py --due --apply), or take it back first (--revert, or a "
                f"candidate with undoes: {stamp})")
        if since and str(row["date"]) >= since:
            raise Refusal(f"{base} already changed on {row['date']}; one change per file per {days} days "
                          "(config one_change_per_days)")


def ledger_gate(home: str, day: datetime.date) -> None:
    """Level 3 waits while the ledger's hash chain is broken, or while a check is overdue: a check
    that did not run must stop the loop, never leave a change in place by default."""
    problems = chain_problems(home)
    if problems:
        raise Refusal(f"the ledger's hash chain is broken ({problems[0]}); level 3 waits until the owner "
                      "restores ledger.md (promote.py --verify-ledger)")
    for row, _stamp, check in open_checks(c.ledger_entries(home)):
        if check < day.isoformat():
            raise Refusal(
                f"the check of a change to {c.display(row_path(row))} was due on {check} and has not run: "
                "run promote.py --due --apply; level 3 waits until every due check has run")


def ledger_text_gate(cfg: Dict, cells: Dict[str, str]) -> None:
    """Gate 5 for the ledger's text cells: the coach reads the ledger and the weekly report quotes
    it, so a row's change, number, kind, producer, --approved and --why pass the same privacy
    patterns (and deny_file words) as the new text. The refusal names the cell, never the match."""
    for name, value in cells.items():
        kind = c.private_kind(cfg, value)
        if kind:
            raise Refusal(c.private_refusal(kind, f"the ledger row's {name}", "take it out"))


def protected_gate(cfg: Dict, old: str, new: str) -> None:
    """Gate 4: the protected sections of the new text are exactly those of the old text. An added
    one is refused too, or the promotion could never be reverted (the revert gate keeps them)."""
    pattern = re.compile(cfg["protected_headings"])
    before, after = protected_sections(old, pattern), protected_sections(new, pattern)
    for heading, lines in before.items():
        if after.get(heading) != lines:
            raise Refusal(f"a protected section would change: {heading}")
    for heading in after:
        if heading not in before:
            raise Refusal(
                f"a protected section would be added: {heading}; the owner adds one by hand, "
                "since no revert could take it out again"
            )


def run_gates(
    cfg: Dict, home: str, candidate: str, target: str, level: int, approved: Optional[str],
    need_approval: bool, day: datetime.date,
) -> Tuple[Dict[str, str], bytes, str, str, int, str, bool]:
    """Every gate in order. Returns (head, old bytes, old, new, changed lines, domain, needs replay)."""
    # 1. the control surface and owners; a holdout edit is never drafted where the coach reads
    surface_gate(cfg, home, target)
    owner_gate(cfg, home, target)
    read_only_gate(home, target)
    held = holdout_dir(home)
    in_key = within(target, key_dir(home))
    in_holdout = within(target, held)
    if in_holdout and within(candidate, home) and not within(candidate, held):
        raise Refusal(
            "a holdout edit holds holdout text: draft it outside the improve home "
            "(a private folder, mode 700), never where the coach reads"
        )
    head, blocks = c.parse_candidate(candidate)
    if head.get("kind", "").strip().casefold() in CLOSE_KINDS:
        raise Refusal(f"a candidate cannot have kind {head['kind'].strip()}; only promote.py writes "
                      f"{', '.join(CLOSE_KINDS)} rows")
    ledger_text_gate(cfg, {"change": head.get("change", ""), "number": head.get("number", ""),
                           "kind": head.get("kind", ""), "producer": head.get("producer", ""),
                           "--approved": approved or ""})

    # 2. the candidate is for this target, drafted on its current text
    if not head.get("target"):
        raise Refusal("the candidate has no target: line")
    if c.volfs(c.canonical(head["target"])):
        raise Refusal("the candidate's target: is a /.vol/ path (a file named by its inode); name its real path")
    if not same_place(c.canonical(head["target"]), target):
        raise Refusal(f"the candidate is for {head['target']}, not {c.display(target)}")
    if not head.get("base_sha256"):
        raise Refusal("the candidate has no base_sha256: line (the target's sha256, or none for a new file)")
    raw, old = read_target(target)
    if head["base_sha256"] != c.sha256_file(target):
        raise Refusal("the target changed since the candidate was drafted (base_sha256 differs); redraft it")
    if guarded(home, target) and not scored_draft(candidate):
        raise Refusal(
            "the answer key and the loop's own skills take only a draft the verifier scored "
            "(verify.py score, candidate_sha256 of this exact file): its revert checks that score"
        )

    # 3. each FIND applies exactly once
    new = c.apply_blocks(old, blocks)
    if new == old:
        raise Refusal("the candidate changes nothing")
    if guard_config(old) or guard_config(new):
        raise Refusal(f"{os.path.basename(target)} looks like the hooks config (it sets the guard's own keys): "
                      "promote.py never writes it; change it by hand")

    # 4. protected sections, both ways: none changes or goes, and none is added, since a revert
    #    never touches one (answer-key lessons are exempt: their titles often say "never")
    if not in_key:
        protected_gate(cfg, old, new)

    # 5. no unsafe added text
    added, removed = diff_lines(old, new)
    kind = c.private_kind(cfg, "\n".join(added))
    if kind:
        raise Refusal(c.private_refusal(kind, "the new text", "take it out"))

    # 6. caps by file name (case ignored)
    base = os.path.basename(target)
    caps = {name.casefold(): cap for name, cap in cfg["caps"].items()}
    cap = caps.get(base.casefold())
    if cap:
        lines, chars = len(c.split_lines(new)), len(new.replace("\r\n", "\n"))
        if lines > cap.get("lines", lines) or chars > cap.get("chars", chars):
            limit = ", ".join(f"{cap[k]} {k}" for k in ("lines", "chars") if k in cap)
            raise Refusal(f"{base} would be {lines} lines, {chars} chars; the cap is {limit}")

    # 7. one change per file at a time (answer-key files are exempt: no number to measure)
    undoes = undo_stamp(home, head, target, level)
    if undoes:
        undo_removes(home, target, undoes, new)
    if not in_key:
        window_gate(cfg, home, target, undoes, day)

    # 8. the domain comes from the target, not from the candidate
    domain, needs_replay = c.domain_of(cfg, target, home)
    if head.get("domain") and head["domain"] != domain:
        raise Refusal(f"the candidate says domain {head['domain']}, but its target is in {domain}")

    # 9. the LEVEL file: 0 is off, level 3 needs 3, level 2 needs a human yes and 1 or more
    known = [d["name"] for d in cfg["domains"]] + [cfg["default_domain"]]
    domain_level = c.level_of(home, domain, known)
    if domain_level == 0:
        raise Refusal(f"LEVEL has {domain}=0 (off): no promotion in this domain; revert still works")
    if level == 3 and domain_level < 3:
        raise Refusal(f"LEVEL has {domain}={domain_level}; level 3 needs {domain}=3, so this needs a human yes")
    if level == 2 and need_approval and not approved:
        raise Refusal("a level-2 change needs --approved <ref> with the human yes")
    standing = cfg["path_fix_approval"].strip()
    if level == 2 and standing and approved == standing:
        name, parent = os.path.basename(target), os.path.dirname(target)
        case_file = name.endswith(".md") and not name.startswith(".") and any(
            same_place(parent, os.path.join(key_dir(home), split)) for split in c.KEY_SPLITS)
        if not case_file:  # a case file directly in train/ or holdout/, as _common.key_files lists them
            raise Refusal(f"approval {standing} is the standing yes for path fixes in answer-key cases only; "
                          "this target needs its own yes")
        if not c.path_only(old, new):
            raise Refusal(f"approval {standing} covers path-only fixes, and this change is more than paths; "
                          "it needs its own yes")

    # 10. level 3 only
    changed = max(len(added), len(removed))
    if level == 3:
        added_chars = sum(len(line) for line in added)
        level3_gates(cfg, home, candidate, target, head, old, new, changed, added_chars, domain, needs_replay,
                     day)
    return head, raw, old, new, changed, domain, needs_replay


# ----- a small undo list, so a failed step puts everything back -----------------------------------

class Undo:
    def __init__(self) -> None:
        self.steps: List[Tuple] = []

    def add(self, *step: object) -> None:
        self.steps.append(step)

    def run(self) -> List[str]:
        problems = []
        for step in reversed(self.steps):
            try:
                if step[0] == "remove":
                    c.remove_file(step[1], unlock=step[2] if len(step) > 2 else True)
                elif step[0] == "move":
                    c.move_file(step[1], step[2], unlock=step[3] if len(step) > 3 else True)
                elif step[0] == "bytes":
                    c.write_bytes(step[1], step[2], unlock=step[3] if len(step) > 3 else True)
            except (OSError, c.CoachError) as err:
                problems.append(str(err) if isinstance(err, c.CoachError) else c.os_error_text(err))
        return problems


def finish(undo: Undo, err: BaseException) -> c.CoachError:
    """Undo after a failed step; the error to report."""
    problems = undo.run()
    reason = c.os_error_text(err) if isinstance(err, OSError) else str(err)
    if problems:
        return c.CoachError(f"{reason}; undo was incomplete: {problems[0]}")
    return c.CoachError(f"{reason}; nothing was changed")


# ----- actions ------------------------------------------------------------------------------------

def free_base(folder: str, stamp: str, taken: Optional[set] = None) -> str:
    """<folder>/<stamp> (or <stamp>-2, ...) where no version file of that name exists yet and no
    ledger row names that stamp (`taken`): a stamp names one change in the whole ledger, so closing
    one file's change never closes another's that went in the same second."""
    base, n = os.path.join(folder, stamp), 2
    exts = (".before", ".target", ".candidate.md", ".score", ".removed", CLOSED_SUFFIX)
    taken = taken or set()
    while any(os.path.lexists(base + ext) for ext in exts) or os.path.basename(base) in taken:
        base, n = os.path.join(folder, f"{stamp}-{n}"), n + 1
    return base


def sidecar_text(target: str, created: bool, after: str, stamp: str, before: str,
                 extra: Optional[Dict[str, str]] = None) -> str:
    """The <stamp>.target note: whose version it is, whether the step created the file, the
    sha256 of what the target holds right after the step ("none" when no file is left), the
    stamp and sha256 of the <stamp>.before it sits next to, and then (`extra`) the chain cell of
    the step's ledger row and, for a promotion with a measure, the measure, the sha256 of its
    command, the baseline promote.py counted and the check date (so a broken ledger cannot hide
    the check)."""
    text = (f"target: {target}\ncreated: {'yes' if created else 'no'}\nafter_sha256: {after}\n"
            f"stamp: {stamp}\nbefore_sha256: {before}\n")
    return text + "".join(f"{key}: {value}\n" for key, value in (extra or {}).items())


def baseline_of(home: str, head: Dict[str, str]) -> Tuple[Optional[Dict[str, str]], str]:
    """(the measures row the candidate's number: names, its count now from the row's own command),
    so the baseline is promote.py's count, never a number the candidate typed. (None, "-") when
    number: names no complete row of answer-key/measures.md: a warning says no check will count
    the change. A command that fails or prints anything but one whole number is a refusal."""
    mid = c.number_id(head.get("number", "")) if has_number(head) else None
    row = c.read_measures(home).get(c.ident(mid)) if mid else None
    if row is None or c.measure_problem(row):
        if mid:
            print(f"warning: number: starts with {mid}, which is no complete row of answer-key/measures.md, "
                  "so no check will count this change and it is never reverted on its own", file=sys.stderr)
        return None, "-"
    try:
        return row, str(c.run_measure(row, home))
    except c.CoachError as err:
        raise Refusal(f"{err}; fix it in answer-key/measures.md, or leave number: out") from None


def version_cell(change: str, stamp: str, before: str) -> str:
    """A promotion row's change cell, naming the version it kept."""
    return f"{change} (version {stamp}, before_sha256 {before})"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def promote(cfg: Dict, home: str, opts: Options, candidate: str, target: str, day: datetime.date) -> int:
    level = opts.level if opts.level is not None else 2
    head, raw, old, new, changed, _domain, needs_replay = run_gates(
        cfg, home, candidate, target, level, opts.approved, not opts.check, day
    )
    undoes = head.get("undoes", "").strip()
    measure, baseline = (None, "-") if undoes else baseline_of(home, head)
    if opts.check:
        print(f"check ok: {changed} changed lines, {len(c.split_lines(new))} lines after, gates passed")
        if measure is not None:
            print(f"measure {measure['id']}: its command prints {baseline} now, the baseline a promotion records")
        if needs_replay:
            print(replay_line(cfg, candidate))
        return 0
    problems = chain_problems(home)
    if problems:
        print(f"warning: the ledger's hash chain is broken ({problems[0]}); level 3 waits until the owner "
              "restores ledger.md (promote.py --verify-ledger)", file=sys.stderr)
    existed = os.path.isfile(target)
    producer = head.get("producer") or "-"
    producer += f", approved {opts.approved}" if level == 2 else ", level 3"
    in_holdout = within(target, holdout_dir(home))
    check_on = (day + datetime.timedelta(days=cfg["check_after_days"])).isoformat()
    mid = c.number_id(head.get("number", "")) if has_number(head) else None
    if undoes:
        value = f"n/a (undoes {undoes})"
    elif measure is not None:
        value = f"pending (check {check_on})"
    else:
        value = f"n/a (no measure {mid})" if mid else "n/a (no number to check)"
    change = "holdout edit" if in_holdout else head.get("change", "-")
    if undoes:
        change = f"undoes {undoes}: {change}"
    folder = versions_dir(home, target)
    base = free_base(folder, c.stamp_now(), ledger_stamps(home))
    stamp, before_sha = os.path.basename(base), sha256_bytes(raw)
    ledger = os.path.join(home, "ledger.md")
    ledger_text, chain = c.ledger_with(home, [
        day.isoformat(), "undo" if undoes else head.get("kind", "-"), producer, f"`{ledger_target(home, target)}`",
        version_cell(change, stamp, before_sha), head.get("number", "-"), baseline, value,
    ])
    extra = {"ledger_chain": chain}
    if measure is not None:
        extra.update(measure=measure["id"], measure_sha256=hashlib.sha256(
            c.measure_command(measure).encode("utf-8")).hexdigest(),
            measure_direction=measure["direction"].split()[0], baseline=baseline, check=check_on)
    undo = Undo()
    try:
        c.make_dirs(folder)
        kept = base + ".before"
        undo.add("remove", kept)
        c.write_bytes(kept, raw)
        undo.add("remove", base + ".target")
        data = new.encode("utf-8")
        c.write_text(base + ".target", sidecar_text(target, not existed, sha256_bytes(data), stamp, before_sha, extra))
        score = c.score_path(candidate)
        c.move_file(candidate, base + ".candidate.md")
        undo.add("move", base + ".candidate.md", candidate)
        if os.path.isfile(score):
            c.move_file(score, base + ".score")
            undo.add("move", base + ".score", score)
        staged = c.stage_bytes(ledger, ledger_text.encode("utf-8"))
        undo.add("remove", staged)
        opened = unlocked_here(home, target)
        undo.add(*(("bytes", target, raw, opened) if existed else ("remove", target, opened)))
        c.write_bytes(target, data, unlock=opened)
        c.commit_staged(staged, ledger)
    except (OSError, c.CoachError) as err:
        raise finish(undo, err) from None
    c.lock_read_only(cfg, home)
    into, where = (shown(home, target), "kept in the holdout's versions") if in_holdout else (target, kept)
    print(f"promoted {os.path.basename(candidate)} into {into}: {changed} changed lines; old version {where}")
    if measure is not None:
        print(f"measure {measure['id']} counts {baseline} now; the check on {check_on} keeps the change only if "
              f"it moved {measure['direction'].split()[0]}")
    return 0


def read_sidecar(before: str) -> Dict[str, str]:
    path = before[: -len(".before")] + ".target"
    try:
        return c.fields_of(c.read_text(path))
    except FileNotFoundError:
        return {}


def holding_dir(cfg: Dict, home: str) -> str:
    raw = os.environ.get("COACH_HOLDING", "").strip() if c.test_mode() else ""
    return c.real(raw) if raw else c.expand_path(cfg["holding"], home)


def hold(cfg: Dict, home: str, target: str, stamp: str, why: str, day: datetime.date, undo: Undo) -> str:
    """Move a file to the holding folder with a MANIFEST.tsv row. Returns the new path. A read-only
    folder is opened for the move only inside the improve home (the answer key); a read-only
    holding folder makes the revert fail and undo."""
    holding = holding_dir(cfg, home)
    c.make_dirs(holding, unlock=False)
    with c.folder_lock(holding):  # homes share the holding folder, so its MANIFEST.tsv has its own lock
        return hold_locked(holding, home, target, stamp, why, day, undo)


def hold_locked(holding: str, home: str, target: str, stamp: str, why: str, day: datetime.date,
                undo: Undo) -> str:
    dest = c.unique_path(os.path.join(holding, f"{os.path.basename(target)}.{stamp}"), "")
    manifest = os.path.join(holding, "MANIFEST.tsv")
    if os.path.isfile(manifest):
        with open(manifest, "rb") as fh:
            undo.add("bytes", manifest, fh.read(), False)
        with open(manifest, encoding="utf-8") as fh:
            text = fh.read()
    else:
        undo.add("remove", manifest, False)
        text = c.MANIFEST_HEADER
    reason = "revert of a promoted new file" + (f": {why}" if why else "")
    purge = (day + datetime.timedelta(days=30)).isoformat()
    size = os.path.getsize(target)
    opened = unlocked_here(home, target)
    c.move_file(target, dest, unlock=opened)
    undo.add("move", dest, target, opened)
    row = [day.isoformat(), target, dest, str(size), reason, purge]
    if text and not text.endswith("\n"):
        text += "\n"
    c.write_text(manifest, text + "\t".join(x.replace("\t", " ").replace("\n", " ") for x in row) + "\n", unlock=False)
    return dest


def promotion_row(home: str, target: str, stamp: str, before_sha: str) -> Optional[Dict[str, object]]:
    """The ledger row that a promotion wrote (not a revert) for this target naming this version and
    its sha256, or None. A holdout file's rows name only the holdout folder."""
    held = holdout_dir(home)
    place = held if within(target, held) else target
    for row in c.ledger_entries(home):
        match = VERSION_RE.search(str(row["change"]))
        if match and match.groups() == (stamp, before_sha) and not is_revert_row(row) \
                and same_place(row_path(row), place):
            return row
    return None


def provenance_gate(home: str, target: str, before: str, note: Dict[str, str], old: bytes,
                    from_note: bool = False) -> None:
    """Only the old version a promotion kept goes back: its .target note and a promotion's
    ledger row both name its stamp and sha256 (a hand-made .before, or a revert's own, has none).
    With from_note (the broken-chain check, where no row can be trusted) the note alone must hold
    them, and it must be a promotion's note: one with a measure, which no revert's note has."""
    name = os.path.basename(before)
    stamp, before_sha = name[: -len(".before")], sha256_bytes(old)
    if note.get("stamp") != stamp or note.get("before_sha256") != before_sha:
        raise Refusal(
            f"{name} does not match its .target note (stamp and before_sha256): only the old version "
            "a promotion kept can be put back"
        )
    if from_note:
        if not note.get("measure"):
            raise Refusal(f"{name} is not a promotion's version (its note names no measure); restore it by hand")
        return
    row = promotion_row(home, target, stamp, before_sha)
    if row is None:
        raise Refusal(
            f"no promotion row in the ledger names {name} with its before_sha256: only the old version "
            "a promotion kept can be put back (to redo a change, draft a candidate)"
        )
    if row_kind(row) == "undo":
        raise Refusal(
            f"{name} is the version an undo kept: putting it back would bring back a change the ledger "
            "counts as taken back; draft a candidate to redo that change instead"
        )


def blocks_give(cand: str, target: str, note: Dict[str, str], old: bytes) -> bool:
    """True when the candidate was drafted for this target on these old bytes (its target and
    base_sha256 lines) and its blocks turn them into the bytes the promotion wrote (after_sha256)."""
    try:
        head, blocks = c.parse_candidate(cand)
        base = "none" if note.get("created") == "yes" else sha256_bytes(old)
        if not head.get("target") or head.get("base_sha256") != base:
            return False
        if not same_place(c.canonical(head["target"]), target):
            return False
        wrote = c.apply_blocks(old.decode("utf-8"), blocks).encode("utf-8")
    except (c.CoachError, UnicodeDecodeError):
        return False
    return sha256_bytes(wrote) == note.get("after_sha256")


def record_gate(home: str, target: str, before: str, note: Dict[str, str], old: bytes) -> None:
    """A guarded target (the answer key, the loop skills) needs more than a ledger row and a
    .before: the <stamp>.candidate.md and <stamp>.score the promotion moved beside the .before,
    the score pinned to that candidate, and the candidate's blocks rebuilding this file from the
    old bytes. So a ledger row for one holdout file never puts back another one."""
    stem, name = before[: -len(".before")], os.path.basename(before)
    cand, score = stem + c.CANDIDATE_SUFFIX, stem + ".score"
    why = "for the answer key or a loop skill, only a version with its promotion's own candidate and score goes back"
    if not (regular_file(cand) and regular_file(score)):
        raise Refusal(f"{name} has no .candidate.md and .score beside it: {why}")
    try:
        pinned = scored_draft(cand)
    except c.CoachError:
        pinned = False
    if not pinned:
        raise Refusal(f"the .score beside {name} is not for its .candidate.md (candidate_sha256): {why}")
    if not blocks_give(cand, target, note, old):
        raise Refusal(f"the .candidate.md beside {name} does not rebuild this file from it: {why}")


def content_gate(cfg: Dict, home: str, target: str, current: bytes, old: bytes) -> None:
    """Gates 4 and 5 for a revert: no protected section changes (the answer key is exempt, as in
    gate 4) and the lines it puts back hold nothing unsafe."""
    try:
        now, back = current.decode("utf-8"), old.decode("utf-8")
    except UnicodeDecodeError:
        raise Refusal("the target or its old version is not UTF-8 text; restore it by hand") from None
    if not within(target, key_dir(home)):
        pattern = re.compile(cfg["protected_headings"])
        here, there = protected_sections(now, pattern), protected_sections(back, pattern)
        for heading in list(here) + [h for h in there if h not in here]:
            if here.get(heading) != there.get(heading):
                raise Refusal(
                    f"a protected section would change: {heading}; a revert never changes one, so "
                    "restore it by hand"
                )
    added, _removed = diff_lines(now, back)
    kind = c.private_kind(cfg, "\n".join(added))
    if kind:
        raise Refusal(c.private_refusal(kind, "the reverted text", "restore it by hand"))


def revert(cfg: Dict, home: str, opts: Options, before: str, target: str, day: datetime.date,
           from_note: bool = False) -> int:
    surface_gate(cfg, home, target)
    owner_gate(cfg, home, target)
    read_only_gate(home, target)
    folder = versions_dir(home, target)
    if not before.endswith(".before") or c.ident(os.path.dirname(before)) != c.ident(folder):
        raise Refusal(f"revert takes a .before file from {c.display(folder)}/, the versions folder of this target")
    if not os.path.isfile(before):
        raise Refusal(f"no version file {c.display(before)}")
    note = read_sidecar(before)
    if not note.get("target") or not same_place(c.canonical(note["target"]), target):
        raise Refusal(
            f"{os.path.basename(before)} is not a saved version of this target "
            "(its .target note is missing or names another file)"
        )
    if os.path.isdir(target):
        raise Refusal(f"{c.display(target)} is a folder, not a file")
    after = note.get("after_sha256", "")
    if not after or c.sha256_file(target) != after:
        why = "its .target note has no after_sha256" if not after else "its sha256 is not the after_sha256 in the .target note"
        raise Refusal(
            f"the target changed since that promotion ({why}), and a revert would drop the later "
            "edits: draft a reverse candidate or ask the owner"
        )
    with open(before, "rb") as fh:
        old = fh.read()
    existed = os.path.isfile(target)
    current = b""
    if existed:
        with open(target, "rb") as fh:
            current = fh.read()
    provenance_gate(home, target, before, note, old, from_note)
    if guarded(home, target):
        record_gate(home, target, before, note, old)
    content_gate(cfg, home, target, current, old)
    in_holdout = within(target, holdout_dir(home))
    created = old == b"" and note.get("created") == "yes"
    change = f"reverted to {os.path.basename(before)}" + (f": {opts.why}" if opts.why else "")
    ledger = os.path.join(home, "ledger.md")
    ledger_text, chain = c.ledger_with(home, [day.isoformat(), "revert", "promote.py",
                                              f"`{ledger_target(home, target)}`", change, "-", "-", "reverted"])
    stamp = c.stamp_now()
    undo = Undo()
    where = ""
    try:
        base = free_base(folder, stamp, ledger_stamps(home))
        if existed:
            undo.add("remove", base + ".before")
            c.write_bytes(base + ".before", current)
            undo.add("remove", base + ".target")
            left = "none" if created else sha256_bytes(old)
            c.write_text(base + ".target", sidecar_text(target, False, left, os.path.basename(base),
                                                        sha256_bytes(current), {"ledger_chain": chain}))
        staged = c.stage_bytes(ledger, ledger_text.encode("utf-8"))
        undo.add("remove", staged)
        if created and existed:
            if in_holdout:
                c.move_file(target, base + ".removed")
                undo.add("move", base + ".removed", target)
                where = "; the created file is kept in the holdout's versions"
            else:
                dest = hold(cfg, home, target, stamp, opts.why, day, undo)
                where = f"; the created file moved to {dest}"
        elif not created:
            opened = unlocked_here(home, target)
            undo.add(*(("bytes", target, current, opened) if existed else ("remove", target, opened)))
            c.write_bytes(target, old, unlock=opened)
        c.commit_staged(staged, ledger)
    except (OSError, c.CoachError) as err:
        raise finish(undo, err) from None
    c.lock_read_only(cfg, home)
    if in_holdout:
        print(f"reverted a file in {shown(home, target)} to an older version{where}")
    else:
        print(f"reverted {target} to {before}{where}")
    return 0


def run(argv: List[str]) -> int:
    opts = parse_args(argv)
    if not opts.check and not opts.verify_ledger and (opts.apply or not opts.due):
        c.refuse_test_env()
    c.refuse_moved_home()
    home = c.canonical(c.improve_home(opts.home))
    c.refuse_test_home(home)
    if not os.path.isdir(home):
        raise c.no_home(home, opts.home)
    c.refuse_linked_controls(home)
    cfg = c.load_config(home)
    day = c.today()
    if opts.due or opts.close or opts.verify_ledger:
        import ledger_tools  # scripts/ledger_tools.py: the checks, the owner's close, the chain
        if opts.verify_ledger:
            return ledger_tools.verify_ledger(home)
        if opts.due and not opts.apply:
            return ledger_tools.due(cfg, home, day, apply=False)
        with c.home_lock(home):
            if opts.close:
                return ledger_tools.close(cfg, home, opts.close, opts.approved or "", opts.why, day)
            return ledger_tools.due(cfg, home, day, apply=True)
    first, target = c.canonical(opts.paths[0]), c.canonical(opts.paths[1])
    if opts.revert:
        ledger_text_gate(cfg, {"--why": opts.why})  # the owner's own words; a check's reason is built by code
        with c.home_lock(home):
            return revert(cfg, home, opts, first, target, day)
    if not first.endswith(c.CANDIDATE_SUFFIX):
        raise c.CoachError(f"a candidate file name ends in {c.CANDIDATE_SUFFIX}")
    if not os.path.isfile(first):
        raise c.CoachError(f"no candidate file {opts.paths[0]}")
    if opts.check:
        return promote(cfg, home, opts, first, target, day)
    with c.home_lock(home):  # every gate reads the ledger and the target under the lock
        return promote(cfg, home, opts, first, target, day)


def main(argv: Optional[List[str]] = None) -> int:
    try:
        return run(sys.argv[1:] if argv is None else argv)
    except c.CoachError as err:
        return c.fail(SCRIPT, str(err), err.code)
    except OSError as err:
        return c.fail(SCRIPT, c.os_error_text(err))


if __name__ == "__main__":
    sys.exit(main())
