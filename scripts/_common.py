#!/usr/bin/env python3
"""Shared helpers for the coach-loop scripts. Standard library only.

Usage:
    python3 scripts/_common.py [--home DIR]    print the merged config of an improve home as JSON
    python3 scripts/_common.py --slug PATH     print the versions slug of a target (versions/<slug>/)

The other scripts import this module: load_config, improve_home, level_of, sha256_file,
key_sha256, parse_candidate, apply_blocks, path_only, slug_of, domain_of, listed_domain, match_any,
canonical, volfs, expand_path, read_score, read_measures, private_kind (the shared private-data
patterns of _patterns.py), and the small file helpers that write
through read-only folders and never lose a file.

Env COACH_TODAY=YYYY-MM-DD and COACH_HOLDING=DIR are for tests: they count only together with
COACH_TEST=1, and a writing run refuses them otherwise (refuse_test_env). The user's home (for ~)
comes from the user database, not from env HOME; HOME counts only with COACH_TEST=1.
"""
import contextlib
import copy
import datetime
import difflib
import errno
import fnmatch
import glob
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unicodedata
from typing import Dict, Iterator, List, Optional, Pattern, Tuple

import _patterns  # scripts/_patterns.py: the private-data patterns every write path shares

PLATFORM_HELP = "coach-loop runs on macOS, Linux or Windows through WSL2, not on native Windows"


def refuse_native_windows(name: str = os.name) -> None:
    """Exit with one line on native Windows: the paths, patterns and locks here are POSIX, so the
    kit refuses there rather than match paths wrongly. WSL, MSYS and Cygwin Pythons are posix."""
    if name == "nt":
        sys.exit(PLATFORM_HELP)


refuse_native_windows()

try:
    import pwd
except ImportError:  # not a POSIX system: the home comes from the environment
    pwd = None  # type: ignore[assignment]

try:
    import fcntl
except ImportError:  # not a POSIX system: canonical() spells paths by listing folders
    fcntl = None  # type: ignore[assignment]
flock_module = fcntl  # home_lock's own name for it: tests turn canonical()'s fcntl off alone

CANDIDATE_SUFFIX = ".candidate.md"
DEFAULT_HOME = "./improve"
DEFAULT_LEVEL = 2
# A ledger row's cells in order: first the change itself (when, which signal, who drafted it,
# the file and what changed), then its check (the measure, where it started, what it reads later).
# The last cell, chain, is the row's link in a hash chain: the first 16 hex of the sha256 of the
# chain cell above it and this row's other cells, so an accidental edit, drop or reorder shows. The
# hash has no key: anyone who can write ledger.md can rewrite a row and hash it again (R16).
CHANGE_CELLS = ("date", "kind", "by", "target", "change")
CHECK_CELLS = ("measure", "baseline", "result")
ROW_KEYS = CHANGE_CELLS + CHECK_CELLS
LEDGER_KEYS = ROW_KEYS + ("chain",)
LEDGER_HEADER = "| " + " | ".join(LEDGER_KEYS) + " |\n" + "|---" * len(LEDGER_KEYS) + "|\n"
OLD_LEDGER_HEADER = "| " + " | ".join(ROW_KEYS) + " |"  # before the chain cell: still read
CHAIN_HEX = 16
CHAIN_RE = re.compile(r"^[0-9a-f]{16}$")
MANIFEST_HEADER = "date\toriginal path\tnew path\tsize\treason\tpurge-after\n"
SKIP_HEADER = (
    "# Session ids whose transcripts hold holdout text. "
    "The coach never reads them; verify.py adds new ones.\n"
)
MEASURES_FILE = os.path.join("answer-key", "measures.md")
HOME_LOCK = ".lock"  # in the improve home: one writing run at a time (home_lock)
TEST_ENV = ("COACH_TODAY", "COACH_HOLDING")
SLUG_READABLE = 67  # readable part of a versions slug; "-" and 12 hex follow, 80 at most
FIRMLINK_ROOT = "/System/Volumes/Data"  # macOS: /System/Volumes/Data/<path> is often /<path>
VOLFS_ROOT = "/.vol"  # macOS: /.vol/<disk>/<inode>/<name> names a file by its inode
KEY_SPLITS = ("train", "holdout")
LEVEL3_MIN_RUNS = 3  # replay runs a side that level 3 needs at the least, whatever replay.repeat says

DEFAULTS = {
    "domains": [
        {"name": "skills", "match": ["*/SKILL.md"], "replay": True},
        {"name": "folders", "match": ["*/layout-rules.md", "*/.claude/rules/layout.md"], "replay": True},
        {"name": "rules", "match": ["*/AGENTS.md", "*/CLAUDE.md", "*/house-rules.md"], "replay": True},
    ],
    "default_domain": "rules",
    "caps": {
        "house-rules.md": {"lines": 40, "chars": 6000},
        "layout-rules.md": {"lines": 25, "chars": 4000},
    },
    "max_changed_lines": 10,
    "max_added_chars": 2000,
    "one_change_per_days": 7,
    "check_after_days": 14,
    "protected_headings": "(?i)^#+ .*(never|guardrail|safety|privacy|secret|security)",
    "owners": [],
    "level3_never": ["{home}/answer-key/*", "*/skills/loop-verifier/*", "*/skills/loop-coach/*",
                     "*/skills/loop-builder/*"],
    "taste_areas": [],
    "read_only": ["{home}/answer-key"],
    "path_fix_approval": "",
    "deny_file": "",
    "transcripts": [],
    "holding": "~/.local/share/coach-loop/holding",
    "role_env": "COACH_ROLE",
    "guard_log": "~/.cache/coach-guard.tsv",
    "replay": {
        "agent": "claude",
        "model": "",
        "command": [],
        "max_cases": 6,
        "timeout": 600,
        "max_turns": 25,
        "jobs": 2,
        "repeat": 3,
        "pass_env": [],
    },
}

