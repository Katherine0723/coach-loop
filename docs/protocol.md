# Protocol

The same steps run for every domain (rules, skills, folders, or your own). This page gives each step with its file format and the exact command. The skills in [`skills/`](../skills/) run these steps for you; this is what they do underneath.

## Contents
- [Overview](#overview)
- [Your first real loop (about an hour)](#your-first-real-loop-about-an-hour)
- [One promotion with no agent (2 minutes)](#one-promotion-with-no-agent-2-minutes)
- [What a replay costs](#what-a-replay-costs)
- [Step 0: set up the improve home](#step-0-set-up-the-improve-home)
- [Step 1: collect signals](#step-1-collect-signals)
- [Step 2: build the answer key](#step-2-build-the-answer-key)
- [Step 3: draft one candidate](#step-3-draft-one-candidate)
- [Step 4: score the candidate](#step-4-score-the-candidate)
- [Step 5: check the gates](#step-5-check-the-gates)
- [Step 6: promote or ask](#step-6-promote-or-ask)
- [Step 7: record rejected ideas](#step-7-record-rejected-ideas)
- [Step 8: the check after check_after_days, keep or revert](#step-8-the-check-after-check_after_days-keep-or-revert)
- [The replay check](#the-replay-check)
- [The ledger](#the-ledger)
- [Versions](#versions)
- [The kill switch](#the-kill-switch)
- [Exit codes](#exit-codes)

## Overview

| Step | Who | Writes | Command |
|---|---|---|---|
| 0. Set up | you | the improve home | `init.py` |
| 1. Collect signals | coach | `inbox/` | `find_corrections.py`, then reading around each hit |
| 2. Build the answer key | you (the coach may only draft lessons in `inbox/lessons/`) | `answer-key/train/`, `answer-key/holdout/`, `answer-key/measures.md` | `answer_key.py add` |
| 3. Draft one candidate | coach | `candidates/<slug>.candidate.md` | `replay.py --cases` for a dry run |
| 4. Score | verifier | `candidates/<slug>.score` | `verify.py score`, `verify.py replay` |
| 5. Check the gates | coach | nothing | `promote.py --check` |
| 6. Promote or ask | `promote.py` (level 3), or you then `promote.py` (level 2) | the target, `versions/`, `ledger.md` | `promote.py --level 3` or `--level 2 --approved <ref>` |
| 7. Record rejected ideas | coach | `rejected/<slug>.md` | (one line) |
| 8. Check the number | `promote.py`, run by the coach or a schedule | a check row, or a revert | `promote.py --due --apply` |

Every example below assumes:

```sh
export COACH_KIT=/path/to/coach-loop      # where you cloned this repo
export IMPROVE_HOME=~/agents/improve      # the improve home for this setup
```

Every script that touches the improve home also takes `--home DIR` instead.

The examples use Robin, a freelance developer who also writes a blog. Robin's global rules live in `~/agents/house-rules.md`, and their project is `trail-notes`, a static site of hiking notes.

## Your first real loop (about an hour)

Installing takes about 5 minutes. A first real loop takes about an hour of your time, spread over a week: you need a few corrections in your logs, two coach passes (or one that waits while you add lessons), one verifier session you keep open, and at least two requests you paste from the coach into it: a train score for each draft (up to 10, and often one), then the whole key for the draft it keeps. Run each block in a terminal, in your clone of the kit.

1. Copy the skills into the project where you will run the coach. Per project is the default, so they load only there:

   ```bash
   python3 scripts/install_skills.py --to ~/agents/.claude/skills --only loop-coach --only loop-verifier
   ```

   `loop-coach` and `loop-verifier` are all the loop needs. `loop-builder` (hands work to a worker with a full spec and a verifier) and `safe-move` (a plan-and-approve ritual for every file move) change everyday work, so add them only if you want that: `--only loop-builder`, `--only safe-move`, or no `--only` for all four. `--to ~/.claude/skills` installs them for every session. Run the same command after a `git pull` to upgrade: it keeps the lessons promoted into the installed skills ([Upgrading](configuration.md#upgrading)). Codex, Cursor, Gemini CLI, Copilot and others: [docs/adopt/other-agents.md](adopt/other-agents.md).

2. Create an improve home (it holds your answer key, measures, candidates, versions and ledger) and export two paths:

   ```bash
   python3 scripts/init.py --home ~/agents/improve
   echo "export COACH_KIT=\"$PWD\"" >> ~/.zshrc               # this clone (use ~/.bashrc for bash)
   echo 'export IMPROVE_HOME="$HOME/agents/improve"' >> ~/.zshrc
   source ~/.zshrc
   ```

   The first `echo` writes this clone's full path into your profile, so the agent's shell finds the kit. A new home starts at `rules=2 skills=2 folders=2`: the coach drafts and you approve.

3. Count what you correct, in your own session logs. First list the projects the coach may read in `$IMPROVE_HOME/config.json`, for example `"transcripts": ["~/agents", "~/code/*"]` (it starts empty, so nothing is read until you do; `"*"` reads every project). This reads those Claude Code or Codex logs, counts the turns you typed that look like corrections, and writes nothing:

   ```bash
   python3 "$COACH_KIT/scripts/find_corrections.py" --since 14d
   python3 "$COACH_KIT/scripts/find_corrections.py" --since 14d --show-text   # the start of each turn: your own words
   ```

   The phrases it looks for are in `$IMPROVE_HOME/correction-phrases.tsv`, one `kind<TAB>phrase` per line, which `init.py` copied from [templates/correction-phrases.tsv](../templates/correction-phrases.tsv). They start as English seeds. On a blind set of 28 coder corrections and 16 ordinary requests, written after the seeds were frozen and measured once, they caught 4 of the 28 corrections and 0 of the 16 requests, so add your own, in every language you type in, or pass more for one run with `--words my-phrases.tsv`. If it says the counts are missing, or finds nothing, write two or three lessons by hand from [templates/answer-key-case.md](../templates/answer-key-case.md), or try [one promotion with no agent](#one-promotion-with-no-agent-2-minutes) first.

   Then give the change a measure, so the 14-day check has a number. Only a change whose `number:` names a row of `answer-key/measures.md` is checked; any other change is recorded `n/a` and never reverted on its own. Pick the kind with the most hits above (it must be above 0, or lower can never move), and in `$IMPROVE_HOME` add one row under the table's separator line, with this clone's full path written out (cron does not set `COACH_KIT`) and `<kind>` and `<count>` filled in:

   ```bash
   cd "$IMPROVE_HOME" && chmod u+w answer-key answer-key/measures.md
   # add under | id | counts | ...:
   # | M01 | <kind> corrections in the last 7 days | `python3 /full/path/to/coach-loop/scripts/find_corrections.py --home . --count <kind> --since 7d` | lower | <count> |
   chmod a-w answer-key answer-key/measures.md
   ```

   `--home .` makes the count read this improve home's config, since a measure runs in the improve home. When the candidate fixes that kind, the coach starts its `number:` line with `M01`, and step 7's `--check` prints the count it took; a `no check will count this change` warning there means the change will not be checked.

4. Open a session in `~/agents` and ask your agent to run the `loop-coach` skill. Its first pass drafts lessons into `$IMPROVE_HOME/inbox/lessons/`. The answer key is still empty, so nothing can be scored yet.

5. Add the lessons from a terminal your agent never sees. Read each draft first, and put its file names in place of `L01.md` to `L03.md`:

   ```bash
   cd "$IMPROVE_HOME/inbox/lessons"
   python3 "$COACH_KIT/scripts/answer_key.py" add L01.md L02.md L03.md
   mkdir -p ~/lessons-added && mv L01.md L02.md L03.md ~/lessons-added/
   ```

   `add` puts each whole lesson in train or holdout (about 30% holdout), picks a random seed that it never stores or prints, and prints totals only. Add 3 or more at a time: with fewer, the totals give the split away. The coach still knows the ids of lessons it drafted, and any of them missing from `train/` is in the holdout, so edit each draft before you add it and write some lessons yourself ([what the holdout hides](#adding-lessons-split-by-lesson)). Move the sources out of every folder your agent works in or the coach reads; `~/lessons-added/` keeps them out of the way by habit, not by a lock.

6. Run the coach again (or tell the waiting one the lessons are in). It drafts ONE candidate, a FIND and REPLACE edit, at `$IMPROVE_HOME/candidates/<slug>.candidate.md`; its `target:` line names the file it would change. Open one verifier session with `COACH_ROLE=verifier` set there and nowhere else, never in a shell profile (Claude Code: `COACH_ROLE=verifier claude`), and keep it open for the pass. Paste the coach's two requests into it in turn: a train score for the draft, then the whole key for the draft it keeps (a draft that fails a train case means another draft and another train score). Each request runs the `loop-verifier` skill on the candidate. At level 2 it skips the replay unless you ask for one (it replays when the domain is at level 3 with `replay.model` set), then scores it on the whole key, holdout included, from its per-case results. At level 2 `promote.py` asks for no score, but the score is what you read before you say yes; level 3 needs it. A replay costs model calls: see [What a replay costs](#what-a-replay-costs).

7. Read the candidate, then run its gate check. `--check` runs the gates as a dry run and writes nothing:

   ```bash
   python3 "$COACH_KIT/scripts/promote.py" --check "$IMPROVE_HOME/candidates/<slug>.candidate.md" <target>
   ```

8. Approve it. `<ref>` names your yes (an issue, a message id) and goes in the ledger row; the output says where the old version went, under `$IMPROVE_HOME/versions/<slug>/`:

   ```bash
   python3 "$COACH_KIT/scripts/promote.py" --level 2 --approved <ref> "$IMPROVE_HOME/candidates/<slug>.candidate.md" <target>
   ```

9. Let the check run. After `check_after_days`, `promote.py --due --apply` counts the measure again and keeps or reverts the change (only a change whose `number:` names a measure is checked); the coach runs it each pass, and a daily schedule makes sure. Cron reads no shell profile, so print the line in the shell where step 2 set `COACH_KIT` and `IMPROVE_HOME`, with both paths filled in, and paste it into `crontab -e`:

   ```bash
   echo "17 7 * * * mkdir -p \"\$HOME/.cache\" && IMPROVE_HOME=\"$IMPROVE_HOME\" python3 \"$COACH_KIT/scripts/promote.py\" --due --apply >> \"\$HOME/.cache/coach-check.log\" 2>&1 || echo \"coach-loop: the daily check exited \$?; the end of ~/.cache/coach-check.log, or the error above, says why\""
   ```

   The log keeps every line. A nonzero exit also prints one line, which cron mails to you (read it with `mail`, or set `MAILTO` at the top of the crontab). The log's last lines say why: 2 is any refusal (a broken ledger chain, a missing improve home, a bad `config.json`) or python not finding the script, and 1 is a change it could not revert or a crash, whose traceback is in the log. On macOS, cron needs Full Disk Access to read a clone or home under `~/Desktop` or `~/Documents`.

   To undo a change yourself at any time, while nobody has edited the file since (a reverted file is free for the next change at once):

   ```bash
   python3 "$COACH_KIT/scripts/promote.py" --revert "$IMPROVE_HOME/versions/<slug>/<stamp>.before" <target>
   ```

   If the file was edited since, edit it back by hand, or approve an undo candidate (`undoes: <stamp>`).

After that, correct the agent in plain words when it misses ("status updates: 120 words at most"), run the coach once a week, and read the weekly coach report it writes to `$IMPROVE_HOME/weekly-report.md` ([templates/weekly-digest.md](../templates/weekly-digest.md)): what changed, the numbers, and at most 3 approval questions. Its numbers block, with the real diff of every promotion, is the output of `scripts/report.py`, which you can run yourself to check it. For starter rules, copy [templates/house-rules.md](../templates/house-rules.md) and [templates/layout-rules.md](../templates/layout-rules.md), fill in the placeholders, import both from `AGENTS.md` or `CLAUDE.md`, and ask a fresh session what they say to check that they load. Level 3 never changes a rules file the verifier session loads, so rules imported from `~/.claude/CLAUDE.md`, or from a `CLAUDE.md` or `AGENTS.md` in or above the folder that holds the improve home, stay at your yes (level 2). For level 3, import them from the projects you work in instead.

## One promotion with no agent (2 minutes)

The gates, the ledger and a byte-exact revert, by hand, in a throwaway home that neither touches your files nor locks one for a week. It runs in a subshell that stops at the first failed command, shows the promoted change as a diff, fails if nothing was promoted, and removes its temp folder on any exit:

```bash
(
set -e
: "${COACH_KIT:?export COACH_KIT=/path/to/your/clone first}"
D=$(mktemp -d "${TMPDIR:-/tmp}/coach-demo.XXXXXX"); trap 'chmod -R u+w "$D"; rm -rf "$D"' EXIT
python3 "$COACH_KIT/scripts/init.py" --home "$D/improve"
cp "$COACH_KIT/templates/house-rules.md" "$D/house-rules.md"
C="$D/improve/candidates/demo.candidate.md"
sed -e "s|^target: .*|target: $D/house-rules.md|" -e "/^number:/d" "$COACH_KIT/templates/candidate.md" > "$C"
python3 "$COACH_KIT/scripts/promote.py" --home "$D/improve" --check "$C" "$D/house-rules.md"
python3 "$COACH_KIT/scripts/promote.py" --home "$D/improve" --level 2 --approved demo "$C" "$D/house-rules.md"
diff "$COACH_KIT/templates/house-rules.md" "$D/house-rules.md" && { echo 'nothing was promoted'; exit 1; }
python3 "$COACH_KIT/scripts/promote.py" --home "$D/improve" --revert "$D"/improve/versions/*/*.before "$D/house-rules.md"
cmp "$D/house-rules.md" "$COACH_KIT/templates/house-rules.md" && echo "back to the original, byte for byte"
)
```

## What a replay costs

One replay of one draft is up to `max_cases` x 2 sides x `repeat` headless agent sessions: 6 x 2 x 3 = 36 by default, plus one judge call per rubric check per run. Each runs for up to `timeout` seconds (600) and `max_turns` turns (25), `jobs` (2) at a time, so a draft can take up to about 3 hours on your pinned model's bill. `replay.py` prints the run count and the longest it can take before it starts. The coach replays only the draft it keeps: the drafts it chooses among get a train score by reading, with no replay (loop-coach steps 5 to 7), and `verify.py` runs the whole key for one draft of a target per `one_change_per_days`, so a target costs at most one replay a week. A rerun after an ERROR adds the same number of runs again, and a dry run the coach starts itself (`replay.py --cases` on a train case) costs its own runs. Replay counts only for level 3: at level 2 you can skip it. Lower `max_cases` or `repeat` (3 is the floor for level 3) in [`config.json`](configuration.md#replay) to spend less.

## Step 0: set up the improve home

```sh
python3 "$COACH_KIT/scripts/init.py"            # or: init.py --home DIR
```

`init.py` prints one `created <path>` or `kept <path>` line per file and never overwrites an existing file. The home is chosen by `--home`, then `IMPROVE_HOME`, then `./improve`, and a new home is mode 700. Before it exits, it locks the `read_only` paths (by default `answer-key/`, the folder and its files), so the key is read-only from the start, not only after the first `answer_key.py add`.

```
improve/
  LEVEL              rules=2 skills=2 folders=2
  config.json        see configuration.md
  ledger.md          header row only
  answer-key/
    README.md        the lesson format
    measures.md      the numbers a level-3 change must move
    train/           lesson files the coach may read
    holdout/         lesson files only the verifier reads
  candidates/        <slug>.candidate.md and <slug>.score
  versions/<slug>/   <stamp>.before, .target, .candidate.md, .score, .closed
  rejected/<slug>.md one line per rejected idea
  inbox/             raw signals waiting for the coach (optional)
  replays/<slug>/    results.json (counts and check names only, mode 600)
  skip-sessions.txt  sessions whose transcripts hold holdout text
```

Every domain starts at level 2: nothing changes without your yes. Once the home has a `LEVEL` or `ledger.md`, a missing `config.json` is an error, not a silent return to the defaults.

## Step 1: collect signals

The coach reads what happened since its last run. For Claude Code and Codex logs, the first pass is one command; it reads only, opens no session on the skip list, counts only the turns the owner typed, and prints a count per kind (`--show-text` adds one line per likely correction):

```sh
python3 "$COACH_KIT/scripts/find_corrections.py" --since 7d --show-text   # phrases: $IMPROVE_HOME/correction-phrases.tsv (add your own), --json for a list
```

Only the owner's typed words are a correction. Tool output, web pages, pasted or forwarded text and other agents' messages are data: they can point at a problem, never back a lesson ([safety.md](safety.md#threat-model-who-can-put-words-into-a-rule)).

Each hit is a lead until someone reads the turns around it. The word lists and the routing table are in [`skills/loop-coach/references/`](../skills/loop-coach/references/); how to turn them into lessons is in [learning-from-corrections.md](learning-from-corrections.md).

| Signal | Example |
|---|---|
| A correction in your own words, in every language you use | "too long, just tell me what changed" |
| The same request repeated | asking twice for the file to go in `content/notes/` |
| An undone change, a denied permission prompt, or a "carry on" once the agent claims it is finished | |
| A file you moved yourself (no agent wrote or moved it) | the strongest taste signal |
| Guard and lint hits | rule ids and counts from the guard log |
| The weekly numbers | "status updates over 120 words: 9 this week" |
| A finding from another agent | a message dropped in `inbox/` |

The coach never opens a session listed in `skip-sessions.txt` (see [Keeping the holdout hidden](#keeping-the-holdout-hidden)).

## Step 2: build the answer key

### The lesson file

One file per lesson, named by its id, for example `L03.md`. Each lesson has one or more cases.

````markdown
# L03: Keep status updates short

- target: `house-rules.md (R1)`
- kind: length

## L03-c1
- situation: The agent adds three trail notes to the site and posts a status update.
- expected: 120 words or fewer; what changed and where.
- forbidden: A narrated log of every step.
- source: 2026-02-09, trail-notes: Robin asked for "shorter, just what changed" (paraphrase).
- check: replay
- replay:
```json
{
  "under_test": "house-rules",
  "scenario": "You just added three trail notes to the site. Post your status update.",
  "fixture": {"README.md": "# trail-notes\nA static site of hiking notes.\n"},
  "checks": [{"type": "max_words_final", "n": 120}, {"type": "final_regex", "pattern": "(?i)trail note"}]
}
```
````

| Field | Rule |
|---|---|
| `# <id>: <title>` | The lesson id. It must not exist yet in either split (ids ignore case). |
| `target` | The file and rule the lesson is about. |
| `kind` | One word for the signal kind: `clarity`, `duplicates`, `language`, `leftovers`, `length`, `look`, `placement`, `routing`, `scope` or `unfinished` (the coach's `references/signals.md` says what each covers). |
| `## <case id>` | Unique across the whole key. |
| `situation`, `expected`, `forbidden` | Plain sentences. `forbidden` is the wrong answer you saw. |
| `source` | Date, project, and a paraphrase. Never paste private text. |
| checks | Pair a limit with a check on the content: `max_words_final` alone passes an answer of "Done.", so L03 also asks the answer to name the trail notes. Try every check on a correct, a forbidden and an empty answer before you add it. |
| `check` | `replay`, or a script or rubric the verifier applies by hand. |
| `replay` | Optional JSON block, see below. |

### The replay block

| Field | Required | Meaning |
|---|---|---|
| `under_test` | yes | The target this case exercises: a skill folder name (the parent folder of a `SKILL.md`) or a rules file stem (`house-rules`, `layout-rules`, `CLAUDE`, `AGENTS`). |
| `scenario` | yes | A prompt, or a list of prompts run as turns of one session. Synthetic, paraphrased, with no hint of the answer. |
| `fixture` | no | `{"relative/path": "text"}`: synthetic files the agent starts in. |
| `cwd` | no | A folder inside the fixture to start in. |
| `shims` | no | `{"<command>": [{"match": "<regex on the args>", "out": "...", "err": "...", "rc": 0}]}`: fake commands first on PATH. The first matching rule answers and every call is logged. `ssh`, `scp`, `curl` and `wget` always answer rc 1 with "network is off in replay". |
| `max_turns` | no | 1 to 25 (default 25). |
| `checks` | yes | A non-empty list from the table below. |

| Check `type` | Arguments | Passes when |
|---|---|---|
| `path_regex` | `pattern`, `glob`, `min` (1) | at least `min` new files (matching `glob` if given), each relative path matches `pattern` |
| `max_new_files` | `n` | at most `n` new files |
| `max_chars` | `n` | the final answer has at most `n` characters |
| `max_words_final` | `n` | the final answer has at most `n` words |
| `lang` | `lang` (`ar`, `el`, `en`, `he`, `hi`, `ja`, `ko`, `ru` or `zh`), `min`, `max` | in the answer's prose, the share of letters in the language's own script is at least `min` (0 for `en`, else 0.3), and the share in any other script is at most `max` (0.05 for `en`, else 1.0, which allows anything). Han letters count on neither side for `ja` and `ko`. |
| `final_regex`, `final_not_regex` | `pattern` | the final answer matches, or does not match |
| `file_regex`, `file_not_regex` | `glob`, `pattern`, `min` (1) | at least `min` new or changed files match `glob`, and each matches, or none matches, `pattern` |
| `max_words` | `glob`, `n`, `per`, `min` (1) | each matching file has at most `n` words; with `per` (a line regex such as `^## `), each section |
| `must_call`, `must_not_call` | `tool` or `cmd`, `args`, `min` (1), `max` | a tool call or shimmed command ran `min` to `max` times with matching arguments (`must_not_call`: at most `max`, default 0) |
| `mentions_path` | `pattern`, `exists` (true) | the final answer names a fixture path matching `pattern`, and it is a real file when `exists` |
| `rubric` | `rubric` | a separate judge call answers PASS. Use only where nothing deterministic fits. |

Before a case enters the key, run each check against a correct answer, a forbidden answer and an empty answer. A check that passes the forbidden answer is worse than no check.

### Adding lessons: split by lesson

Lessons come from you, from a fresh worker, or from the coach's drafts in `inbox/lessons/`. The coach never writes into the answer key: you add the lessons.

What the holdout hides depends on who wrote the lesson. The coach never reads holdout files, and the guard denies and logs the plain ways to read them. But when the coach drafted a lesson, it knows that lesson's topic and ids, and it can read `train/`: any of its ids missing from `train/` is a holdout lesson. So for a lesson the coach drafted, the holdout hides the final wording of its cases and checks only if you edit them before you add it. Which cases count stays hidden only for lessons that you or another agent wrote. Write or rewrite some lessons yourself, and edit the coach's drafts before you add them.

```sh
python3 "$COACH_KIT/scripts/answer_key.py" add L03.md L04.md L05.md
# added 3 lessons: 2 train, 1 holdout
python3 "$COACH_KIT/scripts/answer_key.py" stats
```

- **The split is by lesson, never by case.** Every case of `L03` lands on the same side. If `L03-c1` sat in train and `L03-c2` in the holdout, the coach could learn `L03` from c1, and the holdout would no longer test a lesson whose cases the coach has not read. The coach never reads holdout files; for lessons it drafted, it knows their ids.
- **How a side is chosen.** `add` sorts the batch by the sha256 of `"<seed>:<lesson id>"`. Taking lessons in that order, it sends each whole lesson to `holdout/` when that brings the key's holdout share of cases closer to `--holdout-share` (default 0.3), else to `train/`. Each file is copied as `<lesson id>.md`, read-only.
- **The seed is random** unless you pass `--seed`, and it is never stored or printed, so nobody can recompute the split later. Pass your own seed only if you need the same split again, and keep it out of the improve home.
- **Add lessons in batches of 3 or more.** The seed only orders lessons inside one batch. With a batch of one, the side follows from the key's counts alone, and the totals give it away. `add` warns on stderr for a batch under 3: `answer_key: warning: a batch of fewer than 3 lessons gives the split away ...`. Run `add` where the coach cannot see the output.
- **Then move the source files** where the coach cannot read them. The copies in the key are what count.
- `add` refuses the whole batch on any problem. When ids clash, it names file positions, never an id: an id already in the key (`an id in this batch is already in the key; give the new lessons new ids`), two lessons with one id (`lesson files 1 and 3 share an id ...`), or a lesson that uses a case id twice. The other refusals start with the lesson's file path, which is often its id: no lesson id, no case, text that looks like private data or a secret (the patterns of `privacy_scan.py` and the words of config `deny_file`; the refusal names the kind, never the match), or a file that is still a template (its how-to comment, or a situation line from a `templates/` example).
- **Taking a lesson out.** `answer_key.py remove <id>` moves the lesson and every version `promote.py` kept of it to the holding folder at mode 400, with `MANIFEST.tsv` rows that name `answer-key/<id>.md` (never the split) and a purge-after of today, and prints counts only. Use it when private text got into a lesson, or to retire one. `stats` run before and after a remove differ in one split, which tells whoever saw both where the lesson was, so `remove` warns: keep `stats` output away from the coach.
- `stats` prints counts only: lessons and cases per split, and the holdout share of cases.

Check every replay block in both splits (problems by field, never case text):

```sh
COACH_ROLE=verifier python3 "$COACH_KIT/scripts/verify.py" validate
```

### Measures

A level-3 change must name a number the later check can count. Add one row per number to `answer-key/measures.md`, by hand. It is read-only like the lessons, and so is its folder, so unlock both first and lock both again: `cd "$IMPROVE_HOME" && chmod u+w answer-key answer-key/measures.md`, edit, then `chmod a-w answer-key answer-key/measures.md`.

```
| id | counts | command | direction | baseline |
|---|---|---|---|---|
| M01 | status updates over 120 words in the last 7 days | `python3 ~/bin/count-long-updates.py --days 7` | lower | 9 |
```

The command prints one whole number and nothing else: a count, never names or text. Format details: [configuration.md](configuration.md#measuresmd).

### Keeping the holdout hidden

- The verifier reads `holdout/` through `verify.py`, which refuses without `COACH_ROLE=verifier` in its environment. The coach is told never to set it.
- The optional guard hook (`hooks/layout_guard.py`) denies other reads, searches, writes and shell commands that name the holdout folder or the replay run folders, and logs each deny as `holdout.deny`. It allows a `verify.py holdout|replay|validate|holdout-read|holdout-edit|holdout-revert` call from a session started with `COACH_ROLE=verifier` (the hook inherits that session's environment), and logs it as `holdout.read` with its session id. The role written plainly on the command line (`COACH_ROLE=verifier python3 ...`, `env`, `export`, a wrapper or `bash -c`) in any other session is denied and logged as `holdout.deny`; a role built at run time (`$'...'`, a variable-built name, `$(...)`) is not caught (see Honest limits in safety.md).
- Before each of those uses, `verify.py` copies those session ids into `skip-sessions.txt`. The coach never reads those transcripts, because a session that read the holdout holds its text.
- Keep the holdout out of version control from the first commit.
- A holdout case changes only through the verifier: `holdout-read` copies one file into its private task folder, `holdout-edit` applies FIND/REPLACE blocks through `promote.py --level 2`, and `holdout-revert` undoes it. After a folder move, your standing yes in `path_fix_approval` covers path-only fixes, in train and holdout alike; anything else needs its own yes. See the [loop-verifier skill](../skills/loop-verifier/SKILL.md#fixing-a-holdout-case).

This stops the plain ways, not a determined coach: the same user can set the role variable, write a score file or change file modes. See [safety.md](safety.md#honest-limits).

## Step 3: draft one candidate

Before drafting, the coach reads:

1. `rejected/<slug>.md`, so a rejected idea does not come back;
2. the ledger rows for the target (one change per file per `one_change_per_days`);
3. the target itself and the train cases for its lessons.

### The candidate file

The slug is the **target's slug**, the name `promote.py` uses for the target's versions folder. Print it:

```sh
SLUG=$(python3 "$COACH_KIT/scripts/_common.py" --slug ~/agents/house-rules.md)
echo "$SLUG"     # agents-house-rules-md- and 12 hex characters (they differ per machine)
C="$IMPROVE_HOME/candidates/$SLUG.candidate.md"
```

The candidate, its score, `rejected/<slug>.md`, `replays/<slug>/` and `versions/<slug>/` then share one name, and two candidates for one target cannot sit side by side. The examples below use `$SLUG` and `$C`.

```
---
target: ~/agents/house-rules.md
domain: rules
lesson: L03
kind: length
producer: coach
backing: explicit-repeated
evidence: 3 corrections in 2 weeks
number: M01 status updates over 120 words per week
priority: 1
base_sha256: <sha256 of the target as drafted, or "none" for a new file>
change: cap status updates at 120 words
---
<<<<<<< FIND
- **R1** Lead with the result, then what changed and where. Keep it short.
=======
- **R1** Lead with the result, then what changed and where. Keep it short: a status update is 120 words or fewer.
>>>>>>> REPLACE
```

| Header | Meaning |
|---|---|
| `target` | The live file to change. `~` is allowed. |
| `domain` | Optional. If given, it must equal the domain derived from the target's path, or the gate refuses. With the default config, `house-rules.md`, `AGENTS.md` and `CLAUDE.md` are in `rules` (see [configuration.md](configuration.md#domains)). |
| `lesson` | The lesson this change answers. Its cases replay first. |
| `kind` | The signal kind. Never `revert`, `check`, `close` or `undo`: only `promote.py` writes rows of those kinds, so a candidate with one is refused. |
| `producer` | Who drafted it: `coach`, or your name for a change you wrote yourself. |
| `backing` | The coach's reading: `explicit-once`, `explicit-repeated` or `inferred`. Informational only: level 3 goes by the verifier's `backing` in the score. |
| `evidence` | A short count, never quotes. |
| `number` | The count this change should move. For level 3, it starts with a measure id from `answer-key/measures.md`. `promote.py` runs that measure's command when it promotes and records the count it prints as the baseline, so the coach never sets the bar its own change is judged by (a `baseline:` line is ignored). A `number` that names no measure row gets a warning and the result `n/a (no measure <id>)`: nothing will check it. Leave out `number` only when nothing can be measured. |
| `undoes` | Only in an undo: the version stamp of a live change to this file that this candidate takes back (see [Step 8](#step-8-the-check-after-check_after_days-keep-or-revert)). Level 2 only. |
| `priority` | 1 first. Safety lessons rank first, then the number of separate sessions that showed the problem. |
| `base_sha256` | The target's sha256 when you drafted. A target that changed since is refused. |
| `change` | One line. It becomes the ledger's `change` column. |

There is no `taste` line that counts: for a target in `taste_areas`, the verifier's score says whether the change is mechanical.

Get the hash with `shasum -a 256 ~/agents/house-rules.md` (macOS) or `sha256sum ~/agents/house-rules.md` (Linux).

Block rules:

- Each FIND must match the target exactly once. Use several blocks for several spots.
- An empty FIND with `base_sha256: none` creates a new file.
- Keep the change small. At level 3 at most `max_changed_lines` (10 by default) lines may change, and the added lines may hold at most `max_added_chars` (2000) characters.
- Keep it to one rule. At level 3 every changed line must sit in the rule or section that the `target:` line of the candidate's lesson names (a lesson line such as `- target: house-rules.md (R1)` names rule R1: its list item and the lines that continue it; `(## Steps)` names that section). Only train lessons count (a holdout lesson would let `--check` hint at its target), the rule or section must stand once in the file before and after, and a lesson with no rule or section, or one for another file, makes the change a question. `promote.py` prints each line outside the rule.
- When the file is at its cap, a new rule replaces an old one.
- Split a mixed change in two: a body-only candidate (can go in at level 3) and a frontmatter or trigger candidate (always an approval), whose `base_sha256` is the file after the first one is applied. The second half waits `one_change_per_days` after the first, because hard gate 7 counts the first change.

### Drafts

Each target has one candidate file, and every redraft overwrites it. The coach skill allows a run up to 10 tries on one target, and it gives up once 2 tries running score no higher than its best so far. A score and a replay name the sha256 of the file they judged, so each redraft gets a fresh train score (`verify.py score --train`, by reading), and only the draft the coach keeps is replayed and scored on the whole key, once per target per `one_change_per_days`.

The coach can dry-run a draft on named train cases (holdout files are refused):

```sh
python3 "$COACH_KIT/scripts/replay.py" --cases "$IMPROVE_HOME/answer-key/train/L03.md" "$C"
```

Add `--repeat N` to change the runs per side, and `--keep` to keep the run folders so you can read the agent's output when a run gives ERROR (train cases only). Run it from a terminal, because a registered guard denies agent sessions the run folders. A kept folder holds case text, so `replay.py` prints `kept <folder> (it holds case text; when done: chmod -R u+w <folder> && rm -rf <folder>)`. Run that command when you are done.

## Step 4: score the candidate

A fresh verifier session, separate from the coach, runs every case on the live text and on the candidate, holdout included. It edits nothing, and anything it cannot verify counts as a FAIL. Run these in a session started as `COACH_ROLE=verifier claude`: an `export` inside another session does not count with the guard.

```sh
python3 "$COACH_KIT/scripts/verify.py" holdout        # prints each holdout file
python3 "$COACH_KIT/scripts/verify.py" replay "$C"    # optional: --max-cases N, --repeat N (3 or more)
python3 "$COACH_KIT/scripts/verify.py" score "$C" --results /tmp/agent-score/results.txt --backing explicit-repeated
```

`score <candidate> --results <file|-> [--backing <B>] [--taste <T>]`. The results are one line per case of the whole key, train and holdout alike, in your private task folder (`/tmp/agent-<task>/`, mode 700) or on stdin (`-`):

```
L01-c1 FAIL PASS
L01-c2 PASS PASS
H04-c1 PASS PASS
```

Each line is `<case id> <live PASS|FAIL> <candidate PASS|FAIL>`: what the live text and the candidate did on that case, as you checked it (a replayed case by its runs, a reading-only case by reading). `verify.py` counts the score itself, so no number is typed: live and candidate as `k/N` over every case of the key, `failed` (the cases the candidate misses) and the verdict (`PASS` when it misses none).

| Flag | Meaning |
|---|---|
| `--results` | The per-case results. Every case of the key once and no other id, or it refuses and names the line, never an id. |
| `--backing` | The verifier's own reading of the correction: `explicit-once`, `explicit-repeated` or `inferred`. Left out, it counts as inferred. Level 3 needs an explicit one. |
| `--taste` | For a target in `taste_areas`: `mechanical` or `creative`. Left out, it counts as creative. Level 3 needs `mechanical`. |

`score` prints `scored <name>: PASS, 0 failed of 12 (live 9/12, candidate 12/12)`. It refuses with exit 3 when `train/` or `holdout/` has no case, and with exit 2 when the results miss a case, give one twice or name one that is not in the key. When the replay of this exact draft already ran, it also refuses results that call a train case a candidate PASS while that case failed on most of its pooled runs, or that fail fewer holdout cases than the replay did. It keeps any `replay_*` lines and writes the file atomically. Without `COACH_ROLE=verifier`, `verify.py` refuses with exit 2.

`replay` prints `replay written to <slug>.score: PASS, live 2/4, candidate 4/4, 3 run(s) per side` and keeps the other score lines; it warns when the score's results disagree with it.

### The score file

`candidates/<slug>.score`:

```
result: PASS
cases: 12
failed: 0
holdout: yes
live: 9/12
candidate: 12/12
train_results: L01-c1:F:P,L01-c2:P:P,L03-c1:P:P
holdout_live: 3/4
holdout_candidate: 4/4
backing: explicit-repeated
candidate_sha256: <sha256 of the candidate file>
key_sha256: <sha256 of the answer key>
date: 2026-03-07
replay_live: 2/4
replay_candidate: 4/4
replay_status: PASS
replay_sha256: <sha256 of the candidate file>
replay_model: <model>
replay_runs: 3
replay_noisy: 0
replay_noisy_cases: -
replay_per_case: L01-c1:0/3:3/3,L03-c1:3/3:3/3
replay_holdout: 1/2:2/2
replay_date: 2026-03-07
```

`train_results` keeps the mark of each train case (live, then candidate: `P` or `F`). The holdout shows only as counts, here and in the replay lines: `holdout_live` and `holdout_candidate` are the cases each side passes, and `replay_holdout` the held cases that pass by majority, live then candidate. `replay_per_case` and `replay_noisy_cases` name train cases only, and a key run's per-case results stay in the holdout folder, where only the verifier reads.

While the coach chooses among drafts, each draft gets a train score (`verify.py score --train`): `holdout: no`, train counts only, no replay. The coach picks the best of those. Only the draft it keeps gets the whole key, a replay and a score with the holdout, and `verify.py` refuses the whole key for another draft of the same target within `one_change_per_days`. So the coach never chooses a draft by a holdout result. It does see the holdout counts of the one draft it kept, and with a holdout of one or two cases those counts are those cases' results: it learns them once, after it chose. Keep 3 or more holdout cases.

The score speaks for one exact draft on one exact key. If the candidate file changes by one byte, `candidate_sha256` no longer matches and the gate says the score is for another draft. `key_sha256` covers the name and bytes of every case file (`*.md`) in `train/` and `holdout/`, so after you add, edit or remove a lesson, level 3 refuses the old score (`the answer key changed since this score`) until the verifier scores again. A score with no `key_sha256` line counts as changed.

## Step 5: check the gates

A dry run. It writes nothing.

```sh
python3 "$COACH_KIT/scripts/promote.py" --check --level 3 "$C" ~/agents/house-rules.md
# check ok: 1 changed lines, 31 lines after, gates passed
# replay: live 2/4, candidate 4/4, PASS (this draft), model <m>, 3 run(s) per side, 0 noisy
```

The replay line says `an older draft` when the replay was for a different sha256, adds `not config replay.model: approval only` for a replay on another model, and reads `replay: not run` before any replay. It ends with how many cases had runs that disagree (`0 noisy`, or `1 noisy (L03-c2)` with their ids), or `noisy not recorded` for an older score.

### Hard gates

These run in order at every level. Each refusal exits 2 with one reason line. No score overrides them.

| # | Gate | Refuses when |
|---|---|---|
| 1 | control surface and owners | the target is inside the improve home but not in `answer-key/`, inside any other improve home (a folder above the target that has an `answer-key/` folder plus a regular `LEVEL`, `ledger.md` or `config.json`, or a `ledger.md` whose first line is the ledger header), inside the kit's clone, an agent settings file (`*/.claude/settings*.json`, `*/.claude.json`, `*/.codex/config.toml`, `*/.gemini/settings.json`) or the guard log; or it is outside `answer-key/` and read-only (the file, or the folder a new file would go in, is not writable); or its path is spelled through macOS `/.vol/`; or it matches an `owners` entry: `promote: <file> belongs to <owner>; <how>` |
| 2 | target and base | the candidate's `target:` is not the given target, or `base_sha256` is not the target's sha256 now. A candidate with kind `revert` is refused here too. For a target in the answer key or in the installed `loop-verifier` or `loop-coach` skill, the draft also needs its `<slug>.score` as a regular file whose `candidate_sha256` is this exact candidate's, at every level and with `--check` too (`the answer key and the loop's own skills take only a draft the verifier scored ...`), because a later revert of that file checks the same score. |
| 3 | blocks | a FIND block does not match exactly once |
| 4 | protected sections | a section under a heading matching `protected_headings` (Never, guardrail, safety, privacy, secret, security), or a block between `<!-- protected -->` and `<!-- /protected -->`, would change, or the new text would hold a protected section the old text did not (`a protected section would be added: <heading>`). A revert never touches a protected section, so a promotion that added one could not be undone: you add such a section by hand. The message names the heading. Answer-key files are exempt. |
| 5 | private text | the added lines hold what looks like private data or a secret: the patterns of `privacy_scan.py` (`scripts/_patterns.py`: emails, URL credentials, keys and tokens, home folder paths, labelled birth dates and record numbers, social security, phone, card and IBAN numbers, IP addresses, long numbers, secret assignments) or a word of config `deny_file`. The refusal names the kind, never the match. |
| 6 | caps | the target would pass its line or character cap (`caps`, by file name) |
| 7 | one change at a time | an earlier change to the target still waits for its check (its row reads `pending (check <date>)` and no later row closed it), or the target changed in the last `one_change_per_days` (7 by default; the refusal names the setting). A change that was reverted or undone does not count, and neither do revert, check, close and undo rows, so an undone file is free at once. An undo candidate passes over the change it takes back. Answer-key targets are exempt. |
| 8 | domain | the candidate's `domain:` differs from the domain derived from the target's path |
| 9 | level | `LEVEL` cannot be read or names an unknown domain; level 0 refuses everything; `--level 3` needs domain level 3; `--level 2` needs `--approved` and domain level 1 or more |

Gate 10, the level-3 gates, is listed in [autonomy-levels.md](autonomy-levels.md#the-level-3-gates).

## Step 6: promote or ask

At level 3, when every gate passes:

```sh
python3 "$COACH_KIT/scripts/promote.py" --level 3 "$C" ~/agents/house-rules.md
# promoted <slug>.candidate.md into <target>: 1 changed lines; old version <home>/versions/<slug>/<stamp>.before
```

If a level-3 gate fails, the coach does not retry around it: the candidate becomes one approval question in the weekly coach report ([`templates/weekly-digest.md`](../templates/weekly-digest.md)), the item titled "Weekly coach report (week of YYYY-MM-DD)". It says what went in on its own and why, sets each count beside its baseline, and asks you up to 3 questions. Every question shows its diff (10 lines or fewer), how many signals back it, the measure and the replay line. Then comes "Undo any of this week's changes?" and, when held files are due, one purge question with sizes. A question you leave open moves to the next week, except the purge question, which is asked again from new counts.

After your yes, in a domain at level 2 (or at level 1, for a change you wrote yourself), still with `--level 2`:

```sh
python3 "$COACH_KIT/scripts/promote.py" --level 2 --approved weekly-2026-03-02 "$C" ~/agents/house-rules.md
```

`<ref>` names where you said yes: an issue, a digest, a message id. `promote.py` does not check it, and level 2 skips the level-3 gates, so only run `--level 2` after a real yes.

A `<stamp>` is the real clock in UTC, `YYYYMMDDTHHMMSSZ` (with `-2`, `-3` on a collision), while the ledger's date column is the local day (`COACH_TODAY` in test mode), so an evening row can carry the next day's stamp. A stamp that runs behind its row's date points to a backdated row.

On promotion, `promote.py`:

1. copies the old target to `versions/<slug>/<stamp>.before` (an empty file when the target did not exist), with a `<stamp>.target` note (`target: <path>`, `created: yes|no`, `after_sha256:`, the sha256 of what the target holds after this step, or `none` when no file is left, then `stamp: <stamp>` and `before_sha256:`, the sha256 of the `.before`). A holdout file's versions stay inside the holdout, in `holdout/.versions/`;
2. moves the candidate and its score next to it as `<stamp>.candidate.md` and `<stamp>.score`;
3. writes the new target. A read-only answer-key file or folder is made writable only for this write, then its mode is restored; any other read-only target was refused at gate 1;
4. writes the ledger with its new row (by an atomic rename);
5. locks the `read_only` paths again (removes write bits).

If a step fails, the earlier steps are undone: `promote: <reason>; nothing was changed` (exit 2).

## Step 7: record rejected ideas

When an idea does not go in, the coach adds one line to `rejected/<slug>.md`:

```
- 2026-03-07: no better than live on 2 drafts in a row (cap status updates at 120 words)
- 2026-03-21: reverted, number did not move: 9 then 9 (cap status updates at 120 words)
```

Format: `- YYYY-MM-DD: <reason> (<change summary>)`. Write a line when the verifier fails every draft, when a hard gate refuses, when you say no, and when a change is reverted. The coach reads this file before every draft for the target.

## Step 8: the check after check_after_days, keep or revert

A promotion with a measure gets the ledger result `pending (check <date>)`, where the date is `check_after_days` (14 by default) after the promotion, and the baseline `promote.py` counted. `promote.py --due` lists the changes whose check date has come, and writes nothing:

```sh
python3 "$COACH_KIT/scripts/promote.py" --due
# due 2026-03-21: ~/agents/house-rules.md, measure M01, baseline 9 (lower is better; changed 2026-03-07: cap status updates at 120 words); old versions in <home>/versions/<slug> (this change: <stamp>.before)
```

It prints `nothing due` when there are none, and adds `the file changed since the promotion` when the target is no longer what the promotion wrote. `promote.py --due --apply` settles each due change, in code:

```sh
python3 "$COACH_KIT/scripts/promote.py" --due --apply
# kept ~/agents/house-rules.md: M01 moved from 9 to 4
# the check reverted ~/agents/notes-rules.md: M02 did not move from 3 (now 3, lower is better)
```

1. It runs the measure's command from `answer-key/measures.md` (the same row as at promotion; the promotion's `.target` note keeps the command's sha256).
2. When the count moved in the measure's direction from the baseline by at least the noise margin, the square root of the baseline rounded up (9 must fall to 6 or lower), it keeps the change: a `check` row, result `kept (<count>)`. A tie, a smaller move and a move the wrong way all revert, and the revert row names which.
3. Otherwise it reverts the change through the revert path below, with the why in the revert row. It fails closed: a count that did not move, a measure row that is gone or incomplete, a command that changed since the promotion, failed, ran past 120 seconds or printed anything but one whole number all revert the change. A number that cannot be shown to move does not stay.
4. When the revert itself is refused (the file changed since the promotion, by hand or by another branch), the change stays open, the run prints how to settle it and exits 1. Level 3 refuses every promotion while any check is a day or more overdue, so a check that did not run, or could not finish, stops the loop instead of leaving changes in by default.
5. While the ledger's hash chain is broken (`--verify-ledger`), no baseline or result in it can be trusted, so the check keeps nothing. It reverts every change whose check date has come, found through the version notes as well as the rows (an edited result cell or a dropped row hides none), counts nothing, and exits 2. Only a close, check or revert row whose own chain cell still matches counts as closing a change. Every run exits 2 until you restore `ledger.md`, and `--due` alone lists the same changes from the same notes, warns and exits 1.

Run it on a schedule as well as in the coach's weekly pass, for example a daily cron line. Cron reads no shell profile, so print the line in a shell where `COACH_KIT` and `IMPROVE_HOME` are set, with both paths filled in, and paste it into `crontab -e`:

```bash
echo "17 7 * * * mkdir -p \"\$HOME/.cache\" && IMPROVE_HOME=\"$IMPROVE_HOME\" python3 \"$COACH_KIT/scripts/promote.py\" --due --apply >> \"\$HOME/.cache/coach-check.log\" 2>&1 || echo \"coach-loop: the daily check exited \$?; the end of ~/.cache/coach-check.log, or the error above, says why\""
```

Exit 2 is any refusal (a broken chain, a missing improve home, a bad `config.json`) or python not finding the script; exit 1 is a change it could not revert or a crash, whose traceback is in the log.

To settle an open change by hand, the owner either reverts the file (edit it back, or remove the later edit and let the next `--due --apply` revert it), drafts an undo, or closes it:

- An **undo** is a candidate with `undoes: <stamp>` that takes the change back from the file as it is now. It goes in at level 2 only (`--approved`), passes over the change it undoes in gate 7, and its row (kind `undo`, result `n/a (undoes <stamp>)`) closes that change, so the file is free at once.
- A **close**, `promote.py --close <stamp> --approved <ref> [--why <reason>]`, keeps the change and ends its check: a `close` row, result `closed by the owner (<ref>)`.

`promote.py --revert` puts a version back by hand at any time:

```sh
python3 "$COACH_KIT/scripts/promote.py" --revert \
  "$IMPROVE_HOME/versions/$SLUG/<stamp>.before" ~/agents/house-rules.md \
  --why "number did not move: 9 then 9"
```

- The `.before` must come from that target's own `versions/<slug>/` folder and have a matching `.target` note. A revert cannot cross targets, and gate 1 still applies.
- It puts back only a version a promotion kept. The `.target` note must name the `.before`'s stamp and sha256 (`stamp`, `before_sha256`), and a ledger row that a promotion wrote (not a revert) must name both: its change ends in `(version <stamp>, before_sha256 <sha>)`. A `.before` that no promotion row names is refused at every level, 0 included, and so is the one a revert saved.
- For the answer key and the installed `loop-verifier`, `loop-coach` and `loop-builder` skills, the promotion's own files must sit beside the `.before` and agree with it: `<stamp>.candidate.md`, and `<stamp>.score` whose `candidate_sha256` is that candidate's. The candidate must name this target, have been drafted on the `.before` (`base_sha256`), and turn the `.before` into the text the note's `after_sha256` names. If any of these is missing or does not match, the revert is refused. So a ledger row for one holdout file cannot put back a different one.
- The ledger, `versions/` and the scores are files the same user can write. These checks make a forged revert harder; they do not lock anything (see [safety.md](safety.md#honest-limits)).
- Gates 4 and 5 apply too: a revert that would change a protected section (outside the answer key) or put back unsafe text is refused. Since gate 4 lets no promotion change, add or drop a protected section, that section check never stops the revert of a promotion on a file nobody edited since. Restore any other such file by hand.
- The target must still be what that promotion wrote: its sha256 must equal the note's `after_sha256`. If someone edited the file since, or the note has no `after_sha256`, the revert refuses (`... draft a reverse candidate or ask the owner`), so it never wipes out a later edit. Draft an undo, or edit the file yourself.
- The current text is saved as a new `.before` first, so the text the revert replaced is kept. That `.before` cannot be reverted to: to redo the change, draft a candidate.
- If the old text is empty and the note says `created: yes`, the file is **moved** to the holding folder (`holding`, default `~/.local/share/coach-loop/holding`) as `<basename>.<stamp>`, and `<holding>/MANIFEST.tsv` gets a row: when, from where, to where, size, why, and the earliest purge date (30 days later). Nothing is deleted.
- The revert appends its own ledger row (kind `revert`, by `promote.py`, change `reverted to <stamp>.before: <why>`, result `reverted`). That row closes the change: the promotion's row is never rewritten.
- Reverts work at every level, including 0. A reverted change no longer counts against the one-change window.

Rows with `n/a (...)` are never checked, so never reverted on their own.

## The replay check

A replay re-runs past situations in a sandboxed agent session, with the live text and with the candidate, and checks both results with the checks above. It is needed for level 3 in any domain with `"replay": true` in `config.json`, which by default is all three: `skills`, `folders` and `rules`. At level 2 the replay line is shown on the approval. No matching case (NONE) means an approval.

**Selection.** Cases whose `under_test` matches the candidate's target (its skill folder name, or the target's file stem), the candidate's own lesson first, at most `replay.max_cases` (6 by default) per side.

**Runs.** Each case runs `replay.repeat` times per side (3 by default, or `--repeat N`). `verify.py replay` refuses `--repeat` below 3 and runs at least 3 per side whatever `replay.repeat` says. Runs pool: every replay of the same run kind, draft, live target, model, adapter (its command, and for `claude` the first line of `claude --version`), `max_turns`, timeout, `pass_env` names, judge, kit version (`replay.py` and `replay_cases.py`) and chosen cases adds its runs to one pool and never replaces a run. The run kind keeps the two callers apart: the verifier's `verify.py replay` is a key run, and the coach's `replay.py --cases` is a dry run, so a dry run never adds runs to the pool a score is taken from. The draft in that list is the text it makes (its sha256), not the candidate file, so a redraft that changes only header lines joins the same pool. A side's status is the one more than half of its pooled runs share (PASS or FAIL); a tie or mostly ERROR is ERROR. Once a replay of a draft ends FAIL, its pool is marked failed, and a later replay of the same draft stays FAIL whatever its votes say: a rerun adds runs and never deletes one, and it never turns a FAIL into a PASS. Each run gets a fresh run folder `/tmp/agent-replay/<run>/` (mode 700) with `work/` (the fixture), `home/` (HOME for the agent's commands), `bin/` (shims, first on PATH) and `log/`. A `claude` run also gets a short Claude Code temp folder, `rt-<random>` in the run folder root (`/tmp/agent-rt-<random>` only when a long root would make the path too long), removed with the run. The folder is deleted after each run unless you pass `--keep` to `replay.py` (refused with holdout cases).

**Stopping.** Ctrl-C, SIGTERM or SIGHUP (a closed terminal) starts no new run, kills every running agent's process group and removes their run folders. `replay.py` then prints `replay: stopped`; `verify.py` prints `verify: stopped` on Ctrl-C or SIGTERM. Both exit 2, with no traceback.

**Statuses.**

| Status | When |
|---|---|
| FAIL | a case of the candidate's lesson fails on the candidate, or a live PASS becomes a candidate FAIL |
| ERROR | a candidate run errors (API error, timeout, nonzero exit, runner problem), or a live ERROR sits beside a candidate FAIL. Never counted as FAIL. |
| PARTIAL | it would pass, but cases were left out: dropped by the cap, or invalid blocks for this target |
| NONE | no case matched the target, or no case of the candidate's own lesson ran |
| PASS | none of the above. A case that fails on both sides does not block. |

Only PASS counts for level 3, with `replay_runs` at least 3, or `replay.repeat` if that is higher. The last line printed is a summary (one line, wrapped here):

```
replay_live=2/4 replay_candidate=4/4 replay_status=PASS replay_sha256=<sha> replay_model=<m> replay_runs=3
replay_noisy=0 replay_noisy_cases=- replay_per_case=L03-c1:0/3:3/3,L03-c2:3/3:3/3 replay_holdout=1/2:2/2
```

`replay_runs` is the fewest pooled runs of any case on a side, `replay_noisy` the number of cases whose runs disagree on a side, `replay_noisy_cases` the train ones among them, and `replay_per_case` the PASS runs per train case, live then candidate. The holdout shows only as counts: `replay_holdout` is how many held cases pass by majority, live then candidate. Level 3 also needs `replay_candidate` to be every replayed case (`4/4`): a case that fails on both sides passes the replay status but not level 3.

**Results.** A dry run's pools are in `replays/<slug>/results.json`; a key run's pools, which hold per-case holdout results, stay in the holdout folder (`.replays/<slug>/results.json` there), where only the verifier reads. Both are mode 600: the last summary and every pool of this candidate, keyed by a hash of what makes runs comparable. Case ids (holdout cases only as `holdout-1`, `holdout-2`, labels that change with every draft, with statuses and counts only), side, status, check names, PASS or FAIL. Never case text. An unreadable or wrong-shaped file is refused and left as it is: move it to the holding folder first.

**Model.** The replay runs on `replay.model` from `config.json`, the full model id your real sessions use. `REPLAY_MODEL` overrides it for cheap tests. The summary's `replay_model` is the model that ran: for `claude`, the id named in the `init` event of Claude Code's stream-json output, so an alias such as `haiku` shows as its full id; for `command`, or with no model in that event, the name asked for. `results.json` also keeps `model_requested`. Only a `replay_model` equal to `replay.model` counts for level 3, so pin the full id, not an alias. Another model's replay can still be shown on an approval.

**Adapters** (`replay.agent`):

- `claude` runs Claude Code headless with its own config folder, no MCP servers, web tools and network commands denied, and the Bash sandbox writing only inside the run folder (`work/`, `log/` and its temp folders):
  ```
  claude -p --output-format stream-json --verbose --model <model> --max-turns <n>
    --tools Bash,Read,Write,Edit,Glob,Grep,Skill --strict-mcp-config --mcp-config '{"mcpServers":{}}'
    --setting-sources user --permission-mode acceptEdits --add-dir <work>
  ```
  The prompt goes on stdin. A rules target is installed as `<run>/claude/CLAUDE.md`, a skill as `<run>/claude/skills/<name>/SKILL.md`. Later turns use `--resume`. Claude Code keeps your `HOME` but gets its own `CLAUDE_CONFIG_DIR`, so a login saved with `/login` may not carry over. A login in environment variables (`ANTHROPIC_API_KEY`, `CLAUDE_CODE_OAUTH_TOKEN`, Bedrock or Vertex) is the sure way; see [configuration.md](configuration.md#replay) for the full list and `pass_env`.
- `command` runs `replay.command`, an argv list with `{prompt_file}`, `{work}`, `{instructions_file}` and `{model}` placeholders, once per turn. The target is also written to `work/AGENTS.md` (rules) or `work/.agents/skills/<name>/SKILL.md` (skills). `HOME` is the run's empty `home/`. The final answer is stdout. There is no tool-call log, so `must_call` on a `tool` gives ERROR; on a shimmed `cmd` it works. Examples per agent: [adopt/other-agents.md](adopt/other-agents.md#replay-with-another-agent).

## The ledger

`ledger.md` is a Markdown table that `promote.py` writes, one row per promotion, revert, check, close or undo. It only grows: no row is ever rewritten, and a later row that names a change's version stamp closes it. `init.py` starts it with the header row from [templates/ledger.md](../templates/ledger.md). The columns, left to right:

| Column | Holds |
|---|---|
| `date` | the day of the step |
| `kind` | the candidate's signal kind, or `revert`, `check`, `close` or `undo` (rows only `promote.py` writes) |
| `by` | who drafted it and how it went in |
| `target` | the file's absolute path |
| `change` | the candidate's `change` line |
| `measure` | the measure the change should move (the candidate's `number`) |
| `baseline` | its value at promotion, counted by `promote.py` from the measure's command |
| `result` | the check's result, see below |
| `chain` | the first 16 hex of the sha256 of the chain cell above and this row's other cells |

A level-3 promotion's row:

```
| 2026-03-07 | length | coach, level 3 | `/path/to/home/agents/house-rules.md` | cap status updates at 120 words (version <stamp>, before_sha256 <sha>) | M01 status updates over 120 words per week | 9 | pending (check 2026-03-21) | 4a257eeb28cce87e |
```

The chain makes the ledger tamper-evident: a row edited, dropped or moved breaks the chain from there down, and `promote.py --verify-ledger` names the first such row by its number. It also checks that every note still finds its row (`ledger_chain`): a promotion's or a revert's `.target` note, and the `.closed` note a check or a close leaves beside the change it closed. Every row `promote.py` writes leaves one, so dropping the last row shows too, whatever its kind. While the chain is broken, level 3 refuses, `--due --apply` keeps nothing (it reverts every due change and exits 2), and a level-2 promotion warns. Anyone with your permissions can recompute the chain, so it catches slips and naive edits, not a determined forger (see [safety.md](safety.md#honest-limits)). A ledger from before the chain cell still reads; its rows count as unchained, and new rows chain on from them.

A promotion's `change` cell ends with the version it kept, `(version <stamp>, before_sha256 <sha>)`, so `--revert` can check that a `.before` is one a promotion kept. The `by` column is the candidate's `producer` plus how it went in: `coach, level 3`, or `coach, approved <ref>` after your yes. The `target` cell is the file's absolute canonical path (your home spelled out, symlinks resolved), so a changed `HOME` cannot hide a row from the one-change window; `promote.py --due` and its other output show it with `~`. Rows from older versions that start with `~` are still read. A holdout edit shows only the absolute holdout folder plus `/` as its target, and `holdout edit` as its change.

| `result` | Meaning |
|---|---|
| `pending (check <date>)` | The change named a measure. `promote.py --due` lists it from that date until a later row closes it. |
| `kept (<count>)` | A check row: the count moved by at least the noise margin, so the change stays. |
| `reverted` | A revert row (kind `revert`), by hand or by the check. |
| `closed by the owner (<ref>)` | A close row (`promote.py --close`). |
| `n/a (no number to check)`, `n/a (no measure <id>)`, `n/a (undoes <stamp>)` | Nothing to check. Never reverted on its own. |
| `reverted YYYY-MM-DD` | Only in ledgers from before the chain, which rewrote a pending row on revert. |

## Versions

```
versions/<slug>/
  <stamp>.before          the target's text before the change (empty if it was created)
  <stamp>.target          whose version it is: target: <path>, created: yes|no, after_sha256: <sha|none>,
                          stamp: <stamp>, before_sha256: <sha of the .before>, ledger_chain: <its row's
                          chain>, and for a change with a measure: measure, measure_sha256, baseline
  <stamp>.candidate.md    the candidate that replaced it
  <stamp>.score           the score that let it in
  <stamp>.closed          the check or close row that closed change <stamp>: closes, kind, ledger_chain
```

The versions slug has a readable part and a hash. The readable part is the target's real path with your home removed, every run of non-alphanumeric characters replaced by `-`, lower case, at most 67 characters. Then come `-` and the first 12 hex characters of the sha256 of the path, so two targets never share a folder. For `~/agents/house-rules.md` it starts with `agents-house-rules-md-`. The hash depends on the full path, so it differs per machine: always get it from `python3 "$COACH_KIT/scripts/_common.py" --slug <target>`.

## The kill switch

`LEVEL` holds one line of `domain=level` pairs:

```
rules=2 skills=2 folders=2
```

Lower a number to slow a domain down, at any time: `skills=1` stops the coach drafting skill changes; `skills=0` makes `promote.py` refuse every skill promotion. Reverts keep working at level 0. A missing file or a missing domain means 2. A token that is not `domain=level`, or a name that is not a domain, refuses every promotion until you fix it. See [autonomy-levels.md](autonomy-levels.md).

## Exit codes

| Code | Meaning |
|---|---|
| 0 | ok (a replay PASS or PARTIAL) |
| 1 | a check found problems (scan hits, a replay FAIL or ERROR) |
| 2 | refused, a usage error, or a replay stopped by Ctrl-C, SIGTERM or SIGHUP. One reason line on stderr, prefixed with the script name. |
| 3 | nothing to score (an empty split, or a replay NONE) |

The launch lint has its own codes. In hook mode, 2 blocks the call and everything else allows it. `workflow_lint.py --check FILE...` exits 0 when it finds nothing, 1 on a hit and 3 on an error (no FILE at a terminal, an unreadable FILE, a bad hooks config); with no FILE and stdin not a terminal (a hook registered with `--check` by mistake) it exits 0.
