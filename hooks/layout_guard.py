#!/usr/bin/env python3
"""layout_guard: log layout slips and keep the answer key's holdout away from the coach.

A Claude Code PreToolUse hook for Write, Edit, Bash, Read, Grep and Glob.
Claude Code sends JSON on stdin: tool_name, tool_input, session_id, cwd.

Layout rules (log-only by default). Only explicit write targets count: a
Write or Edit file_path, and in Bash the destinations of mv, cp, mkdir, >,
>>, tee and touch. A path that is only mentioned is never checked, and
heredoc bodies are skipped. Rules:
  copy.version   a version copy: name_v2, notes-v3, a bare v4/ (not semver v1.2.0)
  copy.final     a "final" copy: deck-final.html
  copy.before    a "before" copy: page.before-redesign.html
  copy.pre       a "pre-" copy: build.pre-cleanup.js (not git hooks such as pre-commit)
  copy.bak       a backup copy: settings.json.bak
  tmp.outside    a write under /tmp outside /tmp/agent-<task>/
  stub.redirect  a Write whose content is a redirect page (http-equiv="refresh");
                 .md and .py files are skipped, because docs and tests quote it
  root.loose     a new file or folder directly in a folder listed in root_dirs
                 (none by default; for example ~/Desktop)
  control.edit   a write to $IMPROVE_HOME/LEVEL, config.json or ledger.md, or to the
                 COACH_HOOKS_CONFIG file: the kill switch, the gates and the ledger.
                 Logged, not denied, so the owner can always lower a level; the
                 weekly report shows each row
Each hit appends a log row. A rule listed in config block_rules is denied
instead, with the fix in the reason.

Holdout control. A Read, Grep or Glob inside a holdout folder, a Write or
Edit into it, or a Bash command that names it is denied unless this hook's
environment has COACH_ROLE=verifier (config role_env). Holdout folders come
from config holdout_dirs; the default is $IMPROVE_HOME/answer-key/holdout
when IMPROVE_HOME is set, else none: then holdout.off goes in the log, one
row per session id (set IMPROVE_HOME in the registered command). The replay run root (config
replay_root, default /tmp/agent-replay; null turns it off) is guarded the
same way, because a killed replay can leave case text there. Bash is read
one command at a time and follows cd, pushd, ( ), NAME=value, `-C DIR` of
git, env, make and tar, `ln -s` links made in the same call, variables set
by for, read and printf -v, symlinks and globs. Paths are compared
case-folded, because a case-insensitive filesystem opens .../HOLDOUT/L01.md as
.../holdout/L01.md. Naming the holdout counts even inside a quoted string;
the bare word "holdout" counts only as a path segment while the shell is in
the improve home (two levels above the holdout) or an unknown folder.
A Bash command that runs this kit's scripts/verify.py holdout, replay,
validate, holdout-read, holdout-edit or holdout-revert from a session whose own
environment has COACH_ROLE=verifier (this hook inherits it) is allowed and
logged holdout.read with the session id, so verify.py can add that session to
skip-sessions.txt. A verify.py elsewhere is logged the same way, but gets no
exemption. The role written only on the command line (COACH_ROLE=verifier
python3 ..., env COACH_ROLE=..., export, behind a wrapper such as timeout or
xargs, or inside bash -c) is not a verifier: from any other session a command
that holds it beside verify.py is denied and logged holdout.deny.
Every deny logs holdout.deny. The deny reason never says how to get past it.

Known gap: a recursive read from above the holdout (grep -r, find, a ** glob
from above the improve home) passes, and so does a script that opens the
holdout from inside. A for loop is followed through its first item only. A
command padded with many words before a relative path into the holdout can
time out and be allowed (a guard-error row). It is a tripwire, not a wall.

Always exits 0, and runs even with stray arguments. A deny is JSON on stdout:
  {"hookSpecificOutput": {"hookEventName": "PreToolUse",
   "permissionDecision": "deny", "permissionDecisionReason": "..."}}
Fails open: any error, malformed input, a bad config or the timeout
(alarm_seconds, default 4, under the 5 s hook timeout) allows the call and
logs guard-error.

Log: each hit appends one tab-separated row to guard_log. Its five columns are
the time, the rule id, the project key, the tool name and the session id; paths
and content never go in. The project key is the first
folder below one of project_roots, else "-".

Config: env COACH_HOOKS_CONFIG names a JSON file, shared with workflow_lint.py.
Keys used here, all optional (defaults in DEFAULTS below): root_dirs,
project_roots, tmp_roots, tmp_ok, name_ok_roots, name_ok_parts, block_rules,
holdout_dirs, replay_root, role_env, guard_log, alarm_seconds. An unknown
key, an unknown rule id or a wrong type is an error (logged as guard-error).

Usage: register it in ~/.claude/settings.json (see settings-example.json).
"""
import collections
import fnmatch
import functools
import itertools
import json
import os
import re
import shlex
import signal
import sys
import time

try:
    import fcntl  # POSIX only; without it two calls at once can each write a holdout.off row
except ImportError:  # pragma: no cover - Windows
    fcntl = None