NAME_RE = re.compile(r"^[A-Za-z0-9_-]+$")
ENV_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
DATE_RE = re.compile(r"^\d{4}-\d\d-\d\d$")
GLOB_CHARS = re.compile(r"[*?\[]")
FIELD_RE = re.compile(r"^([a-z_0-9]+):[ \t]*(.*)$", re.M)  # values are stripped in code
COMMENT_RE = re.compile(r"(?<![ \t])[ \t]{2,}#.*$")
HEAD_RE = re.compile(r"\A---[ \t]*\n(.*?)\n---[ \t]*\n(.*)\Z", re.S)
BLOCK_RE = re.compile(
    r"^<<<<<<< FIND\n(.*?)^=======\n(.*?)^>>>>>>> REPLACE[ \t]*(?:\n|\Z)", re.S | re.M
)
FIND_MARK_RE = re.compile(r"^<<<<<<< FIND[ \t]*$", re.M)
FENCE_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
HEADING_RE = re.compile(r"^(#{1,6})[ \t]+\S")
LESSON_RE = re.compile(r"^#[ \t]+([A-Za-z0-9][A-Za-z0-9_-]*)[ \t]*:")
ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")
LEVEL_PAIR_RE = re.compile(r"^([A-Za-z0-9_-]+)=([0-3])$")
NUMBER_ID_RE = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9_-]*)(?=$|[\s:(,;])")
PATTERN_STARTS = ("/", "~", "{home}", "*")

class CoachError(Exception):
    """An expected failure: the script prints one line and exits with `code`."""

    def __init__(self, message: str, code: int = 2) -> None:
        super().__init__(message)
        self.code = code


class ConfigError(CoachError):
    """config.json is missing in an initialized home, unreadable, or has an unknown key or a bad value."""


class CandidateError(CoachError):
    """A candidate file is malformed, or its FIND blocks do not apply."""


def fail(script: str, message: str, code: int = 2) -> int:
    """Print `script: message` to stderr and return the exit code."""
    print(f"{script}: {message}", file=sys.stderr)
    return code


def os_error_text(err: OSError) -> str:
    """One readable line for an OSError."""
    reason = err.strerror or str(err)
    return f"{err.filename}: {reason}" if err.filename else reason


# ----- paths --------------------------------------------------------------------------------------

def passwd_home() -> Optional[str]:
    """The user database's home folder for this user, or None."""
    if pwd is not None:
        try:
            return pwd.getpwuid(os.getuid()).pw_dir
        except (KeyError, OSError):
            pass
    return None


def login_home() -> str:
    """The home folder ~ means, in every script and in the hooks alike: env HOME when it is an
    absolute path, else the user database's home. promote.py, whose gates match ~ patterns,
    refuses a HOME that is not the user database's (refuse_moved_home), so a sandbox, sudo or a
    caller that changes HOME can never move owners, taste areas or the verifier's rules files
    out from under a promotion."""
    env = os.environ.get("HOME", "")
    if os.path.isabs(env):
        return env
    return passwd_home() or os.path.expanduser("~")


def refuse_moved_home() -> None:
    """Raise CoachError when env HOME is not the user database's home (outside test mode): ~ in
    config and patterns would then point somewhere else for this run."""
    if test_mode():
        return
    env, own = os.environ.get("HOME", ""), passwd_home()
    if env and own and os.path.realpath(env) != os.path.realpath(own):
        raise CoachError(f"HOME is {env}, not your login home {own}: ~ in config and patterns would point "
                         "somewhere else, so this refuses to run; run it with your own HOME")


def expand_user(path: str) -> str:
    """A leading ~ or ~/ as the user's home (login_home); ~name as the system expands it."""
    if path == "~" or path.startswith("~/"):
        return login_home() + path[1:]
    return os.path.expanduser(path)


def real(path: str) -> str:
    """The absolute real path, with ~ expanded."""
    return os.path.realpath(expand_user(path))


def ident(path: str) -> str:
    """A path's identity for comparisons: NFC and casefolded, because the default macOS disk
    ignores case and Unicode normalization (two spellings, one file)."""
    return unicodedata.normalize("NFC", path).casefold()


def canonical(path: str) -> str:
    """The real path with each existing part spelled as it is on disk. A part the disk resolves
    under another spelling (case or normalization) takes the on-disk name; missing parts stay
    as typed. On macOS the deepest existing part is named by the kernel (fcntl F_GETPATH), so a
    firmlink spelling (/System/Volumes/Data/<path>) and a /.vol/<disk>/<inode> spelling become
    the file's real path; elsewhere, or when nothing opens, folders are listed part by part."""
    full = real(path)
    named = _kernel_named(full)
    return unfirmlink(named if named is not None else _spelled(full))


def volfs(path: str) -> bool:
    """True for a macOS /.vol/ path (a file named by its disk and inode, not by its folders)."""
    low = ident(path)
    return low == VOLFS_ROOT or low.startswith(VOLFS_ROOT + os.sep)


def _open_part(path: str) -> Optional[int]:
    """A read-only descriptor of an existing folder or regular file, or None (a link, pipe or
    device is never opened, and neither is a part this user cannot read)."""
    try:
        mode = os.lstat(path).st_mode
    except OSError:
        return None
    if stat.S_ISDIR(mode):
        flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0)
    elif stat.S_ISREG(mode):
        flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0)
    else:
        return None
    try:
        return os.open(path, flags | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0))
    except OSError:
        return None


def _kernel_named(full: str) -> Optional[str]:
    """The deepest part of `full` the kernel can name (macOS fcntl F_GETPATH), with the parts
    below it added back; None where F_GETPATH is not available. A file with more than one hard
    link is named through its folder: the kernel names such a file by whichever link was looked
    up last."""
    getpath = getattr(fcntl, "F_GETPATH", None) if fcntl is not None else None
    if getpath is None:
        return None
    probe = full
    rest: List[str] = []
    while True:
        named = _named_part(probe, getpath)
        if named is not None:
            return _spelled(named, rest) if rest else named
        parent = os.path.dirname(probe)
        if parent == probe:
            return None
        rest.insert(0, os.path.basename(probe))
        probe = parent


def _named_part(path: str, getpath: int) -> Optional[str]:
    """The kernel's name for one existing folder or single-link file, or None."""
    fd = _open_part(path)
    if fd is None:
        return None
    try:
        raw = fcntl.fcntl(fd, getpath, bytes(1024))
        info = os.fstat(fd)
    except OSError:
        return None
    finally:
        os.close(fd)
    if stat.S_ISREG(info.st_mode) and info.st_nlink != 1:
        return None
    named = os.fsdecode(raw.split(b"\0", 1)[0])
    return named if os.path.isabs(named) else None


def unfirmlink(full: str) -> str:
    """/System/Volumes/Data/<path> as /<path> when its deepest existing part is the same file
    there (a macOS firmlink); any other path unchanged."""
    if not full.startswith(FIRMLINK_ROOT + os.sep):
        return full
    probe = full
    while probe != FIRMLINK_ROOT and not os.path.lexists(probe):
        probe = os.path.dirname(probe)
    if probe == FIRMLINK_ROOT:
        return full
    try:
        same = os.path.samefile(probe, probe[len(FIRMLINK_ROOT):])
    except OSError:
        return full
    return full[len(FIRMLINK_ROOT):] if same else full


def _spelled(full: str, more: Optional[List[str]] = None) -> str:
    """`full` (or, with `more`, `full` taken as spelled and the parts `more` below it) with each
    existing part spelled as it is on disk."""
    if more is None:
        head, rest = os.sep, [p for p in full.split(os.sep) if p]
    else:
        head, rest = full, list(more)
    for i, part in enumerate(rest):
        try:
            names = os.listdir(head)
        except OSError:
            return os.path.join(head, *rest[i:])
        if part not in names:
            try:
                want = os.lstat(os.path.join(head, part))
            except OSError:
                return os.path.join(head, *rest[i:])
            for name in names:
                if ident(name) != ident(part):
                    continue
                try:
                    if os.path.samestat(os.lstat(os.path.join(head, name)), want):
                        part = name
                        break
                except OSError:
                    continue
        head = os.path.join(head, part)
    return head


_HOMES: Dict[str, str] = {}


def user_home() -> str:
    """The user's home (login_home) as a canonical path, cached."""
    key = login_home()
    if key not in _HOMES:
        _HOMES[key] = canonical(key)
    return _HOMES[key]


def display(path: str) -> str:
    """A real path with the user's home written as ~, for messages (ledger rows keep the
    absolute path, so they never depend on whose home a later run has)."""
    home = user_home()
    if path == home:
        return "~"
    if path.startswith(home + os.sep):
        return "~" + path[len(home):]
    return path


