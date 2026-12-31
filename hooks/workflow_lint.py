#!/usr/bin/env python3
"""workflow_lint: block hardcoded dated or versioned output folders in agent work.

A Claude Code PreToolUse hook. A workflow script or a subagent prompt whose
output folder holds a date or version (examples: .build/x-2026-11-20/,
review/2026-11-20-polish/, .scratch/20261124/, mock-v3/, deck_final/, round2/)
makes a new folder every round, and old rounds pile up. The hook blocks the
call (exit 2) and says on stderr which path to change and how: reuse one
folder per round, overwrite it.

What counts:
  - any dated or versioned folder below a round parent (review/, out/, build/,
    ... config round_parents) or below a hidden folder (.build/, .scratch/, ...)
  - a date computed when the script runs, in such a folder: ${date} from
    new Date().toISOString(), $(date +%F), time.strftime(...), datetime
  - anywhere: a bare date folder (2026-11-20/) and a name with a version or
    "final" suffix (mock-v3/, deck_final/, round2/)

What passes:
  - dates in prose ("since 2026-10-20 ...") and dated file names (2026-11-26-notes.md)
  - reads of existing dated inputs: a read cue (read, load, from, input, compare,
    git, went into, ...) shortly before the path, in the same clause
  - past runs: a past-tense verb before "into" ("the last run wrote into X",
    "we saved the frames into X"); a passive ("frames are saved into X") is
    still a write
  - outside round parents and hidden folders: prefix- or suffix-dated folders
    (trips/ridge-walk-2026-11-20/) and a bare vN folder (src/api/v2/, migrations/v3/)
  - remote paths, URLs, semver, library folders (config name_ok_parts:
    /.venv/, /site-packages/, /node_modules/, /superseded/)
  - /tmp/agent-* and the holding folder (config skip_roots)

Escape hatch: a line "# coach: allow-dated <reason>" (or "// coach: allow-dated
<reason>" in a script). The reason is required. The call passes and the log
gets a lint.allow row.

Usage:
  workflow_lint.py                  hook mode: JSON on stdin (tool_name,
                                    tool_input, session_id, cwd); exit 2 blocks.
                                    An argument here is a registration slip: it
                                    is ignored with a notice on stderr and the
                                    hook runs as usual.
  workflow_lint.py --check FILE...  print hits as "FILE:LINE: ..."; exit 1 if
                                    any (for CI or pre-commit), 3 on an error.
                                    With no FILE it prints the usage line and
                                    exits 0 when stdin is not a terminal (a
                                    hook registered with --check by mistake),
                                    else 3. Only a real block exits 2.

Text it reads from tool_input: script, prompt, command, description, and the
file named by scriptPath. Tools it checks: config lint_tools.

Log: one TSV row per block, allow or error, appended to guard_log:
time, rule id (lint.block, lint.allow, guard-error), project key, tool,
session id. Never paths or content. The project key is the first folder
below one of project_roots, else "-".

Fails open: any error, malformed input, a bad config or the timeout exits 0
and logs guard-error. The timeout (alarm_seconds, default 4) sits under the
5 s hook timeout so the hook can still write its log row.

Config: env COACH_HOOKS_CONFIG names a JSON file, shared with layout_guard.py.
Keys used here, all optional (defaults in DEFAULTS below): lint_tools,
round_parents, companion_parents, skip_roots, local_roots, name_ok_parts,
project_roots, guard_log, alarm_seconds. An unknown key or a wrong type is an
error, so a typo shows up as guard-error rows instead of a silently changed rule.
"""
import json
import os
import re
import signal
import sys
import time

