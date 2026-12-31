#!/usr/bin/env python3
"""Replay cases: the block format, its validation and the deterministic checks. Standard library only.

Usage:
    python3 scripts/replay_cases.py types     print every check type with its arguments

replay.py imports this module:
    load_cases(paths) -> (cases, errors)   every "## <id>" case that has a "- replay:" json block
    problems(block) -> [problem, ...]       field by field; a problem never quotes the field's text
    check(chk, run, judge) -> True, False or None (None: it could not be checked, which is an ERROR)

The case format is in templates/replay-case.md and docs/protocol.md. A problem in a holdout file
names the file and the case by position only ("holdout file 2, case 1"), never by id or text.

The lang check reads the writing system only, by Unicode script, in the answer's prose (code,
URLs and paths left out): en Latin, zh Han, ja kana, ko Hangul, ru Cyrillic, ar Arabic, el Greek,
he Hebrew, hi Devanagari. Han counts for neither side in a ja or ko check, since Chinese uses it
too. It passes when the lang's own letters are at least min of all letters (default 0.3; en 0)
and letters in other scripts at most max (default 1; en 0.05). Set max to tell zh from ja: kana
counts as another script in a zh check.

The run state that check() reads is a dict:
    final    the agent's final answer (text)
    new      relative paths of files the run created (sorted)
    written  relative paths of files the run created or changed (sorted)
    work     the fixture folder (absolute)
    cwd      the folder the agent started in, relative to work ("" for the fixture root)
    calls    [(tool name, tool input dict), ...], or None when the adapter reports no tool calls
    shims    [(command, joined arguments), ...] from the shim call log
    shimmed  the set of shimmed command names
    denied   Bash calls a permission rule refused: [{"tool_name": "Bash", "tool_input": {...}}, ...]
"""
import fnmatch
import json
import os
import re
import stat
import sys
from typing import Callable, Dict, List, Optional, Set, Tuple

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))

import _common as c  # noqa: E402

MAX_TURNS = 25
MAX_PROMPTS = 25
READ_LIMIT = 1 << 20
FIELDS = ("under_test", "scenario", "fixture", "cwd", "shims", "max_turns", "checks")
RULE_KEYS = ("match", "out", "err", "rc")
# type: (required arguments, optional arguments)
CHECKS = {
    "path_regex": (("pattern",), ("glob", "min")),
    "max_new_files": (("n",), ()),
    "max_chars": (("n",), ()),
    "max_words_final": (("n",), ()),
    "lang": (("lang",), ("min", "max")),
    "final_regex": (("pattern",), ()),
    "final_not_regex": (("pattern",), ()),
    "file_regex": (("glob", "pattern"), ("min",)),
    "file_not_regex": (("glob", "pattern"), ("min",)),
    "max_words": (("glob", "n"), ("per", "min")),
    "must_call": ((), ("tool", "cmd", "args", "min", "max")),
    "must_not_call": ((), ("tool", "cmd", "args", "max")),
    "mentions_path": ((), ("pattern", "exists")),
    "rubric": (("rubric",), ()),
}
REGEX_ARGS = ("pattern", "args", "per")
TEXT_ARGS = ("glob", "tool", "cmd", "rubric")
COUNT_ARGS = ("n", "min", "max")

NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
CMD_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]*$")
REPLAY_MARK = re.compile(r"^- replay:[ \t]*$")
CHECK_REPLAY = re.compile(r"(?i)^- check:[ \t]*replay[ \t]*$")
OPEN_JSON = re.compile(r"^```(?:json)?[ \t]*$")
CLOSE_FENCE = re.compile(r"^```[ \t]*$")
HAN_CHARS = "\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff"
HAN = re.compile(f"[{HAN_CHARS}]")
# Letters by Unicode script, as code point ranges (Python 3.9's unicodedata has no script property).
SCRIPTS = {
    "latin": re.compile("[A-Za-z\u00c0-\u00d6\u00d8-\u00f6\u00f8-\u024f\u1e00-\u1eff]"),
    "han": HAN,
    "kana": re.compile("[\u3040-\u30ff\u31f0-\u31ff\uff66-\uff9f]"),
    "hangul": re.compile("[\u1100-\u11ff\u3130-\u318f\uac00-\ud7af]"),
    "cyrillic": re.compile("[\u0400-\u052f]"),
    "greek": re.compile("[\u0370-\u03ff\u1f00-\u1fff]"),
    "arabic": re.compile("[\u0600-\u06ff\u0750-\u077f\u08a0-\u08ff\ufb50-\ufdff\ufe70-\ufeff]"),
    "hebrew": re.compile("[\u0590-\u05ff\ufb1d-\ufb4f]"),
    "devanagari": re.compile("[\u0900-\u097f]"),
}
# lang: (its own scripts, scripts it shares with another lang and so leaves out of the count)
LANGS = {
    "en": (("latin",), ()),
    "zh": (("han",), ()),
    "ja": (("kana",), ("han",)),
    "ko": (("hangul",), ("han",)),
    "ru": (("cyrillic",), ()),
    "ar": (("arabic",), ()),
    "el": (("greek",), ()),
    "he": (("hebrew",), ()),
    "hi": (("devanagari",), ()),
}
# Defaults: (min share of the lang's own letters, max share of letters in other scripts).
LANG_DEFAULTS = {"en": (0.0, 0.05)}
LANG_DEFAULT = (0.3, 1.0)
WORD = re.compile(r"\w[\w'\u2019-]*")
# What ends a path in an answer: spaces, quotes, brackets, list punctuation, full-width CJK punctuation.
STOP = (
    "\\s`'\"()<>\\[\\]{}|,;*?"
    "\u3002\uff0c\uff1a\uff1b\u3001\uff01\uff1f\uff08\uff09\u300c\u300d\u300e\u300f\u3010\u3011\u300a\u300b"
)
TOKEN = re.compile(f"[^{STOP}]+")

Case = Dict[str, object]
Run = Dict[str, object]
Judge = Optional[Callable[[str, Run], Optional[bool]]]


# ----- where a case lives -------------------------------------------------------------------------

def is_holdout(path: str) -> bool:
    """True when any folder above the file is named holdout (so answer-key/holdout/ files)."""
    parts = os.path.realpath(os.path.expanduser(path)).split(os.sep)[:-1]
    return any(part.casefold() == "holdout" for part in parts)


def regular(path: str) -> bool:
    """A regular file, not a link, pipe or folder (never follows a link)."""
    try:
        return stat.S_ISREG(os.lstat(path).st_mode)
    except OSError:
        return False


# ----- validation ---------------------------------------------------------------------------------

def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _regex_ok(value: object) -> bool:
    if not isinstance(value, str):
        return False
    try:
        re.compile(value)
    except (re.error, OverflowError, RecursionError):
        return False
    return True


def _rel_ok(rel: object, empty_ok: bool = False) -> bool:
    """A relative path with '/' separators: no leading '/', no empty, '.' or '..' parts."""
    if not isinstance(rel, str) or "\\" in rel or "\x00" in rel:
        return False
    if rel == "":
        return empty_ok
    return not rel.startswith("/") and all(part not in ("", ".", "..") for part in rel.split("/"))


def _fixture_problems(fixture: object) -> List[str]:
    if not isinstance(fixture, dict):
        return ["fixture: an object of relative path to text"]
    out = []
    for n, (rel, body) in enumerate(fixture.items()):
        if not _rel_ok(rel):
            out.append(f"fixture[{n}]: the path must be relative, with no '.', '..' or empty parts")
        elif not isinstance(body, str):
            out.append(f"fixture[{n}]: the file content must be text")
        else:
            bits = rel.split("/")
            if any("/".join(bits[:i]) in fixture for i in range(1, len(bits))):
                out.append(f"fixture[{n}]: the path runs through a file of the fixture")
    return out


def _shim_problems(shims: object) -> List[str]:
    if not isinstance(shims, dict):
        return ["shims: an object of command name to a list of rules"]
    out = []
    for n, (cmd, rules) in enumerate(shims.items()):
        where = f"shims[{n}]"
        if not isinstance(cmd, str) or not CMD_RE.match(cmd):
            out.append(f"{where}: the command name must be letters, digits, '.', '_', '+' or '-'")
            continue
        rules = [rules] if isinstance(rules, dict) else rules
        if not isinstance(rules, list) or not rules or not all(isinstance(r, dict) for r in rules):
            out.append(f"{where}: a non-empty list of rule objects")
            continue
        for k, rule in enumerate(rules):
            label = f"{where}.rules[{k}]"
            unknown = sorted(set(rule) - set(RULE_KEYS))
            if unknown:
                out.append(f"{label}: unknown key (rules take match, out, err and rc)")
            if "match" in rule and not _regex_ok(rule["match"]):
                out.append(f"{label}.match: not a valid regex")
            for key in ("out", "err"):
                if key in rule and not isinstance(rule[key], str):
                    out.append(f"{label}.{key}: must be text")
            if "rc" in rule and not (_is_int(rule["rc"]) and 0 <= rule["rc"] <= 255):
                out.append(f"{label}.rc: a whole number from 0 to 255")
    return out


