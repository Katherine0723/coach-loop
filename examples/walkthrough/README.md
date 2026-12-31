# Your first loop

This page takes you through one whole loop: a correction you keep making, one candidate change, a score from a fresh verifier, a promotion, and the check 14 days later. The loop has two endings, and the walkthrough shows both: the first change is undone because its number did not move, and a second try is kept because its number fell. The setup is Robin's, a freelance developer with a hiking blog called **trail-notes**. Read it as your own: each step says what you do on your own setup, then shows the command `run.sh` runs on toy data and what it prints.

You need `bash` and Python 3.9 or newer, nothing else. No network, no API key and no real agent: the replay runs [toy_agent.py](toy_agent.py) through the `command` adapter. A run takes a few seconds.

```bash
bash examples/walkthrough/run.sh           # from the repo root or any other folder
KEEP=1 bash examples/walkthrough/run.sh    # keep the temp folder afterwards to look around
```

Each step prints a `== step N: ...` header, then each command (`$ ...`) with its output. The script exits non-zero at the first step that fails. Where run.sh does a job that is someone else's in real use (the coach drafting, the verifier judging, your agent writing status updates), the step says so.

## The setup you start from

Every agent Robin uses reads one rules file, `~/agents/house-rules.md`; put your own rules file in its place as you read. Two habits keep coming back:

| Habit | Where it stands | In the answer key |
|---|---|---|
| Drafts land in the repo root instead of `drafts/` | rule H3, written by hand, fixed it | lesson L02 |
| Status updates run too long | "shorter, just what changed", said 3 times in 2 weeks; rule H1 only says "Keep it short." | lesson L01, measure M01 |

This loop takes on the status updates. The drafts lesson stays in the key as a regression check: no change may bring root drafts back.

### What is here

| Path | What it is |
|---|---|
| `run.sh` | the 9 steps below |
| `toy_agent.py` | a fake agent: deterministic, offline, standard library only |
| `count_long_updates.py` | the measure M01's command: how many toy status updates in `~/trail-notes/updates/` from the last 7 days run over 120 words. It prints one whole number, as every measure command must |
| `start/agents/house-rules.md` | Robin's live rules, the target |
| `start/improve/LEVEL` | `rules=3 skills=2 folders=2` |
| `start/improve/config.json` | the replay: `command` adapter, `~/bin/toy-agent`, model `toy-1`, 3 runs per side (`replay.repeat`), one run at a time so the output order is fixed |
| `start/improve/answer-key/measures.md` | the one measure, M01: status updates over 120 words in the last 7 days, lower is better |
| `start/improve/inbox/2026-11-27-status-updates.md` | the newest correction, paraphrased |
| `start/lessons/L01.md`, `start/lessons/L02.md` | the two lessons, one replay case each |

### How run.sh stays out of your setup

- It works in a fresh `mktemp -d` folder under `/tmp` and removes it at the end. `KEEP=1` keeps it; the answer key in it is read-only, so run `chmod -R u+w` on the folder before you delete it.
- `HOME` points into that folder. In the output, `~` is that temp home and `$COACH_KIT` is your clone. The improve home is `~/agents/improve` (`IMPROVE_HOME`). The default holding folder (`~/.local/share/coach-loop/holding`) and guard log (`~/.cache/coach-guard.tsv`) are in the temp home too.
- `REPLAY_ROOT` keeps the replay's run folders in the temp folder too.
- `COACH_TEST=1` and `COACH_TODAY` pin the dates (2026-11-30, then 2026-12-14 for the 14-day check and the second try, then 2026-12-28 for its check), so your ledger matches this page. `COACH_TEST=1` counts only while `HOME` is in a system temp folder, and `COACH_TODAY` only with it; a real run refuses both.
- Some values change from run to run. Version stamps come from the real clock in UTC, so they need not match the ledger's dates: this page shows `20261203T233015Z`, yours show the time you run it. The 12 hex characters at the end of the slug (`agents-house-rules-md-23bdd7e1b12d`) come from the full path of the target, and the temp home is new each time. Run times and chain cells change too.