NAME = "workflow_lint"
LOG_TIME = "%Y-%m-%dT%H:%M:%S%z"  # local time with its UTC offset
CONFIG_ENV = "COACH_HOOKS_CONFIG"
DEFAULTS = {
    "lint_tools": ["Workflow", "Task", "Agent"],
    # A dated child of these is a rerun, review or scratch folder, not a dated deliverable.
    # Any dated folder below a hidden folder (.build, .scratch, .agent, ...) counts too.
    "round_parents": ["review", "reviews", "scratch", "tmp", "temp", "out", "output", "outputs",
                      "build", "builds", "backup", "backups", "reports", "rounds", "assets"],
    # ... except a dated file's own figure folder: assets/<stem>/ next to <stem>.<ext>.
    "companion_parents": ["assets"],
    # Never blocked: session scratch and the holding folder.
    "skip_roots": ["/tmp/agent-", "/private/tmp/agent-", "~/.local/share/coach-loop/holding/"],
    # Paths on this machine. Any other absolute path (a cluster, a share) is not checked.
    "local_roots": ["~", "/tmp", "/private/tmp", "/var/folders/", "/Volumes/"],
    # Folders whose version names are not round copies (shared with layout_guard.py).
    "name_ok_parts": ["/superseded/", "/.venv/", "/site-packages/", "/node_modules/"],
    # The log's project key is the first folder below one of these. Empty: the key is "-".
    "project_roots": [],
    "guard_log": "~/.cache/coach-guard.tsv",
    "alarm_seconds": 4,
}
# Keys only layout_guard.py uses. Both hooks read one file, so each accepts the other's keys.
OTHER_HOOK_KEYS = {"root_dirs", "tmp_roots", "tmp_ok", "name_ok_roots", "block_rules", "holdout_dirs",
                   "replay_root", "role_env"}
TEXT_FIELDS = ("script", "prompt", "command", "description")
RULE_BLOCK, RULE_ALLOW, RULE_ERROR = "lint.block", "lint.allow", "guard-error"
CHECK_ERROR = 3  # --check usage and read errors; 2 stays the hook's block code
USAGE = "usage: workflow_lint.py (hook: JSON on stdin) | workflow_lint.py --check FILE..."
MAX_BYTES = 2_000_000
WINDOW = 120  # a cue must sit this close before the path, in the same clause

ISO = r"20\d\d-(?:0[1-9]|1[0-2])-(?:0[1-9]|[12]\d|3[01])"
COMPACT = r"20\d\d(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])"
DATED = re.compile(rf"(?<!\d){ISO}(?!\d)|(?<![0-9A-Za-z]){COMPACT}(?![0-9A-Za-z])")
DATE_ONLY = re.compile(rf"(?:{ISO}|{COMPACT})")
# name-v3, name_v2, v4, v6-concepts (not semver v1.0.0), name_final, name-final-v2, final-v3,
# round2, round-7. A bare final/ is one stable folder.
VERSIONED = re.compile(r"(?<=[A-Za-z0-9])[-_]v\d+(?=$|[-_]|\.(?!\d))|^v\d+(?=$|[-_])"
                       r"|(?<=[A-Za-z0-9])[-_]final(?=$|[-_]?v?\d)|^final[-_]?v?\d+(?=$|[-_])"
                       r"|(?:^|[-_])round[-_]?\d+(?=$|[-_])", re.I)
BARE_V = re.compile(r"v\d+", re.I)  # api/v2/, migrations/v3/: a round copy only in a round folder
# A date the script computes when it runs. RUN_DATE stands for such a value in an assigned variable.
RUN_DATE = "${run-time-date}"
RUNTIME = re.compile(r"\$\(\s*date\b|\bstrftime\b|\btoISOString\b|\btoLocaleDateString\b"
                     r"|\bdatetime\b|\bDate\.now\b|\bnew\s+Date\b|\bdate\.today\b|\bisoformat\b|"
                     + re.escape(RUN_DATE))
STR_PREFIX = re.compile(r"(?:[rbuf]|fr|rf|br|rb)", re.I)  # Python f"...", r'...'
OUT_NAMES = re.compile(r"^(?:OUT|OUTDIR|OUT_DIR|OUTPUT|OUTPUT_DIR|DEST|DST|TARGET|TARGET_DIR"
                       r"|[A-Z0-9_]*_OUT|[A-Z0-9_]*_OUT_DIR)$")
