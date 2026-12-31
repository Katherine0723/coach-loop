#!/usr/bin/env python3
"""Point the coach at your own session logs: count the turns you typed that look like corrections.

Usage:
    find_corrections.py [--since 7d|YYYY-MM-DD] [--agent auto|claude|codex] [--logs PATH ...]
                        [--home DIR] [--words FILE] [--show-text] [--json] [--limit N]
                        [--count KIND|total]

It only reads; it writes no file. Where it reads (your HOME, not the user database, so a sandbox
HOME reads the sandbox):
  claude  $CLAUDE_CONFIG_DIR/projects/*/*.jsonl when that variable is set, else
          ~/.claude/projects/*/*.jsonl. A turn is a line of type "user" whose message content is a
          string or text blocks. Tool results, slash commands, text the agent injected and subagent
          turns are left out. IDE context at the front of a text block (<ide_opened_file>,
          <ide_selection> and any other <ide_...> block) is cut off and the words after it stay.
  codex   $CODEX_HOME/sessions/**/*.jsonl, else ~/.codex/sessions/**/*.jsonl, best effort: any line
          whose role is "user", at the top or under "payload", with text content.
  --logs  these files, or folders searched for .jsonl, in place of the default places. --agent
          then says which line formats count.
--agent auto (the default) reads every default place that exists. Before it reads, it prints on
stderr how many log files it will read and under which folders.

Only the projects config transcripts lists are read (an allow list of folders, ~ for HOME, globs
allowed, "*" for all): a log counts for the folder its session started in, the first cwd a line
names, else its Claude Code project folder name (an exact match with a glob-free listed folder), and a
log outside the list is never read (the count of them goes to stderr). The list starts empty,
which reads nothing: the counts are missing until the owner names the projects.

Only turns you typed count. Each turn is typed, pasted, long or agent:
  agent   a headless or SDK session (Claude's entrypoint "sdk-..."), a turn that opens with a
          bracketed sender tag ("[build-bot] ..."), "Message from ...", or a prefix listed in
          <improve home>/ignore-prefixes.txt (one per line, case ignored)
  pasted  a forwarded or quoted message (a forward or reply header, or mostly "> " lines)
  long    over 600 characters: possibly pasted
Turns of the last three kinds are never counted: the tally names how many matched.

The skip list stays closed: each id in <improve home>/skip-sessions.txt (the improve home is
--home, then env IMPROVE_HOME, then ./improve; no file means no ids), each holdout.read session in
the guard log (config guard_log), and each "project:<glob>" line there, which skips every log in a
folder whose name matches (a client project, for example). A file named after a listed id, or kept
in a folder named after one, is never opened, and a file with a line that carries a listed id gives
no hits. The improve home itself is never searched.

A turn is a hit when it matches a phrase of a signal kind. The phrases are the lines
"kind<TAB>phrase" of <improve home>/correction-phrases.tsv (init.py copies it there), or of the
kit's templates/correction-phrases.tsv when the home has none, plus those of --words FILE (blank
lines and # comments are skipped). Case is ignored and phrases match whole words, except in
scripts written without spaces. The same request typed 2 or more times in one session is also a
hit, of kind unfinished.

--since keeps turns dated on or after a day: Nd (N days before today; 7d by default) or YYYY-MM-DD.

Output: the count per kind and the total, then what was not counted. With --show-text, first one
line per hit, oldest first (date, short session id, kind, the first 100 characters of the turn on
one line); --limit N prints only the newest N of them. --json prints a list of objects (date,
session, kind, from, file, and text only with --show-text). --count KIND prints the number of hits
of that kind (or of all kinds, with total) and nothing else, for a measure's command. A hit is a
lead, not yet a correction: read the turns around it, and write paraphrases, never quotes.

A count that could not be taken is missing, never 0: when no log file is found, or the files hold
no turn you typed dated on or after --since in a format it knows, it prints why on stderr and exits
1, with nothing on stdout (--json: []).

Exit codes: 0 ok (no hits is ok too), 1 the counts are missing, 2 usage error.
"""
import sys