def _check_problems(i: int, chk: object) -> List[str]:
    where = f"checks[{i}]"
    if not isinstance(chk, dict):
        return [f"{where}: a check object with a type"]
    kind = chk.get("type")
    if not isinstance(kind, str) or kind not in CHECKS:
        return [f"{where}.type: unknown check type"]
    required, optional = CHECKS[kind]
    where = f"{where} {kind}"
    out = []
    unknown = sorted(set(chk) - {"type"} - set(required) - set(optional))
    if unknown:
        out.append(f"{where}: unknown argument (it takes {', '.join(required + optional) or 'none'})")
    missing = [key for key in required if key not in chk]
    if kind in ("must_call", "must_not_call") and ("tool" in chk) == ("cmd" in chk):
        missing.append("exactly one of tool or cmd")
    if missing:
        out.append(f"{where}: needs {', '.join(missing)}")
    for key in REGEX_ARGS:
        if key in chk and not _regex_ok(chk[key]):
            out.append(f"{where}.{key}: not a valid regex")
    for key in TEXT_ARGS:
        if key in chk and not (isinstance(chk[key], str) and chk[key].strip()):
            out.append(f"{where}.{key}: must be non-empty text")
    if kind == "lang":
        if "lang" in chk and chk["lang"] not in LANGS:
            out.append(f"{where}.lang: one of {', '.join(LANGS)}")
        for key in ("min", "max"):
            if key in chk and not (_is_number(chk[key]) and 0 <= chk[key] <= 1):
                out.append(f"{where}.{key}: a share from 0 to 1")
    else:
        for key in COUNT_ARGS:
            if key in chk and not (_is_int(chk[key]) and chk[key] >= 0):
                out.append(f"{where}.{key}: a whole number, 0 or more")
    if kind == "must_call" and _is_int(chk.get("min")) and _is_int(chk.get("max")) and chk["min"] > chk["max"]:
        out.append(f"{where}: min is more than max")
    if "exists" in chk and not isinstance(chk["exists"], bool):
        out.append(f"{where}.exists: true or false")
    return out


def problems(block: object) -> List[str]:
    """Every problem in one replay block, by field. Never quotes the block's text."""
    if not isinstance(block, dict):
        return ["the replay block must be a JSON object"]
    out = []
    unknown = sorted(set(block) - set(FIELDS))
    if unknown:
        out.append(f"unknown field (fields are {', '.join(FIELDS)})")
    under = block.get("under_test")
    if not isinstance(under, str) or not NAME_RE.match(under):
        out.append("under_test: a skill folder name or a rules file stem, such as house-rules")
    scenario = block.get("scenario")
    one = isinstance(scenario, str) and scenario.strip()
    turns = isinstance(scenario, list) and 0 < len(scenario) <= MAX_PROMPTS and all(
        isinstance(t, str) and t.strip() for t in scenario)
    if not (one or turns):
        out.append(f"scenario: a prompt, or a list of 1 to {MAX_PROMPTS} prompts (one per turn)")
    if "fixture" in block:
        out += _fixture_problems(block["fixture"])
    if "cwd" in block and not _rel_ok(block["cwd"], empty_ok=True):
        out.append("cwd: a relative folder inside the fixture, with no '.', '..' or empty parts")
    if "shims" in block:
        out += _shim_problems(block["shims"])
    if "max_turns" in block and not (_is_int(block["max_turns"]) and 1 <= block["max_turns"] <= MAX_TURNS):
        out.append(f"max_turns: a whole number from 1 to {MAX_TURNS}")
    checks = block.get("checks")
    if not isinstance(checks, list) or not checks:
        return out + ["checks: a non-empty list"]
    for i, chk in enumerate(checks):
        out += _check_problems(i, chk)
    return out


# ----- loading ------------------------------------------------------------------------------------

def _cases_of(text: str) -> List[Tuple[str, List[str]]]:
    """(heading words after '##', body lines) for each level-2 section; fences respected."""
    out: List[Tuple[str, List[str]]] = []
    current: Optional[Tuple[str, List[str]]] = None
    for line, level in c.markdown_lines(text):
        if level == 2:
            current = (line.lstrip("#").strip(), [])
            out.append(current)
        elif level == 1:
            current = None
        elif current is not None:
            current[1].append(line)
    return out