def inside(path: str, folder: str) -> bool:
    """True when `path` is `folder` or anywhere below it (both real paths; case and Unicode
    normalization are ignored, which only ever matches more)."""
    low, top = ident(path), ident(folder).rstrip(os.sep)
    return low == top or low.startswith(top + os.sep)


TEMP_ROOTS = ("/tmp", "/private/tmp", "/var/tmp", "/private/var/tmp", "/var/folders", "/private/var/folders")


def under_temp(path: str) -> bool:
    """True for a path strictly below one of the system's temp folders (TEMP_ROOTS)."""
    if not path or not os.path.isabs(path):
        return False
    full = os.path.realpath(path)
    return any(inside(full, root) and ident(full) != ident(root)
               for root in {os.path.realpath(r) for r in TEMP_ROOTS})


def test_mode() -> bool:
    """True when env COACH_TEST=1 and env HOME is in a system temp folder, as in the tests and the
    walkthrough: only then do COACH_TODAY, COACH_HOLDING and env HOME count."""
    return os.environ.get("COACH_TEST", "") == "1" and under_temp(os.environ.get("HOME", ""))


def refuse_test_home(home: str) -> None:
    """With COACH_TEST=1 the improve home must be in a temp folder too: the test label never
    reaches a real home, whatever HOME says."""
    if os.environ.get("COACH_TEST", "") == "1" and not under_temp(home):
        raise CoachError("COACH_TEST=1 is for an improve home in a system temp folder (the tests and the "
                         "walkthrough); unset it for a real run")


def refuse_test_env() -> None:
    """A writing run refuses COACH_TODAY or COACH_HOLDING outside test mode, and COACH_TEST=1 with a
    HOME outside the temp folders (the label is for tests, never for a real home)."""
    if test_mode():
        return
    if os.environ.get("COACH_TEST", "") == "1":
        raise CoachError("COACH_TEST=1 counts only with HOME in a system temp folder (the tests and the "
                         "walkthrough); unset it for a real run")
    found = [name for name in TEST_ENV if os.environ.get(name, "").strip()]
    if found:
        one = len(found) == 1
        verb, pron = ("is", "it") if one else ("are", "them")
        raise CoachError(
            f"{' and '.join(found)} {verb} set, but {verb} for tests only ({pron} {'counts' if one else 'count'} "
            f"only with COACH_TEST=1); unset {pron} for a real run, so dates come from the real clock"
        )


def today() -> datetime.date:
    """Today's date from the real clock; env COACH_TODAY=YYYY-MM-DD counts only with COACH_TEST=1."""
    raw = os.environ.get("COACH_TODAY", "").strip() if test_mode() else ""
    if not raw:
        return datetime.date.today()
    if not DATE_RE.match(raw):
        raise CoachError("COACH_TODAY must be YYYY-MM-DD")
    try:
        return datetime.date.fromisoformat(raw)
    except ValueError:
        raise CoachError("COACH_TODAY must be a real date (YYYY-MM-DD)") from None


def stamp_now() -> str:
    """A UTC time stamp for version file names."""
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def improve_home(arg: Optional[str] = None) -> str:
    """The improve home: the --home flag, then env IMPROVE_HOME, then ./improve."""
    raw = arg or os.environ.get("IMPROVE_HOME") or DEFAULT_HOME
    return real(raw)


def no_home(home: str, arg: Optional[str], what: str = "improve home") -> CoachError:
    """The refusal for a missing improve home, saying where it looked and why."""
    if arg:
        return CoachError(f"no {what} at {home} (--home); run init.py first: init.py --home {arg}")
    if os.environ.get("IMPROVE_HOME"):
        return CoachError(f"no {what} at {home} (IMPROVE_HOME); run init.py first, or fix IMPROVE_HOME")
    return CoachError(f"IMPROVE_HOME is not set, so it looked in ./improve ({home}) and found no {what}: "
                      "export IMPROVE_HOME, or pass --home")


# ----- config -------------------------------------------------------------------------------------

def _bad(message: str) -> ConfigError:
    return ConfigError(f"config.json: {message}")


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _want_int(name: str, value: object, low: int = 0, high: Optional[int] = None) -> None:
    if not _is_int(value) or value < low or (high is not None and value > high):
        span = f"{low} to {high}" if high is not None else f"{low} or more"
        raise _bad(f"{name} must be a whole number, {span}")


def _want_str(name: str, value: object, empty_ok: bool = True) -> None:
    if not isinstance(value, str) or (not empty_ok and not value.strip()):
        raise _bad(f"{name} must be a{'' if empty_ok else ' non-empty'} string")


def _want_str_list(name: str, value: object) -> None:
    if not isinstance(value, list) or not all(isinstance(x, str) and x for x in value):
        raise _bad(f"{name} must be a list of non-empty strings")


def _want_pattern(name: str, value: str, starts: Tuple[str, ...] = PATTERN_STARTS) -> None:
    """Patterns match absolute paths, so a relative one would quietly match nothing (or the cwd)."""
    if not value.startswith(starts):
        raise _bad(f"{name} {value!r} must start with {', '.join(repr(s) for s in starts)}")


def _want_keys(name: str, value: object, required: Tuple[str, ...], optional: Tuple[str, ...]) -> Dict:
    if not isinstance(value, dict):
        raise _bad(f"{name} must be an object")
    unknown = sorted(set(value) - set(required) - set(optional))
    if unknown:
        raise _bad(f"unknown key {unknown[0]!r} in {name}")
    missing = [k for k in required if k not in value]
    if missing:
        raise _bad(f"{name} needs {missing[0]!r}")
    return value


def _validate(cfg: Dict) -> None:
    if not isinstance(cfg["domains"], list):
        raise _bad("domains must be a list")
    for i, dom in enumerate(cfg["domains"]):
        label = f"domains[{i}]"
        _want_keys(label, dom, ("name", "match"), ("replay",))
        if not isinstance(dom["name"], str) or not NAME_RE.match(dom["name"]):
            raise _bad(f"{label}.name must be letters, digits, '-' or '_'")
        _want_str_list(f"{label}.match", dom["match"])
        for pat in dom["match"]:
            _want_pattern(f"{label}.match", pat)
        if not isinstance(dom.get("replay", False), bool):
            raise _bad(f"{label}.replay must be true or false")
    if not isinstance(cfg["default_domain"], str) or not NAME_RE.match(cfg["default_domain"]):
        raise _bad("default_domain must be letters, digits, '-' or '_'")
    if not isinstance(cfg["caps"], dict):
        raise _bad("caps must be an object")
    for base, cap in cfg["caps"].items():
        _want_keys(f"caps[{base!r}]", cap, (), ("lines", "chars"))
        for key, val in cap.items():
            _want_int(f"caps[{base!r}].{key}", val, 1)
    for key in ("max_changed_lines", "max_added_chars", "one_change_per_days", "check_after_days"):
        _want_int(key, cfg[key])
    _want_str("protected_headings", cfg["protected_headings"], empty_ok=False)
    try:
        re.compile(cfg["protected_headings"])
    except re.error as err:
        raise _bad(f"protected_headings is not a valid regex: {err}") from None
    if not isinstance(cfg["owners"], list):
        raise _bad("owners must be a list")
    for i, own in enumerate(cfg["owners"]):
        _want_keys(f"owners[{i}]", own, ("match", "owner"), ("how",))
        for key in own:
            _want_str(f"owners[{i}].{key}", own[key], empty_ok=(key == "how"))
        _want_pattern(f"owners[{i}].match", own["match"])
    for key in ("level3_never", "taste_areas", "read_only", "transcripts"):
        _want_str_list(key, cfg[key])
        for pat in cfg[key]:
            _want_pattern(key, pat)
    _want_str("path_fix_approval", cfg["path_fix_approval"])
    _want_str("deny_file", cfg["deny_file"])
    if cfg["deny_file"]:
        _want_pattern("deny_file", cfg["deny_file"], ("/", "~"))
    for key in ("holding", "guard_log"):
        _want_str(key, cfg[key], empty_ok=False)
        _want_pattern(key, cfg[key], ("/", "~", "{home}"))
    if not isinstance(cfg["role_env"], str) or not ENV_NAME_RE.match(cfg["role_env"]):
        raise _bad("role_env must be an environment variable name")
    rep = cfg["replay"]
    _want_str("replay.agent", rep["agent"], empty_ok=False)
    _want_str("replay.model", rep["model"])
    _want_str_list("replay.command", rep["command"])
    _want_int("replay.max_cases", rep["max_cases"], 1)
    _want_int("replay.timeout", rep["timeout"], 1)
    _want_int("replay.max_turns", rep["max_turns"], 1, 25)
    _want_int("replay.jobs", rep["jobs"], 1)
    _want_int("replay.repeat", rep["repeat"], 1, 25)
    names = rep["pass_env"]
    if not isinstance(names, list) or not all(isinstance(n, str) and ENV_NAME_RE.match(n) for n in names):
        raise _bad("replay.pass_env must be a list of environment variable names")


