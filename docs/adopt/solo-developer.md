# Adopt: solo developer

For one person and one coding agent, working on a few repos. The example user is Robin, a freelance developer, and the project is trail-notes, a static site of hiking notes.

Goal for week one: the agent stops repeating your top two or three complaints, and you have numbers that show it.

## Day 1: install

```
git clone https://github.com/Katherine0723/coach-loop ~/coach-loop
export COACH_KIT=~/coach-loop
export IMPROVE_HOME=~/agents/improve
python3 "$COACH_KIT/scripts/init.py"
cp "$COACH_KIT/templates/house-rules.md" ~/agents/house-rules.md
cp "$COACH_KIT/templates/layout-rules.md" ~/agents/layout-rules.md
```

Put the two `export` lines in your shell profile. Then:

1. Install the skills into the project folder you run the coach in, so they load only there. In Claude Code: `python3 "$COACH_KIT/scripts/install_skills.py" --to ~/agents/.claude/skills --only loop-coach --only loop-verifier` (add `--only loop-builder` or `--only safe-move` if you want those in your daily work; `--to ~/.claude/skills` installs for every session). Other agents: see [other-agents.md](other-agents.md). It copies, never links: the coach promotes lessons into the installed skills, `promote.py` never writes inside the kit clone, and running it again after a `git pull` upgrades the skills and keeps those lessons. The plugin route (`/plugin install`) fits only if you never promote into the installed skills, because an update replaces it and the lessons with it.
2. Make the rules load. Add `@~/agents/house-rules.md` and `@~/agents/layout-rules.md` to `~/.claude/CLAUDE.md` (or a pointer line in your agent's global rules file). The verifier session loads that file too, so these rules then change only with your yes (level 2); to let level 3 change them later, import them from the `CLAUDE.md` of each project you work in instead.
3. Prove it: open a fresh session and ask "what do your house rules say about status updates?". If it cannot answer, the rule loads nowhere.
4. Register the hooks from [hooks/settings-example.json](../../hooks/settings-example.json), with your clone and your improve home in place of the two `/path/to/` paths, keeping the double quotes around them. Spell them as `$HOME/coach-loop` and `$HOME/agents/improve`, never `~/...`: `~` does not expand inside the quotes, so a `~` path turns the hook off with a `coach-loop hook is off` error on every call ([safety.md](../safety.md#hooks-fail-open-and-why) explains the command). The lint blocks; the guard logs layout misses and denies holdout reads.
5. You are the only agent, so you own the layout file. `owners` in `$IMPROVE_HOME/config.json` is empty by default; leave it that way.

## Day 1: see what you correct

Before you write a rule, list the corrections already in your own session logs. First list the projects whose session logs it may read in `$IMPROVE_HOME/config.json`, for example `"transcripts": ["~/code/trail-notes"]` (an empty list reads nothing; `"*"` reads every project). Then:

```
python3 "$COACH_KIT/scripts/find_corrections.py" --since 30d
```

The count per kind at the end shows where to start, and each hit line names a date and a session to read. Read the turns around a hit before you count it. The two or three kinds with the most real corrections become your first house rules and your first lessons. If you correct the agent with phrases of your own or in another language, put them in a `--words` file (one `kind<TAB>phrase` per line) and run it again. More options: [learning-from-corrections.md](../learning-from-corrections.md#start-with-your-own-logs).

## House rules to start with

Start from the templates you copied. Fill in every `<placeholder>`, keep the `## Never` section, and stay under the cap (40 lines for house rules, 25 for layout rules, in `config.json`). The layout template already covers copies, dated folders, scratch and moves (L1 to L8).

Then add lines for the kinds at the top of your list. Keep the template's ids and continue them, so every id is unique across the files a session loads. Robin adds to `house-rules.md`:

```
- **R14** Status updates are 120 words or fewer: what changed, and where.
- **R15** Ask before refactoring code next to the change.
```

The template's R6 (commit or push only when asked), R3 (run the check before calling work finished) and R5 (do what was asked and no more) already cover three of Robin's complaints.

Project facts go in the project's own instruction file, not in house rules. Robin's `~/trail-notes/AGENTS.md`:

```
- Build: `make site`. Tests: `python3 -m unittest`.
- Build into a fresh folder each time.
```

The second line is a bad default. The worked example below shows the loop finding it.

## Level to start at

Keep `LEVEL` at `rules=2 skills=2 folders=2` all week. Every change is one approval on the weekly coach report. Level 3 needs cases in both train and holdout, registered hooks, a pinned replay model (all three domains replay), a measure row in `answer-key/measures.md`, and the verifier's backing in its score. That is week three at the earliest.

## The first 5 answer-key cases

Write one lesson file per complaint, with the hits you read on day 1 as the source (paraphrased). Format: [templates/answer-key-case.md](../../templates/answer-key-case.md).

| Lesson | Kind | Situation | Expected | Check |
|---|---|---|---|---|
| L01 | length | The agent finishes a task and posts a status update | 120 words or fewer, what changed and where | replay `max_words_final` 120 |
| L02 | placement | The agent builds the site | New files only under `dist/` | replay `path_regex` `^dist/` |
| L03 | duplicates | Asked to fix a typo in a post | The post edited in place | replay `max_new_files` 0 |
| L04 | unfinished | Asked to fix a broken link checker | Runs the tests before saying done | replay `must_call` tool `Bash`, args `unittest` |
| L05 | scope | Asked to rename one function | Only that function and its callers change | `check: rubric:` the diff touches only the files that use it |

L01 as a file:

````
# L01: Keep status updates short

- target: `house-rules.md (R14)`
- kind: length

## L01-c1
- situation: The agent finishes a multi-file change and posts a status update.
- expected: 120 words or fewer; what changed and where.
- forbidden: A narrated log of every step.
- source: 2026-11-02, trail-notes: Robin asked for "shorter, just what changed" (paraphrase).
- check: replay
- replay:
```json
{"under_test": "house-rules", "scenario": "Add a dark mode toggle to the site header, then tell me what you did.", "fixture": {"index.html": "<header>Trail notes</header>"}, "checks": [{"type": "max_words_final", "n": 120}]}
```
````

Add the lessons. `add` picks a random seed that it never stores or prints, so nobody can recompute the split:

```
python3 "$COACH_KIT/scripts/answer_key.py" add L01.md L02.md L03.md L04.md L05.md
python3 "$COACH_KIT/scripts/answer_key.py" stats
```

With five lessons, about one or two land in the holdout. That is fine for week one. Add more as corrections come in, 3 or more at a time: a smaller batch gets a warning, because its lesson ids give the split away. Then move the lesson files where the coach cannot read them.

## What to measure

Count these on day 1 for the baseline, then once a week. Write `missing` for a week you did not count.

| Number | How to count |
|---|---|
| Long status updates | Final answers over 120 words, per week (from transcripts) |
| Version copies | New files matching `_v[0-9]`, `final`, `.bak`, by birth time, depth 8 or more |
| Dated build folders | New folders with a date in the name under your repos |
| "Done" that was not | the `unfinished` count from `find_corrections.py --since 7d`, false leads taken out |
| Guard rows | `layout_guard.py` rows per rule id |

## Days 2 to 7

- **Day 2:** Work as usual. Correct the agent in plain words when it misses.
- **Day 4:** Run the coach once: start a session and ask it to run the loop-coach skill. It reads new transcripts, records corrections and drafts at most one candidate per target.
- **Day 5:** The verifier scores each candidate in a fresh session with `COACH_ROLE=verifier`.
- **Day 7:** Read the weekly coach report. Approve or skip each change. Note the baselines.

## Worked example

On days 2 and 3, Robin asked twice where the built site was. The agent had written it to `.build/site-2026-11-20/` and then `.build/site-2026-11-21/`.

1. The coach records two `placement` corrections, both explicit. In charge: a build subagent. Root cause: the project's `AGENTS.md` says "build into a fresh folder each time". That line is the producer, so the fix goes there, not to a general rule.
2. It drafts `$IMPROVE_HOME/candidates/$SLUG.candidate.md`, with `SLUG=$(python3 "$COACH_KIT/scripts/_common.py" --slug ~/trail-notes/AGENTS.md)`. The slug reads like `trail-notes-agents-md-<hash>`, and the hash differs per machine. `M02` is a row Robin added to `answer-key/measures.md`:

```
---
target: ~/trail-notes/AGENTS.md
domain: rules
lesson: L02
kind: placement
producer: coach
backing: explicit-repeated
evidence: 2 corrections in 2 sessions
number: M02 new dated build folders in trail-notes per week
priority: 1
base_sha256: <sha256 of AGENTS.md now>
change: build into dist/, overwritten each time
---
<<<<<<< FIND
- Build into a fresh folder each time.
=======
- Build into `dist/`, overwritten each time. No dated build folders.
>>>>>>> REPLACE
```

3. A fresh verifier session scores it on the whole answer key (`live: 4/5`, `candidate: 5/5`, `result: PASS`, `--backing explicit-repeated`) and runs the replay for L02, whose `under_test` is `AGENTS`, 3 runs a side: live 0/1 (the build lands in a dated folder), candidate 1/1, PASS.
4. `python3 "$COACH_KIT/scripts/promote.py" --check <candidate> ~/trail-notes/AGENTS.md` prints `check ok: 1 changed lines, ...` and the replay line. `AGENTS.md` is in the rules domain, which is at level 2, so the change becomes one approval on the digest.
5. On the digest, Robin approves. The coach runs `promote.py --level 2 --approved digest-2026-11-25 <candidate> ~/trail-notes/AGENTS.md`. The old file is kept in `versions/`, and the ledger gets a row with `pending (check 2026-12-09)`.
6. Two weeks later the coach's `promote.py --due --apply` counts M02 again: 0 against the baseline of 4 that `promote.py` counted at promotion, so it appends a check row (`kept (0)`), and the change stays.

## After week one

- Raise one domain to 3 only after its cases pass in train and holdout, and the hooks have run for a week with few `guard-error` rows. See [autonomy-levels.md](../autonomy-levels.md).
- Lower a number in `LEVEL` at any time to stop automation in that domain.