ALLOW = re.compile(r"^[ \t]*(?://|#)[ \t]*coach:[ \t]*allow-dated[ \t]+\S", re.M)  # a reason is required

VAR = r"\$\{[^{}\n]{1,120}\}"
CMD = r"\$\([^()\n]{1,80}\)"  # $(date +%F) inside a path
SEG = rf"(?:{VAR}|{CMD}|\$[A-Za-z_]\w*|[\w.~+@-])"
# a/b/c, a/b/, ${ROOT}/x, or a bare folder with a slash such as mock-v3/
PATH = re.compile(rf"{SEG}*(?:/{SEG}+)+/?|{SEG}+/(?![\w.~+@$-])|{VAR}")
URL = re.compile(r"\b[A-Za-z][\w+.-]*://[^\s'\"`<>)]*|\blocalhost:\d+[^\s'\"`<>)]*")
# JS const/let/var, or NAME = value at the start of a line (Python, shell export)
ASSIGN = re.compile(r"(?:\b(?:const|let|var)\s+|^[ \t]*(?:export[ \t]+)?)([A-Za-z_$][\w$]*)[ \t]*=[ \t]*([^\n;]+)",
                    re.M)
PARTS = re.compile(r"'((?:[^'\\\n]|\\.)*)'|\"((?:[^\"\\\n]|\\.)*)\"|`((?:[^`\\]|\\.)*?)`"
                   r"|([A-Za-z_$][\w$]*)|(\+)|(\s+)|(.)")

# The path is the direct object of these ("write X", "write only under X", "into X", "> X").
# Past tense ("wrote", "went into") describes a slip that already happened, not a new write.
WRITE = (r"write|writes|writing|rewrite|save|saves|saving|create|creates|creating|mkdir|tee"
         r"|append|appends|add|adds|put|puts|place|store|stores|into")
# The path is written only after "to", "into" or "under" ("copy A to X", "screenshots to X"),
# or as the second argument of cp, mv or rsync.
DEST = (r"cp(?:\s+-[A-Za-z]+)*|copy|copies|mv|move|moves|rsync(?:\s+-[A-Za-z]+)*|back\s+(?:it\s+|them\s+)?up"
        r"|backup|render|renders|rendering|rendered|export|exports|generate|generates|produce|produces"
        r"|outputs?|screenshots?|reshoot|shoot|emit|emits")
READ = (r"did:|went\s+into|read|reads|reading|re-read|see|evidence|cite|cites|cited|compare|compared|comparing"
        r"|against|from|load|loads|open|opens|view|views|review|reviews|reviewing|inspect|check"
        r"|checks|verify|verifies|audit|served|serve|reuse|reusing|existing|earlier|previous"
        r"|prior|older|known|background|source|sources|baseline|diff|judged|input|inputs|adapt"
        r"|adapting|extend|extends|extending|based\s+on|like|branch|branches|git|tag|tags|commit"
        r"|is\s+in|are\s+in|sits?\s+in|lives?\s+in|already|only\s+copy|read[- ]only|lands?|of|not\s+in"
        r"|(?:is|are|was|were)\s+(?:writing|running)"  # describes another process's output
        r"|(?:never|do\s+not|don't|not)\s+(?:edits?|modify|modifies|touch|touches|writes?|changes?)")
# A past-tense verb in front of "into" tells what a run already did ("the last run wrote into X",
# "we saved the frames into X"): not a write to do now. A passive ("frames are saved into X") still is.
PAST_INTO = re.compile(r"(?<![\w./-])(?:(?P<aux>is|are|was|were|be|been|being|gets?|got|getting)\s+)?"
                       r"(?:wrote|saved|copied|moved|rendered|exported|stored|placed|created|added|appended"
                       r"|dumped|generated|produced|emitted)(?:\s+[\w'-]+){0,4}\s+$", re.I)