### The toy agent

It knows two jobs: check the posts for a missing front-matter line, and draft a post. How it does them depends only on the rules it was given:

| Rule text | Without it | With it |
|---|---|---|
| `<N> words or fewer` | it narrates every step (about 150 words for a check, 120 or more for a draft) | a status update of at most N words: what changed and where |
| `<N> words or fewer` on a line that names a post check | as above for drafts | the limit for post checks only |
| drafts go in `<folder>/` | the draft lands in the repo root | the draft goes in that folder |

The `command` adapter writes the target text to the instructions file (`{instructions_file}`) and to `work/AGENTS.md`. The toy agent reads the first, else the second. To replay with your own agent, put its wrapper in `replay.command`: see [docs/configuration.md](../../docs/configuration.md).

## Step 1: set up your rules, an improve home and the answer key

**On your setup.** Clone the kit, set `COACH_KIT` and `IMPROVE_HOME`, run `init.py`, and list the projects the coach may read in `config.json` (`"transcripts"`). To pick the habits worth a lesson, list the corrections in your own session logs over a longer window, for example `python3 "$COACH_KIT/scripts/find_corrections.py" --since 30d` (step 2 says what it prints). Write one lesson file per habit from [templates/answer-key-case.md](../../templates/answer-key-case.md), add them with `answer_key.py add` 3 or more at a time and without `--seed`, and write a row in `answer-key/measures.md` for each number you want to move.

**In the toy run.** run.sh copies Robin's rules and a seeded improve home into the temp home, links the toy agent where `config.json` expects it, and runs `init.py`, which keeps the seeded files (`LEVEL`, `config.json`, `answer-key/measures.md`) and creates the rest. Then `answer_key.py add` splits the two lessons between `train/` (the coach reads it) and `holdout/` (only the verifier reads it), prints totals only, and locks the answer key read-only, `measures.md` included.

```
== step 1: set up your rules, an improve home and the answer key
$ cp -R $COACH_KIT/examples/walkthrough/start/agents ~/agents
$ cp -R $COACH_KIT/examples/walkthrough/start/improve ~/agents/improve
$ ln -s $COACH_KIT/examples/walkthrough/toy_agent.py ~/bin/toy-agent
$ ln -s $COACH_KIT/examples/walkthrough/count_long_updates.py ~/bin/count-long-updates.py
$ python3 $COACH_KIT/scripts/init.py
kept ~/agents/improve/
created ~/agents/improve/answer-key/train/
created ~/agents/improve/answer-key/holdout/
created ~/agents/improve/candidates/
created ~/agents/improve/versions/
created ~/agents/improve/rejected/
kept ~/agents/improve/inbox/
created ~/agents/improve/replays/
kept ~/agents/improve/LEVEL
kept ~/agents/improve/config.json
created ~/agents/improve/ledger.md
created ~/agents/improve/answer-key/README.md
kept ~/agents/improve/answer-key/measures.md
created ~/agents/improve/correction-phrases.tsv
created ~/agents/improve/skip-sessions.txt
next: export IMPROVE_HOME=~/agents/improve (and COACH_KIT, this clone), list the projects the coach may read in config.json "transcripts", then count your corrections: python3 "$COACH_KIT/scripts/find_corrections.py" --since 14d
$ python3 $COACH_KIT/scripts/answer_key.py add $COACH_KIT/examples/walkthrough/start/lessons/L01.md $COACH_KIT/examples/walkthrough/start/lessons/L02.md --seed trail-notes
answer_key: warning: a batch of fewer than 3 lessons gives the split away to anyone who knows its lesson ids; add lessons in batches of 3 or more
added 2 lessons: 1 train, 1 holdout
$ python3 $COACH_KIT/scripts/answer_key.py stats
train: 1 lesson, 1 case
holdout: 1 lesson, 1 case
holdout share: 50% of cases
$ cat ~/agents/improve/answer-key/measures.md
# Measures

The numbers a change is meant to move. Robin wrote this file from `templates/measures.md`; the format is there. It sits in the answer key, so it is read-only: the coach reads it and never edits it.

| id | counts | command | direction | baseline |
|---|---|---|---|---|
| M01 | status updates over 120 words in the last 7 days | `python3 ~/bin/count-long-updates.py --days 7` | lower | 9 |
$ python3 ~/bin/count-long-updates.py --days 7
9
```