def initialized(home: str) -> bool:
    """True when init.py has set up this home (its LEVEL or ledger.md exists)."""
    return any(os.path.lexists(os.path.join(home, name)) for name in ("LEVEL", "ledger.md"))


CONTROL_FILES = ("LEVEL", "config.json", "ledger.md")


def refuse_linked_controls(home: str) -> None:
    """Raise CoachError when the home's LEVEL, config.json or ledger.md is a symlink. These are
    read and rewritten where they stand, so a link would let a write land on a file outside the
    home (the kill switch itself, once a link points a target at it)."""
    for name in CONTROL_FILES:
        if os.path.islink(os.path.join(home, name)):
            raise CoachError(f"{name} in the improve home is a symlink: replace the link with the real file")


def load_config(home: str) -> Dict:
    """Defaults merged with <home>/config.json. Unknown keys and bad values raise ConfigError,
    and so does a missing config.json in an initialized home, or a link that points nowhere:
    the owner's owners, caps and never lists must never quietly stop applying.

    Top-level keys replace the default; keys inside "replay" are merged one by one.
    The returned dict also carries "_home" (the real improve home) for pattern expansion.
    """
    cfg = copy.deepcopy(DEFAULTS)
    path = os.path.join(home, "config.json")
    if os.path.islink(path) and not os.path.exists(path):
        raise _bad("it is a link to a file that does not exist; put the real file here (copy templates/config.json)")
    if not os.path.exists(path) and initialized(home):
        raise _bad("missing in an initialized improve home; run init.py again to restore it, then re-apply your changes")
    if os.path.exists(path):
        try:
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError) as err:
            raise _bad(f"cannot read it: {err}") from None
        if not isinstance(data, dict):
            raise _bad("it must hold one JSON object")
        unknown = sorted(set(data) - set(DEFAULTS))
        if unknown:
            raise _bad(f"unknown key {unknown[0]!r}")
        for key, value in data.items():
            if key == "replay":
                if not isinstance(value, dict):
                    raise _bad("replay must be an object")
                bad = sorted(set(value) - set(DEFAULTS["replay"]))
                if bad:
                    raise _bad(f"unknown key {bad[0]!r} in replay")
                cfg["replay"].update(value)
            else:
                cfg[key] = value
    _validate(cfg)
    cfg["_home"] = real(home)
    return cfg


def deny_patterns(cfg: Dict) -> List[Pattern]:
    """The compiled entries of config deny_file (your own private words), or [] when it is empty.
    A deny file inside the improve home, or one that cannot be read, is a refusal: the write
    paths must never quietly stop checking your words."""
    if not cfg.get("deny_file"):
        return []
    path = expand_path(cfg["deny_file"], cfg.get("_home"))
    if cfg.get("_home") and inside(path, cfg["_home"]):
        raise ConfigError("config.json: deny_file must sit outside the improve home, which the coach reads")
    try:
        return _patterns.load_deny(path)
    except _patterns.DenyFileError as err:
        raise CoachError(f"config deny_file: {err}") from None


def private_kind(cfg: Dict, text: str) -> Optional[str]:
    """The kind of the first private-data or secret pattern (or deny_file word) in text, or None.
    Every write path refuses on a hit and names the kind, never the match."""
    return _patterns.first_kind(text, deny_patterns(cfg))


def private_refusal(kind: str, what: str, fix: str) -> str:
    """One refusal line for a private_kind hit."""
    home = "; write a home folder as ~/" if kind == "home-path" else ""
    return f"{what} holds what looks like private data or a secret ({kind}); {fix}{home}"


# ----- levels, domains, patterns ------------------------------------------------------------------

def read_levels(home: str) -> Dict[str, int]:
    """Domain (casefolded) -> level from <home>/LEVEL; {} when there is no LEVEL file.

    Every token must be <domain>=<0 to 3>; anything else raises CoachError, so a mistyped kill
    switch refuses promotions instead of falling back to 2. A domain written twice takes its
    lowest value (lowering a number is the kill switch).
    """
    path = os.path.join(home, "LEVEL")
    try:
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
    except FileNotFoundError:
        return {}
    except UnicodeDecodeError:
        raise CoachError("LEVEL is not UTF-8 text; write domain=level pairs such as rules=2") from None
    except OSError as err:
        raise CoachError(f"cannot read LEVEL: {os_error_text(err)}") from None
    levels: Dict[str, int] = {}
    for line in text.lstrip("\ufeff").split("\n"):
        for token in line.split("#", 1)[0].split():
            match = LEVEL_PAIR_RE.match(token)
            if not match:
                raise CoachError(
                    f"LEVEL: cannot read {token!r}; write domain=level pairs with no spaces, "
                    "such as rules=2 skills=0 (levels 0 to 3)"
                )
            name, value = match.group(1).casefold(), int(match.group(2))
            levels[name] = min(levels[name], value) if name in levels else value
    return levels


def level_of(home: str, domain: str, known: Optional[List[str]] = None) -> int:
    """The domain's level from <home>/LEVEL. A missing file or domain means 2; a token that is
    not <domain>=<0-3> raises CoachError. With `known` (the configured domain names), a name in
    LEVEL that is not one of them raises CoachError too (a typo such as rulez=0)."""
    levels = read_levels(home)
    if known is not None:
        unknown = sorted(set(levels) - {k.casefold() for k in known})
        if unknown:
            raise CoachError(
                f"LEVEL names {unknown[0]!r}, which is not a domain in config.json; fix or remove it"
            )
    return levels.get(domain.casefold(), DEFAULT_LEVEL)