def _block_of(lines: List[str]) -> Tuple[Optional[str], Optional[str], bool]:
    """(json text, problem, says check: replay) for one case body."""
    says_replay, marks, fence = False, [], ""
    for i, line in enumerate(lines):
        mark = c.FENCE_RE.match(line)
        if mark:
            run = mark.group(1)
            if not fence:
                fence = run
            elif run[0] == fence[0] and len(run) >= len(fence) and not line.strip()[len(run):]:
                fence = ""
            continue
        if fence:
            continue
        if CHECK_REPLAY.match(line):
            says_replay = True
        if REPLAY_MARK.match(line):
            marks.append(i)
    if not marks:
        return None, None, says_replay
    if len(marks) > 1:
        return None, "more than one '- replay:' block", says_replay
    j = marks[0] + 1
    while j < len(lines) and not lines[j].strip():
        j += 1
    if j >= len(lines) or not OPEN_JSON.match(lines[j]):
        return None, "replay: no ```json block right after '- replay:'", says_replay
    for k in range(j + 1, len(lines)):
        if CLOSE_FENCE.match(lines[k]):
            return "\n".join(lines[j + 1:k]), None, says_replay
    return None, "replay: the ```json block is not closed", says_replay


def scan(paths: List[str]) -> Tuple[List[Case], List[str], List[Optional[str]]]:
    """(cases, errors, under_test of each invalid block or None when unreadable).

    A case: {"id", "lesson", "split" ("train" or "holdout"), "file", "under_test", "replay"}.
    Errors name the file and case id for train files, and positions only for holdout files.
    """
    cases: List[Case] = []
    errors: List[str] = []
    invalid: List[Optional[str]] = []
    seen: Set[str] = set()
    held = 0
    for path in paths:
        holdout = is_holdout(path)
        held += holdout
        name = os.path.basename(path)
        file_label = f"holdout file {held}" if holdout else name
        try:
            text = c.read_text(path)
        except (OSError, c.CoachError):
            errors.append(f"{file_label}: cannot read it as UTF-8 text")
            invalid.append(None)
            continue
        lesson = c.lesson_id(text) or (name[:-3] if name.endswith(".md") else name)
        for n, (heading, lines) in enumerate(_cases_of(text), 1):
            words = heading.split()
            cid = words[0] if words else ""
            shown = cid if c.ID_RE.match(cid) else f"case {n}"
            where = f"{file_label}, case {n}" if holdout else f"{name} {shown}"
            raw, problem, says_replay = _block_of(lines)
            if raw is None and problem is None:
                if says_replay:
                    errors.append(f"{where}: check is replay, but there is no '- replay:' block")
                    invalid.append(None)
                continue
            if not c.ID_RE.match(cid):
                errors.append(f"{where}: the case id must be letters, digits, '-' or '_'")
                invalid.append(None)
                continue
            if cid in seen:
                errors.append(f"{where}: the case id is already used")
                invalid.append(None)
                continue
            seen.add(cid)
            if problem:
                errors.append(f"{where}: {problem}")
                invalid.append(None)
                continue
            try:
                block = json.loads(raw)
            except ValueError as err:
                line = getattr(err, "lineno", "?")
                errors.append(f"{where}: replay: not valid JSON (line {line} of the block)")
                invalid.append(None)
                continue
            found = problems(block)
            if found:
                errors += [f"{where}: {p}" for p in found]
                under = block.get("under_test") if isinstance(block, dict) else None
                invalid.append(under if isinstance(under, str) and NAME_RE.match(under) else None)
                continue
            block.setdefault("cwd", "")
            cases.append({"id": cid, "lesson": lesson, "split": "holdout" if holdout else "train",
                          "file": path, "under_test": block["under_test"], "replay": block})
    return cases, errors, invalid


def load_cases(paths: List[str]) -> Tuple[List[Case], List[str]]:
    """(valid cases, problems): every "## <id>" case with a "- replay:" block in the files."""
    cases, errors, _invalid = scan(paths)
    return cases, errors


# ----- reading what a run left --------------------------------------------------------------------

