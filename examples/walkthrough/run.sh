#!/usr/bin/env bash
# Your first loop: take one correction through the whole loop, on toy data, with a toy agent.
#
# Usage:
#   bash examples/walkthrough/run.sh            from any folder; exits non-zero if a step fails
#   KEEP=1 bash examples/walkthrough/run.sh     keep the temp folder afterwards to look around
#
# Everything happens in a fresh temp folder that is removed at the end. HOME points into it, so
# your real home, agent setup and improve home are never touched: the default holding folder
# (~/.local/share/coach-loop/holding) and guard log (~/.cache/coach-guard.tsv) land in the temp
# home too. No network and no API key: the replay runs toy_agent.py through the command adapter.
# README.md explains each step.
set -Eeuo pipefail
unset CDPATH

HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)
COACH_KIT=$(cd "$HERE/../.." && pwd -P)
DAY0=2026-11-30     # the coach run; COACH_TODAY (with COACH_TEST=1) pins the date so the output matches README.md
DAY14=2026-12-14    # the 14-day check, and the second try
DAY28=2026-12-28    # the second try's check
SEED=trail-notes    # the answer_key.py seed; with it, L01 lands in train/ and L02 in holdout/
STEP=0

die() { echo "walkthrough: step $STEP: $*" >&2; exit 1; }
trap 'echo "walkthrough: step $STEP failed" >&2' ERR

command -v python3 >/dev/null || die "needs python3 (3.9 or newer) on PATH"
python3 -c 'import sys; sys.exit(sys.version_info < (3, 9))' || die "needs Python 3.9 or newer"
[ -x "$HERE/toy_agent.py" ] || die "toy_agent.py is not executable (chmod +x $HERE/toy_agent.py)"

WORK=$(mktemp -d /tmp/coach-walkthrough.XXXXXX)   # /tmp: COACH_TEST=1 counts only for a home in a temp folder
WORK=$(cd "$WORK" && pwd -P)
cleanup() {
  if [ "${KEEP:-}" = 1 ]; then
    echo "kept $WORK"
    return
  fi
  chmod -R u+w "$WORK" 2>/dev/null || true   # promote.py locks the answer key read-only
  rm -rf "$WORK"
}
trap cleanup EXIT

# A private world: HOME, the improve home and the replay run folders all live in WORK.
export HOME="$WORK/home"
export IMPROVE_HOME="$HOME/agents/improve"
export COACH_KIT
export REPLAY_ROOT="$WORK/replay-runs"
export COACH_TEST=1          # COACH_TODAY counts only in test mode; real runs take dates from the clock
export COACH_TODAY="$DAY0"
unset COACH_ROLE COACH_HOLDING COACH_HOOKS_CONFIG REPLAY_MODEL REPLAY_TIMEOUT REPLAY_CLAUDE
mkdir -p "$HOME/bin"
cd "$WORK"
TARGET="$HOME/agents/house-rules.md"

# Output helpers: paths print as ~/... and $COACH_KIT/..., so the output reads the same everywhere.
esc() { printf '%s' "$1" | sed 's|[]#.*$^[\]|\\&|g'; }
KIT_RE=$(esc "$COACH_KIT")
HOME_RE=$(esc "$HOME")
tidy() { sed -e "s#$KIT_RE#\$COACH_KIT#g" -e "s#$HOME_RE#~#g"; }
step() { STEP=$1; shift; printf '\n== step %s: %s\n' "$STEP" "$*"; }
show() {
  local line="" arg
  for arg in "$@"; do
    case "$arg" in
      *[!A-Za-z0-9_./=:,@%+-]*) line="$line '$arg'" ;;
      *) line="$line $arg" ;;
    esac
  done
  printf '$%s\n' "$line" | tidy
}
run() { show "$@"; "$@" 2>&1 | tidy; }
verifier() { show COACH_ROLE=verifier "$@"; COACH_ROLE=verifier "$@" 2>&1 | tidy; }
field() { sed -n "s/^$1: //p" "$2"; }