# Words that are often nouns ("the design review document at X") read only when right before the path.
WEAK_READ = re.compile(r"review|reviews|check|checks|verify|audit|view|views|source|sources|diff|input|inputs",
                       re.I)
# Cue words count only as words, never inside a path or file name such as render.sh.
CUE = re.compile(rf"(?<![\w./-])(?:(?P<r>{READ})|(?P<c>{DEST})|(?P<w>{WRITE}))(?![\w/-]|\.\w)"
                 r"|(?P<redir>(?<![=\-<>])>>?)", re.I)
BOUNDARY = re.compile(r"\n|\\n|`|\.\s|;\s|\?\s|!\s")


class ConfigError(Exception):
    """The COACH_HOOKS_CONFIG file is not valid."""


def read_config_file():
    """The raw JSON object from COACH_HOOKS_CONFIG, or {} when the variable is unset."""
    name = os.environ.get(CONFIG_ENV)
    if not name:
        return {}
    path = os.path.realpath(os.path.expanduser(name))
    try:
        with open(path, encoding="utf-8") as fh:
            raw = json.load(fh)
    except (OSError, ValueError) as exc:
        raise ConfigError(f"cannot read {CONFIG_ENV} file: {exc}") from exc
    if not isinstance(raw, dict):
        raise ConfigError(f"{CONFIG_ENV} file must hold a JSON object")
    return raw


def merge_config(raw):
    """Built-in defaults with the file's values on top. Raises ConfigError on a bad key or type."""
    cfg = dict(DEFAULTS)
    for key, value in raw.items():
        if key in OTHER_HOOK_KEYS:
            continue
        if key not in DEFAULTS:
            raise ConfigError(f"unknown config key {key!r}")
        default = DEFAULTS[key]
        if isinstance(default, list):
            if not isinstance(value, list) or not all(isinstance(v, str) and v for v in value):
                raise ConfigError(f"{key} must be a list of non-empty strings")
        elif isinstance(default, str):
            if not isinstance(value, str) or not value:
                raise ConfigError(f"{key} must be a non-empty string")
        elif isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 < value <= 60:
            raise ConfigError(f"{key} must be a number of seconds above 0 and at most 60")
        cfg[key] = value
    return cfg


def clean_id(value, limit):
    """value when it is a plain id (letters, digits, _ . : -), else '-'. Keeps paths out of the log."""
    text = value if isinstance(value, str) else ""
    return text if re.fullmatch(r"[A-Za-z0-9_.:-]{1,%d}" % limit, text) else "-"


def log_rows(log_path, rows, tool, session):
    """Append one TSV row per (rule, project): time, rule, project, tool, session."""
    path = os.path.realpath(os.path.expanduser(log_path))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    stamp = time.strftime(LOG_TIME)
    text = "".join(f"{stamp}\t{rule}\t{project}\t{tool}\t{session}\n" for rule, project in rows)
    fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    with os.fdopen(fd, "a", encoding="utf-8") as fh:
        fh.write(text)


def log_quietly(log_path, rows, tool, session):
    """log_rows, but a log that cannot be written never changes the hook's decision."""
    try:
        log_rows(log_path, rows, tool, session)
    except (OSError, ValueError):
        pass


def project_key(path, roots, is_dir=False):
    """The first folder below a project root, else '-'."""
    if not path:
        return "-"
    real = os.path.realpath(os.path.expanduser(path))
    for root in roots:
        base = os.path.realpath(os.path.expanduser(root))
        if real.startswith(base.rstrip("/") + "/"):
            rest = real[len(base.rstrip("/")) + 1:].split("/")
            rest = rest if is_dir else rest[:-1]
            key = re.sub(r"[\s/\\]", "", rest[0])[:80] if rest else ""
            return key or "-"
    return "-"