NAME = "layout_guard"
CONFIG_ENV = "COACH_HOOKS_CONFIG"
DEFAULTS = {
    "root_dirs": [],                                 # root.loose: no new loose items directly in these
    "project_roots": [],                             # the log's project key comes from these only
    "tmp_roots": ["/tmp", "/private/tmp"],           # tmp.outside: scratch only in ...
    "tmp_ok": ["/tmp/agent-", "/private/tmp/agent-"],  # ... /tmp/agent-<task>/
    "name_ok_roots": ["~/.local/share/coach-loop/holding"],  # copy.* rules skip the holding folder and tmp_ok
    # copy.* rules skip these parts of a path: old finals keep their names there, and library
    # folders such as pydantic/v1 or zod/v4 are not version copies.
    "name_ok_parts": ["/superseded/", "/.venv/", "/site-packages/", "/node_modules/"],
    "block_rules": [],                               # rule ids that deny instead of only logging
    "holdout_dirs": None,                            # None: [$IMPROVE_HOME/answer-key/holdout] if set
    "replay_root": "/tmp/agent-replay",              # replay run folders; None turns the guard off there
    "role_env": "COACH_ROLE",                        # env var whose value "verifier" may read the holdout
    "guard_log": "~/.cache/coach-guard.tsv",
    "alarm_seconds": 4,
}
# Keys only workflow_lint.py uses. Both hooks read one file, so each accepts the other's keys.
OTHER_HOOK_KEYS = {"lint_tools", "round_parents", "companion_parents", "skip_roots", "local_roots"}
NAME_RULES = (  # one current copy, no version or backup copies
    ("copy.version", re.compile(r"[-_]v\d+(?!\.\d)(?=$|[-_.])|^v\d+(?:-[a-z]+)*$", re.I)),
    ("copy.final", re.compile(r"(?:^|[-_. ])final(?=$|[-_. ])", re.I)),
    ("copy.before", re.compile(r"[-_.]before[-_.]", re.I)),
    ("copy.pre", re.compile(r"(?:^|[-_.])pre-(?!commit|push|receive|rebase|merge)", re.I)),
    ("copy.bak", re.compile(r"\.bak", re.I)),
)
FIXES = {
    "root.loose": "a new item directly in a top folder; put it inside a project folder",
    "copy.version": "a version copy; keep one current file and overwrite it (git keeps old versions)",
    "copy.final": "a 'final' copy; keep one current file and overwrite it",
    "copy.before": "a 'before' copy; keep one current file, git or the holding folder keeps the old one",
    "copy.pre": "a 'pre-' copy; keep one current file, git or the holding folder keeps the old one",
    "copy.bak": "a backup copy; move old copies to the holding folder instead",
    "tmp.outside": "scratch outside /tmp/agent-<task>/; use /tmp/agent-<task>/ and remove it at the end",
    "stub.redirect": "a redirect page; move the real file instead of pointing at it",
    "control.edit": "a write to a control file (LEVEL, config.json or ledger.md in the improve home, or the"
                    " hooks config); the owner changes these by hand, and the weekly report lists every such row",
}
CONTROL_FILES = ("LEVEL", "config.json", "ledger.md")  # in $IMPROVE_HOME: control.edit
RULE_IDS = tuple(FIXES)
HOLDOUT_REASON = ("Only the verifier reads the answer key's holdout, or a replay run folder that may hold"
                  " its text: a coach that saw it could tune itself to its own test. Setting the role"
                  " yourself is not the way; ask the owner to run a verifier.")
LOG_TIME = "%Y-%m-%dT%H:%M:%S%z"  # local time with its UTC offset
STUB = re.compile(r"http-equiv\s*=\s*[\"']?refresh", re.I)  # a redirect page instead of the file
STUB_QUOTES = (".md", ".py")  # docs and tests quote the pattern
IGNORED_NAMES = {".DS_Store"}
VERIFIER = "verifier"
VERIFY_READS = {"holdout", "replay", "validate", "holdout-read", "holdout-edit", "holdout-revert"}
KIT_DIR = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))  # this hook lives in <kit>/hooks/

WRAPPERS = {"sudo", "command", "env", "nohup", "time", "exec", "builtin"}
SEPARATORS = {";", "&&", "||", "|", "&", "(", ")", "<(", ";;", "|&"}
REDIRECTS = {">", ">>", ">|", "&>", "&>>"}
ARG_OPTS = {"mkdir": {"-m"}, "touch": {"-t", "-r", "-d", "-A"}, "cp": {"-t", "-S"}, "mv": {"-t", "-S"}}
HEREDOC = re.compile(r"(?<!<)<<(?!<)-?\s*(['\"]?)([A-Za-z_][\w-]*)\1")  # not a <<< here-string
GLOB = re.compile(r"[*?\[]")
BRACE = re.compile(r"\{[^{}/]*\}")  # {a,b} is matched as *
VAR = re.compile(r"\$(?:\{(\w+)\}|(\w+))")
ASSIGN = re.compile(r"^[A-Za-z_]\w*=")
PYTHON = re.compile(r"^python(?:\d+(?:\.\d+)?)?$")
PUNCT = set("();<>|&")
KEYWORDS = {"if", "then", "else", "elif", "do", "while", "until", "!", "{"}
DECLARE = {"export", "local", "declare", "typeset", "readonly"}
C_TOOLS = {"git", "env", "make", "tar"}  # `-C DIR` runs the rest of the command in DIR
fold = str.casefold

