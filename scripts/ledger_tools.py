#!/usr/bin/env python3
"""The ledger's checks for promote.py: --due, --due --apply, --close and --verify-ledger.

    promote.py --due            list the changes whose check date has come; writes nothing (on a
                                broken chain: what --apply would revert, a warning, exit 1)
    promote.py --due --apply    measure each one with its measure's own command and keep it
                                (a check row) or revert it (a revert row)
    promote.py --close <stamp> --approved <ref> [--why <reason>]
                                the owner closes a change the check could not close
    promote.py --verify-ledger  check the ledger's hash chain and that the row every note names
                                (a version's .target, a check's or close's .closed) is still there

The check keeps a change only when the count moved in the measure's direction from the baseline
promote.py counted at promotion time by at least the noise margin: the square root of the
baseline, rounded up, and at least 1 (a weekly count's own noise is about its square root). So
9 must fall to 6 or lower, 4 to 2, 1 to 0. Anything else reverts it, and the revert row says why:
a tie, a move inside the margin, a move the wrong way, a measure row that is gone or incomplete, a command that changed since the promotion, failed, or
printed anything but one whole number. That is the fail-closed side: a change whose number cannot
be shown to move does not stay. When the revert itself is refused (the file changed since the
promotion), the change stays open, the run exits 1, and level 3 waits until the owner reverts it
by hand, undoes it with a candidate (undoes: <stamp>) or closes it (--close).

On a broken hash chain the ledger's baselines and results cannot be trusted, so the check keeps
nothing: it reverts every change whose check date has come (found through the version notes too,
so an edited result cell or a dropped row hides none) and exits 2 until the owner restores
ledger.md.

This module is promote.py's; run it through promote.py.
"""
import datetime
import hashlib
import math
import os
import sys
from typing import Dict, List, Optional, Tuple

sys.dont_write_bytecode = True
SCRIPT_DIR = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, SCRIPT_DIR)

import _common as c  # noqa: E402
import promote as p  # noqa: E402


def direction_of(measure: Optional[Dict[str, str]]) -> str:
    return measure["direction"].split()[0] if measure else "?"


def margin(baseline: int) -> int:
    """The least move the check counts: the square root of the baseline, rounded up, at least 1."""
    return math.isqrt(baseline - 1) + 1 if baseline > 1 else 1


def moved(direction: str, baseline: int, count: int) -> bool:
    """True when the count moved the measure's way by at least the noise margin."""
    step = baseline - count if direction == "lower" else count - baseline
    return step >= margin(baseline)


def not_moved(mid: str, direction: str, baseline: int, count: int) -> str:
    """Why a counted change is reverted: a tie, a move inside the noise margin, or the wrong way."""
    step = baseline - count if direction == "lower" else count - baseline
    if step == 0:
        how = f"did not move from {baseline} (a tie reverts)"
    elif step > 0:
        how = (f"moved from {baseline} to {count}, less than the noise margin of {margin(baseline)} "
               f"(the square root of {baseline}, rounded up)")
    else:
        how = f"moved the wrong way, from {baseline} to {count}"
    return f"{mid} {how}, {direction} is better"


def why_not_measured(home: str, row: Dict[str, object], measure: Optional[Dict[str, str]],
                     note: Dict[str, str]) -> Optional[str]:
    """Why this change cannot be measured now, or None."""
    if measure is None or c.measure_problem(measure):
        return "its measure is no complete row of answer-key/measures.md any more"
    if not note.get("measure_sha256"):
        return "its version note is missing or names no measure, so nothing shows the measure is the same"
    if note["measure_sha256"] != hashlib.sha256(c.measure_command(measure).encode("utf-8")).hexdigest():
        return f"the command of measure {measure['id']} changed since the promotion"
    if note.get("measure_direction") != direction_of(measure):
        return f"the direction of measure {measure['id']} changed since the promotion"
    if note.get("baseline") != str(row["baseline"]) or note.get("ledger_chain") != str(row["chain"]):
        return "its ledger row does not match its version note (baseline or chain)"
    if not c.WHOLE_RE.match(str(row["baseline"])):
        return "its baseline is not a whole number"
    return None