def expand(text, syms):
    """text with known ${NAME} and $NAME values filled in, and ${'literal'} unquoted."""
    def sub(match):
        if match.group(2) is not None:  # $NAME
            return syms.get(match.group(2), match.group(0))
        inner = match.group(1).strip()
        lit = re.fullmatch(r"'([^']*)'|\"([^\"]*)\"", inner)
        if lit:
            return lit.group(1) if lit.group(1) is not None else lit.group(2)
        return syms.get(inner, match.group(0))
    for _ in range(4):
        new = re.sub(r"\$\{([^{}\n]{1,120})\}|\$([A-Za-z_]\w*)", sub, text)
        if new == text:
            break
        text = new
    return text


def _operand(parts, text, syms):
    """Value of one operand of an `a + 'b'` chain, or None. A computed run-time date gives RUN_DATE."""
    out, i = [], 0
    while i < len(parts):
        single, double, tpl, ident, _plus, space, other = parts[i].groups()
        nxt = parts[i + 1] if i + 1 < len(parts) else None
        if other is not None:  # a call, an attribute or an operator: only a run-time date is known
            return RUN_DATE if RUNTIME.search(text) else None
        if ident is not None and STR_PREFIX.fullmatch(ident) and nxt is not None \
                and nxt.start() == parts[i].end() and (nxt.group(1) is not None or nxt.group(2) is not None):
            value = nxt.group(1) if nxt.group(1) is not None else nxt.group(2)
            if "f" in ident.lower():  # f"{ROOT}/x": Python fields read like ${ROOT}
                value = re.sub(r"(?<!\{)\{([^{}\n]+)\}(?!\})", r"${\1}", value)
            out.append(expand(value, syms))
            i += 1
        elif ident is not None:
            out.append(syms.get(ident, "${%s}" % ident))
        elif tpl is not None:
            out.append(expand(tpl, syms))
        elif space is None:
            out.append(single if single is not None else double)
        i += 1
    return "".join(out)


def evaluate(rhs, syms):
    """Value of a string, template or `a + 'b'` constant, or None if it is not a plain path.

    Operands are split at top-level +. An operand that computes the date when the script runs
    (time.strftime(...), new Date().toISOString()) becomes RUN_DATE."""
    rhs = rhs.strip()
    operands, current, depth = [], [], 0
    for m in PARTS.finditer(rhs):
        if m.group(7) is not None:
            depth += (m.group(7) in "([{") - (m.group(7) in ")]}")
        if m.group(5) is not None and depth <= 0:
            operands.append(current)
            current = []
        else:
            current.append(m)
    operands.append(current)
    out = []
    for parts in operands:
        if not parts:
            continue
        value = _operand(parts, rhs[parts[0].start():parts[-1].end()], syms)
        if value is None:
            return None
        out.append(value)
    value = "".join(out)
    if ("/" in value or RUN_DATE in value) and not re.search(r"\s", value) and len(value) < 400:
        return value
    return None


def normalize(path):
    """The path with the home folder written as ~."""
    home = os.path.expanduser("~").rstrip("/")
    if home and (path == home or path.startswith(home + "/")):
        return "~" + path[len(home):]
    return re.sub(r"^\$\{?HOME\}?(?=/|$)", "~", path)


def _prefixes(entries):
    return tuple(normalize(os.path.expanduser(e)) for e in entries)


def is_local(path, cfg):
    if path.startswith("/"):
        return path.startswith(_prefixes(cfg["local_roots"]))
    return True  # relative, ~ or an unknown ${root}


def companion(prefix, seg, stems):
    """True for assets/<stem>/ when the text names <stem>.<ext> or that file sits next to assets/."""
    if seg in stems:
        return True
    grand = os.path.dirname(os.path.dirname(os.path.expanduser(prefix)))
    try:
        return any(f.startswith(seg + ".") for f in os.listdir(grand or "."))
    except OSError:
        return False


