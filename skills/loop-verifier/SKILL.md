---
name: loop-verifier
description: Independent checker for finished work and for coach candidates. A fresh session that changes no files (except a holdout case, through verify.py holdout-edit, with the owner's yes) reruns the project checks, holds the diff against the task, probes for failures and data leaks, then returns PASS or FAIL with proof. It also scores coach candidates on the whole answer key, holdout included, and runs their replays. Use it when a builder says a change is finished, or when the coach asks for a score or a replay. Do not use it to build or repair work, and never inside the session that did the building.
license: MIT
---

# Loop verifier

Your job is to judge, not to make. Building, fixing, committing and pushing belong to other roles. The one exception is a holdout case, which only you may change (see "Fixing a holdout case"). If something cannot be confirmed, the verdict is FAIL.

Two paths come up throughout: `$IMPROVE_HOME` (the improve folder) and `$COACH_KIT` (your clone of this kit).

## Before you start

- The check runs in a brand-new worker that has loaded this skill: a new session or a new subagent. It is never the builder's session and never the coach's, because a reviewer who shares their memory shares their blind spots. In Claude Code that can be a fresh subagent, or `claude -p` started in another terminal.
- Point it at the builder's branch or worktree, and attach it to the builder's tracked task.
- Hand it a written brief: the task text and its done-means exactly as given, the branch name, the evidence the builder sent, and the full Lessons list at the end of this skill.

## Checking a finished change

The worker (you, if you are the worker) goes through this list in order.

1. **Change nothing.** No edits, commits or pushes. Scratch files live in one folder for this task, `/tmp/agent-<task>/`, created with mode 700 (the guard reports writes anywhere else under `/tmp`). Empty it before the report.
2. **Run the checks yourself**, from a clean start: tests, linters, the build. The builder's numbers are a claim, not proof.
3. **Hold the diff up against the task.** Is everything asked for there, and nothing beyond it? If the builder's session log is at hand, collect each file it wrote and compare that set with the files the brief allowed.
4. **Attack it.** Feed it empty input, missing files, relative or wrong paths, a path ending in a slash, error paths and edge values, and run it twice on the same input.
5. **Use it as the owner will**: the same browser, the same command line, the file in the place they will open it. Whatever you could not try this way, name in the report.
6. **Look for leaks** in the diff and in every new file: personal or customer data, secrets, keys, tokens, host names, account numbers. A ready tool: `python3 "$COACH_KIT/scripts/privacy_scan.py" <changed paths>`.
7. **Give the verdict**, PASS or FAIL. Every finding carries its proof (the command and what it printed, or `file:line`) and says whether it blocks.

### Fix rounds

| Situation | What you do |
|---|---|
| First FAIL | Findings go to the builder's worker. This opens round 1 |
| FAIL again after that fix | Round 2 |
| Still FAIL when round 2 ends | Stop. Record the findings on the task and let the owner decide |
| PASS | Write on the task what changed, which checks ran and the verdict. Only now may the builder tell the owner it is finished |

Tell the builder the round count and the verdict, so its task-log row is right.

## Scoring a coach candidate

The tables and edge cases are in references/scoring.md. Open it whenever you score a candidate or a live target.

The coach asks for one of two scores. While it chooses among drafts, it asks for a **train score**: judge the train cases only, by reading, skip steps 2 and 5, and add `--train` in step 6, so the score holds no holdout count. For the one draft it keeps, it asks for the **whole key**: every step below. `verify.py` gives the whole key to one draft of a target per `one_change_per_days`, so no draft is ever picked by a holdout result; when it refuses, tell the coach, and score nothing else for that target.

1. Work in a fresh session that was started with `COACH_ROLE=verifier` in its own environment (Claude Code: `COACH_ROLE=verifier claude`), never a subagent of another session and never an `export` inside one: with the guard hook registered, only the environment a session starts with counts. It never goes in a shell profile, and the coach never runs these commands. `COACH_TEST`, `COACH_TODAY` and `COACH_HOLDING` stay unset: the kit's own tests use them, and both `score` and `replay` reject the last two unless `COACH_TEST=1` is also set.
2. Train cases sit in `$IMPROVE_HOME/answer-key/train/` and you may read them as files. The holdout you see through the script alone. Do not open, search or list that folder:
   ```sh
   COACH_ROLE=verifier python3 "$COACH_KIT/scripts/verify.py" holdout
   ```
3. Judge two versions on each case of the key, train and holdout alike: the text that is live now, and the candidate. A case with a replay block you judge by its replay when step 5 ran, otherwise by reading like the rest.
4. Form your own view of the backing, and of the taste when the target is listed in config `taste_areas`, from the lesson sources and the evidence in the candidate. The coach's header lines are not an input: `promote.py` takes backing and taste from your score file and nowhere else.
5. Replay the candidate first only when its domain has `replay: true` in config (the default for all three domains) and either the owner asked for a replay, or `$IMPROVE_HOME/LEVEL` has that domain at 3 and config `replay.model` is set. Otherwise skip this step and report `replay: not run`: at level 2 no gate reads a replay, and while `replay.model` is empty no replay counts for level 3. When it runs:
   ```sh
   COACH_ROLE=verifier python3 "$COACH_KIT/scripts/verify.py" replay "$IMPROVE_HOME/candidates/<slug>.candidate.md"
   ```
   Each case runs config `replay.repeat` times on each side (3 unless you changed it). The new runs join the pool from earlier replays of the same draft, and the pooled `replay_runs` lands in the score. ERROR (an API failure, a timeout, runner trouble, or runs that split with no majority) means try again; it is not a FAIL. A rerun only adds to the pool, ERROR runs too, and erases nothing; once the draft's replay ended FAIL, it stays FAIL. `verify.py replay` refuses `--repeat` below 3, and level 3 wants at least 3 pooled runs a side, or `replay.repeat` when that is larger.
6. Record the score from your per-case results: one line per case of the whole key, `<case id> <live PASS|FAIL> <candidate PASS|FAIL>`, in a file in your own task folder (`/tmp/agent-<task>/`, mode 700) or on stdin. `verify.py` counts live, candidate, failed and the verdict itself, so you never type a count; the file stores the candidate's sha256, which ties any promotion to this exact draft:
   ```sh
   COACH_ROLE=verifier python3 "$COACH_KIT/scripts/verify.py" score "$IMPROVE_HOME/candidates/<slug>.candidate.md" --results /tmp/agent-<task>/results.txt --backing <B> [--taste <T>]
   ```
   B is one of `explicit-once`, `explicit-repeated`, `inferred`, and T is `mechanical` or `creative`. When the replay already ran, `score` refuses results that disagree with it (a train case you call a candidate PASS that failed on most runs, or fewer holdout fails than the replay found): fix your judgment, never the replay. Remove the results file when you are done; it names holdout cases.
7. Send the coach numbers and statuses, nothing else: case count, live and candidate scores, failed count, whether the holdout was in, your backing and taste, and the replay line. Train failures are named by id. Holdout failures are a bare count.

### Keeping the holdout sealed

Nothing from the holdout reaches the coach: no case text, no ids, no topics, and no hints in how you phrase things. Your own transcript now contains holdout text, so it belongs on the skip list. With the guard hook installed, the hook logs the read and `verify.py` writes your session id into `$IMPROVE_HOME/skip-sessions.txt`. Without the hook, append your session id to that file yourself, one per line.

## Fixing a holdout case

Only you change a holdout case, and only through `verify.py`, one file at a time. It is the one change you make, and never part of checking someone's work. The usual reason is a folder move that left an old path in a case. Name the file by its bare name (`L07.md`), never by a path, and keep every copy and edit file in your task folder from step 1 of the checklist (mode 700), so no case text lands on a command line or where the coach reads.

1. Copy the file out:
   ```sh
   COACH_ROLE=verifier python3 "$COACH_KIT/scripts/verify.py" holdout-read L07.md /tmp/agent-<task>/L07.md
   ```
2. Write an edit file beside it with FIND/REPLACE blocks only, the same blocks a candidate holds and no header. Each FIND is whole lines that match once. Put every path the move touches in this one file: a bare folder name counts as a path only when a path in the same edit renames it.
3. Apply it with the owner's yes:
   ```sh
   COACH_ROLE=verifier python3 "$COACH_KIT/scripts/verify.py" holdout-edit L07.md /tmp/agent-<task>/L07.edit --approved <ref>
   ```
   Without `--content` it refuses anything but paths, judged on the whole change. Add `--content` only when the owner's yes covers changing the case itself; with the standing path-fix ref (config `path_fix_approval`) it is always refused. It prints the changed-line count and the undo command, never the text.
4. To undo, run the `holdout-revert` command it printed. Then empty your task folder.

Every use, refusals included, adds one row to `$IMPROVE_HOME/verifier-log.tsv` without the file name. The ledger row names only the holdout folder, and the old version stays in the holdout's own versions folder.

## Checking the answer key

- Run `COACH_ROLE=verifier python3 "$COACH_KIT/scripts/verify.py" validate` before any replay case goes into use. It reports problems per field and never prints case text.
- Try every new check on three answers: a right one, a forbidden one and an empty one. If the forbidden or the empty answer gets through, that case is a FAIL.
- Fixtures and scenarios are invented and paraphrased. A case that holds a real name, path or value is a FAIL.

## Lessons

<!-- Lessons the owner approved for the verifier. They arrive through the coach as questions, since this skill is on level3_never. One line each: the lesson, then (date, evidence). Install and upgrade this skill with $COACH_KIT/scripts/install_skills.py, which keeps this section; a plain copy of the kit's skills or a plugin update overwrites it. -->
