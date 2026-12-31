# Concepts

## Contents
- [The idea](#the-idea)
- [Who it is for](#who-it-is-for)
- [The four pieces](#the-four-pieces)
- [The loop](#the-loop)
- [Vocabulary](#vocabulary)
- [Levels](#levels)
- [Adapt it to your setup](#adapt-it-to-your-setup)
- [How it compares](#how-it-compares)
- [What it is not](#what-it-is-not)
- [Where to go next](#where-to-go-next)

## The idea

Your agent repeats mistakes you already corrected. You fix it in chat, it agrees, and a week later it does the same thing again, because the correction never reached the file that caused it. coach-loop turns each correction into a test case and lets a coach propose one small change to the file behind the miss. An independent verifier then scores that change on your past corrections, including a holdout. The coach never reads holdout files, though for lessons it drafted it knows their ids. Only after that does the change go in: with your yes, or automatically behind hard gates. Every change keeps the old version, writes a ledger row naming the number it should move, and after `check_after_days` (14 days by default) `promote.py --due --apply` counts that number again and reverts the change when it did not move. Run that check from the coach's weekly pass or a daily schedule; while a check is overdue, level 3 stops.

It is a framework, not someone's setup. It works with Claude Code, Codex, Cursor, Gemini CLI or any agent that reads instruction files and can run a shell. The scripts are Python 3.9+ with no dependencies.

## Who it is for

> **Who this is for.** You work with a terminal coding agent (Claude Code, Codex, Cursor, Gemini CLI or Copilot CLI) that keeps its session logs on disk, and you are at ease running commands and setting environment variables. New to the words? [docs/concepts.md](#vocabulary).
>
> **What you need.** macOS or Linux (on Windows, WSL2: native Windows is refused), Python 3.9 or newer, bash and git. There is nothing to install and no dependency. The replay, needed only for level 3, also needs your agent's command-line tool signed in through environment variables, and runs on your model's bill ([what it costs](protocol.md#what-a-replay-costs)).
>
> **Not for, yet.** Browser and desktop chat apps (ChatGPT, Claude.ai, Microsoft 365 Copilot): they keep no local logs, environment or separate verifier session. Teams and fleets: one improve home per person works today; a shared coach for many people or machines is not built yet ([docs/adopt/team.md](adopt/team.md#not-yet)).

In three lines:

- **You correct your agent as usual.** Say "shorter, just what changed" in plain words. coach-loop finds those turns in your session logs and turns each into a test case. Its English seed phrases catch few of them at first (4 of 28 on a blind set), so you add the words you type.
- **It proposes one small rule edit at a time.** A coach drafts a FIND and REPLACE edit to the one rule behind the miss. You approve it, or, once you allow it, it goes in on its own through gates written in code.
- **Each edit is tested and can be undone.** A separate verifier scores it on your past corrections, some held back from the coach. Every old version is kept, and an edit with a measure is checked once, 14 days later: it stays only if its number moved the right way.

## The four pieces

| Piece | What it does | In this kit |
|---|---|---|
| Generator | The agent doing your work, plus a builder role that hands work to it with a full spec. | your agent, [`skills/loop-builder`](../skills/loop-builder/SKILL.md) |
| Verifier | An independent checker. It scores work and proposed changes on the answer key of past corrections, with a hidden holdout. It edits nothing (the one exception: a holdout case, through `verify.py holdout-edit` with your yes), and anything it cannot verify is a FAIL. | [`skills/loop-verifier`](../skills/loop-verifier/SKILL.md), `scripts/verify.py`, `scripts/replay.py` |
| Coach | Reads the misses and writes ONE candidate change per target file. It never edits live files, the answer key or the verifier. | [`skills/loop-coach`](../skills/loop-coach/SKILL.md) |
| Autonomy levels | Decide how a scored candidate goes in: not at all, by your hand, by your approval, or automatically through hard gates. Lowering a number is the kill switch. | `LEVEL`, `scripts/promote.py` |

One script writes live targets: `promote.py`. The coach drafts, the verifier scores, and the gates in `promote.py` decide. No piece grades its own work. See [roles.md](roles.md) for who may read and write what.

## The loop

```mermaid
flowchart TD
    S["Signals: your corrections, files you moved yourself, guard and lint hits, weekly numbers"] --> C["Coach: reads rejected ideas, drafts ONE candidate per target"]
    C --> K["Candidate file: FIND and REPLACE blocks against the target's sha256"]
    K --> V["Verifier: scores live and candidate"]
    T[("Answer key: train")] --> V
    H[("Answer key: holdout, verifier only")] --> V
    V --> R["Replay: re-run past corrections in a sandbox, live text vs candidate text"]
    R --> SC["Score file, tied to the exact draft by sha256"]
    V --> SC
    SC --> G{"Hard gates in promote.py"}
    LV["LEVEL file: the kill switch"] --> G
    G -->|level 3 and every gate passes| P["Promote: old version kept in versions/"]
    G -->|level 2, or a level-3 gate fails| A["Approval: one question in the weekly coach report"]
    G -->|a hard gate refuses| X["rejected/: one line with the reason"]
    A -->|yes| P
    A -->|no| X
    X --> C
    P --> L["Ledger row: number, baseline, pending check date"]
    L --> D{"Check after check_after_days: did the number move?"}
    D -->|yes| KEEP["Keep it, write the measured value"]
    D -->|no| RV["The check reverts it: old text back, a created file goes to the holding area"]
```

In words:

1. **Signals** come in: your corrections in your own words, the same request repeated, a rejected tool call, a revert, files you moved yourself, and hits from the guard hooks.
2. **The coach** groups them into lessons, reads the rejected ideas for the target, and drafts one candidate per target file.
3. **The verifier** scores the live version and the candidate on the whole answer key, holdout included, and records its own reading of the backing (and, in a taste area, whether the change is mechanical). In every default domain it also runs a **replay**: the same past situations in a sandbox, with the live text and with the candidate, each run 3 times (`replay.repeat`) so the majority decides.
4. **The gates** in `promote.py` check the score, the size of the change, protected sections, the number to measure and the level for that domain.
5. At **level 3** a candidate that passes every gate goes in. At **level 2**, or when a level-3 gate fails, it becomes one approval question in your weekly coach report.
6. Every promotion keeps the old version and writes a **ledger** row with the number it should move and its baseline.
7. After `check_after_days`, `promote.py --due --apply` runs the measure's counting command from `answer-key/measures.md` again, the same command that counted the baseline at promotion. If the number did not move, or cannot be counted, `promote.py` **reverts** the change itself; if it moved, a check row keeps it.

The full step-by-step version, with file formats and commands, is in [protocol.md](protocol.md).

## Vocabulary

| Term | Meaning | Where it lives |
|---|---|---|
| target | A live file the loop may change: a rules file, a `SKILL.md`, a layout file. Targets can live anywhere. | your setup, for example `~/agents/house-rules.md` |
| domain | A group of targets that share one level: by default `rules` (`AGENTS.md`, `CLAUDE.md`, `house-rules.md`, and anything unmatched, which stays at level 2 at most), `skills` (every `SKILL.md`) and `folders` (layout files). It is derived from the target's path, never from the candidate. | `domains` in `config.json` |
| candidate | One proposed change to one target, written as FIND and REPLACE blocks against the target's sha256 at drafting time. Never a full copy of the file. | `candidates/<slug>.candidate.md` |
| slug | The target's name inside the improve home: a readable part of its path plus 12 hex characters. The candidate, score, versions, replays and rejected ideas of one target all use it. | `python3 "$COACH_KIT/scripts/_common.py" --slug <target>` |
| lesson | One thing you corrected, with an id such as `L03`. | one file per lesson in the answer key |
| case | One situation that tests a lesson (`L03-c1`): what happened, what you expected, what is forbidden, and how to check it. | inside its lesson file |
| answer key | All lessons and their cases, built from your past corrections. Read-only to the coach. | `answer-key/` |
| train / holdout | The answer key split by lesson. The coach reads train. The holdout (about 30%) is read only by the verifier, through `verify.py holdout`. A lesson is never split across the two. | `answer-key/train/`, `answer-key/holdout/` |
| replay | Re-running a past situation in a sandboxed agent session with the live text and with the candidate, each `replay.repeat` times (3 by default; reruns of the same draft pool, the coach's dry runs apart from the verifier's, and the majority over the pool decides), and checking the results with deterministic checks. | `scripts/replay.py`, results in `replays/<slug>/` |
| score | The verifier's result for one exact draft: case counts, a holdout flag, live and candidate scores, the verifier's backing and taste, the replay lines, the candidate's sha256 and the answer key's (`key_sha256`). A new draft or a changed key needs a new score. | `candidates/<slug>.score` |
| measure | A counting command with a direction and a baseline, by id (`M01`). A level-3 change names one in its `number:` line. | `answer-key/measures.md` |
| gate | A check in `promote.py` that refuses a promotion. Hard gates apply at every level; level-3 gates apply only to automatic promotion. | `scripts/promote.py` |
| ledger | One row per promotion, revert, check, close or undo: date, kind, by (who drafted it and how it went in), target, change, measure (what it should move), baseline (counted by `promote.py`), result, and a chain cell that makes an edited row show. It only grows. | `ledger.md` |
| versions | The old text of every target before each promotion, with a note naming the target, the sha256 the promotion left (a revert refuses a file edited since), the stamp and the old text's sha256, and the candidate and score that replaced it. A revert puts back only a version that a promotion's ledger row names. | `versions/<slug>/` |
| rejected ideas | One line per idea that did not go in, with the reason, read before every draft so an idea does not come back. | `rejected/<slug>.md` |
| holding area | Where files go instead of being deleted. A manifest row per move records when, from where, to where, size, why, and the earliest purge date. Never the OS trash. | `~/.local/share/coach-loop/holding` by default |
| level | How much a domain may change on its own: 0 off, 1 report only, 2 approve, 3 automatic behind gates. | `LEVEL` |
| kill switch | Lowering a number in `LEVEL`. It works at any time, and reverts still work at level 0. | `LEVEL` |
| improve home | The one folder that holds all of the above for one setup. `promote.py` knows one by its `answer-key/` folder next to a `LEVEL`, `ledger.md` or `config.json`, or by a `ledger.md` that starts with the ledger header. | `./improve`, `--home DIR` or `IMPROVE_HOME` |

## Levels

The three levels come from a public video on self-improving agents ([credit](#credit)):

| Level | In the video | In this kit |
|---|---|---|
| 0 | (not in the video) | **Off.** `promote.py` refuses every promotion in the domain. Reverts still work. |
| 1 | You suggest the improvement. | **Report only.** The coach reports misses and numbers but writes no candidates. You make the change yourself, and can still run it through `promote.py --level 2 --approved <ref>` so it is versioned and on the ledger. |
| 2 | The AI suggests and you approve. | **Approve.** The coach drafts and the verifier scores. A promotion needs `--approved <ref>` after your yes. This is the default for every domain. |
| 3 | The AI improves itself without you. | **Automatic, behind hard gates.** A candidate goes in only if it passes every gate; otherwise it becomes an approval question. You still see it in the weekly coach report and can revert it. |

The video warns against letting an agent rewrite itself on autopilot, which amounts to "an agent grading its own homework". That is why level 3 here never means "no checks". The coach is told never to read the holdout, write a score or edit the gates; the guard denies and logs the plain ways to read the holdout; and `promote.py` takes the result, backing and taste only from the verifier's score and never writes the kit or the improve home's controls. The same user can still set the role variable, write a score file or chmod the key. The improve home, with its `LEVEL` and lists, is whichever one the caller names, and the backing and taste come from the verifier, which is still an agent (see [Honest limits](safety.md#honest-limits)). Details and the checklist for turning level 3 on are in [autonomy-levels.md](autonomy-levels.md).

### Credit

The generator, verifier and coach split, the answer key, and the three levels follow Austin Marchese's video ["How To Build Self-Improving AI Agents with Claude (Stanford's Method)"](https://www.youtube.com/watch?v=UUg5oij7ptw) (2026), which builds on the Stanford course [CS329A: Self-Improving AI Agents](https://cs329a.stanford.edu/). On top of that, this kit adds level 0, the holdout split by lesson, the replay check, the ledger with auto-revert and the hard gates. Ideas taken from other open-source repos are credited in [design-decisions.md](design-decisions.md).

## Adapt it to your setup

Every setting is in `config.json` ([docs/configuration.md](configuration.md)). Where to start:

| You are | First change | Guide |
|---|---|---|
| A solo developer with one agent and a few repos | The defaults fit. Stay at level 2 until the key has cases. | [docs/adopt/solo-developer.md](adopt/solo-developer.md) |
| A research lab with shared code and experiments | Add domains for lab rules and give shared files an owner. | [docs/adopt/research-lab.md](adopt/research-lab.md) |
| A writer or creator, where taste matters | List your style files in `taste_areas`, so creative taste always asks you. | [docs/adopt/writer-creator.md](adopt/writer-creator.md) |
| A team sharing rules and skills through a repo | Keep every domain at level 2 and approve through pull requests your code owners review (CODEOWNERS). Leave `owners` empty for the team file: in the kit, `owners` means another loop owns a file, so `promote.py` refuses it. | [docs/adopt/team.md](adopt/team.md) |
| Not on Claude Code (Codex, Cursor, Gemini CLI, others) | Use `AGENTS.md` as your rules file (the `rules` domain) and the `command` replay adapter. | [docs/adopt/other-agents.md](adopt/other-agents.md) |

## How it compares

| Approach | What it does | Use it instead when |
|---|---|---|
| Built-in memory and rules files (`CLAUDE.md`, `AGENTS.md`, Cursor rules, chat memory) | The agent or you write notes it loads next time, with no test of whether they help and no check that takes them back | You keep a handful of rules, edit them yourself, and a bad rule is cheap to spot |
| Prompt optimizers such as DSPy and GEPA | Search many prompt variants against a metric on a labeled dataset | You ship a pipeline with a dataset and a metric in code, not an interactive agent you correct |
| Reflection loops such as Reflexion | The agent critiques a failed attempt and retries within the task | The fix only matters inside one task, and nothing needs to persist |
| coach-loop | One small, tested, reversible edit per rule file at a time, from your own corrections, checked against its number after 14 days | You correct the same kinds of misses again and again, and want each fix tested and reversible |

## What it is not

- Not a memory database, fine-tuning or RL. No model weights change: it edits the instruction files you already have (rules, skills, layout rules), keeps them short with caps, and tests the text.
- Not an autopilot that rewrites itself. Level 3 promotes only through hard gates, refuses the loop's own grader (its skills, the answer key, and the rules files and skills folders a verifier session loads, for each agent the kit knows, links under them and inside linked folders included), and you can lower the number at any time.
- Not a sandbox or a security boundary. The holdout guard is a tripwire against accident and habit, not a wall.
- Not tied to one agent or one folder layout. Patterns in `config.json` decide what counts as a rules file, a skill or a layout file.

## Where to go next

| You want to | Read |
|---|---|
| Run one loop on toy data first, in a few seconds | [examples/walkthrough/README.md](../examples/walkthrough/README.md) |
| See what you correct most, in your own session logs | [learning-from-corrections.md](learning-from-corrections.md#start-with-your-own-logs) |
| Run the protocol by hand, with every file format and command | [protocol.md](protocol.md) |
| Decide which level each domain should run at | [autonomy-levels.md](autonomy-levels.md) |
| Change caps, domains, owners or the replay model | [configuration.md](configuration.md) |
| See who may read and write what | [roles.md](roles.md) |
| Turn corrections into lessons and cases | [learning-from-corrections.md](learning-from-corrections.md) |
| Know the limits of the guards | [safety.md](safety.md) |
| Know why it is built this way | [design-decisions.md](design-decisions.md), [lessons-learned.md](lessons-learned.md) |
| Adopt it for your kind of work | [adopt/solo-developer.md](adopt/solo-developer.md), [adopt/research-lab.md](adopt/research-lab.md), [adopt/writer-creator.md](adopt/writer-creator.md), [adopt/team.md](adopt/team.md), [adopt/other-agents.md](adopt/other-agents.md) |
