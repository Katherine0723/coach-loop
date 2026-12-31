#!/usr/bin/env python3
"""Make docs/demo/walkthrough.svg, the README's terminal demo, from a real run of the offline
walkthrough (examples/walkthrough/run.sh). Standard library only.

    python3 docs/demo/make_demo.py                     run run.sh, write walkthrough.svg
    python3 docs/demo/make_demo.py --transcript FILE   use a saved run.sh output instead
    python3 docs/demo/make_demo.py --check             exit 1 when walkthrough.svg is not what run.sh prints now

Each frame is a caption and lines picked from the real output of the walkthrough's steps by the
patterns in FRAMES, with long paths, hashes and stamps shortened the same way every run, and long
lines wrapped, never cut. It leads with the payoff: the reply before and after the one-line rule
change, then the check keeping it. A pattern that no line matches stops the script, so after any change to what run.sh prints, run this again
(tests/test_walkthrough.py checks that the committed SVG is current). The animation is CSS
keyframes in the SVG itself, about 28 seconds a loop, which GitHub shows in a README image.

hero(text) gives the README's before and after block, lines picked from the same run the same
way; tests/test_walkthrough.py checks that the README holds exactly that block.
"""
import argparse
import html
import os
import re
import subprocess
import sys
import textwrap
from typing import List, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
KIT = os.path.dirname(os.path.dirname(HERE))
OUT = os.path.join(HERE, "walkthrough.svg")
COLS, ROWS = 100, 14                # the terminal, in characters
WRAP = 94                           # wrap width: a margin for fonts a little wider than CHAR_W
CHAR_W, LINE_H, FONT = 7.8, 19, 12  # px: a 12 px monospace glyph is about 7.2 px wide
PAD, BAR = 16, 30
SECONDS = (6, 6, 5, 6, 5)  # how long each frame stays

# Every run prints these differently, so they are shortened the same way in every frame.
SUBS = (
    (re.compile(r"\$COACH_KIT/(?:scripts|examples/walkthrough/start/lessons)/"), ""),
    (re.compile(r"~/agents/improve/candidates/agents-house-rules-md-[0-9a-f]{12}(-2)?\.candidate\.md"), r"cand\1.md"),
    (re.compile(r"agents-house-rules-md-[0-9a-f]{12}"), "house-rules"),
    (re.compile(r"\b\d{8}T\d{6}Z(?:-\d+)?\b"), "<stamp>"),
    (re.compile(r"\b[0-9a-f]{64}\b"), "<sha256>"),
    (re.compile(r"\b[0-9a-f]{16}\b"), "<chain>"),
    (re.compile(r"\b\d+\.\ds\b"), "0.2s"),
)
# (caption, [(step, line pattern), ...]): each pattern picks the first line of its step after the
# last line picked there. Captions are the only words not printed by run.sh.
FRAMES = (
    ("# 1/5 the correction: the toy agent's status updates run long", (
        (2, r"^- wanted:"), (2, r"^- seen:"), (8, r"^with the old rules, \d+ words:$"), (8, r"^Status update\."))),
    ("# 2/5 first try: rule H1 limits post-check updates; the verifier and gates pass it", (
        (6, r"^-- \*\*H1\*\*"), (6, r"^\+- \*\*H1\*\*"), (4, r"^scored .*: PASS, 0 failed of 2"),
        (5, r"--check --level 3"), (5, r"^check ok:"), (5, r"^promoted "), (5, r"^measure M01 counts \d+ now"))),
    ("# 3/5 a week of drafts later, M01 (long updates) barely moved, so it is reverted", (
        (7, r"--due --apply$"), (7, r"^the check reverted "), (7, r"^house-rules\.md is the original text again"))),
    ("# 4/5 second try: rule H1 limits every status update, and the reply gets short", (
        (8, r"^-- \*\*H1\*\*"), (8, r"^\+- \*\*H1\*\*"), (8, r"^with the new rule, \d+ words:$"),
        (8, r"^Checked \d+ posts"))),
    ("# 5/5 14 days later M01 fell by more than the noise margin, so it is kept", (
        (8, r"--due --apply$"), (8, r"^kept .*by at least the noise margin"), (8, r"--verify-ledger$"),
        (8, r"^ledger ok: 4 rows"), (9, r"^walkthrough: all 9 steps passed$"))),
)
# The README hero: (step, line pattern), in order, from the same run.
HERO = ((2, r"^- wanted:"), (7, r"^the check reverted "), (8, r"^-- \*\*H1\*\*"), (8, r"^\+- \*\*H1\*\*"),
        (8, r"^with the old rules, \d+ words:$"), (8, r"^Status update\."), (8, r"^with the new rule, \d+ words:$"),
        (8, r"^Checked \d+ posts"), (8, r"^kept .*by at least the noise margin"))