def bad_folder(path, cfg, stems=frozenset()):
    """(prefix, kind, segment) for the first dated or versioned folder in path, or None."""
    rounds = {p.lower() for p in cfg["round_parents"]}
    companions = {p.lower() for p in cfg["companion_parents"]}
    segs = path.split("/")
    if not path.endswith("/"):
        last = re.sub(rf"{VAR}|{CMD}", "x", segs[-1])  # ${d.slice(0,10)} is not a file extension
        if re.search(r"[^.]\.[A-Za-z]", last) or last.endswith(("-", "_")):
            segs = segs[:-1]  # a file, or a prefix written in prose ("2026-11-03-*.md")
    for i, seg in enumerate(segs):
        if not seg or seg in (".", ".."):
            continue
        hidden = any(s.startswith(".") and s not in (".", "..") for s in segs[:i])
        parent = segs[i - 1].lower() if i else ""
        prefix = "/".join(segs[: i + 1])
        in_round = hidden or parent in rounds  # where a run or round folder lives
        if RUNTIME.search(seg):  # review/${date}/, .build/run-$(date +%F)/
            if in_round:
                return prefix, "dated", seg
            continue
        if seg.startswith("$"):  # an unknown ${root} or $(command)
            continue
        if VERSIONED.search(seg):
            if in_round or not BARE_V.fullmatch(seg):
                return prefix, "versioned", seg
            continue  # src/api/v2/, migrations/v3/, proto/v1/: not a round copy
        if DATED.search(seg):
            if parent in companions and not hidden and companion(prefix, seg, stems):
                continue
            if in_round or DATE_ONLY.fullmatch(seg):
                return prefix, "dated", seg
    return None


def is_write(text, pos):
    """True when the path at pos is the object of a write, copy-destination or redirect cue."""
    lo = max(0, pos - WINDOW)
    starts = [m.end() for m in BOUNDARY.finditer(text, lo, pos)]
    clause_start = starts[-1] if starts else lo
    clause = text[clause_start:pos]
    if re.search(r"(?:^|\()\s*logs?:?\s*$", clause, re.I):  # "(logs X)": logs go to X
        return True
    if re.match(r"\s*(?:build|make)\b[^,;:()]{0,40}$", clause, re.I):  # "Build the plan X" opening a clause
        return True
    cues = [c for c in CUE.finditer(clause)
            if not (c.group("r") and WEAK_READ.fullmatch(c.group("r")) and len(clause) - c.end() > 12)]
    if not cues:
        return False
    cue = cues[-1]  # the nearest cue before the path decides
    if cue.group("r"):
        return False
    if cue.group("w") and cue.group("w").lower() == "into":
        past = PAST_INTO.search(clause[:cue.start()])
        if past and not past.group("aux"):
            return False
    if cue.group("c"):
        between = clause[cue.end():]
        if re.search(r"\b(?:to|into|under)\s+(?:the\s+\w+\s+)?$", between):
            return True
        shell = re.match(r"(?:cp|mv|rsync)\b", cue.group("c"))
        return bool(shell and len(between.split()) == 1)  # `cp SRC DEST`: this is DEST
    return True


def stable_name(seg):
    s = re.sub(rf"{VAR}|{CMD}", lambda m: "" if RUNTIME.search(m.group(0)) else m.group(0), seg)
    s = DATED.sub("", s)
    s = re.sub(r"[-_]v\d+(?=$|[-_.])|^v\d+(?=$|[-_])|(?:^|[-_])round[-_]?\d+(?=$|[-_])", "", s, flags=re.I)
    s = re.sub(r"(?:^|[-_])final(?=$|[-_])", "", s, flags=re.I)
    s = re.sub(r"[-_]\d+$", "", s)
    s = re.sub(r"[-_]{2,}", "-", s).strip("-_.")
    return s or "<topic>"


def suggestion(folder, seg):
    parent = folder[: -len(seg)].rstrip("/")
    return (parent + "/" if parent else "") + stable_name(seg) + "/"