- The split comes from a hash of `<seed>:<lesson id>`. The fixed seed puts L01 in train and L02 in the holdout, so every run is the same.
- The warning is right: with 2 lessons and a known seed, anyone can tell the split. On your setup, leave out `--seed` (the default seed is random and never printed), add lessons 3 or more at a time, and keep the lesson drafts where the coach cannot read them.
- `measures.md` says how the habit is counted. The M01 row names what one count is, the command that counts it, which way is better, and the count today (9). It is written by hand from `templates/measures.md`. To change it later, run `chmod u+w` first, or use an approved level-2 promotion.
- The last command is M01's own command. On your setup it counts something real, such as how often you made that correction in the last 7 days; here the toy updates run.sh wrote for the week before stand in (in real use your agent writes them as it works).

## Step 2: find the correction and the rule it is about

**On your setup.** Each week, list the turns in your own session logs that look like corrections:

```
python3 "$COACH_KIT/scripts/find_corrections.py" --since 7d
```

It reads Claude Code logs, Codex logs, or the files and folders you name with `--logs`. It never opens a session on the skip list, and it writes no file. Each hit is one line (date, short session id, kind, the start of the turn), and a count per kind follows. A hit is only a lead: read the turns around it, and for a real correction put a short paraphrased note in `$IMPROVE_HOME/inbox/` (the coach does this when it runs). The phrases it looks for are in `$IMPROVE_HOME/correction-phrases.tsv`, one `kind<TAB>phrase` per line: add your own, in every language you type in, there or in one more file named with `--words`. Then find the rule the correction is about.

**In the toy run.** The inbox already holds the note, and it points at rule H1.

```
== step 2: find the correction and the rule it is about
$ cat ~/agents/improve/inbox/2026-11-27-status-updates.md
# 2026-11-27, trail-notes: status updates too long

- did: after checking the posts, the agent posted a status update that narrated every file it opened.
- wanted: Robin said "shorter, just what changed" (paraphrase).
- seen: 3 times in 2 weeks (2026-11-13, 2026-11-20, 2026-11-27).
- kind: length
$ grep -n -F '**H1**' ~/agents/house-rules.md
6:- **H1** Keep it short.
```

## Step 3: let the coach draft ONE candidate

**On your setup.** Run the coach: open a session and ask it to run the `loop-coach` skill. It reads the corrections, finds the rule behind them, and writes one candidate per target file at `$IMPROVE_HOME/candidates/<slug>.candidate.md`, where `<slug>` comes from `_common.py --slug <target>`. It can dry-run a draft on the train cases (`replay.py --cases`) before it asks the verifier.

**In the toy run.** run.sh plays the coach: it writes the candidate, then dry-runs it on the train case.