HERO_ROWS = 3  # a long reply in the hero is wrapped and cut to its first rows, marked with [...]


def steps(text: str) -> dict:
    """step number -> (its header line, its lines)."""
    out, number = {}, None
    for line in text.splitlines():
        found = re.match(r"^== step (\d+): ", line)
        if found:
            number = int(found.group(1))
            out[number] = (line, [])
        elif number is not None:
            out[number][1].append(line)
    return out


def short(line: str) -> List[str]:
    """The line with SUBS applied, wrapped at WRAP (never cut), continuation lines indented."""
    for pattern, repl in SUBS:
        line = pattern.sub(repl, line)
    return textwrap.wrap(line, width=WRAP, subsequent_indent="  ", break_on_hyphens=False) or [""]


def pick(found: dict, wanted) -> List[str]:
    """The lines the (step, pattern) list picks, unwrapped, in order."""
    picked, at = [], {}
    for number, pattern in wanted:
        if number not in found:
            raise SystemExit(f"make_demo: run.sh printed no step {number}")
        lines = found[number][1]
        for i in range(at.get(number, 0), len(lines)):
            if re.search(pattern, lines[i]):
                picked.append(lines[i])
                at[number] = i + 1
                break
        else:
            raise SystemExit(f"make_demo: step {number}: no line matches {pattern!r}; update FRAMES or HERO")
    return picked


def frames(text: str) -> List[Tuple[str, List[str]]]:
    found = steps(text)
    out = []
    for caption, wanted in FRAMES:
        picked = [row for line in pick(found, wanted) for row in short(line)]
        if len(picked) > ROWS - 2:
            raise SystemExit(f"make_demo: frame {caption!r} has {len(picked)} rows, more than {ROWS - 2}")
        out.append((caption, picked))
    if len(out) != len(SECONDS):
        raise SystemExit("make_demo: FRAMES and SECONDS differ in length")
    return out


def hero(text: str) -> str:
    """The README's before and after block: the HERO lines of this run, with SUBS applied; a line
    longer than HERO_ROWS rows of WRAP columns is wrapped and cut there with [...]."""
    lines = []
    for line in pick(steps(text), HERO):
        for pattern, repl in SUBS:
            line = pattern.sub(repl, line)
        rows = textwrap.wrap(line, width=WRAP, break_on_hyphens=False) or [""]
        lines += rows[:HERO_ROWS - 1] + [rows[HERO_ROWS - 1] + " [...]"] if len(rows) > HERO_ROWS else [line]
    return "```text\n" + "\n".join(lines) + "\n```\n"


def color(line: str) -> str:
    if line.startswith(("== step", "# ")):
        return "step"
    if line.startswith("$ "):
        return "cmd"
    if line.startswith("- ") and ":" in line[:14]:  # the step 9 summary
        return "text"
    if line.startswith(("+", ">>>>>>>")) or re.search(r"\b(PASS|kept|ledger ok|passed)\b", line):
        return "good"
    if line.startswith(("-- ", "<<<<<<<")) or re.search(r"\b(FAIL|reverted)\b", line):
        return "bad"
    return "text"


