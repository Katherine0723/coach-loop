#!/usr/bin/env python3
"""The verifier's tools. Refuses to run unless env COACH_ROLE (config "role_env") is "verifier".

Usage:
    COACH_ROLE=verifier verify.py holdout
        print every holdout case file ("===== <name>" then its text)
    COACH_ROLE=verifier verify.py score <candidate> --results <file|->
                                        [--backing explicit-once|explicit-repeated|inferred]
                                        [--taste mechanical|creative]
        count the score from per-case results and write <slug>.score next to the candidate,
        pinned to the candidate's sha256 and to the answer key's (key_sha256: every train/ and
        holdout/ file name and its bytes), so promote.py promotes only the exact draft that was
        scored, on the key as it is now (replay_* lines already there are kept). The results are
        one line per case of the whole key, "<case id> <live PASS|FAIL> <candidate PASS|FAIL>",
        in a file in your private task folder (see <copy> below) or on stdin (-); every case
        once, no other id. verify.py counts live k/N, candidate k/N, failed (N minus the
        candidate's k) and PASS (no failed case) itself: no count is typed. The score keeps the
        train cases' marks (train_results) and the holdout only as counts (holdout_live,
        holdout_candidate). When the replay of this exact draft already ran, a train case the
        results call a candidate PASS must pass on most of its pooled runs, and the results must
        fail at least as many holdout cases as the replay did. --backing and --taste are the
        verifier's own reading of the correction and the change; promote.py takes them only
        from this score, never from the candidate (no --backing means inferred, no --taste means
        creative in a taste area).
    COACH_ROLE=verifier verify.py score <candidate> --results <file|-> --train [...]
        the same on the train cases only, for the drafts the coach chooses among: the results
        name every train case once and no holdout case, and the score says holdout: no and holds
        no holdout count, so level 3 never takes it. The whole key (score without --train, and
        replay) runs for one draft of a target per max(1, one_change_per_days) days: another
        draft of the same target in that window is refused (key-scores.tsv in the improve home
        keeps date, target slug and draft), so no draft is ever picked by a holdout result.
    COACH_ROLE=verifier verify.py replay <candidate> [--max-cases N] [--repeat N]
        replay the candidate's cases (replay.run_replay, as key runs: kind "key", so a coach's
        dry runs never join their pool), each max(3, --repeat or config replay.repeat) times
        per side (3 is LEVEL3_MIN_RUNS), and write the replay_* lines from its summary line
        into the score: replay_runs, then replay_noisy (how many cases had runs that disagree),
        the train ones by id in replay_noisy_cases, then replay_per_case with one
        <id>:<live passes/runs>:<candidate passes/runs> entry per train case, and replay_holdout,
        the holdout as counts only: <live passing cases>/<cases>:<candidate passing cases>/<cases>.
        A key run's per-case results stay in the holdout folder, never in replays/. When the
        score's results disagree with this replay, it warns.
    COACH_ROLE=verifier verify.py validate
        check every replay block in train/ and holdout/ (problems by field, never case text)
    COACH_ROLE=verifier verify.py holdout-read <name> <copy>
        write an exact copy of one holdout file, named by its bare name (L07.md), to <copy>, mode 600
    COACH_ROLE=verifier verify.py holdout-edit <name> <edit> --approved <ref> [--content]
        apply <edit>, a file of FIND/REPLACE blocks with no header, to one holdout file through
        promote.py --level 2 --approved <ref>. It builds the candidate and its record (the
        verifier's .score, pinned to the draft) beside <edit>, and promote.py moves both into the
        holdout's versions. Without --content the whole change must be paths only
        (_common.path_only); --content is refused when <ref> is config "path_fix_approval", the
        owner's standing yes for path fixes. Prints counts and the undo command, never the text.
    COACH_ROLE=verifier verify.py holdout-revert <name> <stamp>.before
        put back, byte for byte, the version a holdout-edit kept (promote.py --revert)

<copy> and <edit> sit in your own task folder, /tmp/agent-<task>/ or the same under the system
temp folder, made with mode 700, outside the improve home and this kit, so no holdout text is
on a command line or where the coach reads. A copy is written through a temp file and a rename,
so a link at its path is replaced, never followed. Each holdout-read, -edit and -revert adds one
row to <home>/verifier-log.tsv (mode 600): time, use, approval ref (holdout-edit only), and ok,
refused, stopped or error. The row never holds a file name or text, because a holdout file name
is holdout text too: holdout-edit refuses a ref that holds a holdout file's name. A signal that
arrives during a use waits until its row is written.

Every form takes --home DIR (else env IMPROVE_HOME, else ./improve).

Before every holdout use (holdout, replay, validate, holdout-read, -edit and -revert), verify.py
reads the guard log (config "guard_log", a TSV of time, rule, project, tool and session). A
session with a `holdout.read` line goes into skip-sessions.txt once: it saw holdout text, so the
coach must never open its transcript.

Env COACH_TODAY is for tests (with COACH_TEST=1); score, replay and holdout-edit refuse it otherwise.

Exit codes: 0 ok, 1 replay FAIL or ERROR, 2 refused, usage error or stopped (Ctrl-C or
SIGTERM), 3 nothing to score.
"""
import datetime
import hashlib
import inspect
import os
import re
import shlex
import signal
import stat
import subprocess
import sys
import tempfile
from typing import Dict, List, Optional, Tuple