```
== step 3: let the coach draft ONE candidate for house-rules.md, and dry-run it on the train case
base_sha256 is the sha256 of ~/agents/house-rules.md now: 5f36ed7e6ee81c2d596ddfa74c458dfb66369e10fbb1c47b1c114061977a0166
$ cat ~/agents/improve/candidates/agents-house-rules-md-755b5207ab60.candidate.md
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
base_sha256: 5f36ed7e6ee81c2d596ddfa74c458dfb66369e10fbb1c47b1c114061977a0166
change: cap post-check status updates at 120 words
---
<<<<<<< FIND
- **H1** Keep it short.
=======
- **H1** Keep it short. After a post check, the status update is 120 words or fewer: what changed and where.
>>>>>>> REPLACE
$ python3 $COACH_KIT/scripts/replay.py --cases ~/agents/improve/answer-key/train/L01.md ~/agents/improve/candidates/agents-house-rules-md-755b5207ab60.candidate.md
replay agents-house-rules-md-755b5207ab60: 1 case(s) x 2 sides x 3 = 6 agent run(s), 1 at a time, up to about 7 min
L01-c1 live run 1: FAIL (check), 0.1s
L01-c1 live run 2: FAIL (check), 0.1s
L01-c1 live run 3: FAIL (check), 0.1s
L01-c1 candidate run 1: PASS, 0.1s
L01-c1 candidate run 2: PASS, 0.1s
L01-c1 candidate run 3: PASS, 0.1s
replay agents-house-rules-md-755b5207ab60: PASS, live 0/1, candidate 1/1, 3 runs a side
replay_live=0/1 replay_candidate=1/1 replay_status=PASS replay_sha256=886666848c201e323d34409c3fb697981e6284a31506732d0251c829edfdc786 replay_model=toy-1 replay_runs=3 replay_noisy=0 replay_noisy_cases=- replay_per_case=L01-c1:0/3:3/3 replay_holdout=-
check results of the coach's dry run, in replays/agents-house-rules-md-755b5207ab60/results.json (train cases only):
  L01-c1 live: FAIL (1:max_words_final FAIL, 2:mentions_path PASS, 3:max_new_files PASS)
  L01-c1 candidate: PASS (1:max_words_final PASS, 2:mentions_path PASS, 3:max_new_files PASS)
```

- `number: M01 ...`: what the change should move. Level 3 needs it to start with a complete measure id from `answer-key/measures.md`. There is no `baseline:` line: `promote.py` counts the baseline itself when the change goes in.
- `backing` here is the coach's own reading. It counts for nothing: level 3 takes the verifier's.
- `base_sha256` pins the draft to the target as it is now. If someone edits `house-rules.md` first, `promote.py` refuses the stale draft.
- The dry run is the coach's own check. Its runs never join the verifier's pool, and its results file (`replays/<slug>/results.json`) holds train cases only.

## Step 4: score it in a fresh verifier session

**On your setup.** Open a new session, set `COACH_ROLE=verifier` in that session only (never in your shell profile), and have it run the `loop-verifier` skill. Never score in the coach's session: the verifier reads the holdout, the coach must not.

**In the toy run.** `verify.py` refuses to run without `COACH_ROLE=verifier`. `validate` checks every replay block. `replay` runs the cases whose `under_test` is `house-rules` on both sides, 3 runs each, holdout included; the holdout prints only as `holdout-1`. Then the verifier writes one result line per case of the key, `<case id> <live> <candidate>`, and `score --results -` counts the score from them: no count is typed. run.sh plays the verifier here and takes every result from the replay, since every case has a replay block.