sys.dont_write_bytecode = True  # before any other import: it writes no cache file either

import argparse  # noqa: E402
import datetime  # noqa: E402
import fnmatch  # noqa: E402
import json  # noqa: E402
import os  # noqa: E402
import re  # noqa: E402
from typing import Dict, List, Optional, Pattern, Set, Tuple  # noqa: E402

SCRIPT_DIR = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, SCRIPT_DIR)

import _common as c  # noqa: E402

SCRIPT = "find_corrections.py"
KINDS = ("clarity", "duplicates", "language", "leftovers", "length", "look", "placement", "routing",
         "scope", "unfinished")
PHRASES_FILE = "correction-phrases.tsv"  # kind<TAB>phrase lines, in the improve home or the kit
KIT_PHRASES = os.path.join(os.path.dirname(SCRIPT_DIR), "templates", PHRASES_FILE)
AGENTS = ("auto", "claude", "codex")
IGNORE_FILE = "ignore-prefixes.txt"  # turns that start with one of these are an agent's, not yours
PROJECT_SKIP = "project:"            # a skip-sessions.txt line that skips a whole project's folder
LONG_CHARS = 600                     # a longer turn is possibly pasted, so it never counts
ORIGINS = ("typed", "pasted", "long", "agent")
# A sender tag such as [build-bot status]; not a checkbox, an [Image #1] placeholder or a [text](link).
AGENT_LEAD = re.compile(r"^(?:\[(?![xX ]\])(?!Image #\d+\])[^\]\n]*[A-Za-z][^\]\n]*\](?!\()|Message from\b)", re.I)
FORWARD = re.compile(r"(?im)^(?:-{2,}\s*(?:forwarded|original) message|begin forwarded message|"
                     r"from:[^\n]+\n(?:[^\n]*\n){0,3}?(?:sent|date|subject|to):)")
DEFAULT_SINCE = "7d"
TEXT_CHARS = 100
SHORT_ID = 8
MIN_REPEAT_CHARS = 12  # shorter repeats ("ok", "yes please") are replies, not requests
SKIP_FILE = "skip-sessions.txt"
LOG_SUFFIX = ".jsonl"
SINCE_DAYS = re.compile(r"^(\d{1,5})d$")
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
UUID_TAIL = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)
SLASH_COMMAND = re.compile(r"^/[A-Za-z][\w:.-]*(?:\s|$)")
INJECTED = re.compile(r"^(?:<[A-Za-z][\w-]*[\s>]|\[Request interrupted|# AGENTS\.md instructions)")
REMINDER = re.compile(r"<system-reminder>.*?</system-reminder>", re.S)
IDE_LEAD = re.compile(r"\s*<(ide_[\w-]*)\b[^>]*?(?:/>|>.*?</\1\s*>)", re.S)  # editor context, not typed
QUOTES = str.maketrans({"\u2018": "'", "\u2019": "'"})
# Scripts written without spaces between words: Thai, Lao, Myanmar, Khmer, kana, CJK.
SPACELESS = ((0x0E00, 0x0EFF), (0x1000, 0x109F), (0x1780, 0x17FF), (0x3040, 0x30FF),
             (0x3400, 0x4DBF), (0x4E00, 0x9FFF), (0xF900, 0xFAFF), (0x20000, 0x2FFFF))
TOOL_BLOCKS = ("tool_result", "function_call_output")


class Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:  # type: ignore[override]
        self.print_usage(sys.stderr)
        raise SystemExit(c.fail(SCRIPT, message))


def positive(raw: str) -> int:
    if not raw.isdigit() or int(raw) < 1:
        raise argparse.ArgumentTypeError("--limit wants a whole number of 1 or more")
    return int(raw)


