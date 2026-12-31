# Learning from corrections

Each time you have to correct an agent, your setup failed to tell it something. The coach turns those moments into small, measured changes. This page covers what to treat as a correction, how to read transcripts for them without leaking anything, what to write down for each one, and which file the fix belongs in.

The coach keeps its own working copy of the kinds and routes in the skill: [signals.md](../skills/loop-coach/references/signals.md) and [routes.md](../skills/loop-coach/references/routes.md). This page is the reasoning behind them.

## Contents
- [Start with your own logs](#start-with-your-own-logs)
- [Signals](#signals)
- [Mining transcripts safely](#mining-transcripts-safely)
- [Recording each correction](#recording-each-correction)
- [When a correction becomes a lesson](#when-a-correction-becomes-a-lesson)
- [Routes: the smallest fix](#routes-the-smallest-fix)
- [From lesson to answer-key case](#from-lesson-to-answer-key-case)
- [What the coach measures](#what-the-coach-measures)

## Start with your own logs

Before you write a rule or a lesson, look at what you really correct. [`find_corrections.py`](../scripts/find_corrections.py) counts the turns you typed in your own session logs that look like corrections. First list the projects whose session logs it may read in `$IMPROVE_HOME/config.json`, for example `"transcripts": ["~/code/trail-notes"]` (an empty list reads nothing; `"*"` reads every project). Then run it:

```
python3 "$COACH_KIT/scripts/find_corrections.py" --since 30d     # the first time: a month back
python3 "$COACH_KIT/scripts/find_corrections.py" --since 7d      # then once a week (the default)
```

- **Where it reads.** Claude Code logs (`$CLAUDE_CONFIG_DIR/projects/`, else `~/.claude/projects/`) and Codex logs (`$CODEX_HOME/sessions/`, else `~/.codex/sessions/`), under your `HOME`, whichever you have, and only for the projects config `transcripts` lists: a log counts for the folder its session started in. Before it reads, it says on stderr how many files it reads and where. `--agent claude` or `--agent codex` keeps to one format, and `--logs PATH ...` reads the files or folders you name instead.
- **Only what you typed.** Tool results, slash commands, text the agent injected and subagent turns are left out, and so are turns that are not yours: a headless or SDK session, a turn that opens with a sender tag (`[build-bot] ...`) or `Message from`, a prefix you list in `$IMPROVE_HOME/ignore-prefixes.txt` (one per line, such as the opening words of your scheduler's prompts), a forwarded or quoted message, and a turn over 600 characters, which may be pasted. The tally says how many such turns matched; they never count.
- **What it leaves closed.** Every session id in `$IMPROVE_HOME/skip-sessions.txt`, every `project:<glob>` line there (a whole project's folder, such as a client's), and every session the guard log tags `holdout.read`. It never searches the improve home, and it writes no file.
- **What it prints.** Counts only by default: one per kind, a total, and what was not counted. `--show-text` adds one line per hit, oldest first: date, short session id, kind, and the first 100 characters of your turn. `--json` gives a list instead (with text only with `--show-text`), `--limit N` shows only the newest N hits while the counts still cover them all, and `--count length` (or any kind, or `total`) prints one number, for a measure's command.
- **Missing, never 0.** An empty `transcripts` list, no log files, or files with no turn you typed in the window in a format it knows (such as a Gemini chat, or a week you did not work), is a count it could not take: it says why on stderr, prints nothing and exits 1, so a measure built on it fails instead of reading 0.
- **Your words.** The phrases live in `$IMPROVE_HOME/correction-phrases.tsv`, one `kind<TAB>phrase` per line, which `init.py` copies from [`templates/correction-phrases.tsv`](../templates/correction-phrases.tsv); a home without one falls back to the kit's copy. They start as a few English seeds, so add your own there, in every language you type in. `--words FILE` adds a second file of the same lines for one run. The same request typed twice in one session is a hit of kind `unfinished` without any phrase.
- **Turns that start in your editor.** In VS Code or JetBrains a turn can open with an IDE context block such as `<ide_opened_file>` or `<ide_selection>`. Those blocks are cut from the front and the words you typed after them are still searched; only a block with nothing typed in it is skipped.
- **No logs.** It says so on stderr and exits 0. Record the counts for that week as `missing`, not 0.

Each hit is a lead. Read the turns on both sides of it before you call it a correction, then record it as [below](#recording-each-correction), in your own words.

## Signals

### What you say: ten kinds

Start from what `find_corrections.py` finds in your own logs, not from this table. The phrases below are examples of how each kind can sound, not the seed file: the seeds are in [`templates/correction-phrases.tsv`](../templates/correction-phrases.tsv), and your copy of it is where the words you really type go, in every language you type in. A coach that knows only these examples misses most of yours.

| Kind | The miss | Phrases you might see |
|---|---|---|
| clarity | You could not follow it | say it plainly, I'm lost, less jargon, what do you mean by |
| duplicates | A second version, a backup, a stub or an extra folder | keep just one, which one is current, why are there two, drop the copy |
| language | The wrong language, or a language request forgotten | reply in Spanish, I wrote to you in French, slides stay English |
| leftovers | Scratch files, renders or temp output left lying around | tidy this up, what are these files, get rid of the temp stuff |
| length | Too long, or more than you needed | shorter please, cut it down, one line is enough, skip the recap |
| look | The result looks off to you | looks like a template, feels machine-made, not polished, spacing is off |
| placement | A file landed in the wrong spot, sits too deep or hidden, or was never handed to you | which folder, I can't see it, bring it up a level, why is it buried |
| routing | The wrong skill, model, team or path through the setup | you have a skill for this, hand it to the team, wrong model, do this one yourself |
| scope | Misread the ask, or did more or less than it | I only wanted, that's not the question, leave the rest alone, nobody asked for that |
| unfinished | Reported done when it was not | it still fails, same error, you said it was fixed, carry on |

A matching phrase is a lead, not yet a correction. Read the turns on both sides of it first. "Could you tidy up the intro?" asks for an edit; it is no leftovers complaint.

### What you do: often louder than words

| Signal | How it shows up |
|---|---|
| Asking twice | The same request two or more times in one session, or again in a later one |
| A refused or stopped tool call | You declined a permission prompt, or cut a tool call off |
| An undo | You reversed the agent's change: a git revert, a restore, or an edit that brings the old text back |
| Continue after "done" | The agent reported it had finished, and your next turn tells it to keep going |
| Your own file moves | A file shows up at a new path, and no transcript has an agent writing, moving or copying to that path |

### Your own moves: the strongest taste signal

When you move a file yourself, you give no reason. You simply put it where it belongs, and nothing tells the coach more about your taste.

Spotting such moves takes a weekly listing of path, size and birth time, kept in a hidden folder, or kept by the files agent, which reports them in its [folder counts](roles.md#folder-counts). When the same size and birth time reappear under another path, and no transcript shows an agent writing, moving or copying there, you made that move. Most Linux file systems report no birth time; there, use the first week the listing saw the path. The kit ships no script for this.

Record the date, the extension, the project, and the old and new folders relative to the project. Leave out the file name. A move can go straight into the answer key as a layout case through [`answer_key.py add`](../scripts/answer_key.py), which picks each lesson's side by a random seed. The coach never reads holdout files, but for lessons it drafted it knows their ids, so which side a move case landed on stays hidden only if you or another agent wrote it.

### Other places corrections show up

- Comments where you turn down, redo or reopen a result: issues, review threads, approval questions.
- The guard log: layout rule ids and lint rows (`lint.block`, `lint.allow`), counted by id. The log holds no paths.
- Messages from other agents, such as folder counts and folder issues ([roles.md](roles.md#messages-between-agents)).
- Scheduled runs that failed or timed out. File these as tool or environment failures.

## Mining transcripts safely

A transcript records everything a session saw: file contents, command output, sometimes a secret. Treat it as private, and as a place holdout text may have leaked into.

1. **New material only.** The state file `$IMPROVE_HOME/coach-state.json` keeps a read position per transcript file. Each run starts there; old sessions are never reread to double-check.
2. **Skip list before anything opens.** The list is `$IMPROVE_HOME/skip-sessions.txt` plus every session the guard log tags `holdout.read` (config `guard_log`, default `~/.cache/coach-guard.tsv`). `verify.py` copies those ids into the skip list itself before each holdout read, replay and validate. A listed session's transcript and its subagent folder stay closed, correction or not, since that session read holdout text. The guard writes these rows only where its hook is registered (Claude Code). With another agent, add each verifier session's id by hand.
3. **Tally holdout rows, never inspect them.** Count the `holdout.*` rows in the guard log, and do not open a transcript to learn what one was about.
4. **Named folders only.** No recursive search, `find` or glob that starts above the improve home. History commands get a path: `git log -p -- skills/`, never a bare `git log -p`.
5. **One list for every worker.** For a large backlog, run one worker per project folder in slightly overlapping chunks, and give each of them the same skip list.
6. **Context around each hit.** Look at the turns before and after, and keep only real corrections.
7. **Paraphrase.** Write "Robin wanted the build in dist/", not the quote. No file contents, secrets, other people's names or data values.
8. **Counts every run.** Write the number of corrections per kind, per skill and per project to the state file. When a lesson works, its kind fades from these counts.
9. **A second reader.** Before a lesson turns into a candidate, a separate skeptical worker rechecks its evidence. Neat patterns are often wrong: one file counted twice, an example that never happened, a limit you never actually set.

Where transcripts live depends on the agent. Claude Code: `~/.claude/projects/`, with each session's subagents in a folder named after its id, and typed prompts in `~/.claude/history.jsonl`. Codex: `~/.codex/sessions/` (check your version). Others: [adopt/other-agents.md](adopt/other-agents.md). If your agent keeps nothing you can read, drop short paraphrased notes into `$IMPROVE_HOME/inbox/` instead.

For Claude Code and Codex logs, [`find_corrections.py`](#start-with-your-own-logs) does the first pass and keeps the skip list of step 2 closed for you. Steps 6 to 9 stay yours.

## Recording each correction

One record per real correction:

| Field | What goes in it |
|---|---|
| date and session | The date, and the session id so it can join a skip list later |
| kind | One of the ten kinds, or an action signal |
| did | What the agent did, in your words |
| wanted | What you wanted, in your words |
| in charge | Who really acted: the agent or subagent type, the project folder, the instruction file it loaded, the last skill it loaded. That last skill is often innocent |
| root cause | One of five: an instruction was missing, an instruction said the wrong thing, a project fact was out of date, a default was wrong, or a tool or the environment broke |
| route | Where the fix goes (see the routes below) |

Example, from Robin's trail-notes site:

```
- date: 2026-02-27, session 7f3c2a10
- kind: placement
- did: put the built site in .build/site-2026-02-27/
- wanted: the build in dist/, replaced each time
- in charge: a build subagent started by a launch script; project trail-notes; AGENTS.md loaded, with nothing about output folders
- root cause: wrong default; the launch script hardcoded the dated folder
- route: fix the launch script (the producer) first, then send a layout proposal
```

## When a correction becomes a lesson

- Two real corrections, in your own words, make a lesson. So does a single one that carries a safety flag: a refused credential, a wrong host, path, database or account, lost work, or exposed sensitive data.
- A lesson resting on one long session is marked weak.
- Tool and environment failures go on a list of their own. No wording repairs a crashed tool.
- Order: safety lessons come first; rank the rest by the number of distinct sessions where the miss appeared.
- Tag the backing honestly: `explicit-once`, `explicit-repeated` or `inferred`. Keep what you said apart from what you did, and drop any limit or habit you never stated. The coach's tag is only its reading. The verifier records its own with `verify.py score --backing`, and only an explicit backing there can promote at level 3. An inferred rule always comes to you as a question.

## Routes: the smallest fix

Specific beats general. If a task prompt, project file, skill or script names the wrong path, a general rule somewhere else loses to it. So fix the producer, the thing that caused the miss, and write a general rule only when no single producer exists.

| The fix is about | It goes to |
|---|---|
| How to work with you: language, length, reporting, plain words | `house-rules.md`, the file every session imports. Never a file that only one machine loads |
| Something true on one machine only | That machine's local rules file |
| Placement, folder names, cleanup | The files agent, as a layout proposal, when an `owners` entry gives it the layout file. With no files agent and no entry, a candidate against `layout-rules.md` or the project's layout file |
| A project fact (build command, folder, owner, host) | That project's instruction file (`AGENTS.md`, `CLAUDE.md` or your agent's equivalent), plus a message to the knowledge agent |
| A miss caused by one of your skills | That skill's `SKILL.md`, at the real path a session loads (resolve links with `realpath`). A skill a verifier session loads (a personal skills folder, or one in or above the folder that holds the improve home) changes only at level 2, by its real path or through the link |
| A miss caused by a third-party skill | A scoped line in house rules ("With the deploy skill: ...") or a small companion skill of your own. Never edit the library skill, since its next update overwrites you |
| A hardcoded path in a launch script, task prompt or renderer | That script or prompt. The [launch lint](../hooks/workflow_lint.py) flags dated and versioned folders |
| Knowledge base content | The knowledge agent, as a message: page, what is wrong, session, date |
| Another agent's behavior | That agent, as a message with the exact text you propose |
| The loop's own controls: `LEVEL`, `config.json`, the ledger, the kit clone, an agent settings file | You, as an item in the weekly coach report with the exact text. `promote.py` refuses these at every level |
| Tool or environment failure | A separate list in the weekly coach report. No candidate |

A few habits go with the table:
- **Confirm the rule loads.** Text in a file no session imports is still a draft. Before drafting, open a fresh session, or read the replay's start-up event, and check that the target loads where the miss happened.
- **Look for contradictions.** When a general rule changes, search project instruction files, skills and scripts for lines that say otherwise, and route each one.
- **Retire stale rules.** A rule pointing at a path that is gone, or contradicted by newer corrections, gets a candidate that rewrites or removes it.
- **Moving existing files is your call.** Bringing old files in line with a new layout rule is always a question, one per change, naming the projects and the file counts.
- **Escalate to a choke point.** If the same lesson fails twice as text, propose a hook, a lint or a gate instead; text alone drifts back. Registering a hook edits an agent settings file, so that too is your call.

## From lesson to answer-key case

Each lesson becomes a lesson file holding one or more cases: the situation, what is expected, what is forbidden, the source (a dated paraphrase) and a check. The format is in [templates/answer-key-case.md](../templates/answer-key-case.md); replay checks are in [templates/replay-case.md](../templates/replay-case.md).

```
python3 "$COACH_KIT/scripts/answer_key.py" add L07.md L08.md L09.md
```

Run it in a shell the coach never sees. `add` draws a random seed and never stores or prints it, so nobody can recompute the split, and it prints totals only. Add lessons three or more at a time: with fewer, the totals give the split away, and `add` warns you. The coach can still tell which of its own drafts went to the holdout, so edit them before you add them and write some lessons yourself. Then move the source files out of every folder the coach reads or your agents work in. Details: [protocol.md](protocol.md#adding-lessons-split-by-lesson).

Try every check before it enters the key, on a correct answer, a forbidden answer and an empty one. A check that lets the forbidden answer through is worse than having none.

## What the coach measures

- Corrections per kind, per skill and per project, each run, plus the read positions so the next run picks up where this one stopped. A count it could not take is `missing`, never `0`.
- For each promoted change, in `ledger.md`: the number it should move, the baseline `promote.py` counted when it went in, and the count once the check period ends (`check_after_days` in `config.json`, 14 by default). The counting command is a row of `answer-key/measures.md`, which the coach reads and never edits. `promote.py --due --apply` counts the due ones and reverts any change that failed to shift its number the way the measure points.