def _pieces(pattern: str, home: Optional[str]) -> List[Tuple[str, bool]]:
    """The pattern as (text, literal) pieces: a leading ~ and each {home} become the user's home
    and the real improve home (literal text); the rest is the pattern as written."""
    pieces: List[Tuple[str, bool]] = []
    rest = pattern
    if rest == "~" or rest.startswith("~/"):
        pieces.append((user_home(), True))
        rest = rest[1:]
    parts = rest.split("{home}") if home else [rest]
    for i, part in enumerate(parts):
        if i:
            pieces.append((real(home or ""), True))
        if part:
            pieces.append((part, False))
    return pieces


def expand_path(value: str, home: Optional[str]) -> str:
    """A config path (holding, guard_log) with {home} and a leading ~ expanded, as a real path."""
    return real("".join(text for text, _lit in _pieces(value, home)))


def expand(pattern: str, home: Optional[str]) -> str:
    """Expand {home} (the improve home) and a leading ~, and resolve the fixed part of an
    absolute pattern to its real path (so /tmp and /private/tmp compare equal). The result is an
    fnmatch and glob pattern: the homes and the resolved part are escaped (glob.escape), so a
    [ ] ? or * in a folder name is a plain character there."""
    pieces = _pieces(pattern, home)
    plain = "".join(text for text, _lit in pieces)
    if not os.path.isabs(plain):
        return "".join(glob.escape(text) if lit else text for text, lit in pieces)
    glob_at, at = -1, 0
    for text, lit in pieces:
        hit = None if lit else GLOB_CHARS.search(text)
        if hit:
            glob_at = at + hit.start()
            break
        at += len(text)
    if glob_at < 0:
        return glob.escape(os.path.realpath(plain))
    cut = plain.rfind("/", 0, glob_at)
    out, at = [glob.escape(os.path.realpath(plain[:cut] or "/").rstrip("/"))], 0
    for text, lit in pieces:
        end = at + len(text)
        if end > cut:
            part = text[max(cut - at, 0):]
            out.append(glob.escape(part) if lit else part)
        at = end
    return "".join(out)


def match_any(patterns: List[str], path: str, home: Optional[str], below: bool = True) -> bool:
    """True when the real `path` matches one fnmatch pattern (`*` also matches `/`).

    With `below` (the default) a pattern also matches everything below it, so a folder pattern
    covers its files. Matching ignores case and Unicode normalization, which only ever matches
    more, never less.
    """
    low = ident(path)
    for pattern in patterns:
        exp = ident(expand(pattern, home))
        if fnmatch.fnmatchcase(low, exp) or (below and fnmatch.fnmatchcase(low, exp.rstrip("/") + "/*")):
            return True
    return False


def listed_domain(cfg: Dict, target: str, home: Optional[str] = None) -> Optional[Dict]:
    """The first configured domain whose match list names the target path itself (no folder
    rule: */AGENTS.md never lists a file below a folder called AGENTS.md), or None (the target
    then falls into default_domain, which never allows level 3)."""
    home = home if home is not None else cfg.get("_home")
    for dom in cfg["domains"]:
        if match_any(dom["match"], target, home, below=False):
            return dom
    return None


def domain_of(cfg: Dict, target: str, home: Optional[str] = None) -> Tuple[str, bool]:
    """(domain name, needs replay) for a target: the first matching domain, else default_domain.
    A default domain that is not listed in domains needs a replay (fail closed)."""
    home = home if home is not None else cfg.get("_home")
    listed = listed_domain(cfg, target, home)
    if listed is not None:
        return listed["name"], bool(listed.get("replay", False))
    for dom in cfg["domains"]:
        if dom["name"] == cfg["default_domain"]:
            return dom["name"], bool(dom.get("replay", False))
    return cfg["default_domain"], True


def expand_paths(patterns: List[str], home: Optional[str]) -> List[str]:
    """Existing paths named by a list of paths or glob patterns."""
    out = []
    for pattern in patterns:
        exp = expand(pattern, home)
        if GLOB_CHARS.search(exp):
            out.extend(sorted(glob.glob(exp)))
        elif os.path.lexists(exp):
            out.append(exp)
    return out


# ----- files --------------------------------------------------------------------------------------

def sha256_file(path: str) -> str:
    """The sha256 of a file's bytes, or "none" when it does not exist."""
    if not os.path.isfile(path):
        return "none"
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            digest.update(chunk)
    return digest.hexdigest()


def key_files(home: str, split: str) -> List[str]:
    """The case files of answer-key/<split>/: its *.md files (not hidden ones), sorted."""
    folder = os.path.join(home, "answer-key", split)
    try:
        names = os.listdir(folder)
    except FileNotFoundError:
        return []
    return sorted(os.path.join(folder, n) for n in names if n.endswith(".md") and not n.startswith("."))


def key_sha256(home: str) -> str:
    """The sha256 over every train/ and holdout/ case file name and its bytes, in sorted order.
    A score pins it, so a key that changed since the score no longer counts. An error names no
    file, because a holdout file name is holdout text."""
    digest = hashlib.sha256()
    try:
        for split in KEY_SPLITS:
            for path in key_files(home, split):
                with open(path, "rb") as fh:
                    data = fh.read()
                digest.update(f"{split}/{os.path.basename(path)}\0{len(data)}\0".encode("utf-8"))
                digest.update(data)
    except OSError:
        raise CoachError("cannot read the answer key's case files to check the score") from None
    return digest.hexdigest()


def read_text(path: str) -> str:
    """A UTF-8 text file, newlines read as \\n. Raises CoachError when it is not UTF-8, OSError
    when unreadable. Live targets use read_raw instead, which keeps CRLF and lone CR."""
    try:
        with open(path, encoding="utf-8") as fh:
            return fh.read()
    except UnicodeDecodeError:
        raise CoachError(f"{display(path)} is not UTF-8 text") from None


def read_raw(path: str) -> Tuple[bytes, str]:
    """(bytes, text) of a UTF-8 file with its line endings exactly as stored."""
    with open(path, "rb") as fh:
        data = fh.read()
    try:
        return data, data.decode("utf-8")
    except UnicodeDecodeError:
        raise CoachError(f"{display(path)} is not UTF-8 text") from None


def split_lines(text: str) -> List[str]:
    """Lines split on \\n only (never on \\x1c, \\x85, U+2028 and the like, which markdown and
    agents treat as ordinary characters); no empty last line for a final \\n."""
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    return lines


def _new_file_mode() -> int:
    mask = os.umask(0)
    os.umask(mask)
    return 0o666 & ~mask


@contextlib.contextmanager
def writable(path: str, unlock: bool = True) -> Iterator[None]:
    """Add the owner's write bit to an existing path for the block, then restore its mode.
    With unlock=False the mode is left alone (a folder the owner locked stays locked)."""
    if not unlock or (not os.path.isdir(path) and not os.path.isfile(path)):
        yield
        return
    mode = stat.S_IMODE(os.stat(path).st_mode)
    if mode & stat.S_IWUSR:
        yield
        return
    os.chmod(path, mode | stat.S_IWUSR)
    try:
        yield
    finally:
        os.chmod(path, mode)


def make_dirs(path: str, unlock: bool = True) -> None:
    """Create a folder and its missing parents, even below a read-only folder (unless unlock=False)."""
    if os.path.isdir(path):
        return
    parent = os.path.dirname(path)
    if parent and parent != path:
        make_dirs(parent, unlock=unlock)
    with writable(parent, unlock=unlock):
        os.mkdir(path)