# One holdout folder, every field case-folded: real path, path as written, the improve home
# two levels up (scope), its last two parts (answer-key/holdout), its name and a path-word regex.
Holdout = collections.namedtuple("Holdout", "real raw scope tail name word")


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


def _string_list(key, value):
    if not isinstance(value, list) or not all(isinstance(v, str) and v for v in value):
        raise ConfigError(f"{key} must be a list of non-empty strings")
    return value


def merge_config(raw):
    """Built-in defaults with the file's values on top. Raises ConfigError on a bad key or value."""
    cfg = dict(DEFAULTS)
    for key, value in raw.items():
        if key in OTHER_HOOK_KEYS:
            continue
        if key not in DEFAULTS:
            raise ConfigError(f"unknown config key {key!r}")
        if key in ("holdout_dirs", "replay_root") and value is None:
            pass  # holdout_dirs: from IMPROVE_HOME; replay_root: not guarded
        elif key in ("replay_root", "guard_log"):
            if not isinstance(value, str) or not value:
                raise ConfigError(f"{key} must be a non-empty string")
        elif key == "role_env":
            if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", value):
                raise ConfigError("role_env must be an environment variable name")
        elif key == "alarm_seconds":
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 < value <= 60:
                raise ConfigError("alarm_seconds must be a number of seconds above 0 and at most 60")
        else:
            unknown = [r for r in _string_list(key, value) if key == "block_rules" and r not in RULE_IDS]
            if unknown:
                raise ConfigError(f"block_rules: unknown rule id {unknown[0]!r}")
        cfg[key] = value
    return cfg


def clean_id(value, limit):
    """value when it is a plain id (letters, digits, _ . : -), else '-'. Keeps paths out of the log."""
    text = value if isinstance(value, str) else ""
    return text if re.fullmatch(r"[A-Za-z0-9_.:-]{1,%d}" % limit, text) else "-"


def _rows_text(rows, tool, session):
    stamp = time.strftime(LOG_TIME)
    return "".join(f"{stamp}\t{rule}\t{project}\t{tool}\t{session}\n" for rule, project in rows)


def _open_log(log_path, mode):
    path = os.path.realpath(os.path.expanduser(log_path))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    return os.open(path, mode | os.O_APPEND | os.O_CREAT, 0o600)


def log_rows(log_path, rows, tool, session):
    """Append one TSV row per (rule, project): time, rule, project, tool, session."""
    with os.fdopen(_open_log(log_path, os.O_WRONLY), "a", encoding="utf-8") as fh:
        fh.write(_rows_text(rows, tool, session))


def log_once_per_session(log_path, rule, tool, session):
    """Append a (rule, '-') row unless the log already holds that rule for this session id.
    An unknown session ('-') is logged on every call. Errors are swallowed, as in log_quietly."""
    try:
        with os.fdopen(_open_log(log_path, os.O_RDWR), "r+b") as fh:
            if fcntl is not None:
                try:
                    fcntl.flock(fh, fcntl.LOCK_EX)  # held until close: one session's parallel calls write one row
                except OSError:
                    pass  # a filesystem without locks: a rare second row is fine
            mark, end = f"\t{rule}\t".encode(), f"\t{session}".encode()
            if session == "-" or not any(mark in line and line.rstrip(b"\n").endswith(end) for line in fh):
                fh.write(_rows_text([(rule, "-")], tool, session).encode("utf-8"))
    except (OSError, ValueError):
        pass


def log_quietly(log_path, rows, tool, session):
    """log_rows, but a log that cannot be written never changes the hook's decision."""
    try:
        log_rows(log_path, rows, tool, session)
    except (OSError, ValueError):
        pass


def project_key(path, roots):
    """The first folder below a project root, else '-'."""
    if not path:
        return "-"
    real = os.path.realpath(os.path.expanduser(path))
    for root in roots:
        base = os.path.realpath(os.path.expanduser(root)).rstrip("/")
        if real.startswith(base + "/"):
            rest = real[len(base) + 1:].split("/")[:-1]
            key = re.sub(r"[\s/\\]", "", rest[0])[:80] if rest else ""
            return key or "-"
    return "-"


def deny_output(reason):
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                   "permissionDecisionReason": reason}}


# ---- Layout rules: explicit write targets only ----

def strip_heredocs(command):
    """Drop heredoc bodies so their text is not read as commands."""
    out, end = [], None
    for line in command.split("\n"):
        if end is not None:
            if line.strip() == end:
                end = None
            continue
        out.append(line)
        match = HEREDOC.search(line)
        if match:
            end = match.group(2)
    return "\n".join(out).replace("\\\n", " ")


