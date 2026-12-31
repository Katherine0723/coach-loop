# Design decisions

Each entry says what the kit does, what else was considered, and why that was rejected. Where an idea came from another open-source repo, the repo is credited by name. The guard behind each choice, and the risk it prevents, is in [lessons-learned.md](lessons-learned.md).

## Contents
- **Changes**
  - [1. Changes are candidates, never live edits](#1-changes-are-candidates-never-live-edits)
  - [2. One candidate per target, one change per file per week](#2-one-candidate-per-target-one-change-per-file-per-week)
  - [3. Revise lines under a cap, do not only append](#3-revise-lines-under-a-cap-do-not-only-append)
- **Verification**
  - [4. A separate verifier, never self-grading](#4-a-separate-verifier-never-self-grading)
  - [5. A holdout split by lesson, hidden by structure](#5-a-holdout-split-by-lesson-hidden-by-structure)
  - [6. No rotating holdout yet](#6-no-rotating-holdout-yet)
  - [7. Replay with deterministic checks](#7-replay-with-deterministic-checks)
  - [8. Scores are tied to the draft's hash](#8-scores-are-tied-to-the-drafts-hash)
  - [9. Ties on the key are allowed; the later number is the strict test](#9-ties-on-the-key-are-allowed-the-later-number-is-the-strict-test)
- **Autonomy**
  - [10. Levels per domain, in one file](#10-levels-per-domain-in-one-file)
  - [11. The domain comes from the target's path](#11-the-domain-comes-from-the-targets-path)
  - [12. Only explicit corrections go in at level 3](#12-only-explicit-corrections-go-in-at-level-3)
  - [13. One coach, one owner per file, one weekly report](#13-one-coach-one-owner-per-file-one-weekly-report)
- **Records**
  - [14. Revert when the number did not move](#14-revert-when-the-number-did-not-move)
  - [15. The ledger is a markdown table](#15-the-ledger-is-a-markdown-table)
  - [16. Rejected ideas are kept with a reason](#16-rejected-ideas-are-kept-with-a-reason)
  - [17. Never delete: a holding folder with a manifest](#17-never-delete-a-holding-folder-with-a-manifest)
- **Hooks and packaging**
  - [18. Hooks fail open, gates fail closed](#18-hooks-fail-open-gates-fail-closed)
  - [19. Hooks are opt-in](#19-hooks-are-opt-in)
  - [20. Python standard library only](#20-python-standard-library-only)
  - [21. Skills name actions, not tools](#21-skills-name-actions-not-tools)

## Changes

### 1. Changes are candidates, never live edits

- **Chosen:** the coach writes FIND and REPLACE blocks against the target's sha256 into a candidate file. Only `promote.py` writes the live file, and it keeps the old text.
- **Considered:** letting the learner edit the live file, as many self-improving setups do. **Rejected because** there is no old version to go back to and nothing to tie a score to.
- **Considered:** regenerating the whole file. **Rejected because** a big diff hides the one line that changed, and whole-file rewrites drift.
- **Credit:** delta operations only, never a regenerated playbook, from [ace-agent/ace](https://github.com/ace-agent/ace).

### 2. One candidate per target, one change per file per week

- **Chosen:** one candidate per target file, at most `max_changed_lines` at level 3, and one change per file per `one_change_per_days`.
- **Considered:** several candidates per file in parallel, or a batch of changes. **Rejected because** when the number moves, nobody can tell which change moved it.
- **Credit:** one component per iteration, round-robin, from [gepa-ai/gepa](https://github.com/gepa-ai/gepa); at most one skill change per run, from [letta-ai/letta-code](https://github.com/letta-ai/letta-code); a small patch budget per step, from [rohitg00/pro-workflow](https://github.com/rohitg00/pro-workflow); one bounded edit to one document per step, from [microsoft/SkillOpt](https://github.com/microsoft/SkillOpt).

### 3. Revise lines under a cap, do not only append

- **Chosen:** rules files that load in every session have line and character caps, enforced by the gate. A new rule replaces or sharpens an old one.
- **Considered:** add-only memory, as in [mem0ai/mem0](https://github.com/mem0ai/mem0), or bullets with helpful and harmful counters, as in [ace-agent/ace](https://github.com/ace-agent/ace) and [kayba-ai/agentic-context-engine](https://github.com/kayba-ai/agentic-context-engine). **Rejected because** every line of a loaded rules file costs context in every session, and narrow rules pile up.
- **Credit:** "a growing count of narrow rules is a sign of failure" and size caps in a pre-commit hook, from [letta-ai/letta-code](https://github.com/letta-ai/letta-code).

## Verification

### 4. A separate verifier, never self-grading

- **Chosen:** a fresh verifier session scores every change. It edits nothing but a holdout case you approved, re-runs every check itself, and treats anything it cannot verify as a FAIL. `verify.py` refuses to run without `COACH_ROLE=verifier`.
- **Known limit:** that is a variable, not an identity check. The same user can set it, and the verifier is still an agent: its backing and taste readings are attested, not proven. See [safety.md](safety.md#honest-limits).
- **Considered:** the coach scoring its own change, or one model's overall verdict. **Rejected because** that is "an agent grading its own homework", as the source video puts it ([concepts.md](concepts.md#credit)). Builders test what they meant to build.
- **Credit:** a validator made read-only by its config rather than its prompt, from [disler/claude-code-hooks-mastery](https://github.com/disler/claude-code-hooks-mastery).

### 5. A holdout split by lesson, hidden by structure

- **Chosen:** `answer_key.py` sends each whole lesson to train or holdout, in the order of a hash of a seed and the lesson id, until the holdout holds the share of cases set by `--holdout-share`. The seed is random unless you pass `--seed`, and it is never stored or printed. A very small batch gets a warning, because its totals give the split away. The coach is told not to read the holdout, the guard denies and logs the plain ways, and sessions that read it through `verify.py` go on a skip list.
- **Considered:** no holdout. **Rejected because** a coach that sees every case tunes wording to the checks instead of fixing the behavior.
- **Considered:** the last part of the case list as the holdout, as in [promptfoo/promptfoo](https://github.com/promptfoo/promptfoo) and the auto split in [stanfordnlp/dspy](https://github.com/stanfordnlp/dspy). **Rejected because** the split depends on file order and anyone editing the file can see it.
- **Considered:** a random split by case. **Rejected because** a lesson divided across both sides leaks: the coach learns it from the train half.
- **Considered:** hiding the holdout by the guard alone. **Rejected because** the guard is a tripwire with known gaps ([honest limits](safety.md#honest-limits)). Structure does the hiding: the holdout stays out of the coach's reading list and out of version control, and the guard is tested with ordinary unit tests.
- **Credit:** visible tests to learn from and hidden tests to score, from [noahshinn/reflexion](https://github.com/noahshinn/reflexion); a test set the optimizer cannot reach by construction, from [gepa-ai/gepa](https://github.com/gepa-ai/gepa); a train and held-out split in skill-creator, from [anthropics/skills](https://github.com/anthropics/skills); test scenarios kept outside the installed skills folder, from [obra/superpowers](https://github.com/obra/superpowers).

### 6. No rotating holdout yet

- **Chosen:** one fixed split. The draft limits per run (a cap, and an early stop after drafts that do not improve) and counts-only scores limit how hard the coach can select on the holdout.
- **Considered:** rotating the private half on a schedule, as [wshobson/agents](https://github.com/wshobson/agents) does. **Not built yet because** re-splitting moves old holdout cases into train, where the coach can read them. A safe rotation needs fresh lessons, not reshuffled ones.
- **Known limit:** [neosigmaai/auto-harness](https://github.com/neosigmaai/auto-harness) shows that ratcheting on one fixed split overfits through selection. Add fresh holdout lessons as you go.

### 7. Replay with deterministic checks

- **Chosen:** each case runs in a sandbox with the live text and with the candidate, `replay.repeat` times a side (the majority decides), and is checked by deterministic checks (paths, file counts, length, language, commands called). A rubric judge is the last resort. API errors and timeouts are ERROR, never FAIL.
- **Considered:** a judge model reading the candidate text next to past corrections, as in [rohitg00/pro-workflow](https://github.com/rohitg00/pro-workflow). **Rejected because** the judge never runs the task, so it measures plausibility, not behavior.
- **Considered:** a cheaper model for the replay. **Rejected for gating because** behavior differs by model. A cheap replay can be shown on an approval but never counts for level 3.
- **Credit:** a scenario as a story plus deterministic checks, from [prime-radiant-inc/superpowers-evals](https://github.com/prime-radiant-inc/superpowers-evals); named deterministic failure checks and hidden tests copied in only after the run, from [wshobson/agents](https://github.com/wshobson/agents); checks calibrated against known-good and known-bad outputs, from [promptfoo/promptfoo](https://github.com/promptfoo/promptfoo); infrastructure failures left unscored, from [Human-Agent-Society/reef](https://github.com/Human-Agent-Society/reef).

### 8. Scores are tied to the draft's hash

- **Chosen:** the score and the replay record the candidate's sha256. The gate refuses a mismatch: "the score is for another draft".
- **Considered:** a score tied to the candidate's file name. **Rejected because** draft 2 could go in on draft 1's score.
- **Credit:** a lock file with a published content hash, from [vercel-labs/skills](https://github.com/vercel-labs/skills); a hash stamped into each accepted file, from [rohitg00/pro-workflow](https://github.com/rohitg00/pro-workflow).

### 9. Ties on the key are allowed; the later number is the strict test

- **Chosen:** at level 3 the candidate must pass every case (`failed: 0`) and score at least as well as live. A tie is allowed, because the key cannot see everything a change fixes (a path fix after a move, for example). The later test is the 14-day check: a change whose number does not move by at least the noise margin (the square root of the baseline, rounded up) is reverted, a tie included. It is a rough filter, not proof: see [Honest limits](safety.md#honest-limits) for how often it keeps a change that did nothing.
- **Considered:** strict improvement on the held-out score, as in [microsoft/SkillOpt](https://github.com/microsoft/SkillOpt) and [gepa-ai/gepa](https://github.com/gepa-ai/gepa). **Rejected because** it would block small, correct fixes the key has no case for, while the outcome check removes many of the changes that do nothing (not all of them).
- **Also:** the docs and the code agree that a tie passes. A doc that promises strict improvement while the code accepts ties misleads anyone who relies on it.

## Autonomy

### 10. Levels per domain, in one file

- **Chosen:** `LEVEL` holds a number per domain. Lowering a number is the kill switch. A missing file or a missing domain means 2, ask first. A token it cannot read, or a name that is not a configured domain, refuses every promotion.
- **Considered:** one global on and off switch. **Rejected because** you want "skills back to level 2" while layout fixes keep going.
- **Considered:** a stop file, as in [rohitg00/pro-workflow](https://github.com/rohitg00/pro-workflow) and [gepa-ai/gepa](https://github.com/gepa-ai/gepa). **Rejected as the only switch because** it is all or nothing, and a missing stop file means "go". Here a missing file means ask first.
- **Considered:** a confidence threshold for automatic changes, as in [affaan-m/ECC](https://github.com/affaan-m/ECC). **Rejected because** the confidence numbers are set by hand and never checked against outcomes. This kit uses the kind of backing plus a measured number.
- **Known limit:** the improve home is whichever one the caller names (`--home` or `IMPROVE_HOME`), and `LEVEL`, owners and the never lists come from that home. A second home with its own `LEVEL` gets past the first one's settings; only the refusals fixed in code (the improve home's controls, the kit, agent settings files, the guard log) still apply.
- **Credit:** off, review and auto per kind of change, from [OpenTracy/OpenTracy](https://github.com/OpenTracy/OpenTracy); trust per skill rather than one global switch, from [fainir/most-capable-agent-system-prompt](https://github.com/fainir/most-capable-agent-system-prompt); proposals staged for a human to adopt, from [microsoft/SkillOpt](https://github.com/microsoft/SkillOpt); merge mode `auto` or `explicit`, from [letta-ai/letta-code](https://github.com/letta-ai/letta-code).

### 11. The domain comes from the target's path

- **Chosen:** `promote.py` derives the domain from the target's path through `config.json`, and refuses a candidate whose `domain:` line disagrees.
- **Considered:** trusting the candidate's header. **Rejected because** the party being gated wrote it, and a candidate can simply claim a looser domain.
- **Credit:** the approval kind computed from the files a change touches, from [OpenTracy/OpenTracy](https://github.com/OpenTracy/OpenTracy).

### 12. Only explicit corrections go in at level 3

- **Chosen:** level 3 needs the verifier's score to say `backing: explicit-once` or `explicit-repeated` (`verify.py score --backing`). Inferred rules and creative taste are always approvals; a mechanical rule in a taste area needs the verifier's `--taste mechanical`. The candidate's own header lines are only the coach's reading and never count.
- **Considered:** applying habits the system inferred. **Rejected because** an inferred habit can rest on thin or misread evidence, and only you can say whether it holds.
- **Credit:** "update only from a pattern or an explicit instruction, not a single ambiguous event", from [letta-ai/letta-code](https://github.com/letta-ai/letta-code); a human check on by default with a risk rating per change, from [kayba-ai/agentic-context-engine](https://github.com/kayba-ai/agentic-context-engine).

### 13. One coach, one owner per file, one weekly report

- **Chosen:** one coach mines corrections. Other agents send it findings. `owners` refuses changes to files another agent owns. You get one standing item, "Weekly coach report (week of YYYY-MM-DD)", with a small, capped number of approval questions.
- **Considered:** a learning loop in every agent. **Rejected because** two coaches would edit the same file.
- **Considered:** a message for every change or every check. **Rejected because** items pile up and you stop reading them.
- **Credit:** a review step that shows the top 3 changes with before and after, from [kayba-ai/agentic-context-engine](https://github.com/kayba-ai/agentic-context-engine).

## Records

### 14. Revert when the number did not move

- **Chosen:** every change names a number. Level 3 needs `number:` to start with a measure id from `answer-key/measures.md`, whose counting command the coach cannot edit. `promote.py` runs that command when it promotes and records the baseline itself, so the drafter never sets its own bar. After `check_after_days`, `promote.py --due --apply` runs the command again and reverts the change in code if the number did not move or cannot be counted, and level 3 stops while a check is overdue: an agent instruction to revert would fail open. Rows with no number (level 2 only) are never reverted automatically.
- **Considered:** reverting only when a validation score drops, as in [zou-group/textgrad](https://github.com/zou-group/textgrad) (off by default there), or flagging a regression for a human to roll back. **Rejected because** rules that change nothing stay forever and cost context in every session.
- **Credit:** a rollback recorded as a new version, so nothing is lost, from [OpenTracy/OpenTracy](https://github.com/OpenTracy/OpenTracy). A revert here saves the current text as a new `.before` and writes its own ledger row.

### 15. The ledger is a markdown table

- **Chosen:** `ledger.md`, one row per promotion or revert, plus the old text in `versions/`.
- **Considered:** one git commit per learning, with git revert as the undo, as in [letta-ai/letta-code](https://github.com/letta-ai/letta-code). **Rejected as the main record because** targets live in many folders, some outside git, and a revert in a shared repo can collide with other work.
- **Considered:** JSONL run logs, as in [gepa-ai/gepa](https://github.com/gepa-ai/gepa) and [ace-agent/ace](https://github.com/ace-agent/ace). **Rejected because** you read the ledger in a weekly review, and a table is easier to read and to diff.
- **Credit:** a one-file results table as the ledger, from [neosigmaai/auto-harness](https://github.com/neosigmaai/auto-harness); a version history with parent and pass rate, from skill-creator in [anthropics/skills](https://github.com/anthropics/skills).

### 16. Rejected ideas are kept with a reason

- **Chosen:** `rejected/<slug>.md`, one dated line per idea with the reason. The coach reads it before every draft.
- **Considered:** dropping failed drafts. **Rejected because** the coach then proposes the same idea again next week.
- **Credit:** a rejection buffer fed to the next step, from [rohitg00/pro-workflow](https://github.com/rohitg00/pro-workflow) and [microsoft/SkillOpt](https://github.com/microsoft/SkillOpt); a reason for every rejection, from [gepa-ai/gepa](https://github.com/gepa-ai/gepa); a ledger row with a reason even for a step that changed nothing, from [Human-Agent-Society/reef](https://github.com/Human-Agent-Society/reef).

### 17. Never delete: a holding folder with a manifest

- **Chosen:** a revert of a created file moves it to the holding folder, with a `MANIFEST.tsv` row that also says the earliest day it may be purged. Nothing in the kit deletes.
- **Considered:** deleting, or using the OS trash. **Rejected because** deleting cannot be undone, and the trash has its own retention policy and no audit trail.
- **Credit:** "nothing is overwritten", from [mem0ai/mem0](https://github.com/mem0ai/mem0).

## Hooks and packaging

### 18. Hooks fail open, gates fail closed

- **Chosen:** the hooks allow the call on any error, bad input or timeout. `promote.py` and `verify.py` refuse on any doubt.
- **Considered:** fail-closed hooks, which [kenryu42/cc-safety-net](https://github.com/kenryu42/cc-safety-net) recommends for enforcement hooks. **Rejected for these hooks because** a hook that fails closed on its own error can stop all work, including the work that would fix it. These hooks are tripwires and loggers; the real gate is `promote.py`.
- **Credit:** observability hooks that fail open by contract, with enforcement elsewhere, from [microsoft/SkillOpt](https://github.com/microsoft/SkillOpt); a broken config that falls back to defaults instead of locking you out, from [kenryu42/cc-safety-net](https://github.com/kenryu42/cc-safety-net).

### 19. Hooks are opt-in

- **Chosen:** `hooks/settings-example.json`, which you copy into your own settings.
- **Considered:** `hooks/hooks.json`, which a Claude Code plugin enables on install. **Rejected because** a kit that reads your workspace should not change how your tool calls behave until you say so.
- **Credit:** an explicit hooks decision at install time, from [affaan-m/ECC](https://github.com/affaan-m/ECC); never writing to the user's global config, from [obra/superpowers](https://github.com/obra/superpowers).

### 20. Python standard library only

- **Chosen:** Python 3.9+ standard library for every script and test. State is plain text files.
- **Considered:** a database for state (SQLite in [rohitg00/pro-workflow](https://github.com/rohitg00/pro-workflow), Postgres in [parcadei/Continuous-Claude-v3](https://github.com/parcadei/Continuous-Claude-v3)) or a Node toolchain. **Rejected because** each prerequisite stands between you and the first run, and text files can be read and diffed.

### 21. Skills name actions, not tools

- **Chosen:** skills follow the [Agent Skills spec](https://github.com/agentskills/agentskills) and say "start a fresh worker that ...", with the Claude Code way as one example.
- **Considered:** skills written for one agent. **Rejected because** readers use Claude Code, Codex, Cursor, Gemini CLI and others.
- **Credit:** one tool-neutral skills tree with a per-tool mapping, from [obra/superpowers](https://github.com/obra/superpowers); the `skills/<name>/SKILL.md` layout that skill installers read without extra manifests, from [vercel-labs/skills](https://github.com/vercel-labs/skills).

## Acknowledgements

No code was copied from any of these projects, only ideas. [docs/design-decisions.md](design-decisions.md) credits a few more projects, each next to the choice it shaped.

- Austin Marchese, ["How To Build Self-Improving AI Agents with Claude (Stanford's Method)"](https://www.youtube.com/watch?v=UUg5oij7ptw): the generator, verifier, answer key, coach and three-levels framing.
- [Stanford CS329A Self-Improving AI Agents](https://cs329a.stanford.edu/) (Aakanksha Chowdhery and Azalia Mirhoseini): related reading on the same ideas.
- [borghei/Claude-Skills](https://github.com/borghei/Claude-Skills) self-improving-agent: lesson metadata, promoting explicit rules after one occurrence, regression checks, and sample data that contains the failure.
- The [Agent Skills specification](https://agentskills.io/specification) and the skill-creator skill in [anthropics/skills](https://github.com/anthropics/skills): the skill format, evals and a held-out split.
- [gepa-ai/gepa](https://github.com/gepa-ai/gepa): a test set the optimizer never receives, and a stop file: the run ends once that file exists.
- [microsoft/SkillOpt](https://github.com/microsoft/SkillOpt): one bounded edit per document per step, a buffer of rejected edits, and staged proposals a human adopts.
- [obra/superpowers](https://github.com/obra/superpowers): an AGENTS.md written for AI contributors, tests that encode real incidents, and keeping test cases out of installed skill folders.
- [kenryu42/cc-safety-net](https://github.com/kenryu42/cc-safety-net): a hook tested on cases it must block and cases it must allow, and a broken config that falls back to safe defaults instead of stopping the agent.
- [promptfoo/promptfoo](https://github.com/promptfoo/promptfoo): a runnable example as the first step, and checking the checks with an echo-style agent (known good passes, known bad fails).
- [openai/evals](https://github.com/openai/evals): a smoke test against a dummy model that costs nothing.
- [ace-agent/ace](https://github.com/ace-agent/ace) and [kayba-ai/agentic-context-engine](https://github.com/kayba-ai/agentic-context-engine): delta edits instead of rewriting a whole file, a guard against leaking the answer key into the drafter's view, and a "considered X, rejected because Y" decision log.
- [letta-ai/letta-code](https://github.com/letta-ai/letta-code): at most one change per run, size caps and read-only files.
- [zou-group/textgrad](https://github.com/zou-group/textgrad): revert when the score drops.
- [affaan-m/ECC](https://github.com/affaan-m/ECC): hooks that are opt-in, and a check that no personal paths ship.
- [agentsmd/agents.md](https://github.com/agentsmd/agents.md): AGENTS.md as one instruction file that many agents read.
- [noahshinn/reflexion](https://github.com/noahshinn/reflexion): learning from visible cases while success is scored on hidden ones.
- [rohitg00/pro-workflow](https://github.com/rohitg00/pro-workflow): a frozen set of past corrections for scoring, and a size budget per change.
- [OpenTracy/OpenTracy](https://github.com/OpenTracy/OpenTracy): off, review and auto approval per kind of change, and a rollback recorded as a new version.
- [neosigmaai/auto-harness](https://github.com/neosigmaai/auto-harness): a gate script with an exit-code contract.
- [Human-Agent-Society/reef](https://github.com/Human-Agent-Society/reef): code that runs on your machine, such as hooks, stays off until a person turns it on.
- [fainir/most-capable-agent-system-prompt](https://github.com/fainir/most-capable-agent-system-prompt): autonomy set per area instead of one global switch, and keep-or-revert after each bounded change.