def stage_bytes(path: str, data: bytes, mode: Optional[int] = None, unlock: bool = True) -> str:
    """Write `data` to a temp file beside `path` and return the temp path (commit_staged moves
    it into place). The file keeps the old file's mode unless `mode` is given."""
    parent = os.path.dirname(path)
    make_dirs(parent, unlock=unlock)
    if mode is None:
        mode = stat.S_IMODE(os.stat(path).st_mode) if os.path.isfile(path) else _new_file_mode()
    with writable(parent, unlock=unlock):
        fd, tmp = tempfile.mkstemp(prefix="." + os.path.basename(path) + ".", suffix=".tmp", dir=parent)
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(data)
            os.chmod(tmp, mode)
        except BaseException:
            if os.path.exists(tmp):
                os.unlink(tmp)
            raise
    return tmp


def commit_staged(tmp: str, path: str, unlock: bool = True) -> None:
    """Move a staged temp file over `path` (one rename), through a read-only folder if needed."""
    with writable(os.path.dirname(path), unlock=unlock):
        os.replace(tmp, path)


def remove_file(path: str, unlock: bool = True) -> None:
    """Remove a file this run created (a staged temp file or a half-made version), if it is there."""
    with writable(os.path.dirname(path), unlock=unlock):
        if os.path.lexists(path):
            os.unlink(path)


def write_bytes(path: str, data: bytes, mode: Optional[int] = None, unlock: bool = True) -> None:
    """Write a file atomically (temp file, then rename), through a read-only folder if needed
    (with unlock=False a read-only folder makes it fail instead).

    The file keeps its old mode (a read-only file stays read-only) unless `mode` is given.
    """
    tmp = stage_bytes(path, data, mode, unlock=unlock)
    try:
        commit_staged(tmp, path, unlock=unlock)
    except BaseException:
        remove_file(tmp, unlock=unlock)
        raise


def write_text(path: str, text: str, mode: Optional[int] = None, unlock: bool = True) -> None:
    write_bytes(path, text.encode("utf-8"), mode, unlock=unlock)


def move_file(src: str, dest: str, unlock: bool = True) -> None:
    """Move a file, opening read-only folders on both sides for the move (unless unlock=False).
    Never deletes a file that was not copied first (a move across disks copies, then removes the
    source), and never replaces an existing file."""
    if os.path.lexists(dest):
        raise CoachError(f"will not overwrite {display(dest)}")
    make_dirs(os.path.dirname(dest), unlock=unlock)
    with writable(os.path.dirname(src), unlock=unlock):
        with writable(os.path.dirname(dest), unlock=unlock):
            try:
                os.replace(src, dest)
            except OSError as err:
                if err.errno != errno.EXDEV:
                    raise
                shutil.copy2(src, dest)
                os.unlink(src)


def unique_path(base: str, ext: str) -> str:
    """`base + ext`, or `base-2 + ext`, `base-3 + ext`, ... when it already exists."""
    path, n = base + ext, 2
    while os.path.lexists(path):
        path, n = f"{base}-{n}{ext}", n + 1
    return path


def lock_tree(path: str) -> None:
    """Remove every write bit from a file, or from a folder and everything in it."""
    if os.path.islink(path):
        return
    if os.path.isfile(path):
        os.chmod(path, stat.S_IMODE(os.stat(path).st_mode) & ~0o222)
        return
    for root, _dirs, files in os.walk(path, topdown=False):
        for name in files:
            full = os.path.join(root, name)
            if not os.path.islink(full):
                os.chmod(full, stat.S_IMODE(os.stat(full).st_mode) & ~0o222)
        os.chmod(root, stat.S_IMODE(os.stat(root).st_mode) & ~0o222)


def lock_read_only(cfg: Dict, home: str) -> None:
    """Re-lock every config `read_only` path."""
    for path in expand_paths(cfg["read_only"], home):
        lock_tree(path)


@contextlib.contextmanager
def home_lock(home: str) -> Iterator[None]:
    """Hold an exclusive lock on <home>/.lock for one writing run: a promotion, a revert, a
    check, a ledger row, an answer-key or holding change. A second run waits for the first, so
    two runs at once never read the same ledger and drop each other's row. The lock is its own
    file, because the ledger is replaced by a rename; the system frees it when the run ends.
    folder_lock is the same lock on any folder (the holding folder, which homes share)."""
    with folder_lock(home):
        yield


@contextlib.contextmanager
def folder_lock(folder: str) -> Iterator[None]:
    """An exclusive flock on <folder>/.lock, held for the block."""
    if flock_module is None:
        raise CoachError("this system has no file locks (fcntl), so writing runs could lose rows")
    path = os.path.join(folder, HOME_LOCK)
    fd = os.open(path, os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0), 0o600)
    try:
        flock_module.flock(fd, flock_module.LOCK_EX)
        yield
    finally:
        os.close(fd)


# ----- candidates, scores, markdown ---------------------------------------------------------------

def candidate_slug(path: str) -> str:
    """The candidate's slug: its file name without .candidate.md."""
    name = os.path.basename(path)
    return name[: -len(CANDIDATE_SUFFIX)] if name.endswith(CANDIDATE_SUFFIX) else name


def score_path(candidate: str) -> str:
    """<slug>.score next to <slug>.candidate.md."""
    if candidate.endswith(CANDIDATE_SUFFIX):
        return candidate[: -len(CANDIDATE_SUFFIX)] + ".score"
    return candidate + ".score"


def fields_of(text: str) -> Dict[str, str]:
    """The `key: value` lines of a text, values stripped."""
    return {key: value.strip() for key, value in FIELD_RE.findall(text)}


def read_score(path: str) -> Dict[str, str]:
    """The `key: value` lines of a score file (a candidate path is accepted too); {} if missing."""
    if path.endswith(CANDIDATE_SUFFIX):
        path = score_path(path)
    try:
        text = read_text(path)
    except FileNotFoundError:
        return {}
    return fields_of(text)


def parse_candidate(path: str) -> Tuple[Dict[str, str], List[Tuple[str, str]]]:
    """(header fields, [(find, replace), ...]) from a candidate file.

    A header value may end in a comment after two or more spaces (`backing: inferred   # why`).
    """
    try:
        text = read_text(path)
    except FileNotFoundError:
        raise CandidateError(f"no candidate file {path}") from None
    match = HEAD_RE.match(text)
    if not match:
        raise CandidateError("the candidate has no --- header")
    head = {key: COMMENT_RE.sub("", value).strip() for key, value in fields_of(match.group(1)).items()}
    body = match.group(2)
    blocks = BLOCK_RE.findall(body)
    if not blocks:
        raise CandidateError("the candidate has no FIND/REPLACE block")
    if len(FIND_MARK_RE.findall(body)) != len(blocks):
        raise CandidateError("a FIND/REPLACE block is not closed (=======, then >>>>>>> REPLACE)")
    return head, blocks


def _count(text: str, find: str) -> int:
    count, start = 0, text.find(find)
    while start != -1:
        count += 1
        start = text.find(find, start + 1)
    return count


def crlf_only(text: str) -> bool:
    """True when the text has line breaks and every \\n is part of a \\r\\n."""
    return "\n" in text and text.count("\r\n") == text.count("\n")