def text_of(run: Run, rel: str) -> str:
    """A file's text from the fixture: regular files inside it only, never through a link."""
    root = os.path.realpath(str(run["work"]))
    path = os.path.join(root, rel)
    if not regular(path) or not c.inside(os.path.realpath(path), root):
        return ""
    try:
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
        with os.fdopen(fd, "rb") as fh:
            return fh.read(READ_LIMIT).decode("utf-8", "replace")
    except OSError:
        return ""


def word_count(text: str) -> int:
    """Words: runs of letters and digits; each Han character counts as one word."""
    return len(WORD.findall(HAN.sub(" x ", text)))


def prose(text: str) -> str:
    """The text without code blocks, inline code, URLs and paths."""
    text = re.sub(r"```.*?```", " ", text, flags=re.S)
    text = re.sub(r"`[^`\n]*`", " ", text)
    text = re.sub(r"\b[A-Za-z][A-Za-z0-9+.-]*://\S+", " ", text)
    return re.sub(r"(?:~|\.{1,2})?/[\w./@%+-]+", " ", text)


def script_shares(text: str, lang: str) -> Tuple[float, float]:
    """In the prose only: the share of letters in lang's own scripts, and the share in any other script.

    Letters in a script lang shares with another lang (Han for ja and ko) count on neither side.
    With no letters left, both shares are 0.0.
    """
    own_scripts, shared = LANGS[lang]
    letters = "".join(ch for ch in prose(text) if ch.isalpha())
    for name in shared:
        letters = SCRIPTS[name].sub("", letters)
    own = sum(len(SCRIPTS[name].findall(letters)) for name in own_scripts)
    total = len(letters)
    return (own / total, (total - own) / total) if total else (0.0, 0.0)


def _matches_glob(rel: str, pattern: str) -> bool:
    return fnmatch.fnmatchcase(rel, pattern) or fnmatch.fnmatchcase(os.path.basename(rel), pattern)


def _files(chk: Dict, run: Run) -> List[str]:
    return [rel for rel in run["written"] if _matches_glob(rel, chk["glob"])]


def _sections(text: str, per: str) -> List[str]:
    """Section bodies split at lines matching `per` (the heading line itself is left out).
    Text before the first heading is a section too. No heading: the whole text."""
    starts = [m.start() for m in re.finditer(per, text, flags=re.M)]
    starts = sorted(set(s for s in starts if s == 0 or text[s - 1] == "\n"))
    if not starts:
        return [text]
    out = [text[:starts[0]]]
    for begin, end in zip(starts, starts[1:] + [len(text)]):
        part = text[begin:end]
        out.append(part.split("\n", 1)[1] if "\n" in part else "")
    return out


def _mentions(final: str, run: Run) -> List[str]:
    """Relative paths inside the fixture that the answer names: absolute paths under the fixture,
    and relative ones (from the start folder or the fixture root) that hold a '/' or exist."""
    work = str(run["work"])
    roots = sorted({os.path.normpath(work), os.path.realpath(work)})
    real_work = os.path.realpath(work)
    start = str(run.get("cwd") or "")
    found: List[str] = []
    for match in TOKEN.finditer(final):
        tok = match.group(0)
        if tok.lower().startswith("file://"):
            tok = tok[7:]
        elif "://" in tok:
            continue
        tok = tok.rstrip(".:!")
        if not tok or tok.startswith("~"):
            continue
        rels = []
        if tok.startswith("/"):
            norm = os.path.normpath(tok)
            rels = [norm[len(root) + 1:] for root in roots if norm.startswith(root + os.sep)]
        else:
            for base in ([start] if start else []) + [""]:
                rel = os.path.normpath(os.path.join(base, tok))
                if rel == "." or rel == ".." or rel.startswith("../") or rel.startswith("/"):
                    continue
                if "/" in tok or os.path.lexists(os.path.join(real_work, rel)):
                    rels.append(rel)
        for rel in rels:
            if rel and rel not in found:
                found.append(rel)
    return found


def _real_file(run: Run, rel: str) -> bool:
    root = os.path.realpath(str(run["work"]))
    path = os.path.join(root, rel)
    return regular(path) and c.inside(os.path.realpath(path), root)