# week DAY: a toy week of work. The toy agent does 9 tasks (7 post drafts, then 2 post checks) under
# the rules file that is live now, ~/agents/house-rules.md, and each status update it writes is saved
# as ~/trail-notes/updates/DAY-<n>.md, for M01 to count. Nothing here sets a count: the counts follow
# from what the live rules say and what the toy agent does with them.
week() {
  local n prompt
  mkdir -p "$HOME/trail-notes/updates"
  for n in 1 2 3 4 5 6 7 8 9; do
    rm -rf "$WORK/task" && mkdir -p "$WORK/task"
    fixture "$WORK/task" > /dev/null
    if [ "$n" -le 7 ]; then
      prompt="Please draft a post about hike $n."
    else
      prompt="Check every post for a missing date line, then post a status update."
    fi
    printf '%s\n' "$prompt" > "$WORK/task.prompt"
    python3 "$HERE/toy_agent.py" --prompt-file "$WORK/task.prompt" --work "$WORK/task" --instructions "$TARGET" \
      > "$HOME/trail-notes/updates/$1-$n.md"
  done
}

# fixture DIR: write case L01-c1's fixture files into DIR and print its scenario.
fixture() {
  python3 - "$HERE/start/lessons/L01.md" "$1" <<'PY'
import json
import os
import re
import sys

text = open(sys.argv[1], encoding="utf-8").read()
case = json.loads(re.search(r"```json\n(.*?)\n```", text, re.S).group(1))
for rel, body in case["fixture"].items():
    path = os.path.join(sys.argv[2], rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(body)
print(case["scenario"])
PY
}

# reply LABEL RULES: the toy agent's real status update for case L01-c1 when RULES is its rules file,
# in a fresh copy of the case's fixture, with its word count.
reply() {
  local out
  rm -rf "$WORK/reply" && mkdir -p "$WORK/reply"
  fixture "$WORK/reply" > "$WORK/reply.prompt"
  out=$(python3 "$HERE/toy_agent.py" --prompt-file "$WORK/reply.prompt" --work "$WORK/reply" --instructions "$2")
  echo "$1, $(printf '%s' "$out" | wc -w | tr -d ' ') words:"
  printf '%s\n' "$out"
}

step 1 "set up your rules, an improve home and the answer key"
run cp -R "$HERE/start/agents" "$HOME/agents"
run cp -R "$HERE/start/improve" "$IMPROVE_HOME"
run ln -s "$HERE/toy_agent.py" "$HOME/bin/toy-agent"
run ln -s "$HERE/count_long_updates.py" "$HOME/bin/count-long-updates.py"
run python3 "$COACH_KIT/scripts/init.py"
run python3 "$COACH_KIT/scripts/answer_key.py" add "$HERE/start/lessons/L01.md" "$HERE/start/lessons/L02.md" --seed "$SEED"
run python3 "$COACH_KIT/scripts/answer_key.py" stats
run cat "$IMPROVE_HOME/answer-key/measures.md"
week 2026-11-27   # the week before, under the rules as they are
run python3 "$HOME/bin/count-long-updates.py" --days 7
# The target's slug names its candidate, score, replay and versions folders. Its last 12 hex come
# from the full path, so they differ on every run (the temp home is new each time).
SLUG=$(python3 "$COACH_KIT/scripts/_common.py" --slug "$TARGET")
CAND="$IMPROVE_HOME/candidates/$SLUG.candidate.md"
SCORE="$IMPROVE_HOME/candidates/$SLUG.score"
VERSIONS="$IMPROVE_HOME/versions/$SLUG"

step 2 "find the correction and the rule it is about"
run cat "$IMPROVE_HOME/inbox/2026-11-27-status-updates.md"
run grep -n -F '**H1**' "$TARGET"

step 3 "let the coach draft ONE candidate for house-rules.md, and dry-run it on the train case"
BASE_SHA=$(python3 -c 'import hashlib,sys; print(hashlib.sha256(open(sys.argv[1],"rb").read()).hexdigest())' "$TARGET")
echo "base_sha256 is the sha256 of ~/agents/house-rules.md now: $BASE_SHA"
cat > "$CAND" <<EOF
---
target: ~/agents/house-rules.md
domain: rules
lesson: L01
kind: length
producer: coach
backing: explicit-repeated
evidence: 3 corrections in 2 weeks
number: M01 status updates over 120 words in the last 7 days
priority: 1
base_sha256: $BASE_SHA
change: cap post-check status updates at 120 words
---
<<<<<<< FIND
- **H1** Keep it short.
=======
- **H1** Keep it short. After a post check, the status update is 120 words or fewer: what changed and where.
>>>>>>> REPLACE
EOF
run cat "$CAND"
run python3 "$COACH_KIT/scripts/replay.py" --cases "$IMPROVE_HOME/answer-key/train/L01.md" "$CAND"
echo "check results of the coach's dry run, in replays/$SLUG/results.json (train cases only):"
python3 - "$IMPROVE_HOME/replays/$SLUG/results.json" <<'PY'
import json
import sys

with open(sys.argv[1], encoding="utf-8") as fh:
    cases = json.load(fh)["cases"]
for case in cases:
    for side in ("live", "candidate"):
        checks = ", ".join(f"{name} {status}" for name, status in case["checks"][side])
        print(f"  {case['id']} {side}: {case[side]} ({checks})")
PY

step 4 "score it in a fresh verifier session: replay live and candidate on the whole key, then score"
verifier python3 "$COACH_KIT/scripts/verify.py" validate
verifier python3 "$COACH_KIT/scripts/verify.py" replay "$CAND"
LIVE=$(field replay_live "$SCORE")
MINE=$(field replay_candidate "$SCORE")
STATUS=$(field replay_status "$SCORE")
MODEL=$(field replay_model "$SCORE")
RUNS=$(field replay_runs "$SCORE")
[ "$STATUS" = PASS ] || echo "the replay status is $STATUS: the verifier scores it anyway, and the gates decide"
# The verifier writes one result line per case of the key: "<case id> <live> <candidate>". Every
# case here has a replay block, so its results are the replay's: the train cases from
# replay_per_case, the holdout cases (whose ids only the verifier reads) from replay_holdout's
# counts. In real use the verifier judges each case itself; the toy key has one held case, so the
# counts say which.
RESULTS=$(COACH_ROLE=verifier python3 "$COACH_KIT/scripts/verify.py" holdout | python3 -c '
import sys
per, held = sys.argv[1], sys.argv[2]
mark = lambda f: "PASS" if 2 * int(f.split("/")[0]) > int(f.split("/")[1]) else "FAIL"
for entry in per.split(","):
    case, live, cand = entry.split(":")
    print(case, mark(live), mark(cand))
ids = [line.split()[1] for line in sys.stdin if line.startswith("## ")]
live, cand = (int(side.split("/")[0]) for side in held.split(":"))
for n, case in enumerate(ids):
    print(case, "PASS" if n < live else "FAIL", "PASS" if n < cand else "FAIL")
' "$(field replay_per_case "$SCORE")" "$(field replay_holdout "$SCORE")")
echo "the verifier's results: $(printf '%s\n' "$RESULTS" | wc -l | tr -d ' ') lines, one per case of the key"
printf '%s\n' "$RESULTS" | verifier python3 "$COACH_KIT/scripts/verify.py" score "$CAND" --results - --backing explicit-repeated
run cat "$SCORE"
CASES=$(field cases "$SCORE")
FAILED=$(field failed "$SCORE")
RESULT=$(field result "$SCORE")

step 5 "promote through the gates at level 3"
run cat "$IMPROVE_HOME/LEVEL"
run python3 "$COACH_KIT/scripts/promote.py" --check --level 3 "$CAND" "$TARGET"
run python3 "$COACH_KIT/scripts/promote.py" --level 3 "$CAND" "$TARGET"

step 6 "read the ledger row and the old version"
# tail -n +3 skips the two header lines (the column names are in templates/ledger.md)
run tail -n +3 "$IMPROVE_HOME/ledger.md"
run ls -1 "$VERSIONS"
set -- "$VERSIONS"/*.before
BEFORE=$1
if [ "$#" -ne 1 ] || [ ! -f "$BEFORE" ]; then
  die "expected one .before file in $VERSIONS"
fi
STAMP=$(basename "$BEFORE" .before)
grep -q -F "(version $STAMP, before_sha256 " "$IMPROVE_HOME/ledger.md" || die "the ledger row does not name version $STAMP"
BASELINE=$(field baseline "${BEFORE%.before}.target")
[ "$BASELINE" = 9 ] || die "promote.py counted a baseline of $BASELINE, not 9"
show diff -u --label before --label after "$BEFORE" "$TARGET"
rc=0
diff -u --label before --label after "$BEFORE" "$TARGET" > "$WORK/diff.txt" || rc=$?
[ "$rc" -eq 1 ] || die "house-rules.md did not change (diff exit $rc)"
tidy < "$WORK/diff.txt"
run python3 "$COACH_KIT/scripts/promote.py" --due
run python3 "$COACH_KIT/scripts/promote.py" --verify-ledger

step 7 "14 days later: the check counts again, and reverts when the number did not move"
export COACH_TODAY="$DAY14"
week 2026-12-10   # a week under the first try, which speaks of post checks only
run python3 "$COACH_KIT/scripts/promote.py" --due
run python3 "$COACH_KIT/scripts/promote.py" --due --apply
C14=$(python3 "$HOME/bin/count-long-updates.py" --days 7)
echo "- $DAY14: M01 went from $BASELINE to $C14, too little, the check reverted it (its rule named post checks only)" \
  >> "$IMPROVE_HOME/rejected/$SLUG.md"
run tail -n +3 "$IMPROVE_HOME/ledger.md"
cmp -s "$TARGET" "$HERE/start/agents/house-rules.md" || die "house-rules.md is not the original text after the revert"
echo "house-rules.md is the original text again, and free for the next change: a reverted change locks nothing"

step 8 "the other ending: a second try that you approve, and the check keeps it"
BASE_SHA=$(python3 -c 'import hashlib,sys; print(hashlib.sha256(open(sys.argv[1],"rb").read()).hexdigest())' "$TARGET")
CAND2="$IMPROVE_HOME/candidates/$SLUG-2.candidate.md"
cat > "$CAND2" <<EOF
---
target: ~/agents/house-rules.md
domain: rules
lesson: L01
kind: length
producer: coach
backing: explicit-repeated
evidence: 3 corrections in 2 weeks, and the first try did not move M01
number: M01 status updates over 120 words in the last 7 days
base_sha256: $BASE_SHA
change: status updates lead with what changed, in 120 words or fewer
---
<<<<<<< FIND
- **H1** Keep it short.
=======
- **H1** Keep it short. A status update starts with what changed, then where, in 120 words or fewer.
>>>>>>> REPLACE
EOF
run python3 "$COACH_KIT/scripts/promote.py" --level 2 --approved robin-yes-2026-12-14 "$CAND2" "$TARGET"
{ diff -u --label before --label after "$HERE/start/agents/house-rules.md" "$TARGET" || true; } | grep '^[-+]- ' | tidy
echo "the toy agent's status update for case L01-c1, before and after the change:"
reply "with the old rules" "$HERE/start/agents/house-rules.md"
reply "with the new rule" "$TARGET"
export COACH_TODAY="$DAY28"
week 2026-12-24   # a week under the second try, which speaks of every status update
C28=$(python3 "$HOME/bin/count-long-updates.py" --days 7)
run python3 "$COACH_KIT/scripts/promote.py" --due --apply
run tail -n +3 "$IMPROVE_HOME/ledger.md"
grep -q -F "status update starts with what changed" "$TARGET" || die "the second try is not live after the check"
run python3 "$COACH_KIT/scripts/promote.py" --verify-ledger

step 9 "what your first loop did"
cat <<EOF
- correction: status updates too long (kind: length), 3 times in 2 weeks
- candidate:  cap post-check status updates at 120 words, one changed line in ~/agents/house-rules.md
- verifier:   $RESULT on $CASES cases (train and holdout), failed $FAILED, counted from its per-case results
- replay:     $STATUS on $MODEL, the model in config.json, $RUNS runs per side, so it counts for level 3
- promoted:   automatically at level 3 on $DAY0; promote.py counted the baseline itself: M01 $BASELINE
- $DAY14: promote.py --due --apply counted M01 again, $C14 (its rule named post checks, and most updates were drafts): reverted
- second try: approved at level 2 on $DAY14; on $DAY28 M01 counted $C28 (the toy agent kept every update short): kept
walkthrough: all 9 steps passed
EOF