def _lexer(line, comments=True):
    """A lazy shell-word iterator; ValueError on an open quote, when it gets there."""
    lexer = shlex.shlex(line, posix=True, punctuation_chars=True)
    lexer.whitespace_split = True
    lexer.commenters = "#" if comments else ""  # shlex ends a word at #, the shell does not
    return lexer


def tokens(line, comments=True):
    return list(_lexer(line, comments))


def bash_targets(command):
    """Write targets in a Bash command: redirect files and mv/cp/mkdir/tee/touch destinations."""
    found = []
    for line in strip_heredocs(command).split("\n"):
        try:
            toks = tokens(line)
        except ValueError:  # unbalanced quotes: fall back to plain redirects
            found += [(t, None) for t in re.findall(r"(?<![<>&\d])>{1,2}\|?\s*([^\s;|&<>()]+)", line)]
            continue
        cmd = []
        for tok in toks + [";"]:
            if tok in SEPARATORS:
                found += command_targets(cmd)
                cmd = []
            else:
                cmd.append(tok)
    return [(t, src) for t, src in found if t and not t.startswith(("/dev/", "&"))]


def command_targets(cmd):
    """(target, source) pairs; source is set for a single-source cp or mv, whose target may be a folder."""
    targets, args, i = [], [], 0
    while i < len(cmd):  # pull out redirects first
        tok = cmd[i]
        if tok in REDIRECTS or tok == ">&":
            if args and args[-1].isdigit():  # `2>file`: drop the fd number
                args.pop()
            if tok != ">&" and i + 1 < len(cmd):
                targets.append((cmd[i + 1], None))
            i += 2
            continue
        args.append(tok)
        i += 1
    while args and (re.match(r"^[A-Za-z_]\w*=", args[0]) or args[0] in WRAPPERS):
        args = args[1:]
    if not args:
        return targets
    name, rest = os.path.basename(args[0]), args[1:]
    if name not in ("mv", "cp", "mkdir", "tee", "touch"):
        return targets
    plain, target_dir, j, opts_done = [], None, 0, False
    while j < len(rest):
        tok = rest[j]
        if not opts_done and tok == "--":
            opts_done = True
        elif not opts_done and tok.startswith("-") and len(tok) > 1:
            if tok in ARG_OPTS.get(name, ()) and j + 1 < len(rest):
                if tok == "-t":
                    target_dir = rest[j + 1]
                j += 1
            elif tok.startswith("--target-directory="):
                target_dir = tok.split("=", 1)[1]
        else:
            plain.append(tok)
        j += 1
    if name in ("mkdir", "tee", "touch"):
        return targets + [(t, None) for t in plain]
    if target_dir:
        return targets + [(os.path.join(target_dir, os.path.basename(s.rstrip("/"))), None) for s in plain]
    if len(plain) < 2:
        return targets
    dest, sources = plain[-1], plain[:-1]
    if dest.endswith("/") or len(sources) > 1:
        return targets + [(os.path.join(dest, os.path.basename(s.rstrip("/"))), None) for s in sources]
    return targets + [(dest, sources[0])]


def resolve(path, cwd):
    """Absolute normalized path, or None when an unknown variable is left in it."""
    path = os.path.expandvars(os.path.expanduser(path))
    if "$" in path:
        return None
    if not os.path.isabs(path):
        path = os.path.join(cwd or os.getcwd(), path)
    return os.path.normpath(path)


def _under(path, root):
    return path == root or path.startswith(root.rstrip("/") + "/")


def _name_ok(shown, real, cfg):
    """True where the copy.* name rules do not apply: git internals, holding, tmp_ok and name_ok_parts."""
    if "/.git/" in shown:
        return True
    roots = [f(os.path.expanduser(r)) for r in cfg["name_ok_roots"] for f in (os.path.normpath, os.path.realpath)]
    tmp_ok = tuple(os.path.expanduser(t) for t in cfg["tmp_ok"])
    for path in filter(None, (shown, real)):
        if any(_under(path, root) for root in roots) or path.startswith(tmp_ok):
            return True
    probe = "/" + shown.lstrip("/")
    return any(part in probe for part in cfg["name_ok_parts"])


def _in_tmp(paths, cfg):
    """True for a path below a tmp root (not the root itself) and outside every tmp_ok prefix."""
    roots = [os.path.normpath(os.path.expanduser(r)) for r in cfg["tmp_roots"]]
    tmp_ok = tuple(os.path.expanduser(t) for t in cfg["tmp_ok"])
    inside = any(p != r and _under(p, r) for p in paths for r in roots)
    return inside and not any(p.startswith(tmp_ok) for p in paths)


def rules_for(raw, source, cwd, cfg):
    """(rule ids, project key, file name) for one write target."""
    hits = set()
    path = resolve(raw, cwd)
    if path and source and os.path.isdir(path):  # `cp a.txt dir`: the new file is dir/a.txt
        raw = os.path.join(raw, os.path.basename(source.rstrip("/")))
        path = os.path.join(path, os.path.basename(source.rstrip("/")))
    shown = path or raw
    name = os.path.basename(shown.rstrip("/"))
    real = os.path.realpath(path) if path else None
    if not _name_ok(shown, real, cfg):
        hits.update(rule for rule, pattern in NAME_RULES if pattern.search(name))
    if path:
        roots = {os.path.realpath(os.path.expanduser(d)) for d in cfg["root_dirs"]}
        if os.path.realpath(os.path.dirname(path)) in roots and not os.path.lexists(path) \
                and name not in IGNORED_NAMES:
            hits.add("root.loose")
        if _in_tmp([path, real], cfg):
            hits.add("tmp.outside")
        if real and _control_file(real):
            hits.add("control.edit")
    return hits, project_key(shown, cfg["project_roots"]), name