sys.dont_write_bytecode = True
SCRIPT_DIR = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, SCRIPT_DIR)

import _common as c  # noqa: E402

SCRIPT = "verify"
SESSION_RE = re.compile(r"^(?=.*[A-Za-z0-9])[A-Za-z0-9-]+$")
FRACTION_RE = re.compile(r"^(\d+)/(\d+)$")
SHA_RE = re.compile(r"^[0-9a-f]{64}$")
MODEL_RE = re.compile(r"^[^\s|]*$")
STATUSES = ("PASS", "PARTIAL", "FAIL", "ERROR", "NONE")
REPLAY_FIELDS = ("live", "candidate", "status", "sha256", "model")
NOISY_FIELDS = ("noisy", "noisy_cases", "per_case", "holdout")  # written when the summary has them
HOLDOUT_COUNTS_RE = re.compile(r"^(?:-|\d+/\d+:\d+/\d+)$")
VERDICTS = ("pass", "fail")
COUNT_RE = re.compile(r"^\d+$")
CASE_ID = r"[A-Za-z0-9][A-Za-z0-9_.-]*"
NOISY_CASES_RE = re.compile(rf"^(?:-|{CASE_ID}(?:,{CASE_ID})*)$")
PER_CASE_ENTRY = rf"{CASE_ID}:\d+/\d+:\d+/\d+"
PER_CASE_RE = re.compile(rf"^(?:-|{PER_CASE_ENTRY}(?:,{PER_CASE_ENTRY})*)$")
TASTES = ("mechanical", "creative")
BACKINGS = ("explicit-once", "explicit-repeated", "inferred")
USAGE = (
    "usage: verify.py holdout | score <candidate> --results <file|-> [--train]"
    " [--backing B] [--taste T] | replay <candidate> [--max-cases N] [--repeat N] | validate"
    " | holdout-read <name> <copy> | holdout-edit <name> <edit> --approved <ref> [--content]"
    " | holdout-revert <name> <stamp>.before"
)
HELD_NAME_RE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]*")  # a bare name: no path, no leading dot
STAMP_RE = re.compile(r"\d{8}T\d{6}Z(?:-\d+)?\.before")
REF_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:#/@+-]{0,79}")  # an approval ref for holdout-edit
QUOTED_RE = re.compile(r"'[^']*'|\"[^\"]*\"|`[^`]*`")
USE_LOG = "verifier-log.tsv"
KEY_SCORES = "key-scores.tsv"  # each whole-key score or replay: date, target slug, draft (key_use)
KEY_SCORES_HEADER = "date\tslug\tdraft\n"
USE_LOG_HEADER = "time\tuse\tapproval\tresult\n"


def split_args(argv: List[str]) -> Tuple[Optional[str], List[str]]:
    """(--home value, the other arguments)."""
    home, rest, args = None, [], list(argv)
    while args:
        arg = args.pop(0)
        if arg in ("-h", "--help"):
            print(__doc__)
            sys.exit(0)
        if arg == "--home":
            if not args:
                raise c.CoachError("--home needs a value")
            home = args.pop(0)
        elif arg.startswith("--home="):
            home = arg.split("=", 1)[1]
        else:
            rest.append(arg)
    return home, rest


def case_files(home: str, split: str) -> List[str]:
    return c.key_files(home, split)


def count_cases(paths: List[str]) -> int:
    return sum(len(c.case_ids(c.read_text(p))) for p in paths)


def sync_skip(cfg: Dict, home: str) -> int:
    """Copy each holdout.read session id from the guard log into skip-sessions.txt, once.
    Returns how many ids were added."""
    skip = os.path.join(home, "skip-sessions.txt")
    known = set()
    if os.path.isfile(skip):
        known = {s.strip() for s in c.split_lines(c.read_text(skip)) if s.strip() and not s.startswith("#")}
    else:
        c.write_text(skip, c.SKIP_HEADER)
    log = c.real(cfg["guard_log"].replace("{home}", home))
    if not os.path.isfile(log):
        return 0
    try:
        with open(log, encoding="utf-8", errors="replace") as fh:
            rows = c.split_lines(fh.read())
    except OSError as err:
        print(f"{SCRIPT}: cannot read the guard log: {c.os_error_text(err)}", file=sys.stderr)
        return 0
    new = []
    for row in rows:
        cols = row.split("\t")
        if len(cols) >= 5 and cols[1].strip() == "holdout.read":
            session = cols[4].strip()
            if SESSION_RE.match(session) and session not in known and session not in new:
                new.append(session)
    if new:
        with open(skip, "a", encoding="utf-8") as fh:
            fh.write("".join(s + "\n" for s in new))
    return len(new)


def check_candidate(path: str) -> str:
    full = c.real(path)
    if not full.endswith(c.CANDIDATE_SUFFIX) or not os.path.isfile(full):
        raise c.CoachError(f"no candidate file {path} (a <slug>{c.CANDIDATE_SUFFIX})")
    return full