def apply_blocks(old: str, blocks: List[Tuple[str, str]]) -> str:
    """Apply FIND/REPLACE blocks in order. Each FIND must match exactly once (overlaps count).

    An empty FIND creates a new file: it is allowed only while the text is still empty.
    When the old text uses CRLF line breaks only, the blocks' \\n become \\r\\n, so the file
    keeps its own line endings.
    """
    if crlf_only(old):
        blocks = [(f.replace("\n", "\r\n"), r.replace("\n", "\r\n")) for f, r in blocks]
    new = old
    for number, (find, repl) in enumerate(blocks, 1):
        if find == "":
            if new:
                raise CandidateError(f"FIND block {number} is empty, and an empty FIND only creates a new file")
            new = repl
            continue
        hits = _count(new, find)
        if hits != 1:
            raise CandidateError(f"FIND block {number} matches {hits} times, not once")
        new = new.replace(find, repl, 1)
    return new


# What ends a word in a case file, and the characters a path word may hold.
WORD_SEP_RE = re.compile(r"([\s\"'`,;:()\[\]{}<>=|]+)")
PATH_WORD_RE = re.compile(r"[\w.~@+%$-]*(?:/[\w.~@+%$-]*)+")
EXTENSION_RE = re.compile(r"\.[A-Za-z0-9]+$")


def _is_path(word: str) -> bool:
    """A word that reads as a file path: path characters only, a / and a letter, and a sure sign:
    it starts with ~/, /, ./, ../ or $, ends with /, or its last part has an extension. So yes/no,
    n/a and and/or are words, not paths."""
    if not PATH_WORD_RE.fullmatch(word) or not any(ch.isalpha() for ch in word):
        return False
    return (word.startswith(("~/", "/", "./", "../", "$")) or word.endswith("/")
            or bool(EXTENSION_RE.search(word.rsplit("/", 1)[1])))


def path_only(old: str, new: str) -> bool:
    """True when the change from `old` to `new` touches paths only: the same lines in the same
    order, the same words and separators on each line, and every changed word either a path that
    became another path, or a folder name that one of those paths renames. A rename comes only from
    two paths of the same depth that differ in one part (a/old-name/b.md to a/new-name/b.md renames
    old-name to new-name). The whole change is judged, never block by block, so blocks chained
    through a temporary word cannot turn one word into another.
    ponytail: a path that changes what a case expects (out/ to build/) still counts as a path, and a
    made-up path in the same edit can license a bare word; the verifier reads the diff for those."""
    a, b = old.split("\n"), new.split("\n")
    pairs: List[Tuple[str, str]] = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag == "equal":
            continue
        if tag != "replace" or i2 - i1 != j2 - j1:  # a line added or removed
            return False
        for x, y in zip(a[i1:i2], b[j1:j2]):
            wx, wy = WORD_SEP_RE.split(x), WORD_SEP_RE.split(y)
            if len(wx) != len(wy) or wx[1::2] != wy[1::2]:
                return False
            pairs += [(p, q) for p, q in zip(wx[0::2], wy[0::2]) if p != q]
    paths = {(x, y) for x, y in pairs if _is_path(x) and _is_path(y)}
    renames = set()
    for x, y in paths:
        px, py = x.strip("/").split("/"), y.strip("/").split("/")
        moved = [(o, n) for o, n in zip(px, py) if o != n]
        if len(px) == len(py) and len(moved) == 1 and all(moved[0]):
            renames.add(moved[0])
    return bool(paths) and all(p in paths or p in renames for p in pairs)


def slug_of(path: str) -> str:
    """The versions slug of a target: a readable part (its canonical path without the user's
    home, every run of non-alphanumerics as '-', lower case, at most 67 characters), then '-'
    and the first 12 hex of the sha256 of the path's identity, so two targets never share one."""
    full, home = canonical(path), user_home()
    rel = full
    if ident(full) == ident(home):
        rel = ""
    elif full.startswith(home + os.sep):
        rel = full[len(home):]
    readable = re.sub(r"[^A-Za-z0-9]+", "-", rel).lower().strip("-")[-SLUG_READABLE:].strip("-")
    digest = hashlib.sha256(ident(full).encode("utf-8")).hexdigest()[:12]
    return f"{readable}-{digest}" if readable else digest


def markdown_lines(text: str) -> Iterator[Tuple[str, int]]:
    """Yield (line, heading level) for each line (split on \\n only); 0 when it is not a heading.
    Lines inside fenced code blocks are never headings."""
    fence = ""
    for line in split_lines(text):
        mark = FENCE_RE.match(line)
        if mark:
            run = mark.group(1)
            if not fence:
                fence = run
            elif run[0] == fence[0] and len(run) >= len(fence) and not line.strip()[len(run):]:
                fence = ""
            yield line, 0
            continue
        heading = HEADING_RE.match(line) if not fence else None
        yield line, (len(heading.group(1)) if heading else 0)


def case_ids(text: str) -> List[str]:
    """The case ids of a lesson file: the `## <id>` headings."""
    return [line.split()[1] for line, level in markdown_lines(text) if level == 2]


def lesson_id(text: str) -> Optional[str]:
    """The lesson id from the first `# <id>: <title>` line, or None."""
    for line, level in markdown_lines(text):
        if level == 1:
            match = LESSON_RE.match(line)
            return match.group(1) if match else None
    return None


# ----- ledger and measures ------------------------------------------------------------------------

def ledger_entries(home: str) -> List[Dict[str, object]]:
    """Each ledger row as a dict of LEDGER_KEYS (the target without backticks), plus "line" (its
    index in the ledger text split on \\n) and "cells" (its first eight cells as written, which the
    chain hashes). A row written before the chain cell has chain ""."""
    path = os.path.join(home, "ledger.md")
    try:
        text = read_text(path)
    except FileNotFoundError:
        return []
    rows: List[Dict[str, object]] = []
    for number, line in enumerate(text.split("\n")):
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) >= 4 and DATE_RE.match(cells[0]):
            cells += [""] * (len(LEDGER_KEYS) - len(cells))
            row: Dict[str, object] = dict(zip(LEDGER_KEYS, cells))
            row["cells"] = cells[: len(ROW_KEYS)]
            row["target"] = str(row["target"]).strip("`")
            row["line"] = number
            rows.append(row)
    return rows


def clean_cells(cells: List[str]) -> List[str]:
    """Ledger cells as a row holds them: | and line breaks replaced, empty as "-"."""
    return [str(c).replace("|", "/").replace("\n", " ").replace("\r", " ").strip() or "-" for c in cells]


def ledger_line(cells: List[str]) -> str:
    """One ledger table row (no newline); | and line breaks inside a cell are replaced."""
    return "| " + " | ".join(clean_cells(cells)) + " |"


def chain_of(prev: str, cells: List[str]) -> str:
    """The chain cell of a row: its first eight cells after the chain cell above it."""
    data = prev + "\n" + "\x1f".join(cells)
    return hashlib.sha256(data.encode("utf-8")).hexdigest()[:CHAIN_HEX]


def chained_header(home: str) -> bool:
    """True when ledger.md opens with the header that has the chain column (every row then needs one)."""
    try:
        with open(os.path.join(home, "ledger.md"), encoding="utf-8", errors="replace") as fh:
            first = fh.readline()
    except OSError:
        return False
    return first.lstrip("\ufeff").strip() == LEDGER_HEADER.splitlines()[0]