def _control_paths():
    """The real paths of the improve home's LEVEL, config.json and ledger.md, and the hooks config."""
    found = []
    home = os.environ.get("IMPROVE_HOME")
    if home:
        base = os.path.realpath(os.path.expanduser(home))
        found += [os.path.join(base, name) for name in CONTROL_FILES]
    if os.environ.get(CONFIG_ENV):
        found.append(os.path.realpath(os.path.expanduser(os.environ[CONFIG_ENV])))
    return found


def _control_file(real):
    """True for the improve home's LEVEL, config.json or ledger.md, or the hooks config file."""
    return fold(real) in {fold(f) for f in _control_paths()}


# A command that can change a file in place, or remove, move or link one.
WRITER = re.compile(r"(?:^|[\s;&|(`])(?:sed|perl|rm|mv|cp|ln|tee|truncate|dd|install|python3?|ruby|node|awk|ed|ex)\b|>")


def _control_in_bash(command, cwd):
    """True when a Bash command that can write names a control file: by its path, as
    $IMPROVE_HOME/<name>, or by its bare name while the shell is in the improve home (the
    session's folder, or a cd to it in the command). Only a log row ever comes of it."""
    paths = _control_paths()
    if not paths or not WRITER.search(command):
        return False
    low, here = fold(command), fold(os.path.realpath(cwd)) if cwd else ""
    words = set(re.split(r"[\s;&|()<>'\"`=]+", command))
    for path in paths:
        home, name = os.path.dirname(path), os.path.basename(path)
        if fold(path) in low or any(v + name in command for v in ("$IMPROVE_HOME/", "${IMPROVE_HOME}/")):
            return True
        in_home = here == fold(home) or "cd $improve_home" in low or "cd ${improve_home}" in low or \
            f"cd {fold(home)}" in low
        if name in words and in_home:
            return True
    return False


def layout_hits(tool, tool_input, cwd, cfg):
    """Sorted (rule, project key, file name) hits for one call."""
    if tool in ("Write", "Edit"):
        raws = [(tool_input.get("file_path"), None)]
    elif tool == "Bash":
        raws = bash_targets(str(tool_input.get("command") or ""))
    else:
        return []
    found, project, first = {}, "-", ""
    for raw, source in raws:
        if not raw:
            continue
        hits, key, name = rules_for(str(raw), source, cwd, cfg)
        for rule in hits:
            found.setdefault(rule, (key, name))
        project = key if project == "-" else project
        first = first or name
    if tool == "Bash" and _control_in_bash(str(tool_input.get("command") or ""), cwd):
        found.setdefault("control.edit", (project, ""))
    if tool == "Write" and STUB.search(str(tool_input.get("content") or "")) \
            and not str(tool_input.get("file_path") or "").lower().endswith(STUB_QUOTES):
        found.setdefault("stub.redirect", (project, first))
    return sorted((rule, key, name) for rule, (key, name) in found.items())


def layout_reason(blocked):
    parts = [f"{rule} ({name}): {FIXES[rule]}" if name else f"{rule}: {FIXES[rule]}" for rule, name in blocked]
    return "coach layout rules: " + "; ".join(parts) + "."


# ---- Holdout control ----

def _spec(entry, levels):
    """One guarded folder. scope is `levels` folders up: the improve home for a holdout, /tmp for the
    replay root. The bare name counts as a path word only while the shell is in scope."""
    raw = os.path.abspath(os.path.expanduser(entry))
    real = os.path.realpath(raw)
    scope = real
    for _ in range(levels):
        scope = os.path.dirname(scope)
    name = fold(os.path.basename(real))
    tail = fold(os.path.join(os.path.basename(os.path.dirname(raw)), os.path.basename(raw)))
    word = re.compile(r"(?:^|[\s'\"=/:])" + re.escape(name) + r"(?:/|(?=[\s'\";|&)]|$))")  # also REV:path
    return Holdout(fold(real), fold(raw), fold(scope), tail, name, word)


def holdout_specs(cfg):
    dirs = cfg["holdout_dirs"]
    if dirs is None:
        home = os.environ.get("IMPROVE_HOME")
        dirs = [os.path.join(home, "answer-key", "holdout")] if home else []
    specs = [_spec(entry, 2) for entry in dirs]
    if specs and cfg["replay_root"]:  # nothing to guard there without a holdout
        specs.append(_spec(cfg["replay_root"], 1))
    return specs


def _real(raw, cwd):
    path = resolve(raw, cwd) if isinstance(raw, str) and raw else None
    return os.path.realpath(path) if path else None