def write_score(candidate: str, lines: List[str], keep_replay: bool) -> str:
    """Write the score atomically. keep_replay keeps old replay_* lines, else keeps the others."""
    path = c.score_path(candidate)
    old = c.split_lines(c.read_text(path)) if os.path.isfile(path) else []
    kept = [line for line in old if line.startswith("replay_") == keep_replay and line.strip()]
    body = lines + kept if keep_replay else kept + lines
    c.write_text(path, "\n".join(body) + "\n")
    return path


def cmd_holdout(cfg: Dict, home: str, args: List[str]) -> int:
    if args:
        raise c.CoachError(USAGE)
    sync_skip(cfg, home)
    files = case_files(home, "holdout")
    if not files:
        print("no holdout cases yet")
        return 0
    for path in files:
        text = c.read_text(path)
        if not text.endswith("\n"):
            text += "\n"
        sys.stdout.write(f"===== {os.path.basename(path)}\n{text}")
    return 0


def take_flag(args: List[str], name: str, allowed: Optional[Tuple[str, ...]] = None) -> Optional[str]:
    """Remove `name VALUE` or `name=VALUE` from args and return VALUE (None when absent)."""
    found = None
    for i, arg in enumerate(list(args)):
        if arg == name or arg.startswith(name + "="):
            if arg == name:
                if i + 1 >= len(args):
                    raise c.CoachError(f"{name} needs a value")
                found = args[i + 1]
                del args[i:i + 2]
            else:
                found = arg.split("=", 1)[1]
                del args[i]
            break
    if found is not None and allowed is not None and found not in allowed:
        raise c.CoachError(f"{name} is {' or '.join(allowed)}")
    return found


RESULTS_HELP = ("verify.py score counts the score itself from --results <file> (or - for stdin): one line per "
                "case of the whole key, '<case id> <live PASS|FAIL> <candidate PASS|FAIL>'")