def waiting_changes(cfg: Dict, home: str) -> Dict[str, Tuple[str, str]]:
    """stamp -> (target, check date) of every change that a version note or a ledger row shows
    waiting for its check, for a ledger whose chain is broken. A promotion note with a measure
    counts unless an intact row (its chain cell matches) closed that stamp, so a result cell edited
    from pending, or a dropped check row, never hides a change. The note's target wins over a row's."""
    rows = c.ledger_entries(home)
    _last, marks = c.chain_marks(rows, strict=c.chained_header(home))
    intact = [row for row, mark in zip(rows, marks) if mark is None]
    closed = {p.closes(row) for row in intact} - {None}
    # Only an intact row's check date counts: an edited row could move it into the future.
    pending = {stamp: (p.row_path(row), check) for row, stamp, check in p.open_checks(intact)}
    out: Dict[str, Tuple[str, str]] = {}
    for note, _held in p.version_notes(home, (".target",)):
        try:
            fields = c.fields_of(c.read_text(note))
        except (OSError, c.CoachError):
            continue
        stamp = fields.get("stamp", "")
        if not fields.get("measure") or not fields.get("target") or not p.STAMP_RE.match(stamp):
            continue
        check = fields.get("check") or pending.get(stamp, ("", ""))[1]
        if not c.DATE_RE.match(check):  # a note from before the check field: the stamp's UTC day
            check = (datetime.date(int(stamp[:4]), int(stamp[4:6]), int(stamp[6:8]))
                     + datetime.timedelta(days=cfg["check_after_days"])).isoformat()
        out[stamp] = (c.canonical(fields["target"]), check)
    for row, stamp, check in p.open_checks(rows):  # a row with no note: listed, though no revert can run
        out.setdefault(stamp, (p.row_path(row), check))
    return {stamp: found for stamp, found in out.items() if stamp not in closed}


def keep_nothing(cfg: Dict, home: str, day: datetime.date, problem: str) -> int:
    """--due --apply on a broken chain: no count or baseline in the ledger can be trusted, so the
    check keeps nothing. It reverts every change whose check date has come, read from the version
    notes as well as the rows, and then refuses (exit 2) until the owner restores ledger.md."""
    why = f"check {day.isoformat()}: the ledger's hash chain is broken, so the check keeps nothing"
    reverted, stuck = 0, 0
    for stamp, (target, check) in sorted(waiting_changes(cfg, home).items()):
        if check > day.isoformat():
            continue
        opts = p.Options()
        opts.why = why
        try:
            p.revert(cfg, home, opts, os.path.join(p.versions_dir(home, target), stamp + ".before"), target, day,
                     from_note=True)
        except c.CoachError as err:
            stuck += 1
            print(f"could not revert {p.shown(home, target)} (change {stamp}): {err}. It stays live: revert it by "
                  "hand", file=sys.stderr)
            continue
        reverted += 1
        print(f"the check reverted {p.shown(home, target)}: the ledger's hash chain is broken, so it keeps nothing")
    left = f", and {stuck} could not be reverted (above)" if stuck else ""
    raise p.Refusal(f"the ledger's hash chain is broken ({problem}); the check kept nothing: it reverted "
                    f"{reverted} due change(s){left}. Restore ledger.md (promote.py --verify-ledger); until then "
                    "every --due --apply exits 2 and level 3 waits")


def broken_list(cfg: Dict, home: str, day: datetime.date, problem: str) -> int:
    """--due on a broken chain: the changes --due --apply would revert, from the version notes and
    the intact rows (an edited row hides none), then a warning and exit 1."""
    found = 0
    for stamp, (target, check) in sorted(waiting_changes(cfg, home).items()):
        if check > day.isoformat():
            continue
        found += 1
        held = p.within(target, p.holdout_dir(home))  # its versions folder is named after a holdout file
        folder = p.versions_dir(home, target)
        if not os.path.isfile(os.path.join(folder, stamp + ".before")):
            print(f"due {check}: {p.shown(home, target)}, change {stamp}; the chain is broken and its old version "
                  "is gone, so --due --apply cannot revert it: revert it by hand")
            continue
        print(f"due {check}: {p.shown(home, target)}, change {stamp}; the chain is broken, so --due --apply "
              "reverts it" + ("" if held else f"; old versions in {c.display(folder)}"))
    if not found:
        print("nothing due")
    print(f"{p.SCRIPT}: warning: the ledger's hash chain is broken ({problem}); --due --apply keeps nothing, so "
          "restore ledger.md first (promote.py --verify-ledger)", file=sys.stderr)
    return 1