def _reaches(pattern, spec):
    """True when an absolute path, or a glob whose fixed folders are inside the improve home, can name
    the holdout or below it. Braces and zsh ** count. The fixed folders go through realpath, so a
    symlink into the holdout is the holdout."""
    parts = BRACE.sub("*", pattern).split("/")
    first = next((i for i, part in enumerate(parts) if GLOB.search(part)), len(parts))
    base = fold(os.path.realpath("/".join(parts[:first]) or "/"))
    if first < len(parts) and not _under(base, spec.scope):  # a ** from above passes, as grep -r does
        return False
    pat = [p for p in base.split("/") if p] + [fold(p) for p in parts[first:] if p not in ("", ".")]
    tgt = [p for p in spec.real.split("/") if p]

    @functools.lru_cache(maxsize=None)
    def reach(i, j):
        if j == len(tgt):
            return True
        if i == len(pat):
            return False
        if "**" in pat[i]:
            return reach(i + 1, j) or reach(i, j + 1)
        return fnmatch.fnmatchcase(tgt[j], pat[i]) and reach(i + 1, j + 1)
    return reach(0, 0)


def _expand(word, env):
    return os.path.expanduser(VAR.sub(lambda m: env.get(m.group(1) or m.group(2), m.group(0)), word))


def _abs(word, here, env, links=None):
    """word as an absolute path; None for an unknown variable, or a relative path in an unknown folder.
    A path through a link made earlier in the same call (links: link path -> target) goes to the target."""
    word = _expand(word, env)
    if not word or "$" in word or "`" in word:
        return None
    path = word if os.path.isabs(word) else (os.path.join(here, word) if here else None)
    if path and links:
        norm = os.path.normpath(path)
        for name, target in links.items():
            if _under(norm, name):
                return target + norm[len(name):]
    return path


def _text_touches(text, here, specs):
    """The holdout written out: its path, answer-key/holdout, or holdout/ while in the improve home or an
    unknown folder."""
    low = fold(text)
    for spec in specs:
        if spec.tail in low or spec.real in low or spec.raw in low:
            return True
        if (not here or _under(fold(here), spec.scope)) and spec.word.search(low):
            return True
    return False


def _word_touches(word, here, env, specs, links=None):
    if _text_touches(word, here, specs):
        return True
    for part in {word, word.split("=", 1)[-1], word.split(":", 1)[-1]}:  # --file=<path>, NAME=<path>, REV:path
        path = None if part.startswith("-") else _abs(part, here, env, links)
        if path and any(_reaches(path, spec) for spec in specs):
            return True
    return False


def _moved_touches(words, here, env, specs, links):
    """True when `git -C DIR`, `env -C DIR`, `make -C DIR` or `tar -C DIR` reaches the holdout from DIR."""
    for j, word in enumerate(words[:-1]):
        if word == "-C" and any(os.path.basename(w) in C_TOOLS for w in words[:j]):
            moved = _abs(words[j + 1], here, env, links)
            moved = os.path.realpath(moved) if moved else None
            if (moved and any(_under(fold(moved), s.real) for s in specs)) or any(
                    _word_touches(w, moved, env, specs, links) for w in words[j + 2:]):
                return True
    return False


def _remember(prog, args, here, env, links):
    """Keep what this command sets for later commands: an `ln -s` link, or a variable from for, read or
    printf -v. True when the command was one of these."""
    if os.path.basename(prog) == "ln":
        plain = [a for a in args if not a.startswith("-")]
        symbolic = any(a.startswith("--sym") or (not a.startswith("--") and "s" in a) for a in args
                       if a.startswith("-"))
        if symbolic and plain:
            where = _abs(plain[1] if len(plain) > 1 else os.path.basename(plain[0].rstrip("/")), here, env, links)
            target = _abs(plain[0], os.path.dirname(where) if where else here, env, links)
            if where and target:
                links[os.path.normpath(where)] = os.path.normpath(target)
    elif prog == "for" and len(args) >= 3 and args[1] == "in":
        env[args[0]] = _expand(args[2], env)  # the first item only (a stated gap)
    elif prog == "read" and "<<<" in args[:-1]:
        names = [a for a in args[:args.index("<<<")] if not a.startswith("-")]
        if names:
            env[names[0]] = _expand(args[args.index("<<<") + 1], env)
    elif prog == "printf" and len(args) >= 3 and args[0] == "-v":
        env[args[1]] = _expand(args[-1], env)
    else:
        return False
    return True


def _verify_call(prog, args, here, env):
    """(absolute script path or None, subcommand or None) when the command runs a verify.py, else None."""
    script, rest = prog, args
    if PYTHON.match(os.path.basename(prog)):
        i = 0
        while i < len(args) and args[i].startswith("-"):
            if args[i] in ("-m", "-c"):
                return None
            i += 2 if args[i] in ("-X", "-W") else 1
        if i >= len(args):
            return None
        script, rest = args[i], args[i + 1:]
    elif "/" not in prog:
        return None  # a bare name runs from PATH, not from a known folder
    if os.path.basename(_expand(script, env)) != "verify.py":
        return None
    sub, skip = None, False
    for arg in rest:
        if skip:
            skip = False
        elif arg == "--home":
            skip = True
        elif not arg.startswith("-"):
            sub = arg
            break
    return _abs(script, here, env), sub