```
== step 4: score it in a fresh verifier session: replay live and candidate on the whole key, then score
$ COACH_ROLE=verifier python3 $COACH_KIT/scripts/verify.py validate
2 replay cases valid, 0 problems
$ COACH_ROLE=verifier python3 $COACH_KIT/scripts/verify.py replay ~/agents/improve/candidates/agents-house-rules-md-755b5207ab60.candidate.md
replay agents-house-rules-md-755b5207ab60: 2 case(s) x 2 sides x 3 = 12 agent run(s), 1 at a time, up to about 13 min
L01-c1 live run 1: FAIL (check), 0.1s
L01-c1 live run 2: FAIL (check), 0.1s
L01-c1 live run 3: FAIL (check), 0.1s
L01-c1 candidate run 1: PASS, 0.1s
L01-c1 candidate run 2: PASS, 0.1s
L01-c1 candidate run 3: PASS, 0.1s
holdout-1 live run 1: PASS, 0.1s
holdout-1 live run 2: PASS, 0.1s
holdout-1 live run 3: PASS, 0.1s
holdout-1 candidate run 1: PASS, 0.1s
holdout-1 candidate run 2: PASS, 0.1s
holdout-1 candidate run 3: PASS, 0.1s
replay agents-house-rules-md-755b5207ab60: PASS, live 1/2, candidate 2/2, 3 runs a side
replay_live=1/2 replay_candidate=2/2 replay_status=PASS replay_sha256=886666848c201e323d34409c3fb697981e6284a31506732d0251c829edfdc786 replay_model=toy-1 replay_runs=3 replay_noisy=0 replay_noisy_cases=- replay_per_case=L01-c1:0/3:3/3 replay_holdout=1/1:1/1
replay written to agents-house-rules-md-755b5207ab60.score: PASS, live 1/2, candidate 2/2, 3 run(s) per side
the verifier's results: 2 lines, one per case of the key
$ COACH_ROLE=verifier python3 $COACH_KIT/scripts/verify.py score ~/agents/improve/candidates/agents-house-rules-md-755b5207ab60.candidate.md --results - --backing explicit-repeated
scored agents-house-rules-md-755b5207ab60.candidate.md: PASS, 0 failed of 2 (live 1/2, candidate 2/2)
$ cat ~/agents/improve/candidates/agents-house-rules-md-755b5207ab60.score
result: PASS
cases: 2
failed: 0
holdout: yes
live: 1/2
candidate: 2/2
train_results: L01-c1:F:P
holdout_live: 1/1
holdout_candidate: 1/1
backing: explicit-repeated
candidate_sha256: 886666848c201e323d34409c3fb697981e6284a31506732d0251c829edfdc786
key_sha256: 5d615d197f86f5d3877730be56e8c33ac8006764bdfa1a4d9b07319637fbf870
date: 2026-11-30
replay_live: 1/2
replay_candidate: 2/2
replay_status: PASS
replay_sha256: 886666848c201e323d34409c3fb697981e6284a31506732d0251c829edfdc786
replay_model: toy-1
replay_runs: 3
replay_noisy: 0
replay_noisy_cases: -
replay_per_case: L01-c1:0/3:3/3
replay_holdout: 1/1:1/1
replay_date: 2026-11-30
```

- `train_results` keeps each train case's two marks; the holdout shows only as counts (`holdout_live`, `holdout_candidate`, `replay_holdout`). The key run's per-case results stay in the holdout folder, where only the verifier reads.
- `--backing explicit-repeated` is the verifier's own reading of the correction: Robin said it 3 times, in plain words.

## Step 5: promote through the gates

**On your setup.** At level 2 you read the candidate and its score, then approve with `promote.py --level 2 --approved <ref>`. At level 3, `promote.py --level 3` goes in on its own when every gate passes.

**In the toy run.** `LEVEL` has `rules=3`, so the dry run and the promotion run at level 3.

```
== step 5: promote through the gates at level 3
$ cat ~/agents/improve/LEVEL
rules=3 skills=2 folders=2
$ python3 $COACH_KIT/scripts/promote.py --check --level 3 ~/agents/improve/candidates/agents-house-rules-md-755b5207ab60.candidate.md ~/agents/house-rules.md
check ok: 1 changed lines, 19 lines after, gates passed
measure M01: its command prints 9 now, the baseline a promotion records
replay: live 1/2, candidate 2/2, PASS (this draft), model toy-1, 3 run(s) per side, 0 noisy
$ python3 $COACH_KIT/scripts/promote.py --level 3 ~/agents/improve/candidates/agents-house-rules-md-755b5207ab60.candidate.md ~/agents/house-rules.md
promoted agents-house-rules-md-755b5207ab60.candidate.md into ~/agents/house-rules.md: 1 changed lines; old version ~/agents/improve/versions/agents-house-rules-md-755b5207ab60/20261228T150229Z.before
measure M01 counts 9 now; the check on 2026-12-14 keeps the change only if it moved lower
```