def parse_args(argv: Optional[List[str]]) -> argparse.Namespace:
    p = Parser(prog=SCRIPT, allow_abbrev=False,
               description="List the user turns in your session logs that look like corrections. Reads only.")
    p.add_argument("--since", default=DEFAULT_SINCE, help="Nd or YYYY-MM-DD (default 7d)")
    p.add_argument("--agent", choices=AGENTS, default="auto")
    p.add_argument("--logs", nargs="+", metavar="PATH", help="log files or folders instead of the default places")
    p.add_argument("--home", help="the improve home, for its skip list")
    p.add_argument("--words", metavar="FILE", help="more phrases, one kind<TAB>phrase per line")
    p.add_argument("--show-text", action="store_true", help="also show the start of each matching turn")
    p.add_argument("--json", action="store_true", help="print a JSON list of hits")
    p.add_argument("--limit", type=positive, metavar="N", help="print only the newest N hits")
    p.add_argument("--count", metavar="KIND", choices=KINDS + ("total",),
                   help="print only the number of hits of KIND (or total), for a measure")
    return p.parse_args(argv)


# ----- inputs -------------------------------------------------------------------------------------

def read_lines(path: str, what: str) -> List[str]:
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return fh.read().splitlines()
    except OSError as err:
        raise c.CoachError(f"cannot read {what}: {c.os_error_text(err)}") from None


def since_date(raw: str) -> str:
    days = SINCE_DAYS.match(raw)
    if days:
        return (c.today() - datetime.timedelta(days=int(days.group(1)))).isoformat()
    if DATE.match(raw):
        try:
            return datetime.date.fromisoformat(raw).isoformat()
        except ValueError:
            pass
    raise c.CoachError("--since wants Nd (such as 7d) or a date YYYY-MM-DD")