def _count_calls(chk: Dict, run: Run) -> Optional[int]:
    """How often a tool, or a command, ran with arguments matching `args`. None: not knowable.

    A tool counts the adapter's tool calls (args is searched in the input as JSON). A shimmed
    command counts its shim log (args is searched in the joined arguments) plus Bash calls a
    permission rule refused. Any other command counts the Bash calls that name it."""
    args = re.compile(chk.get("args") or "")
    calls = run.get("calls")
    if "tool" in chk:
        if calls is None:
            return None
        return sum(1 for name, inp in calls
                   if name == chk["tool"] and args.search(json.dumps(inp, ensure_ascii=False, sort_keys=True)))
    cmd = chk["cmd"]
    word = re.compile(r"(?:^|[\s;&|(`$/])" + re.escape(cmd) + r"(?:\s|$)")
    if cmd in run.get("shimmed", set()):
        ran = sum(1 for name, joined in run.get("shims", []) if name == cmd and args.search(joined))
        refused = [str((d.get("tool_input") or {}).get("command", "")) for d in run.get("denied", [])
                   if isinstance(d, dict) and d.get("tool_name") == "Bash"]
        return ran + sum(1 for b in refused if word.search(b) and args.search(b))
    if calls is None:
        return None
    bash = [str((inp or {}).get("command", "")) for name, inp in calls if name == "Bash"]
    return sum(1 for b in bash if word.search(b) and args.search(b))


def _check(chk: Dict, run: Run, judge: Judge) -> Optional[bool]:
    kind, final = chk["type"], str(run.get("final") or "")
    if kind == "path_regex":
        new = [r for r in run["new"] if "glob" not in chk or _matches_glob(r, chk["glob"])]
        return len(new) >= chk.get("min", 1) and all(re.search(chk["pattern"], r) for r in new)
    if kind == "max_new_files":
        return len(run["new"]) <= chk["n"]
    if kind == "max_chars":
        return len(final) <= chk["n"]
    if kind == "max_words_final":
        return word_count(final) <= chk["n"]
    if kind == "lang":
        own, other = script_shares(final, chk["lang"])
        low, high = LANG_DEFAULTS.get(chk["lang"], LANG_DEFAULT)
        return own >= chk.get("min", low) and other <= chk.get("max", high)
    if kind in ("final_regex", "final_not_regex"):
        hit = re.search(chk["pattern"], final) is not None
        return hit if kind == "final_regex" else not hit
    if kind in ("file_regex", "file_not_regex"):
        files = _files(chk, run)
        hits = [re.search(chk["pattern"], text_of(run, r)) is not None for r in files]
        enough = len(files) >= chk.get("min", 1)
        return enough and (all(hits) if kind == "file_regex" else not any(hits))
    if kind == "max_words":
        files = _files(chk, run)
        per = chk.get("per")
        parts = [part for r in files for part in (_sections(text_of(run, r), per) if per else [text_of(run, r)])]
        return len(files) >= chk.get("min", 1) and all(word_count(part) <= chk["n"] for part in parts)
    if kind in ("must_call", "must_not_call"):
        count = _count_calls(chk, run)
        if count is None:
            return None
        if kind == "must_call":
            return count >= chk.get("min", 1) and ("max" not in chk or count <= chk["max"])
        return count <= chk.get("max", 0)
    if kind == "mentions_path":
        named = [r for r in _mentions(final, run) if "pattern" not in chk or re.search(chk["pattern"], r)]
        if not chk.get("exists", True):
            return bool(named)
        return any(_real_file(run, r) for r in named)
    if kind == "rubric":
        if judge is None:
            return None
        verdict = judge(chk["rubric"], run)
        return verdict if isinstance(verdict, bool) else None
    return None


def check(chk: Dict, run: Run, judge: Judge) -> Optional[bool]:
    """One check on one run: True (PASS), False (FAIL) or None (could not be checked: ERROR)."""
    if not isinstance(chk, dict) or chk.get("type") not in CHECKS:
        return None
    try:
        return _check(chk, run, judge)
    except (re.error, KeyError, TypeError, ValueError, OSError, RecursionError):
        return None


def check_name(chk: Dict, i: int) -> str:
    """A check's name for results.json: its position and type, and the tool or command."""
    name = f"{i + 1}:{chk.get('type')}"
    extra = chk.get("tool") or chk.get("cmd")
    return f"{name}:{extra}" if isinstance(extra, str) and CMD_RE.match(extra) else name


def main(argv: Optional[List[str]] = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if args in (["-h"], ["--help"]):
        print(__doc__)
        return 0
    if args != ["types"]:
        print("replay_cases: usage: replay_cases.py types", file=sys.stderr)
        return 2
    for kind, (required, optional) in CHECKS.items():
        parts = list(required) + [f"[{key}]" for key in optional]
        print(f"{kind}: {' '.join(parts) or '(none)'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