def private_text(path: str) -> str:
    """A file's text, opened without following a link, and only a regular file with one name: a
    link or a second hard link could place the results somewhere the coach reads."""
    try:
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    except OSError:
        raise c.CoachError("the results file goes in your own task folder as a plain file, never a link") from None
    with os.fdopen(fd, "rb") as fh:
        info = os.fstat(fh.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise c.CoachError("the results file goes in your own task folder as a plain file with one name")
        data = fh.read()
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        raise c.CoachError("the results file is not UTF-8 text") from None


def read_results(home: str, source: str) -> List[Tuple[int, str, bool, bool]]:
    """(line number, case id, live passes, candidate passes) per line of a results file. The file
    names holdout cases, so it sits in a private task folder (as holdout-read's copy does) or
    comes on stdin; a refusal names a line number, never a case id."""
    text = sys.stdin.read() if source == "-" else private_text(scratch_file(home, source, "the results file"))
    out = []
    for number, line in enumerate(c.split_lines(text), 1):
        body = line.split("#", 1)[0].split()
        if not body:
            continue
        if len(body) != 3 or body[1].lower() not in VERDICTS or body[2].lower() not in VERDICTS:
            raise c.CoachError(f"results line {number}: write '<case id> <live PASS|FAIL> <candidate PASS|FAIL>'")
        out.append((number, body[0], body[1].lower() == "pass", body[2].lower() == "pass"))
    return out


def split_ids(home: str, split: str) -> List[str]:
    return [i for path in case_files(home, split) for i in c.case_ids(c.read_text(path))]


def replay_disagrees(score: Dict[str, str], sha: str, train: Dict[str, Tuple[bool, bool]],
                     held_cand_fails: Optional[int]) -> Optional[str]:
    """Why the replay of this exact draft contradicts these per-case results, or None. A case the
    results call a candidate PASS must pass on most of its pooled runs, and the results must fail
    at least as many holdout cases on the candidate as the replay did (held_cand_fails None: a train
    score, which says nothing about the holdout)."""
    if score.get("replay_sha256") != sha:
        return None
    for entry in score.get("replay_per_case", "-").split(","):
        parts = entry.split(":")
        if len(parts) != 3 or not FRACTION_RE.match(parts[2]):
            continue
        passed, runs = (int(x) for x in parts[2].split("/"))
        verdict = train.get(c.ident(parts[0]))
        if verdict and verdict[1] and not 2 * passed > runs:
            return (f"the replay of this draft fails train case {parts[0]} on most candidate runs "
                    f"({passed}/{runs} passed), but the results call it a PASS")
    counts = score.get("replay_holdout", "-")
    if held_cand_fails is not None and HOLDOUT_COUNTS_RE.match(counts) and counts != "-":
        cand = counts.split(":")[1]
        passed, cases = (int(x) for x in cand.split("/"))
        if held_cand_fails < cases - passed:
            return (f"the replay of this draft fails {cases - passed} holdout case(s) on the candidate, "
                    f"but the results fail {held_cand_fails}")
    return None


def key_use(cfg: Dict, home: str, candidate: str, what: str, record: bool = True) -> None:
    """The whole key, holdout included, is scored or replayed for one draft of a target per
    max(1, one_change_per_days) days: while the coach chooses among drafts, it sees train results
    only (score --train), so no draft is picked by a holdout result. Refuses another draft of the
    same target in that window; with record, notes this one in key-scores.tsv (date, slug, draft)."""
    days = max(1, cfg["one_change_per_days"])
    today = c.today()
    since = (today - datetime.timedelta(days=days - 1)).isoformat()
    try:
        target = c.parse_candidate(candidate)[0].get("target", "")
    except c.CoachError:
        target = ""
    slug = c.slug_of(c.canonical(target)) if target else c.candidate_slug(candidate)
    draft = c.sha256_file(candidate)[:16]
    path = os.path.join(home, KEY_SCORES)
    rows = [line.split("\t") for line in c.split_lines(c.read_text(path))[1:]] if os.path.isfile(path) else []
    for row in rows:
        if len(row) == 3 and row[1] == slug and row[2] != draft and row[0] >= since:
            until = (datetime.date.fromisoformat(row[0]) + datetime.timedelta(days=days)).isoformat()
            raise c.CoachError(
                f"no {what} on the whole key: it was already scored or replayed for another draft of this "
                f"target on {row[0]}, and the holdout counts for one draft per target in {days} day(s) (config "
                f"one_change_per_days), so no draft is chosen by a holdout result. Score drafts with score "
                f"--train, or wait until {until}")
    if record and not any(len(row) == 3 and row[1] == slug and row[2] == draft and row[0] == today.isoformat()
                          for row in rows):
        text = c.read_text(path) if rows or os.path.isfile(path) else KEY_SCORES_HEADER
        c.write_text(path, text + f"{today.isoformat()}\t{slug}\t{draft}\n", mode=0o600)


def cmd_score(cfg: Dict, home: str, args: List[str]) -> int:
    rest = list(args)
    backing = take_flag(rest, "--backing", BACKINGS)
    taste = take_flag(rest, "--taste", TASTES)
    source = take_flag(rest, "--results")
    train_only = "--train" in rest
    rest = [arg for arg in rest if arg != "--train"]
    if source is None:
        raise c.CoachError(RESULTS_HELP + "; no count is typed by hand")
    if len(rest) != 1:
        raise c.CoachError(USAGE)
    c.refuse_test_env()
    candidate = check_candidate(rest[0])
    train_ids, held_ids = split_ids(home, "train"), split_ids(home, "holdout")
    if not train_ids or not held_ids:
        raise c.CoachError("train/ or holdout/ has no case yet; nothing scored, every change needs a human yes", 3)
    if train_only:
        held_ids = []
    else:
        key_use(cfg, home, candidate, "score", record=False)
    split_of = {c.ident(i): "train" for i in train_ids}
    split_of.update({c.ident(i): "holdout" for i in held_ids})
    verdicts: Dict[str, Tuple[bool, bool]] = {}
    for number, case, live, cand in read_results(home, source):
        key = c.ident(case)
        if key not in split_of:
            raise c.CoachError(f"results line {number}: that case id is not "
                               + ("a train case (score --train takes train cases only)" if train_only else "in the key"))
        if key in verdicts:
            raise c.CoachError(f"results line {number}: that case is given twice")
        verdicts[key] = (live, cand)
    total = len(split_of)
    if len(verdicts) != total:
        raise c.CoachError(f"the results name {len(verdicts)} of the key's {total} cases; {RESULTS_HELP}")
    live_n = sum(1 for live, _ in verdicts.values() if live)
    cand_n = sum(1 for _, cand in verdicts.values() if cand)
    held = [verdicts[c.ident(i)] for i in held_ids]
    train = {c.ident(i): verdicts[c.ident(i)] for i in train_ids}
    sha = c.sha256_file(candidate)
    old = c.read_score(candidate)
    problem = replay_disagrees(old, sha, train, None if train_only else sum(1 for _, cand in held if not cand))
    if problem:
        raise c.CoachError(f"{problem}; score it from what ran")
    failed = total - cand_n
    result = "PASS" if failed == 0 else "FAIL"
    marks = ",".join(f"{i}:{'P' if train[c.ident(i)][0] else 'F'}:{'P' if train[c.ident(i)][1] else 'F'}"
                     for i in train_ids)
    lines = [
        f"result: {result}",
        f"cases: {total}",
        f"failed: {failed}",
        f"holdout: {'no' if train_only else 'yes'}",
        f"live: {live_n}/{total}",
        f"candidate: {cand_n}/{total}",
        f"train_results: {marks}",
    ]
    lines += [] if train_only else [f"holdout_live: {sum(1 for live, _ in held if live)}/{len(held)}",
                                    f"holdout_candidate: {sum(1 for _, cand in held if cand)}/{len(held)}"]
    lines += [f"backing: {backing}"] if backing else []
    lines += [f"taste: {taste}"] if taste else []
    lines += [
        f"candidate_sha256: {sha}",
        f"key_sha256: {c.key_sha256(home)}",
        f"date: {c.today().isoformat()}",
    ]
    write_score(candidate, lines, keep_replay=True)
    if not train_only:
        key_use(cfg, home, candidate, "score")
    print(f"scored {os.path.basename(candidate)}{' on the train cases' if train_only else ''}: {result}, "
          f"{failed} failed of {total} (live {live_n}/{total}, candidate {cand_n}/{total})")
    return 0


def summary_values(replay: object, summary: Dict) -> Dict[str, str]:
    """key (without "replay_") -> text, from the summary line when replay.py prints one
    (replay_<key>=<value> ...), else from the summary dict (keys with or without "replay_")."""
    line = None
    fmt = getattr(replay, "summary_line", None)
    if callable(fmt):
        try:
            line = fmt(summary)
        except (KeyError, TypeError, ValueError):
            line = None
    if isinstance(line, str):
        pairs = (token.partition("=") for token in line.split())
        return {key[len("replay_"):]: value for key, eq, value in pairs if eq and key.startswith("replay_")}
    out = {}
    for key in REPLAY_FIELDS + ("runs",) + NOISY_FIELDS:
        value = summary.get("replay_" + key, summary.get(key))
        if isinstance(value, (list, tuple)):
            value = ",".join(str(v) for v in value) or "-"
        if value is not None:
            out[key] = str(value).strip()
    return out


def holdout_ids(home: str) -> set:
    """The holdout's case ids, casefolded."""
    return {c.ident(i) for path in case_files(home, "holdout") for i in c.case_ids(c.read_text(path))}


def replay_fields(home: str, replay: object, summary: object) -> Dict[str, str]:
    """The replay values from run_replay's summary. A summary with no runs field ran each case
    once per side; one with no noisy fields (an older replay.py) leaves them out of the score.
    A holdout case id in a case list is refused (they show only as holdout-1, holdout-2, ...),
    and the refusal names no id."""
    if not isinstance(summary, dict):
        raise c.CoachError("replay gave no summary", 1)
    got = summary_values(replay, summary)
    out = {key: got.get(key, "") for key in REPLAY_FIELDS}
    out["runs"] = got.get("runs") or "1"
    checks = [
        FRACTION_RE.match(out["live"]), FRACTION_RE.match(out["candidate"]),
        out["status"] in STATUSES, SHA_RE.match(out["sha256"]), MODEL_RE.match(out["model"]),
        out["runs"].isdigit() and int(out["runs"]) >= 1,
    ]
    for key, pattern in (("noisy", COUNT_RE), ("noisy_cases", NOISY_CASES_RE), ("per_case", PER_CASE_RE),
                         ("holdout", HOLDOUT_COUNTS_RE)):
        if key in got:
            out[key] = got[key]
            checks.append(pattern.match(got[key]))
    if not all(checks):
        raise c.CoachError(
            "replay gave an unreadable summary (live, candidate, status, sha256, model, runs, noisy, "
            "noisy_cases, per_case, holdout)", 1)
    named = [i for i in out.get("noisy_cases", "-").split(",") if i != "-"]
    named += [e.split(":")[0] for e in out.get("per_case", "-").split(",") if e != "-"]
    held = holdout_ids(home) if named else set()
    if any(c.ident(i) in held for i in named):
        raise c.CoachError(
            "replay named a holdout case in its summary (holdout cases show only as holdout-1, "
            "holdout-2, ...); nothing was written", 1)
    return out


def whole(name: str, value: Optional[str]) -> Optional[int]:
    if value is None:
        return None
    if not value.isdigit() or int(value) < 1:
        raise c.CoachError(f"{name} needs a whole number, 1 or more")
    return int(value)


def repeat_flag(value: Optional[str]) -> Optional[int]:
    """--repeat: 3 or more, the runs a side level 3 needs at the least (c.LEVEL3_MIN_RUNS)."""
    runs = whole("--repeat", value)
    if runs is not None and runs < c.LEVEL3_MIN_RUNS:
        raise c.CoachError(
            f"--repeat is {c.LEVEL3_MIN_RUNS} or more: a replay of fewer runs a side never counts for level 3"
        )
    return runs


def cmd_replay(cfg: Dict, home: str, args: List[str]) -> int:
    rest = list(args)
    max_cases = whole("--max-cases", take_flag(rest, "--max-cases"))
    repeat = repeat_flag(take_flag(rest, "--repeat"))
    if len(rest) != 1:
        raise c.CoachError(USAGE)
    c.refuse_test_env()
    candidate = check_candidate(rest[0])
    repeat = max(c.LEVEL3_MIN_RUNS, repeat or cfg["replay"]["repeat"])
    key_use(cfg, home, candidate, "replay")  # its run lines show holdout statuses, so it counts at the start
    sync_skip(cfg, home)
    try:
        import replay  # scripts/replay.py
    except ImportError as err:
        raise c.CoachError(f"cannot load replay.py next to verify.py: {err}") from None
    files = case_files(home, "train") + case_files(home, "holdout")
    kwargs: Dict[str, object] = {"max_cases": max_cases, "holdout_ok": True}
    try:
        params = set(inspect.signature(replay.run_replay).parameters)
    except (TypeError, ValueError):
        params = set()
    if "repeat" in params:
        kwargs["repeat"] = repeat
    if "kind" in params:  # key runs pool apart from the coach's dry runs
        kwargs["kind"] = "key"
    try:
        summary = replay.run_replay(home, candidate, files, **kwargs)
    except c.CoachError:
        raise
    except Exception as err:  # a runner problem is reported in one line, never a traceback
        raise c.CoachError(f"replay failed: {type(err).__name__}: {err}", 1) from None
    got = replay_fields(home, replay, summary)
    lines = [
        f"replay_live: {got['live']}",
        f"replay_candidate: {got['candidate']}",
        f"replay_status: {got['status']}",
        f"replay_sha256: {got['sha256']}",
        f"replay_model: {got['model']}",
        f"replay_runs: {got['runs']}",
    ] + [f"replay_{key}: {got[key]}" for key in NOISY_FIELDS if key in got] + [
        f"replay_date: {c.today().isoformat()}",
    ]
    path = write_score(candidate, lines, keep_replay=False)
    score = c.read_score(path)
    if score.get("train_results") and score.get("candidate_sha256") == got["sha256"]:
        train = {}
        for entry in score["train_results"].split(","):
            parts = entry.split(":")
            if len(parts) == 3:
                train[c.ident(parts[0])] = (parts[1] == "P", parts[2] == "P")
        held = FRACTION_RE.match(score.get("holdout_candidate", ""))
        fails = int(held.group(2)) - int(held.group(1)) if held else 0
        problem = replay_disagrees(score, got["sha256"], train, fails)
        if problem:
            print(f"{SCRIPT}: warning: {problem}; score this draft again (verify.py score --results)",
                  file=sys.stderr)
    print(
        f"replay written to {os.path.basename(path)}: {got['status']}, "
        f"live {got['live']}, candidate {got['candidate']}, {got['runs']} run(s) per side"
    )
    if got["status"] in ("PASS", "PARTIAL"):
        return 0
    return 3 if got["status"] == "NONE" else 1


def cmd_validate(cfg: Dict, home: str, args: List[str]) -> int:
    if args:
        raise c.CoachError(USAGE)
    sync_skip(cfg, home)
    files = case_files(home, "train") + case_files(home, "holdout")
    if not files:
        raise c.CoachError("no case files in train/ or holdout/", 3)
    script = os.path.join(SCRIPT_DIR, "replay.py")
    if not os.path.isfile(script):
        raise c.CoachError("replay.py is missing next to verify.py")
    return subprocess.run([sys.executable, script, "validate"] + files).returncode


# ----- one holdout file at a time: read, edit, revert ---------------------------------------------

def held_file(home: str, name: str) -> str:
    """The holdout file with this bare name, a regular file directly in holdout/."""
    if not HELD_NAME_RE.fullmatch(name):
        raise c.CoachError("name the holdout file by its bare name (L07.md), never by a path")
    path = os.path.join(home, "answer-key", "holdout", name)
    try:
        regular = stat.S_ISREG(os.lstat(path).st_mode)
    except FileNotFoundError:
        regular = False
    if not regular:
        raise c.CoachError(f"no holdout file {name} (a regular file directly in holdout/)")
    return path


def scratch_file(home: str, path: str, what: str) -> str:
    """`path` with its folder resolved, when it sits in a private task folder: agent-<task>/ directly
    in /tmp or the system temp folder, owned by you with mode 700, outside the improve home and this
    kit. The file itself is never followed: writes replace whatever is there."""
    name = os.path.basename(path)
    folder = os.path.realpath(os.path.dirname(os.path.abspath(c.expand_user(path))))
    full = os.path.join(folder, name)
    top = None
    roots = sorted({os.path.realpath("/tmp"), os.path.realpath(tempfile.gettempdir())}, key=len, reverse=True)
    for root in roots:  # the deepest root first, so a temp folder nested in /tmp decides, the same way every run
        if c.inside(folder, root) and c.ident(folder) != c.ident(root):
            first = folder[len(root.rstrip(os.sep)) + 1:].split(os.sep)[0]
            if first.startswith("agent-") and first != "agent-":
                top = os.path.join(root, first)
                break
    kit = os.path.dirname(SCRIPT_DIR)
    if top is None or c.inside(folder, home) or c.inside(folder, kit):
        raise c.CoachError(f"{what} goes in your own task folder, /tmp/agent-<task>/ (mode 700), "
                           "outside the improve home and the kit")
    st = os.stat(top) if os.path.isdir(top) else None
    if st is None or st.st_uid != os.getuid() or stat.S_IMODE(st.st_mode) & 0o077:
        raise c.CoachError(f"make {c.display(top)} yours with mode 700 first (chmod 700), so only you can read it")
    if not name or name in (".", "..") or not os.path.isdir(folder) or os.path.isdir(full):
        raise c.CoachError(f"{what} is a file name in an existing folder")
    return full


def withheld(line: str) -> str:
    """A promote.py message with anything quoted withheld, so no case text passes through."""
    return QUOTED_RE.sub("<withheld>", line.split(": ", 1)[1] if line.startswith("promote: ") else line)


def run_promote(home: str, *args: str) -> str:
    proc = subprocess.run([sys.executable, os.path.join(SCRIPT_DIR, "promote.py"), "--home", home, *args],
                          capture_output=True, text=True)
    if proc.returncode != 0:
        last = (proc.stderr.strip().splitlines() or ["no message"])[-1]
        raise c.CoachError(f"promote.py refused (exit {proc.returncode}): {withheld(last)}")
    return proc.stdout


def cmd_holdout_read(cfg: Dict, home: str, args: List[str]) -> int:
    if len(args) != 2:
        raise c.CoachError(USAGE)
    sync_skip(cfg, home)
    source, copy = held_file(home, args[0]), scratch_file(home, args[1], "the copy")
    with open(source, "rb") as fh:
        data = fh.read()
    c.write_bytes(copy, data, mode=0o600, unlock=False)
    print(f"copied {args[0]} ({len(data)} bytes) to {c.display(copy)}")
    return 0


def edit_blocks(path: str) -> List[Tuple[str, str]]:
    """The FIND/REPLACE blocks of an edit file that holds blocks and nothing else."""
    if not os.path.isfile(path):
        raise c.CoachError("no edit file there")
    text = c.read_text(path)
    blocks = c.BLOCK_RE.findall(text)
    if not blocks or c.BLOCK_RE.sub("", text).strip() or len(c.FIND_MARK_RE.findall(text)) != len(blocks):
        raise c.CoachError("the edit file holds FIND/REPLACE blocks only, closed, with no --- header")
    if any(find == "" for find, _ in blocks):
        raise c.CoachError("an empty FIND makes a new file; holdout-edit changes an existing one")
    return blocks


def cmd_holdout_edit(cfg: Dict, home: str, args: List[str]) -> int:
    rest = [a for a in args if a != "--content"]
    content = len(rest) != len(args)
    ref = (take_flag(rest, "--approved") or "").strip()
    if len(rest) != 2 or not ref:
        raise c.CoachError(USAGE)
    problem = ref_problem(home, ref)
    if problem:
        raise c.CoachError(problem)
    standing = cfg["path_fix_approval"].strip()
    if content and standing and ref == standing:
        raise c.CoachError(f"approval {ref} is the standing yes for path fixes only; --content needs its own yes")
    c.refuse_test_env()
    sync_skip(cfg, home)
    name = rest[0]
    target, edit = held_file(home, name), scratch_file(home, rest[1], "the edit file")
    blocks = edit_blocks(edit)
    raw, old = c.read_raw(target)
    new = c.apply_blocks(old, blocks)  # each FIND once, checked here so promote.py never names one
    if new == old:
        raise c.CoachError("the edit changes nothing")
    only = c.path_only(old, new)
    if not only and not content:
        raise c.CoachError("this edit changes more than paths; add --content only when the owner's yes "
                           "covers a change to the case itself")
    stem = re.sub(r"[^A-Za-z0-9]+", "-", name)
    cand = os.path.join(os.path.dirname(edit), f"holdout-edit-{stem}{c.CANDIDATE_SUFFIX}")
    score = c.score_path(cand)
    if c.ident(edit) in (c.ident(cand), c.ident(score)):
        raise c.CoachError("name the edit file something else: holdout-edit writes its candidate and score there")
    what = "path only" if only else "content"
    head = {"target": target, "kind": "path fix" if only else "case edit", "change": "holdout edit",
            "producer": f"verify.py holdout-edit ({what})", "base_sha256": hashlib.sha256(raw).hexdigest()}
    c.write_text(cand, "---\n" + "".join(f"{k}: {v}\n" for k, v in head.items()) + "---\n" + "".join(
        f"<<<<<<< FIND\n{f}=======\n{r}>>>>>>> REPLACE\n" for f, r in blocks), mode=0o600, unlock=False)
    pinned = c.sha256_file(cand)
    c.write_text(score, f"edit: {what}\napproved: {ref}\ncandidate_sha256: {pinned}\nkey_sha256: "
                        f"{c.key_sha256(home)}\ndate: {c.today().isoformat()}\n", mode=0o600, unlock=False)
    try:
        out = run_promote(home, "--level", "2", "--approved", ref, cand, target)
    except c.CoachError:
        for path in (cand, score):
            c.remove_file(path, unlock=False)
        raise
    kept = os.path.join(os.path.dirname(target), ".versions", c.slug_of(target))
    stamps = sorted(n[: -len(c.CANDIDATE_SUFFIX)] for n in os.listdir(kept)
                    if n.endswith(c.CANDIDATE_SUFFIX) and c.sha256_file(os.path.join(kept, n)) == pinned)
    lines = re.search(r"(\d+) changed lines", out)
    undo = (f"{cfg['role_env']}=verifier python3 {shlex.quote(os.path.join(SCRIPT_DIR, 'verify.py'))} --home "
            f"{shlex.quote(home)} holdout-revert {name} {stamps[-1] if stamps else '<stamp>'}.before")
    print(f"edited {name} with approval {ref}: {lines.group(1) if lines else '?'} changed lines ({what}); undo: {undo}")
    return 0


def cmd_holdout_revert(cfg: Dict, home: str, args: List[str]) -> int:
    if len(args) != 2:
        raise c.CoachError(USAGE)
    sync_skip(cfg, home)
    target, stamp = held_file(home, args[0]), args[1]
    if not STAMP_RE.fullmatch(stamp):
        raise c.CoachError("give the <stamp>.before name that holdout-edit printed")
    before = os.path.join(os.path.dirname(target), ".versions", c.slug_of(target), stamp)
    if not os.path.isfile(before) or os.path.islink(before):
        raise c.CoachError(f"no kept version {stamp} of {args[0]}")
    run_promote(home, "--revert", before, target, "--why", "verify.py holdout-revert")
    print(f"reverted {args[0]} to {stamp}")
    return 0


def open_use_log(home: str) -> int:
    """The verifier log, open for one appended row. It opens before the use runs, so a use that
    could not be logged never runs."""
    path = os.path.join(home, USE_LOG)
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND | getattr(os, "O_NOFOLLOW", 0), 0o600)
    except OSError as err:
        raise c.CoachError(f"cannot write {USE_LOG} in the improve home ({err.strerror}); every holdout use "
                           "is logged, so nothing was done") from None
    if os.fstat(fd).st_size == 0:
        os.write(fd, USE_LOG_HEADER.encode("utf-8"))
    return fd