def chain_marks(rows: List[Dict[str, object]], strict: bool = False) -> Tuple[str, List[Optional[str]]]:
    """(the chain value a new row links to, for each row the problem with it or None). A problem
    names a row by its number and its ledger line, never its text: a chain cell that is not the hash
    of the row and the one above it (a row edited, dropped or moved), or a row with no chain cell
    below one that has it, or, with `strict` (the header has the chain column), any row with none."""
    prev, marks, chained = "", [], strict
    for number, row in enumerate(rows, 1):
        want = chain_of(prev, [str(x) for x in row["cells"]])  # type: ignore[union-attr]
        have = str(row["chain"])
        where = f"row {number} (ledger line {int(row['line']) + 1})"  # type: ignore[call-overload]
        if not have:
            marks.append(f"{where} has no chain cell, though the rows above or the header have one"
                          if chained else None)
            prev = want
            continue
        chained = True
        marks.append(None if have == want else f"{where}: its chain cell does not match the row and the one above it")
        prev = have
    return prev, marks


def ledger_chain(rows: List[Dict[str, object]], strict: bool = False) -> Tuple[str, List[str]]:
    """(the chain value a new row links to, the problems of chain_marks)."""
    prev, marks = chain_marks(rows, strict)
    return prev, [mark for mark in marks if mark]


def ledger_with(home: str, cells: List[str]) -> Tuple[str, str]:
    """(the ledger text with one row appended, that row's chain cell). The ledger only grows: no
    row above is ever rewritten."""
    path = os.path.join(home, "ledger.md")
    text = read_text(path) if os.path.exists(path) else LEDGER_HEADER
    prev, _problems = ledger_chain(ledger_entries(home))
    row = clean_cells(cells)
    chain = chain_of(prev, row)
    if text and not text.endswith("\n"):
        text += "\n"
    return text + ledger_line(row + [chain]) + "\n", chain


def split_cells(line: str) -> List[str]:
    """The cells of a markdown table row. A pipe inside backticks or written as \\| stays text."""
    cells, cell, tick = [], [], False
    body = line.strip()
    body = body[1:] if body.startswith("|") else body
    i = 0
    while i < len(body):
        ch = body[i]
        if ch == "\\" and body[i + 1:i + 2] == "|":
            cell.append("|")
            i += 2
            continue
        if ch == "`":
            tick = not tick
        if ch == "|" and not tick:
            cells.append("".join(cell).strip())
            cell = []
        else:
            cell.append(ch)
        i += 1
    rest = "".join(cell).strip()
    if rest:
        cells.append(rest)
    return cells


MEASURE_COLUMNS = ("id", "counts", "command", "direction", "baseline")


def read_measures(home: str) -> Dict[str, Dict[str, str]]:
    """The measures table of <home>/answer-key/measures.md: id (casefolded) -> {id, counts,
    command, direction, baseline}. Only rows of a table whose header is exactly those five
    columns count, and only lines that start with "|", outside code blocks and HTML comments.
    A line that looks like a row but sits outside that table (below it, past a blank line or
    other text) gets a warning on stderr, since it does not count."""
    try:
        text = read_text(os.path.join(home, MEASURES_FILE))
    except FileNotFoundError:
        return {}
    out: Dict[str, Dict[str, str]] = {}
    stray: List[Tuple[int, str]] = []  # (line number, id) of row-like lines outside the table
    fence, comment = "", False
    header: List[str] = []
    in_table = False
    for number, line in enumerate(split_lines(text)):
        if comment:
            comment = "-->" not in line
            continue
        if line.lstrip().startswith("<!--"):
            comment = "-->" not in line
            continue
        mark = FENCE_RE.match(line)
        if mark:
            fence = "" if fence else mark.group(1)
            continue
        if fence or not line.startswith("|"):
            header, in_table = [], False
            continue
        cells = split_cells(line)
        if cells and not set("".join(cells)) - set("-: "):  # the separator under a header
            if stray and stray[-1][0] == number - 1:
                stray.pop()  # the line above was a header, not a row
            in_table = [ident(x) for x in header] == list(MEASURE_COLUMNS)
            continue
        header = cells
        if in_table and cells and ID_RE.match(cells[0]):
            cells += [""] * (len(MEASURE_COLUMNS) - len(cells))
            out[ident(cells[0])] = dict(zip(MEASURE_COLUMNS, cells[: len(MEASURE_COLUMNS)]))
        elif not in_table and len(cells) == len(MEASURE_COLUMNS) and ID_RE.match(cells[0]):
            stray.append((number, cells[0]))
    for _number, mid in stray:
        print(f"warning: answer-key/measures.md: row {mid} sits outside the measures table (below it, or past "
              "a blank line), so it does not count; move it up, right under the table's last row", file=sys.stderr)
    return out


def measure_problem(row: Dict[str, str]) -> Optional[str]:
    """What is missing from a measures row, or None when it is complete."""
    if not row["counts"]:
        return "it says nothing in 'counts'"
    if not row["command"].strip("` "):
        return "it has no command"
    if row["direction"].split()[:1] not in (["lower"], ["higher"]):
        return "its direction is not 'lower' or 'higher'"
    try:
        float(row["baseline"])
    except ValueError:
        return "its baseline is not a number"
    return None


MEASURE_TIMEOUT = 120  # seconds a measure's command may run
WHOLE_RE = re.compile(r"^[0-9]+$")


def measure_command(row: Dict[str, str]) -> str:
    """A measures row's command without its backticks."""
    return row["command"].strip().strip("`").strip()


def run_measure(row: Dict[str, str], cwd: str) -> int:
    """Run a measures row's command (sh -c, in `cwd`, no input) and return the one whole number it
    prints. Raises CoachError when it fails, runs past MEASURE_TIMEOUT or prints anything else;
    the message never quotes what it printed."""
    name = row.get("id", "?")
    try:
        proc = subprocess.run(["/bin/sh", "-c", measure_command(row)], cwd=cwd, stdin=subprocess.DEVNULL,
                              capture_output=True, text=True, timeout=MEASURE_TIMEOUT)
    except subprocess.TimeoutExpired:
        raise CoachError(f"measure {name}: its command ran past {MEASURE_TIMEOUT} s") from None
    except OSError as err:
        raise CoachError(f"measure {name}: its command did not start ({os_error_text(err)})") from None
    out = proc.stdout.strip()
    if proc.returncode != 0:
        raise CoachError(f"measure {name}: its command exited {proc.returncode}")
    if not WHOLE_RE.match(out):
        what = "nothing" if not out else "something other than one whole number"
        raise CoachError(f"measure {name}: its command printed {what}")
    return int(out)


def number_id(value: str) -> Optional[str]:
    """The measure id a candidate's `number:` starts with (its first word), or None."""
    match = NUMBER_ID_RE.match(value or "")
    return match.group(1) if match else None


def main() -> int:
    args = sys.argv[1:]
    home_arg = None
    while args:
        flag = args.pop(0)
        if flag == "--home" and args:
            home_arg = args.pop(0)
        elif flag == "--slug" and args:
            print(slug_of(args.pop(0)))
            return 0
        elif flag in ("-h", "--help"):
            print(__doc__)
            return 0
        else:
            return fail("_common", f"unknown argument {flag}")
    try:
        cfg = load_config(improve_home(home_arg))
    except CoachError as err:
        return fail("_common", str(err), err.code)
    cfg.pop("_home", None)
    print(json.dumps(cfg, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