def due(cfg: Dict, home: str, day: datetime.date, apply: bool) -> int:
    """List (or, with apply, settle) every change whose check date has come."""
    problems = p.chain_problems(home)
    if problems and apply:
        return keep_nothing(cfg, home, day, problems[0])
    if problems:
        return broken_list(cfg, home, day, problems[0])
    measures = c.read_measures(home)
    found, stuck = 0, 0
    for row, stamp, check in p.open_checks(c.ledger_entries(home)):
        if check > day.isoformat():
            continue
        found += 1
        target = p.row_path(row)
        folder = p.versions_dir(home, target)
        before = os.path.join(folder, stamp + ".before")
        note = p.read_sidecar(before)
        mid = c.number_id(str(row["measure"]))
        measure = measures.get(c.ident(mid)) if mid else None
        named = c.display(target)
        change = str(row["change"])
        version = p.VERSION_RE.search(change)
        if version:
            change = change[: version.start()].rstrip()
        moved_on = os.path.isfile(target) and note.get("after_sha256") not in (None, c.sha256_file(target))
        if not apply:
            print(f"due {check}: {named}, measure {measure['id'] if measure else 'none'}, baseline {row['baseline']}"
                  f" ({direction_of(measure)} is better; changed {row['date']}: {change}); old versions in "
                  f"{folder} (this change: {stamp}.before)"
                  + ("; the file changed since the promotion" if moved_on else ""))
            continue
        why = why_not_measured(home, row, measure, note)
        count = None
        if why is None and measure is not None:
            try:
                count = c.run_measure(measure, home)
            except c.CoachError as err:
                why = str(err)
        baseline = int(str(row["baseline"])) if why is None else 0
        if count is not None and measure is not None and moved(direction_of(measure), baseline, count):
            p.closing_row(cfg, home, target, stamp, [
                day.isoformat(), "check", "promote.py", f"`{p.ledger_target(home, target)}`",
                f"kept {stamp}: {measure['id']} from {baseline} to {count}, by at least the noise margin of "
                f"{margin(baseline)} ({direction_of(measure)} is better)",
                measure["id"], str(baseline), f"kept ({count})"])
            print(f"kept {named}: {measure['id']} moved from {baseline} to {count}, by at least the noise margin of "
                  f"{margin(baseline)}")
            continue
        if why is None and measure is not None and count is not None:
            why = not_moved(measure["id"], direction_of(measure), baseline, count)
        opts = p.Options()
        opts.why = f"check {day.isoformat()}: {why}"
        try:
            p.revert(cfg, home, opts, before, target, day)
        except c.CoachError as err:
            stuck += 1
            print(f"could not revert {named} ({why}): {err}. It stays open and level 3 waits: revert it by hand "
                  f"and draft a candidate with undoes: {stamp}, or close it (promote.py --close {stamp} --approved "
                  "<ref>)", file=sys.stderr)
            continue
        print(f"the check reverted {named}: {why}")
    if not found:
        print("nothing due")
    return 1 if stuck else 0


def close(cfg: Dict, home: str, stamp: str, ref: str, why: str, day: datetime.date) -> int:
    """The owner's close of a change still waiting for its check: a close row names its stamp."""
    p.ledger_text_gate(cfg, {"--approved": ref, "--why": why})
    for row, open_stamp, _check in p.open_checks(c.ledger_entries(home)):
        if open_stamp != stamp:
            continue
        target = p.row_path(row)
        p.closing_row(cfg, home, target, stamp, [
            day.isoformat(), "close", "promote.py", f"`{p.ledger_target(home, target)}`",
            f"closed {stamp}: {why or 'the owner keeps it'}", "-", "-", f"closed by the owner ({ref})"])
        print(f"closed the change {stamp} to {c.display(target)}; nothing checks it any more")
        return 0
    raise p.Refusal(f"no change {stamp} waits for its check in the ledger")


def verify_ledger(home: str) -> int:
    """Check the hash chain and that the ledger row each note names is still there."""
    rows = c.ledger_entries(home)
    last, _links = c.ledger_chain(rows)
    problems = p.chain_problems(home)
    for problem in problems:
        print(f"ledger: {problem}")
    if problems:
        print(f"ledger: {len(problems)} problem(s) in {len(rows)} rows")
        return 1
    old = sum(1 for row in rows if not row["chain"])
    print(f"ledger ok: {len(rows)} rows" + (f", {old} from before the hash chain" if old else "")
          + (f", last chain {last}" if rows else ""))
    return 0
