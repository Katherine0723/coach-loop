# Regulated or client data

Read this before you point the kit at work that holds health, financial, legal or client data. The kit runs on your machine and copies text from your sessions into files and model calls. Plan for where that text goes.

## What leaves the machine

| What | Where it goes | When |
|---|---|---|
| The transcripts the coach reads, and everything in its session | your agent's model endpoint, as with any session | every coach run |
| The verifier's session, holdout included | the same endpoint | every scoring |
| Replay prompts: each case's scenario and fixture, and the live and candidate text of the target | the endpoint the login in the replay's environment points to (`ANTHROPIC_API_KEY`, `CLAUDE_CODE_OAUTH_TOKEN`, Bedrock with `CLAUDE_CODE_USE_BEDROCK=1` and `AWS_*`, Vertex, or your `command` adapter's own) | every `verify.py replay` and `replay.py --cases` |
| Rubric judge prompts: the agent's output | the same endpoint as the replay | each rubric check |
| A diff in a team pull request or the weekly report | wherever you post them | when you post them |

Use the same contract-covered endpoint for the replay as for your sessions. A replay login set by hand (an API key in your shell) can reach a different endpoint than your sessions use; the run records only the names of the variables it passed, not the endpoint.

## What stays on the machine, and for how long

| Where | What it holds | How long |
|---|---|---|
| `$IMPROVE_HOME/candidates/`, `rejected/`, `inbox/` | drafts, reasons and correction notes, paraphrased | until you remove them |
| `$IMPROVE_HOME/versions/<slug>/` | the text of every target before each change, the candidate and its score | no expiry: a version is how a change comes back |
| the holdout's `.versions/` and `.replays/` | old versions of hidden cases; key-run results (statuses, no text) | no expiry |
| `$IMPROVE_HOME/ledger.md` | one row per change: the change line, measure, baseline, result | it only grows |
| `$IMPROVE_HOME/replays/<slug>/results.json` | case ids, statuses and check names, no case text | until you remove it |
| the replay run folders (`/tmp/agent-replay/`) | the fixture and the agent's output while a run lasts | removed after each run, unless `--keep` (train cases only) |
| the holding folder (config `holding`) | files a revert or `answer_key.py remove` moved there | until you say yes to the purge question after the row's purge-after date |
| the guard log and `verifier-log.tsv` | ids, rule names and counts, never paths or text | they grow; trim them by hand |

## Keeping it out in the first place

- Paraphrase in every case, note and candidate; fixtures are synthetic. The write paths refuse text that matches the private-data patterns (`scripts/_patterns.py`), and with config `deny_file` your own terms (client names, project codes). They are patterns: names and formats they were never told about still pass.
- List only the projects the coach may learn from in config `transcripts` (for example `["~/code/personal-*"]`): it is an allow list, so with exact folders (no glob, no `"*"`) client work and any project you start later stay unread until you add them. Inside the list, you can still keep a client project's sessions out: add `project:<glob>` to `$IMPROVE_HOME/skip-sessions.txt` (for example `project:*client-x*`). `find_corrections.py` then never opens a log under a matching folder; tell the coach in the same file's header comment.
- `find_corrections.py` prints counts only unless you add `--show-text`.
- Run `privacy_scan.py --deny-file <outside> "$IMPROVE_HOME" <holding folder>` after a week of use and before you share anything.

## When private text got in

1. Find it: `python3 "$COACH_KIT/scripts/privacy_scan.py" --deny-file <your list> "$IMPROVE_HOME" <holding folder> <the target file>`.
2. A lesson: `answer_key.py remove <id>` moves it and its kept versions to the holding folder, with a purge-after of today.
3. A version, candidate, score or note in `versions/` or `rejected/`: this is the stated exception to "nothing is deleted". Delete the file yourself, by hand, and write down that you did. A deleted `.before` can no longer be reverted to, and `promote.py --verify-ledger` will name the version note you removed.
4. The live target: edit it by hand, or approve an undo candidate.
5. A ledger row: editing it breaks the hash chain (level 3 then waits). Move `ledger.md` to the holding folder and let `init.py` start a new one, or keep the row and record the reason elsewhere.
6. A transcript or git history: outside the kit. Your agent's own retention settings and `git filter-repo` are the tools.

## When not to use it

- The data may not reach your model endpoint, or you cannot point the replay at a covered one.
- Your sessions hold data you may not keep in plain files on this machine.
- The agent's output feeds a clinical, legal or financial decision without a person checking it.
- Several people share one OS account or one improve home.

In those cases keep every domain at level 2, write lessons from synthetic examples only, and run the replay with a local or covered model, or not at all.