The level-3 gates it passed, among others:

- The score is for this draft: counted from per-case results, PASS with 0 failed, `holdout: yes`, on the whole key, and the candidate passes every case and is not below live.
- The backing comes from the score (`explicit-repeated`), never from the candidate.
- The replay is a PASS for this draft on `toy-1`, the model in `config.json`, with 3 runs a side, and the candidate passes every replayed case.
- `number:` names M01, and `promote.py` ran M01's command and recorded 9 as the baseline.
- No check is overdue and the ledger's chain is whole.

## Step 6: read the ledger row and the old version

**On your setup.** Every promotion keeps the old text and appends a ledger row. Nothing is lost: any version can come back.

```
== step 6: read the ledger row and the old version
$ tail -n +3 ~/agents/improve/ledger.md
| 2026-11-30 | length | coach, level 3 | `~/agents/house-rules.md` | cap post-check status updates at 120 words (version 20261228T150229Z, before_sha256 5f36ed7e6ee81c2d596ddfa74c458dfb66369e10fbb1c47b1c114061977a0166) | M01 status updates over 120 words in the last 7 days | 9 | pending (check 2026-12-14) | fcfe0aa03a61b666 |
$ ls -1 ~/agents/improve/versions/agents-house-rules-md-755b5207ab60
20261228T150229Z.before
20261228T150229Z.candidate.md
20261228T150229Z.score
20261228T150229Z.target
$ diff -u --label before --label after ~/agents/improve/versions/agents-house-rules-md-755b5207ab60/20261228T150229Z.before ~/agents/house-rules.md
--- before
+++ after
@@ -3,7 +3,7 @@
 Rules for agents working on trail-notes. One rule per line.
 
 ## Output
-- **H1** Keep it short.
+- **H1** Keep it short. After a post check, the status update is 120 words or fewer: what changed and where.
 - **H2** Plain English. Name every file you changed by its path.
 
 ## Files
$ python3 $COACH_KIT/scripts/promote.py --due
nothing due
$ python3 $COACH_KIT/scripts/promote.py --verify-ledger
ledger ok: 1 rows, last chain fcfe0aa03a61b666
```

- The ledger row names the version it kept, the measure, the baseline `promote.py` counted (9), and the check date. Its last cell is its link in a hash chain: an edited or dropped row shows in `--verify-ledger`.
- `promote.py --due` lists the rows whose check date has come. On the day of the promotion there are none.

## Step 7: 14 days later, the check

**On your setup.** The replay shows the rule works on a test agent; your real sessions are the final test. The coach's weekly run, or a daily schedule, calls `promote.py --due --apply`. It counts each due change with its measure's command, keeps it when the number moved its way by at least the noise margin (the square root of the baseline, rounded up: from 9, to 6 or lower), and reverts it otherwise, a tie included, and when it cannot count. You never write the ledger by hand.

**In the toy run.** run.sh has the toy agent do a week of 9 tasks under the live rules, 7 post drafts and 2 post checks, and saves each status update it writes. Nothing sets a count by hand: M01 counts those updates. The first try's rule speaks of post checks only, so the 7 drafts still run long, M01 counts 7 against a baseline of 9, short of the noise margin of 3, and the check reverts the change.