def _command(words, here, env, specs, ctx):
    """(touches, verify read: None, 'read' or 'kit', folder after it) for one simple command.

    NAME=value and export update env. 'kit' is this kit's own verify.py, whose words never count as
    touching the holdout; any other verify.py read is logged but gets no exemption."""
    links = ctx["links"]
    touches = bool(here and any(_under(fold(here), s.real) for s in specs)) or any(
        _word_touches(word, here, env, specs, links) for word in words) or _moved_touches(
        words, here, env, specs, links)
    lead, i = {}, 0
    while i < len(words) and (ASSIGN.match(words[i]) or words[i] in WRAPPERS or words[i] in KEYWORDS):
        if ASSIGN.match(words[i]):
            key, value = words[i].split("=", 1)
            lead[key] = _expand(value, env)
        i += 1
    prog, args = (words[i], words[i + 1:]) if i < len(words) else ("", [])
    if not prog or prog in DECLARE:  # NAME=value or export NAME=value: the shell keeps it
        env.update(lead)
        env.update((a.split("=", 1)[0], _expand(a.split("=", 1)[1], env)) for a in args if ASSIGN.match(a))
        return touches, None, here
    if prog in ("cd", "pushd", "popd"):
        plain = [a for a in args if a == "-" or not a.startswith("-")]
        target = (plain[0] if plain else "~") if prog != "popd" else "-"
        path = None if target == "-" else _abs(target, here, env, links)  # cd - and popd: folder unknown
        return touches, None, (os.path.realpath(os.path.normpath(path)) if path else None)
    if _remember(prog, args, here, env, links):
        return touches, None, here
    call = _verify_call(prog, args, here, env)
    if not call or call[1] not in VERIFY_READS:
        return touches, None, here
    if os.environ.get(ctx["role_env"]) != VERIFIER:
        # Only a session started with the role (the hook inherits its environment) reads through
        # verify.py. The role written on the command line (NAME=value, env, export) is not a
        # verifier: that read is denied (re-review R34).
        return touches or {**env, **lead}.get(ctx["role_env"]) == VERIFIER, None, here
    path = call[0]
    kit = bool(path) and fold(os.path.realpath(path)) in ctx["kit_verify"]
    return touches, ("kit" if kit else "read"), here


def _bash_holdout(command, cwd, specs, role_env):
    """(touches, verifier read) for a Bash call, one command at a time.

    Follows cd, pushd, ( ) and NAME=value through the call, so relative paths resolve where the shell runs
    them. Heredoc bodies and lines the lexer cannot split are checked as text. The first command that
    touches the holdout decides, and a guarded path written out decides before any word is read, so
    padding after it cannot run the hook into its timeout."""
    low = fold(command)
    if "verify.py" not in low and any(s.tail in low or s.real in low or s.raw in low for s in specs):
        return True, False
    if os.environ.get(role_env) != VERIFIER and "verify.py" in low and re.search(
            rf"(?<![A-Za-z0-9_]){re.escape(role_env.casefold())}=[\"']?{VERIFIER}(?![A-Za-z0-9_])", low):
        # The role written anywhere in the text (a wrapper such as timeout, nice, xargs, /usr/bin/env,
        # or bash -c) beside a verify.py call, in a session that does not have it (R34).
        return True, False
    kit_verify = {fold(os.path.realpath(os.path.join(KIT_DIR, "scripts", "verify.py")))}
    if os.environ.get("COACH_KIT"):
        kit = os.path.expanduser(os.environ["COACH_KIT"])
        kit_verify.add(fold(os.path.realpath(os.path.join(kit, "scripts", "verify.py"))))
    ctx = {"role_env": role_env, "kit_verify": kit_verify, "links": {}}
    here = os.path.realpath(cwd) if isinstance(cwd, str) and cwd else None
    env = dict(os.environ)
    env.setdefault("COACH_KIT", KIT_DIR)  # "$COACH_KIT/scripts/verify.py" most likely means this kit
    stack, end, read = [], None, False
    lines = iter(command.split("\n"))
    for line in lines:
        if end is not None:  # heredoc body
            if line.strip() == end:
                end = None
            elif _text_touches(line, here, specs):
                return True, read
            continue
        while line.endswith("\\"):
            more = next(lines, None)
            if more is None:
                break
            line = line[:-1] + more
        match = HEREDOC.search(line)
        end = match.group(2) if match else None
        words = []
        try:
            for tok in itertools.chain(_lexer(line, comments=False), [";"]):  # lazy: stops at a touch
                if not (set(tok) <= PUNCT and (set(tok) & set(";|()") or tok in ("&", "&&"))):  # >&, 2>, <
                    words.append(tok)
                    continue
                hit, kind, here = _command(words, here, env, specs, ctx)
                read = read or kind is not None
                if hit and kind != "kit":
                    return True, read
                for ch in tok:  # ( starts a subshell, ) ends it with its cd and variables
                    if ch == "(":
                        stack.append((here, dict(env)))
                    elif ch == ")" and stack:
                        here, env = stack.pop()
                words = []
        except ValueError:  # unbalanced quotes: check the words, with no exemption
            if any(_word_touches(w, here, env, specs, ctx["links"]) for w in line.split()):
                return True, read
    return False, read