def svg(shots: List[Tuple[str, List[str]]]) -> str:
    width = round(PAD * 2 + COLS * CHAR_W)
    screen = ROWS * LINE_H
    height = BAR + PAD + screen + PAD
    total = sum(SECONDS)
    keys, start = [], 0.0
    for i, seconds in enumerate(SECONDS):
        keys.append(f"{100 * start / total:.3f}%{{transform:translateY({-i * screen}px)}}")
        start += seconds
    keys.append(f"100%{{transform:translateY({-(len(SECONDS) - 1) * screen}px)}}")
    rows = []
    for i, (header, lines) in enumerate(shots):
        y0 = i * screen
        for j, line in enumerate([header, ""] + lines):
            if line:
                rows.append(f'<text class="{color(line)}" x="0" y="{y0 + (j + 1) * LINE_H - 5}">'
                            f"{html.escape(line, quote=False)}</text>")
    title = "coach-loop: bash examples/walkthrough/run.sh (offline, a toy agent, no API key)"
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-labelledby="t d">
<title id="t">coach-loop offline walkthrough</title>
<desc id="d">A real run of examples/walkthrough/run.sh in 5 frames, in order: the correction and the toy agent's long status update; a first try that limits post-check updates only, passed by the verifier and the gates; its revert, because the long updates barely fell in a week of mostly drafts; a second try that limits every update, and the short reply after it; and the 14-day check keeping it.</desc>
<style>
.bg{{fill:#0d1117}} .bar{{fill:#161b22}} .dot{{opacity:.9}}
text{{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:{FONT}px;white-space:pre;fill:#c9d1d9}}
.title{{fill:#8b949e;font-size:12px}} .step{{fill:#79c0ff;font-weight:bold}} .cmd{{fill:#e6edf3;font-weight:bold}}
.good{{fill:#7ee787}} .bad{{fill:#ff7b72}} .text{{fill:#c9d1d9}}
.strip{{animation:play {total}s step-end infinite}}
@keyframes play{{{"".join(keys)}}}
@media (prefers-reduced-motion:reduce){{.strip{{animation:none;transform:translateY({-(len(SECONDS) - 1) * screen}px)}}}}
</style>
<rect class="bg" width="{width}" height="{height}" rx="8"/>
<rect class="bar" width="{width}" height="{BAR}" rx="8"/>
<rect class="bar" y="{BAR - 8}" width="{width}" height="8"/>
<circle class="dot" cx="18" cy="15" r="6" fill="#ff5f56"/><circle class="dot" cx="38" cy="15" r="6" fill="#ffbd2e"/><circle class="dot" cx="58" cy="15" r="6" fill="#27c93f"/>
<text class="title" x="78" y="19">{html.escape(title, quote=False)}</text>
<clipPath id="screen"><rect x="0" y="0" width="{width - 2 * PAD}" height="{screen}"/></clipPath>
<g transform="translate({PAD} {BAR + PAD})" clip-path="url(#screen)">
<g class="strip">
{chr(10).join(rows)}
</g>
</g>
</svg>
"""


def run_walkthrough() -> str:
    env = {k: v for k, v in os.environ.items()
           if k not in ("IMPROVE_HOME", "COACH_ROLE", "COACH_TEST", "COACH_TODAY", "COACH_HOLDING", "KEEP")}
    run = subprocess.run(["bash", os.path.join(KIT, "examples", "walkthrough", "run.sh")], capture_output=True,
                         text=True, env=env, timeout=300)
    if run.returncode != 0:
        raise SystemExit(f"make_demo: run.sh failed (exit {run.returncode}):\n{run.stderr[-2000:]}")
    return run.stdout + run.stderr


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Make docs/demo/walkthrough.svg from a real run.sh run.")
    parser.add_argument("--transcript", help="a saved run.sh output to use instead of a new run")
    parser.add_argument("--check", action="store_true", help="exit 1 when the committed SVG is out of date")
    parser.add_argument("--out", default=OUT)
    args = parser.parse_args(argv)
    if args.transcript:
        with open(args.transcript, encoding="utf-8") as fh:
            text = fh.read()
    else:
        text = run_walkthrough()
    made = svg(frames(text))
    if args.check:
        with open(args.out, encoding="utf-8") as fh:
            same = fh.read() == made
        print("walkthrough.svg is current" if same else "walkthrough.svg is out of date: run docs/demo/make_demo.py")
        return 0 if same else 1
    with open(args.out, "w", encoding="utf-8") as fh:
        fh.write(made)
    print(f"wrote {os.path.relpath(args.out, KIT)}: {len(FRAMES)} frames, {sum(SECONDS)} s a loop")
    print("README hero block:")
    print(hero(text), end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