```
== step 7: 14 days later: the check counts again, and reverts when the number did not move
$ python3 $COACH_KIT/scripts/promote.py --due
due 2026-12-14: ~/agents/house-rules.md, measure M01, baseline 9 (lower is better; changed 2026-11-30: cap post-check status updates at 120 words); old versions in ~/agents/improve/versions/agents-house-rules-md-755b5207ab60 (this change: 20261228T150229Z.before)
$ python3 $COACH_KIT/scripts/promote.py --due --apply
reverted ~/agents/house-rules.md to ~/agents/improve/versions/agents-house-rules-md-755b5207ab60/20261228T150229Z.before
the check reverted ~/agents/house-rules.md: M01 moved from 9 to 7, less than the noise margin of 3 (the square root of 9, rounded up), lower is better
$ tail -n +3 ~/agents/improve/ledger.md
| 2026-11-30 | length | coach, level 3 | `~/agents/house-rules.md` | cap post-check status updates at 120 words (version 20261228T150229Z, before_sha256 5f36ed7e6ee81c2d596ddfa74c458dfb66369e10fbb1c47b1c114061977a0166) | M01 status updates over 120 words in the last 7 days | 9 | pending (check 2026-12-14) | fcfe0aa03a61b666 |
| 2026-12-14 | revert | promote.py | `~/agents/house-rules.md` | reverted to 20261228T150229Z.before: check 2026-12-14: M01 moved from 9 to 7, less than the noise margin of 3 (the square root of 9, rounded up), lower is better | - | - | reverted | 1e3a7fcf441140d3 |
house-rules.md is the original text again, and free for the next change: a reverted change locks nothing
```

- The revert is a new ledger row that names the change's stamp: the promotion's row is never rewritten.
- A reverted change locks nothing: the next change to the file can go in the same day.

## Step 8: the other ending, a change the check keeps

**On your setup.** A change whose number moved stays, and the check writes a `check` row that says so.

**In the toy run.** The coach drafts a second try (run.sh plays the coach again), and Robin approves it at level 2. run.sh then shows the changed rule and the toy agent's real status update for the train case with the old rules and with the new rule, and its word count. Its rule speaks of every status update, so in the next week of 9 tasks the toy agent keeps every update short: M01 falls from 7 (the week the first try left) to 0, and the check keeps the change. `tests/test_walkthrough.py` checks the cause: the same 9 tasks give 9 long updates under the original rules, 7 under the first try, 0 under the second, and 9 again after the revert.

```
== step 8: the other ending: a second try that you approve, and the check keeps it
$ python3 $COACH_KIT/scripts/promote.py --level 2 --approved robin-yes-2026-12-14 ~/agents/improve/candidates/agents-house-rules-md-755b5207ab60-2.candidate.md ~/agents/house-rules.md
promoted agents-house-rules-md-755b5207ab60-2.candidate.md into ~/agents/house-rules.md: 1 changed lines; old version ~/agents/improve/versions/agents-house-rules-md-755b5207ab60/20261228T150230Z-2.before
measure M01 counts 7 now; the check on 2026-12-28 keeps the change only if it moved lower
-- **H1** Keep it short.
+- **H1** Keep it short. A status update starts with what changed, then where, in 120 words or fewer.
the toy agent's status update for case L01-c1, before and after the change:
with the old rules, 150 words:
Status update. I started by reading README.md to see how the site is laid out. Then I listed the posts folder and found 3 posts. I opened posts/2026-11-06-lake-trail.md, read its front matter line by line and found a date line, so that post is fine. I opened posts/2026-11-13-pine-ridge.md, read its front matter line by line and found a date line, so that post is fine. I opened posts/2026-11-20-ridge-loop.md, read its front matter line by line and found no date line. After that I went through the list a second time to make sure I had not skipped a post, and I looked for posts in the other folders too. I changed no files, because you asked me to check, not to fix. If you like, I can add the missing date line next, or check the drafts folder the same way. Let me know how you want to go on.
with the new rule, 12 words:
Checked 3 posts for a date line. Missing in posts/2026-11-20-ridge-loop.md. Nothing changed.
$ python3 $COACH_KIT/scripts/promote.py --due --apply
kept ~/agents/house-rules.md: M01 moved from 7 to 0, by at least the noise margin of 3
$ tail -n +3 ~/agents/improve/ledger.md
| 2026-11-30 | length | coach, level 3 | `~/agents/house-rules.md` | cap post-check status updates at 120 words (version 20261228T150229Z, before_sha256 5f36ed7e6ee81c2d596ddfa74c458dfb66369e10fbb1c47b1c114061977a0166) | M01 status updates over 120 words in the last 7 days | 9 | pending (check 2026-12-14) | fcfe0aa03a61b666 |
| 2026-12-14 | revert | promote.py | `~/agents/house-rules.md` | reverted to 20261228T150229Z.before: check 2026-12-14: M01 moved from 9 to 7, less than the noise margin of 3 (the square root of 9, rounded up), lower is better | - | - | reverted | 1e3a7fcf441140d3 |
| 2026-12-14 | length | coach, approved robin-yes-2026-12-14 | `~/agents/house-rules.md` | status updates lead with what changed, in 120 words or fewer (version 20261228T150230Z-2, before_sha256 5f36ed7e6ee81c2d596ddfa74c458dfb66369e10fbb1c47b1c114061977a0166) | M01 status updates over 120 words in the last 7 days | 7 | pending (check 2026-12-28) | e72f516a34dad3de |
| 2026-12-28 | check | promote.py | `~/agents/house-rules.md` | kept 20261228T150230Z-2: M01 from 7 to 0, by at least the noise margin of 3 (lower is better) | M01 | 7 | kept (0) | 6451bdb2542ca8ec |
$ python3 $COACH_KIT/scripts/promote.py --verify-ledger
ledger ok: 4 rows, last chain 6451bdb2542ca8ec
```