def check(path, found, cfg, stems, pos):
    if not is_local(path, cfg) or path.startswith(_prefixes(cfg["skip_roots"])) or "/.git/" in path:
        return
    bad = bad_folder(path, cfg, stems)
    if bad and not any(part in "/" + bad[0].strip("/") + "/" for part in cfg["name_ok_parts"]):
        found.setdefault(bad[0], bad + (pos,))


def find_violations(text, cfg):
    """List of (folder, kind, segment, offset) for dated or versioned folders the text writes into."""
    text = URL.sub(lambda m: " " * len(m.group(0)), text)
    stems = frozenset(re.findall(r"([\w.-]+)\.[A-Za-z][A-Za-z0-9]{0,5}\b", text))  # file names it mentions
    syms, found = {}, {}
    for m in ASSIGN.finditer(text):
        value = evaluate(m.group(2), syms)
        if value is None:
            continue
        syms[m.group(1)] = value
        if OUT_NAMES.match(m.group(1)):
            check(normalize(value), found, cfg, stems, m.start(2))
    for m in PATH.finditer(text):
        raw = m.group(0).rstrip(".,:;")
        path = normalize(expand(raw, syms))
        if "/" not in path or not bad_folder(path, cfg, stems):
            continue
        if all(re.fullmatch(r"v\d+", seg, re.I) for seg in path.strip("/").split("/")):
            continue  # "v1/v2" in prose means "v1 or v2", not a folder
        if is_write(text, m.start()):
            check(path, found, cfg, stems, m.start())
    return list(found.values())


def shown(folder):
    return folder.replace(RUN_DATE, "<date at run time>")


def message(violations, tool):
    lines = [f"coach lint: this {tool} call writes into a dated or versioned folder."]
    for folder, kind, seg, _pos in violations[:3]:
        lines.append(f"  {shown(folder)}/  ({kind}) -> use {suggestion(folder, seg)}")
        if os.path.isdir(os.path.expanduser(folder)):
            lines.append("    That folder already exists. To keep writing there, add the line"
                         " `# coach: allow-dated <reason>`; moving it is the owner's call.")
    lines.append("Fix: reuse one folder per round, overwrite it. Git keeps old versions. Scratch goes in"
                 " /tmp/agent-<task>/. If the owner asked for a dated folder, add a line"
                 " `# coach: allow-dated <reason>` (or `// coach: allow-dated <reason>` in a script).")
    return "\n".join(lines)


def read_text(tool_input, cwd):
    """The text fields of tool_input, plus the file named by scriptPath."""
    parts = [tool_input[k] for k in TEXT_FIELDS if isinstance(tool_input.get(k), str)]
    script_path = tool_input.get("scriptPath")
    if isinstance(script_path, str) and script_path:
        full = os.path.join(cwd or os.getcwd(), os.path.expanduser(script_path))
        with open(full, encoding="utf-8", errors="replace") as fh:
            parts.append(fh.read(MAX_BYTES))
    return "\n".join(parts)[:MAX_BYTES]


def lint_call(data, cfg, log_path):
    """Exit code for one hook call. Writes the log row and the stderr message."""
    if data.get("tool_name") not in cfg["lint_tools"]:
        return 0
    tool = clean_id(data.get("tool_name"), 64)
    session = clean_id(data.get("session_id"), 80)
    cwd = data.get("cwd") if isinstance(data.get("cwd"), str) else ""
    tool_input = data.get("tool_input") if isinstance(data.get("tool_input"), dict) else {}
    text = read_text(tool_input, cwd)
    violations = find_violations(text, cfg)
    if not violations:
        return 0
    project = project_key(violations[0][0], cfg["project_roots"], is_dir=True)
    if project == "-" and cwd:
        project = project_key(cwd, cfg["project_roots"], is_dir=True)
    if ALLOW.search(text):
        log_quietly(log_path, [(RULE_ALLOW, project)], tool, session)
        return 0
    log_quietly(log_path, [(RULE_BLOCK, project)], tool, session)
    print(message(violations, tool), file=sys.stderr)
    return 2