def held_stems(home: str) -> List[str]:
    """The casefolded names (without extension) of the holdout's files, two characters or more."""
    try:
        names = os.listdir(os.path.join(home, "answer-key", "holdout"))
    except OSError:
        return []
    stems = (n.rsplit(".", 1)[0].casefold() for n in names if not n.startswith("."))
    return [s for s in stems if len(s) >= 2]


def ref_problem(home: str, ref: str) -> Optional[str]:
    """Why holdout-edit refuses this approval ref, or None. The ref goes into the log and the
    ledger, which the coach reads, so it must be a short id that names no holdout file."""
    if not REF_RE.fullmatch(ref):
        return "an approval ref is a short id: up to 80 letters, digits and . _ : # / @ + -"
    if any(stem in ref.casefold() for stem in held_stems(home)):
        return "the approval ref holds a holdout file's name; give the id of the yes alone"
    return None


def log_ref(home: str, use: str, args: List[str]) -> str:
    """The approval ref for the log row: holdout-edit's own, when it is a clean id, else '-'."""
    if use != "holdout-edit":
        return "-"
    for i, arg in enumerate(args):
        if arg == "--approved" and i + 1 < len(args) or arg.startswith("--approved="):
            ref = (arg.split("=", 1)[1] if "=" in arg else args[i + 1]).strip()
            return "withheld" if ref_problem(home, ref) else ref
    return "-"