def read_phrases(path: str, what: str) -> List[Tuple[str, str]]:
    found = []
    for number, line in enumerate(read_lines(path, what), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        kind, tab, phrase = line.partition("\t")
        kind, phrase = kind.strip().lower(), phrase.strip()
        if not tab or kind not in KINDS or not phrase:
            raise c.CoachError(f"{what} line {number}: want kind<TAB>phrase, the kind one of {', '.join(KINDS)}")
        found.append((kind, phrase))
    return found


def phrase_lists(improve: str, words: Optional[str]) -> List[Tuple[str, str]]:
    """The home's correction-phrases.tsv, else the kit's, then the --words file."""
    own = os.path.join(improve, PHRASES_FILE)
    base = own if os.path.isfile(own) else KIT_PHRASES
    found = read_phrases(base, base)
    return found + (read_phrases(words, f"--words {words}") if words else [])


def skip_ids(home: str) -> Set[str]:
    """Ids from skip-sessions.txt and from the guard log's holdout.read rows, casefolded, and
    each project glob as "project:<glob>"."""
    ids = set()
    path = os.path.join(home, SKIP_FILE)
    if os.path.isfile(path):
        for line in read_lines(path, SKIP_FILE):
            if line.strip() and not line.lstrip().startswith("#"):
                ids.add(line.strip().casefold())
    log = c.real(c.load_config(home)["guard_log"].replace("{home}", home))
    if os.path.isfile(log):
        for row in read_lines(log, "the guard log"):
            cols = row.split("\t")
            if len(cols) >= 5 and cols[1].strip() == "holdout.read" and cols[4].strip():
                ids.add(cols[4].strip().casefold())
    return ids


def walk(top: str, improve: str, unread: Optional[List[str]] = None) -> List[str]:
    """The .jsonl files below top; a folder it cannot list goes in unread."""
    found = []
    for folder, dirs, names in os.walk(top, onerror=lambda err: unread.append(str(err.filename)) if unread is not None else None):
        dirs[:] = sorted(d for d in dirs if not c.inside(os.path.join(folder, d), improve))
        found += [os.path.join(folder, n) for n in sorted(names) if n.endswith(LOG_SUFFIX)]
    return found


def your_home() -> str:
    """Env HOME when it is an absolute path, else the user database's home."""
    env = os.environ.get("HOME", "")
    return env if os.path.isabs(env) else c.login_home()


def default_roots(agent: str) -> List[Tuple[str, str]]:
    """(agent, folder) for each default place: CLAUDE_CONFIG_DIR and CODEX_HOME when they are set."""
    home = your_home()
    claude = os.environ.get("CLAUDE_CONFIG_DIR", "").strip() or os.path.join(home, ".claude")
    codex = os.environ.get("CODEX_HOME", "").strip() or os.path.join(home, ".codex")
    roots = []
    if agent in ("auto", "claude"):
        roots.append(("claude", os.path.join(os.path.expanduser(claude), "projects")))
    if agent in ("auto", "codex"):
        roots.append(("codex", os.path.join(os.path.expanduser(codex), "sessions")))
    return roots


def shown_path(path: str) -> str:
    home = your_home().rstrip(os.sep)
    return "~" + path[len(home):] if path == home or path.startswith(home + os.sep) else path


def claude_files(top: str, unread: List[str]) -> List[str]:
    """<top>/*/*.jsonl, with every project folder it cannot list in unread (a glob skips them)."""
    try:
        projects = sorted(os.listdir(top))
    except FileNotFoundError:
        return []
    except OSError:
        unread.append(top)
        return []
    found = []
    for name in projects:
        folder = os.path.join(top, name)
        if not os.path.isdir(folder):
            continue
        try:
            found += [os.path.join(folder, n) for n in sorted(os.listdir(folder)) if n.endswith(LOG_SUFFIX)]
        except OSError:
            unread.append(folder)
    return found


def log_files(args: argparse.Namespace, improve: str, unread: List[str]) -> List[Tuple[str, str]]:
    """(file, the place it was found under) for each log to read; folders it cannot list go in unread."""
    files: List[Tuple[str, str]] = []
    if args.logs:
        for raw in args.logs:
            path = c.real(raw)
            if not os.path.exists(path):
                raise c.CoachError(f"--logs: no such file or folder: {raw}")
            if c.inside(path, improve):
                raise c.CoachError(f"--logs: {raw} is inside the improve home, which is never searched")
            files += [(f, path) for f in ([path] if os.path.isfile(path) else walk(path, improve, unread))]
    else:
        for agent, top in default_roots(args.agent):
            if agent == "claude":
                files += [(f, top) for f in claude_files(top, unread)]
            elif os.path.isdir(top):
                files += [(f, top) for f in walk(top, improve, unread)]
    seen: Dict[str, str] = {}
    for f, top in files:
        if not c.inside(f, improve):
            seen.setdefault(f, top)
    return list(seen.items())


def roots_text(args: argparse.Namespace) -> str:
    places = args.logs if args.logs else [top for _agent, top in default_roots(args.agent)]
    return ", ".join(shown_path(c.real(p)) for p in places)


def named_after(path: str, skip: Set[str]) -> bool:
    """True when the file, or a folder it sits in, is named after a skipped session, or a folder
    it sits in matches a project:<glob> line."""
    parts = [p.casefold() for p in path.split(os.sep) if p]
    stem = parts[-1][:-len(LOG_SUFFIX)] if parts[-1].endswith(LOG_SUFFIX) else parts[-1]
    globs = [i[len(PROJECT_SKIP):].strip() for i in skip if i.startswith(PROJECT_SKIP)]
    ids = {i for i in skip if not i.startswith(PROJECT_SKIP)}
    if any(fnmatch.fnmatchcase(p, g) for p in parts[:-1] for g in globs if g):
        return True
    return any(p in ids for p in parts[:-1]) or any(i in stem for i in ids)


def ignore_prefixes(home: str) -> List[str]:
    """The casefolded prefixes of <home>/ignore-prefixes.txt: a turn that starts with one is an
    agent's."""
    path = os.path.join(home, IGNORE_FILE)
    if not os.path.isfile(path):
        return []
    return [line.strip().casefold() for line in read_lines(path, IGNORE_FILE)
            if line.strip() and not line.lstrip().startswith("#")]


def origin(text: str, prefixes: List[str], entrypoint: object) -> str:
    """typed, pasted, long or agent: only typed turns count as the owner's own words."""
    lead = text.lstrip()
    if isinstance(entrypoint, str) and entrypoint.startswith("sdk"):
        return "agent"
    if AGENT_LEAD.match(lead) or any(lead.casefold().startswith(p) for p in prefixes):
        return "agent"
    if FORWARD.search(text) or not unquoted(text).strip():
        return "pasted"
    return "long" if len(text) > LONG_CHARS else "typed"


def unquoted(text: str) -> str:
    """The turn without its "> " quoted lines: what the owner wrote around a quote of the agent."""
    return "\n".join(line for line in text.splitlines() if not line.lstrip().startswith(">"))


# ----- one log line -------------------------------------------------------------------------------

def blocks_text(content: object, types: Tuple[str, ...]) -> Optional[str]:
    """The owner's words in a message, read block by block."""
    if isinstance(content, str):
        return owner_text(content)
    if not isinstance(content, list):
        return None
    parts = []
    for block in content:
        if not isinstance(block, dict):
            continue
        if block.get("type") in TOOL_BLOCKS:
            return None
        text = block.get("text")
        typed = owner_text(text) if block.get("type") in types and isinstance(text, str) else None
        if typed:
            parts.append(typed)
    return "\n".join(parts) if parts else None


def claude_text(obj: Dict) -> Optional[str]:
    if obj.get("type") != "user" or "toolUseResult" in obj:
        return None
    if obj.get("isMeta") or obj.get("isSidechain") or obj.get("isCompactSummary"):
        return None
    message = obj.get("message")
    return blocks_text(message.get("content"), ("text",)) if isinstance(message, dict) else None


def codex_text(obj: Dict) -> Optional[str]:
    for item in (obj, obj.get("payload")):
        if isinstance(item, dict) and item.get("role") == "user":
            return blocks_text(item.get("content"), ("input_text", "text"))
    return None


def owner_text(text: Optional[str]) -> Optional[str]:
    """The text the owner typed, or None for a slash command or injected text. Reminders go
    wherever they sit; IDE blocks go from the front, so the words after them stay."""
    if text is None:
        return None
    text = REMINDER.sub("", text)
    lead = IDE_LEAD.match(text)
    while lead:
        text = text[lead.end():]
        lead = IDE_LEAD.match(text)
    text = text.strip()
    if not text or SLASH_COMMAND.match(text) or INJECTED.match(text):
        return None
    return text


def line_session(obj: Dict, first: bool) -> Optional[str]:
    """The session id a line names: Claude's sessionId, Codex's session_meta id, or the id on an
    old Codex log's first line."""
    payload = obj.get("payload")
    meta = payload.get("id") if obj.get("type") == "session_meta" and isinstance(payload, dict) else None
    head = obj.get("id") if first and "role" not in obj and "type" not in obj else None
    for found in (obj.get("sessionId"), meta, head):
        if isinstance(found, str) and found.strip():
            return found.strip()
    return None


def line_date(obj: Dict, fallback: str) -> str:
    for item in (obj, obj.get("payload")):
        stamp = item.get("timestamp") if isinstance(item, dict) else None
        if isinstance(stamp, str) and DATE.match(stamp[:10]):
            return stamp[:10]
        if isinstance(stamp, (int, float)) and not isinstance(stamp, bool) and stamp > 0:
            seconds = stamp / 1000 if stamp > 1e11 else stamp
            try:
                return datetime.datetime.fromtimestamp(seconds, datetime.timezone.utc).date().isoformat()
            except (OverflowError, OSError, ValueError):
                pass
    return fallback


# ----- one log file -------------------------------------------------------------------------------

def file_date(path: str) -> str:
    stamp = os.stat(path).st_mtime
    return datetime.datetime.fromtimestamp(stamp, datetime.timezone.utc).date().isoformat()


def in_scope(cwd: str, scope: List[str]) -> bool:
    """True when a session's working folder is a folder config transcripts lists, or below one
    ("*" lists every folder). ~ is your HOME, and case is ignored."""
    low = cwd.casefold().rstrip("/")
    for raw in scope:
        glob = (your_home() + raw[1:] if raw.startswith("~") else raw).casefold().rstrip("/")
        if raw == "*" or fnmatch.fnmatchcase(low, glob) or fnmatch.fnmatchcase(low, glob + "/*"):
            return True
    return False


def folder_in_scope(folder: str, scope: List[str]) -> bool:
    """For a log with no working folder on any line: Claude Code names its project folder after the
    path, with every character but letters and digits written as "-", so each listed folder is
    compared in that spelling, as a whole ("*" lists every folder). That spelling cannot tell
    ~/agents/sub from ~/agents-sub, so a folder below a listed one is not admitted this way, and a
    glob entry (~/agents/* would match ~/agents-old) admits no such log at all."""
    for raw in scope:
        if raw == "*":
            return True
        if c.GLOB_CHARS.search(raw):
            continue
        folder_path = your_home() + raw[1:] if raw.startswith("~") else raw
        if folder.casefold() == re.sub(r"[^A-Za-z0-9]", "-", folder_path.rstrip("/")).casefold():
            return True
    return False


def project_skipped(obj: Dict, globs: List[str]) -> bool:
    """True when a line's working folder (Claude's cwd, Codex's session_meta cwd) matches a
    project:<glob> line, by the whole path or by one of its folder names."""
    payload = obj.get("payload")
    cwd = obj.get("cwd") or (payload.get("cwd") if isinstance(payload, dict) else None)
    if not isinstance(cwd, str) or not cwd or not globs:
        return False
    low = cwd.casefold().rstrip("/")
    parts = [p for p in low.split("/") if p]
    return any(fnmatch.fnmatchcase(low, g) or any(fnmatch.fnmatchcase(p, g) for p in parts) for g in globs)


def read_turns(path: str, agent: str, skip: Set[str], stats: Dict[str, int],
               scope: List[str]) -> Optional[List[Dict[str, str]]]:
    """The owner's turns in one log file, or None when a line carries a skipped session id or a
    working folder a project:<glob> line skips, or when the session's working folder (the first
    one a line names, else the log's folder name) is outside config transcripts."""
    globs = [i[len(PROJECT_SKIP):].strip() for i in skip if i.startswith(PROJECT_SKIP)]
    fallback = file_date(path)
    stem = os.path.basename(path)[:-len(LOG_SUFFIX)]
    tail = UUID_TAIL.search(stem)
    session = tail.group(0) if tail else stem
    turns, placed = [], False
    with open(path, encoding="utf-8", errors="replace") as fh:
        for number, line in enumerate(fh, 1):
            if not line.strip():
                continue
            try:
                obj = json.loads(line)
            except ValueError:
                obj = None
            if not isinstance(obj, dict):
                stats["bad"] += 1
                continue
            named = line_session(obj, number == 1)
            if (named and named.casefold() in skip) or project_skipped(obj, globs):
                return None
            payload = obj.get("payload")
            cwd = obj.get("cwd") or (payload.get("cwd") if isinstance(payload, dict) else None)
            if isinstance(cwd, str) and cwd and not placed:
                placed = True
                if not in_scope(cwd, scope):
                    stats["outside"] += 1
                    return None
            session = named or session
            text = claude_text(obj) if agent in ("auto", "claude") else None
            if text is None and agent in ("auto", "codex"):
                text = codex_text(obj)
            if text is not None:
                uuid = obj.get("uuid")
                turns.append({"date": line_date(obj, fallback), "session": session, "text": text,
                              "uuid": uuid if isinstance(uuid, str) else "", "file": path,
                              "entrypoint": obj.get("entrypoint")})
    if not placed and not folder_in_scope(os.path.basename(os.path.dirname(path)), scope):
        stats["outside"] += 1
        return None
    return turns


# ----- matching -----------------------------------------------------------------------------------

def spaceless(ch: str) -> bool:
    return any(low <= ord(ch) <= high for low, high in SPACELESS)


def phrase_pattern(phrase: str) -> str:
    """Whole words where the script has spaces; spaces in the phrase match any whitespace. A phrase
    that starts with ^ matches only at the start of the turn ("^shorter", not "a shorter timeout"),
    after an optional lead word no, nope or nah ("no, shorter")."""
    if phrase.startswith("^"):
        return r"\A\s*(?:(?:no|nope|nah)(?!\w)[\s,.!:;]*)?(?:" + phrase_pattern(phrase[1:].strip()) + ")"
    words = phrase.translate(QUOTES).split()
    first, last = words[0][0], words[-1][-1]
    head = r"(?<!\w)" if re.match(r"\w", first) and not spaceless(first) else ""
    tail = r"(?!\w)" if re.match(r"\w", last) and not spaceless(last) else ""
    return head + r"\s+".join(re.escape(w) for w in words) + tail


def matchers(pairs: List[Tuple[str, str]]) -> Dict[str, Pattern[str]]:
    """One pattern per kind that has phrases; a kind with none is left out, so it never matches."""
    phrases: Dict[str, List[str]] = {}
    for kind, phrase in pairs:
        phrases.setdefault(kind, []).append(phrase)
    return {kind: re.compile("|".join(phrase_pattern(p) for p in found), re.I) for kind, found in phrases.items()}


def request_key(text: str) -> str:
    return " ".join(text.translate(QUOTES).casefold().split()).strip(" .!?,;:")


def find_hits(files: List[Tuple[str, str]], args: argparse.Namespace, skip: Set[str], since: str,
              match: Dict[str, Pattern[str]], prefixes: List[str],
              scope: List[str]) -> Tuple[List[Dict[str, str]], Dict[str, int]]:
    """(hits from turns you typed, stats): stats counts the files read, the typed turns dated in
    the window, the lines that were not JSON objects, the files it could not read, per origin the
    other turns that matched, and under "silent:<place>" each place whose files it read held no
    turn at all in a format it knows."""
    stats = {"bad": 0, "files": 0, "typed": 0, "pasted": 0, "long": 0, "agent": 0, "unreadable": 0, "outside": 0}
    places: Dict[str, List[int]] = {}  # place -> [files read, turns found]
    hits: List[Dict[str, str]] = []
    seen: Set[Tuple[str, str]] = set()
    asked: Dict[Tuple[str, str], int] = {}
    early = (datetime.date.fromisoformat(since) - datetime.timedelta(days=1)).isoformat()
    for path, place in files:
        if named_after(path, skip):
            continue
        try:
            if file_date(path) < early:
                continue
            turns = read_turns(path, args.agent, skip, stats, scope)
        except OSError as err:
            stats["unreadable"] += 1
            print(f"{SCRIPT}: cannot read a log: {c.os_error_text(err)}", file=sys.stderr)
            continue
        if turns is None:  # a skipped session or project
            continue
        stats["files"] += 1
        tally = places.setdefault(place, [0, 0])
        tally[0], tally[1] = tally[0] + 1, tally[1] + len(turns)
        for turn in turns:
            if turn["date"] < since:
                continue
            if turn["uuid"]:
                if (turn["session"], turn["uuid"]) in seen:
                    continue
                seen.add((turn["session"], turn["uuid"]))
            plain = unquoted(turn["text"]).translate(QUOTES)
            kinds = [k for k in KINDS if k in match and match[k].search(plain)]
            source = origin(turn["text"], prefixes, turn.get("entrypoint"))
            if source != "typed":
                stats[source] += bool(kinds)
                continue
            stats["typed"] += 1
            key = (turn["session"], request_key(unquoted(turn["text"])))
            if len(key[1]) >= MIN_REPEAT_CHARS:
                asked[key] = asked.get(key, 0) + 1
                if asked[key] >= 2 and "unfinished" not in kinds:
                    kinds = [k for k in KINDS if k in kinds or k == "unfinished"]
            short = " ".join(turn["text"].split())[:TEXT_CHARS]
            hits += [{"date": turn["date"], "session": turn["session"], "kind": k, "from": source, "text": short,
                      "file": turn["file"]} for k in kinds]
    if stats["bad"]:
        print(f"{SCRIPT}: skipped {stats['bad']} lines that were not JSON objects", file=sys.stderr)
    for place, (read, found) in places.items():
        if read and not found:
            stats["silent:" + place] = read
    return sorted(hits, key=lambda h: h["date"]), stats


# ----- output -------------------------------------------------------------------------------------

def not_counted(stats: Dict[str, int]) -> str:
    parts = [f"{stats[k]} {'from agents' if k == 'agent' else k}" for k in ("pasted", "long", "agent") if stats[k]]
    return "not counted: " + (", ".join(parts) if parts else "none") + " (only turns you typed count)"


def report(hits: List[Dict[str, str]], stats: Dict[str, int], args: argparse.Namespace) -> None:
    if args.count:
        print(len(hits) if args.count == "total" else sum(1 for h in hits if h["kind"] == args.count))
        return
    shown = hits[-args.limit:] if args.limit else hits
    if args.json:
        keys = ("date", "session", "kind", "from", "file") + (("text",) if args.show_text else ())
        print(json.dumps([{k: h[k] for k in keys} for h in shown], ensure_ascii=False, indent=2))
        return
    if args.show_text:
        for hit in shown:
            print(f"{hit['date']}  {hit['session'][:SHORT_ID]:<{SHORT_ID}}  {hit['kind']:<10}  {hit['text']}")
        if len(shown) < len(hits):
            print(f"(the newest {len(shown)} of {len(hits)} hits)")
        if shown:
            print()
    for kind in KINDS:
        print(f"{kind:<10}  {sum(1 for h in hits if h['kind'] == kind)}")
    print(f"{'total':<10}  {len(hits)}")
    print(not_counted(stats))


def missing(args: argparse.Namespace, why: str) -> int:
    print(f"{SCRIPT}: {why}; record the counts as missing, not 0", file=sys.stderr)
    if args.json and not args.count:
        print("[]")
    return 1


def run(args: argparse.Namespace) -> int:
    since = since_date(args.since)
    improve = c.improve_home(args.home)
    match = matchers(phrase_lists(improve, args.words))
    skip = skip_ids(improve)
    scope = c.load_config(improve)["transcripts"]
    if not scope:
        return missing(args, "config.json transcripts lists no project folder, so no session log is read: list "
                             "the folders whose sessions the coach may read, such as \"transcripts\": "
                             "[\"~/agents\", \"~/code/*\"] (\"*\" reads them all)")
    unread: List[str] = []
    files = log_files(args, improve, unread)
    where = roots_text(args)
    if args.count and args.count not in ("total", "unfinished") and args.count not in match:
        return missing(args, f"no phrase for kind {args.count} in the phrase files, so it was never counted")
    if unread:
        return missing(args, f"cannot list {len(unread)} log folder(s) under {where}")
    if not files:
        return missing(args, f"no session logs under {where}; pass --logs PATH to read others")
    print(f"{SCRIPT}: reading {len(files)} log file(s) under {where}", file=sys.stderr)
    hits, stats = find_hits(files, args, skip, since, match, ignore_prefixes(improve), scope)
    if stats["outside"]:
        print(f"{SCRIPT}: left {stats['outside']} log file(s) unread: their project is not in config transcripts",
              file=sys.stderr)
    if stats["unreadable"]:
        return missing(args, f"cannot read {stats['unreadable']} log file(s) under {where}")
    silent = [k[len("silent:"):] for k in stats if k.startswith("silent:")]
    if silent:
        return missing(args, f"read log files under {', '.join(shown_path(p) for p in silent)} but found no turn "
                             "in a format it knows (Claude Code or Codex)")
    if not stats["typed"]:
        return missing(args, f"read {stats['files']} log file(s) but found no turn you typed dated on or after "
                             f"{since} in a format it knows (Claude Code or Codex)")
    report(hits, stats, args)
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    args = parse_args(argv)
    try:
        return run(args)
    except c.CoachError as err:
        return c.fail(SCRIPT, str(err), err.code)
    except BrokenPipeError:
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return 0
    except KeyboardInterrupt:
        return 130
    except Exception as err:  # never a traceback: one line, and a code that is not 0 or 2
        return c.fail(SCRIPT, f"unexpected error: {err!r}", 1)


if __name__ == "__main__":
    sys.exit(main())