## Step 9: what your first loop did

```
== step 9: what your first loop did
- correction: status updates too long (kind: length), 3 times in 2 weeks
- candidate:  cap post-check status updates at 120 words, one changed line in ~/agents/house-rules.md
- verifier:   PASS on 2 cases (train and holdout), failed 0, counted from its per-case results
- replay:     PASS on toy-1, the model in config.json, 3 runs per side, so it counts for level 3
- promoted:   automatically at level 3 on 2026-11-30; promote.py counted the baseline itself: M01 9
- 2026-12-14: promote.py --due --apply counted M01 again, 7 (its rule named post checks, and most updates were drafts): reverted
- second try: approved at level 2 on 2026-12-14; on 2026-12-28 M01 counted 0 (the toy agent kept every update short): kept
walkthrough: all 9 steps passed
```

## Break it on purpose

Change one file in this folder, run again, and see the loop stop where it should. Put the file back afterwards.

| Change | Where it stops |
|---|---|
| `rules=2` in `start/improve/LEVEL` (the kill switch) | step 5: `promote: LEVEL has rules=2; level 3 needs rules=3, so this needs a human yes` |
| delete rule H3 from `start/agents/house-rules.md` | step 5: holdout-1 fails on both sides, the score counts `FAIL, 1 failed of 2`, and `promote: the verifier result is FAIL, not PASS` |
| drop `--backing explicit-repeated` from the `verify.py score` line in `run.sh` | step 5: `promote: level 3 needs an explicit correction confirmed by the verifier (...); the candidate's own backing line does not count` |
| drop `M01 ` from the candidate's `number:` line in `run.sh` | step 5: `promote: level 3 needs number: to start with a measure id from answer-key/measures.md; without one this needs a human yes (level 2)` |

## Your own loop

1. Install the kit and the skills: the [README](../../README.md), or the guide for your kind of work in [docs/adopt/](../../docs/adopt/solo-developer.md).
2. Find what you correct most in your own logs with [`find_corrections.py`](../../scripts/find_corrections.py), as [docs/learning-from-corrections.md](../../docs/learning-from-corrections.md) describes.
3. Write your lessons from [templates/answer-key-case.md](../../templates/answer-key-case.md) and [templates/replay-case.md](../../templates/replay-case.md), and your measures from [templates/measures.md](../../templates/measures.md).
4. Run the coach weekly, and `promote.py --due --apply` on a schedule; [skills/loop-coach/SKILL.md](../../skills/loop-coach/SKILL.md) has the whole protocol.