def logged_use(cfg: Dict, home: str, use: str, args: List[str]) -> int:
    """Run one holdout use and log it once, whatever happens: ok, refused (a check said no),
    stopped (Ctrl-C) or error (anything else, reported in one line, never a traceback). SIGTERM and
    SIGHUP wait until the row is written, so a use that changed a file is never left unlogged."""
    ref = log_ref(home, use, args)
    fd = open_use_log(home)
    result, caught = "error", []
    held_back = [s for s in (getattr(signal, "SIGTERM", None), getattr(signal, "SIGHUP", None)) if s is not None]
    old = {s: signal.signal(s, lambda num, _frame: caught.append(num)) for s in held_back}
    try:
        role_env = cfg["role_env"]
        if os.environ.get(role_env) != "verifier":
            result = "refused"
            raise c.CoachError(f"for verifier workers only ({role_env}=verifier)")
        code = HOLDOUT_USES[use](cfg, home, args)
        result = "ok"
    except c.CoachError:
        result = "refused"
        raise
    except KeyboardInterrupt:
        result = "stopped"
        raise
    except OSError as err:
        raise c.CoachError(f"{use} stopped: {c.os_error_text(err)}") from None
    except Exception as err:  # one line, never a traceback that could quote a case
        raise c.CoachError(f"{use} stopped on an unexpected {type(err).__name__}") from None
    finally:
        stamp = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
        os.write(fd, f"{stamp}\t{use}\t{ref}\t{result}\n".encode("utf-8"))
        os.close(fd)
        for sig, handler in old.items():
            signal.signal(sig, handler)
    if caught:
        raise c.CoachError(f"{use} finished ({result}), then stopped by a signal")
    return code