class _Timeout(Exception):
    pass


def _on_alarm(*_):
    raise _Timeout()


def _install_alarm():
    """The old SIGALRM handler, or None when there is no alarm (Windows, or not the main thread)."""
    try:
        return signal.signal(signal.SIGALRM, _on_alarm)
    except (AttributeError, ValueError):
        return None


def _arm(seconds, old):
    if old is not None:
        signal.setitimer(signal.ITIMER_REAL, seconds)


def run_hook(stdin):
    """Hook mode. Returns the exit code: 2 blocks, 0 passes. Never raises."""
    log_path, tool, session = DEFAULTS["guard_log"], "-", "-"
    old = _install_alarm()
    try:
        _arm(DEFAULTS["alarm_seconds"], old)
        raw_cfg = read_config_file()
        if isinstance(raw_cfg.get("guard_log"), str) and raw_cfg["guard_log"]:
            log_path = raw_cfg["guard_log"]  # so a bad config can still be logged
        cfg = merge_config(raw_cfg)
        _arm(cfg["alarm_seconds"], old)
        data = json.loads(stdin.read(MAX_BYTES))
        if not isinstance(data, dict):
            raise ValueError("hook input is not a JSON object")
        tool = clean_id(data.get("tool_name"), 64)
        session = clean_id(data.get("session_id"), 80)
        return lint_call(data, cfg, log_path)
    except Exception:  # fail open on anything, including the timeout, and say so in the log
        log_quietly(log_path, [(RULE_ERROR, "-")], tool, session)
        return 0
    finally:
        _arm(0, old)
        if old is not None:
            signal.signal(signal.SIGALRM, old)


def check_files(paths):
    """--check mode: print hits; 0 clean, 1 hits, 3 error (never 2, the hook's block code)."""
    try:
        cfg = merge_config(read_config_file())
    except ConfigError as exc:
        print(f"{NAME}: {exc}", file=sys.stderr)
        return CHECK_ERROR
    hits = 0
    for name in paths:
        try:
            with open(os.path.expanduser(name), encoding="utf-8", errors="replace") as fh:
                text = fh.read(MAX_BYTES)
        except OSError as exc:
            print(f"{NAME}: cannot read {name}: {exc.strerror or exc}", file=sys.stderr)
            return CHECK_ERROR
        allowed = bool(ALLOW.search(text))
        for folder, kind, seg, pos in find_violations(text, cfg):
            line = text.count("\n", 0, pos) + 1
            if allowed:
                print(f"{name}:{line}: allowed by coach: allow-dated: {shown(folder)}/ ({kind})")
                continue
            hits += 1
            print(f"{name}:{line}: {shown(folder)}/ ({kind}): reuse one folder per round, overwrite it;"
                  f" use {suggestion(folder, seg)}")
    return 1 if hits else 0


def stdin_is_terminal():
    try:
        return sys.stdin is not None and sys.stdin.isatty()
    except (OSError, ValueError):
        return False


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if os.name == "nt":  # its path checks are POSIX: say so on every call instead of failing open in silence
        print("coach-loop hook is off: native Windows is not supported (use WSL2)", file=sys.stderr)
        return 1
    if argv[:1] in (["-h"], ["--help"]):
        print(__doc__)
        return 0
    if argv[:1] == ["--check"]:
        if len(argv) < 2:
            print(f"{NAME}: --check needs at least one FILE; {USAGE}", file=sys.stderr)
            # stdin not a terminal: likely a hook registered with --check by mistake, so never block
            return CHECK_ERROR if stdin_is_terminal() else 0
        return check_files(argv[1:])
    if argv:  # a registration slip must not turn the lint off; only a real block exits 2
        print(f"{NAME}: ignoring {len(argv)} argument(s); hook mode takes none,"
              " use --check FILE... for files (try --help)", file=sys.stderr)
    return run_hook(sys.stdin)


if __name__ == "__main__":
    sys.exit(main())