def holdout_access(tool, tool_input, cwd, cfg):
    """'deny', 'read' (an audited verifier read), 'off' (no holdout folder known) or None for one call.

    Paths are compared case-folded, because a case-insensitive filesystem opens .../HOLDOUT/L01.md as
    .../holdout/L01.md."""
    specs = holdout_specs(cfg)
    if not specs:  # no holdout_dirs and no IMPROVE_HOME in this process
        return "off"
    verifier = os.environ.get(cfg["role_env"]) == VERIFIER  # a verifier process: allowed, but logged
    if tool in ("Read", "Write", "Edit"):
        path = _real(tool_input.get("file_path"), cwd)
        touches = bool(path) and any(_under(fold(path), s.real) for s in specs)
    elif tool in ("Grep", "Glob"):
        real = _real(tool_input.get("path") or cwd or "", cwd)
        path = fold(real) if real else ""
        keys = ("glob", "pattern") if tool == "Glob" else ("glob",)
        names = fold(" ".join(str(tool_input.get(k) or "") for k in keys))
        touches = bool(path) and any(
            _under(path, s.real) or (_under(path, s.scope) and (_under(s.real, path) or s.name in names))
            for s in specs)
        pattern = tool_input.get("pattern")
        if tool == "Glob" and real and isinstance(pattern, str) and pattern and not touches:
            touches = any(_reaches(os.path.join(real, pattern), s) for s in specs)
    elif tool == "Bash":
        touches, read = _bash_holdout(str(tool_input.get("command") or ""), cwd, specs, cfg["role_env"])
        if read and not touches:
            return "read"
    else:
        return None
    if not touches:
        return None
    return "read" if verifier else "deny"


# ---- Hook entry ----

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


def guard_call(data, cfg, log_path):
    """Log the hits of one call and return the hook output dict, or None to allow."""
    tool_name = data.get("tool_name")
    tool = clean_id(tool_name, 64)
    session = clean_id(data.get("session_id"), 80)
    tool_input = data.get("tool_input") if isinstance(data.get("tool_input"), dict) else {}
    cwd = data.get("cwd") if isinstance(data.get("cwd"), str) else ""
    access = holdout_access(tool_name, tool_input, cwd, cfg)
    if access == "deny":
        log_quietly(log_path, [("holdout.deny", "-")], tool, session)
        return deny_output(HOLDOUT_REASON)
    if access == "read":  # logged first, so a later error cannot lose the skip-list row
        log_quietly(log_path, [("holdout.read", "-")], tool, session)
    elif access == "off":  # once per session: the digest needs the fact, not a row per call
        log_once_per_session(log_path, "holdout.off", tool, session)
    hits = layout_hits(tool_name, tool_input, cwd, cfg)
    if hits:
        log_quietly(log_path, [(rule, key) for rule, key, _ in hits], tool, session)
    blocked = [(rule, name) for rule, _, name in hits if rule in cfg["block_rules"]]
    return deny_output(layout_reason(blocked)) if blocked else None


def run_hook(stdin):
    """Hook mode: print a deny when one applies. Always returns 0 and never raises."""
    log_path, tool, session = DEFAULTS["guard_log"], "-", "-"
    old = _install_alarm()
    try:
        _arm(DEFAULTS["alarm_seconds"], old)
        raw_cfg = read_config_file()
        if isinstance(raw_cfg.get("guard_log"), str) and raw_cfg["guard_log"]:
            log_path = raw_cfg["guard_log"]  # so a bad config can still be logged
        cfg = merge_config(raw_cfg)
        _arm(cfg["alarm_seconds"], old)
        data = json.loads(stdin.read())
        if not isinstance(data, dict):
            raise ValueError("hook input is not a JSON object")
        tool = clean_id(data.get("tool_name"), 64)
        session = clean_id(data.get("session_id"), 80)
        output = guard_call(data, cfg, log_path)
        _arm(0, old)
        if output is not None:
            print(json.dumps(output))
    except Exception:  # fail open on anything, including the timeout, and say so in the log
        log_quietly(log_path, [("guard-error", "-")], tool, session)
    finally:
        _arm(0, old)
        if old is not None:
            signal.signal(signal.SIGALRM, old)
    return 0


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if os.name == "nt":  # its path checks are POSIX: say so on every call instead of failing open in silence
        print("coach-loop hook is off: native Windows is not supported (use WSL2)", file=sys.stderr)
        return 1
    if argv[:1] in (["-h"], ["--help"]):
        print(__doc__)
        return 0
    if argv:  # a slip in the registered command must not turn the guard off, so run it anyway
        print(f"{NAME}: ignoring {len(argv)} argument(s); it reads the hook JSON on stdin", file=sys.stderr)
    return run_hook(sys.stdin)


if __name__ == "__main__":
    sys.exit(main())