COMMANDS = {"holdout": cmd_holdout, "score": cmd_score, "replay": cmd_replay, "validate": cmd_validate}
HOLDOUT_USES = {"holdout-read": cmd_holdout_read, "holdout-edit": cmd_holdout_edit,
                "holdout-revert": cmd_holdout_revert}


def run(argv: List[str]) -> int:
    home_arg, args = split_args(argv)
    home = c.improve_home(home_arg)
    c.refuse_test_home(home)
    cfg = c.load_config(home)
    role_env = cfg["role_env"]
    has_key = os.path.isdir(os.path.join(home, "answer-key"))
    if args and args[0] in HOLDOUT_USES and has_key:
        return logged_use(cfg, home, args[0], args[1:])
    if os.environ.get(role_env) != "verifier":
        raise c.CoachError(f"for verifier workers only ({role_env}=verifier)")
    if not args or args[0] not in COMMANDS and args[0] not in HOLDOUT_USES:
        raise c.CoachError(USAGE)
    if not has_key:
        raise c.no_home(home, home_arg, "answer key")
    return COMMANDS[args[0]](cfg, home, args[1:])


def main(argv: Optional[List[str]] = None) -> int:
    try:
        return run(sys.argv[1:] if argv is None else argv)
    except c.CoachError as err:
        return c.fail(SCRIPT, str(err), err.code)
    except OSError as err:
        return c.fail(SCRIPT, c.os_error_text(err))
    except KeyboardInterrupt:  # Ctrl-C, or SIGTERM during a replay: one line, never a traceback
        return c.fail(SCRIPT, "stopped")


if __name__ == "__main__":
    sys.exit(main())
