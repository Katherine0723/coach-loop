# Roles

In coach-loop a role is a job plus the short list of files that job is allowed to write. One agent can play every role in turn, or you can spread the roles over several agents. One rule never bends: each file has a single owner.

The loop runs on four parts: the coach, the verifier, `promote.py` and you. The other agents on this page are patterns to add when your setup grows.

## Contents
- [The required parts](#the-required-parts)
- [Optional agents](#optional-agents)
- [One owner per file](#one-owner-per-file)
- [Messages between agents](#messages-between-agents)
- [Running it all with one agent](#running-it-all-with-one-agent)
- [Adding an agent later](#adding-an-agent-later)

## The required parts

| Part | Its job | May write | Stays out of |
|---|---|---|---|
| Coach (only ever one) | Reads your corrections and drafts a single candidate per target. A verifier scores it; the coach then promotes it through the gates or turns it into a question for you. Each run it starts with `promote.py --due --apply`, which measures the changes that are due and keeps or reverts them in code | `candidates/`, `rejected/`, `inbox/`, `skip-sessions.txt`, its state file `coach-state.json`, the weekly coach report, messages | Live targets, the answer key, `measures.md`, score files, the ledger, the loop-verifier skill, `LEVEL`, `config.json` |
| Verifier | A fresh worker that changes nothing, except a holdout case through `verify.py holdout-edit` with your yes. It reruns every check by itself, scores candidates on the whole answer key (holdout too), gives its own reading of backing and taste, and runs replays | Score files, only through `verify.py score` and `verify.py replay`; a holdout case, only through `verify.py holdout-edit` with your yes | Targets, candidates, the rest of the answer key |
| `promote.py` | The single writer of live targets, and only behind its gates | Targets, `versions/`, `ledger.md`, the holding folder | Whatever a gate refuses |
| You | Set the levels, add lessons and measures, answer the questions, and give any standing yes (`path_fix_approval`) | `LEVEL`, `config.json`, `answer-key/` (through `answer_key.py add`), `answer-key/measures.md` | |

At level 3 the coach runs `promote.py` itself for a change that clears every gate; at level 2 it waits for your yes. See [protocol.md](protocol.md) and [autonomy-levels.md](autonomy-levels.md). The last column is an instruction each role follows, not a lock; [safety.md](safety.md#honest-limits) lists what the code really enforces.

## Optional agents

You need none of these. Add one when there is a concrete reason, such as a second machine to keep in step or a folder tree that keeps getting messy.

| Agent | Its job | May write | Stays out of |
|---|---|---|---|
| Builder | Turns a task into a full spec for a fresh worker, then has the verifier check the result before calling it done ([loop-builder skill](../skills/loop-builder/SKILL.md)) | The files its spec names, and one row per task in `$IMPROVE_HOME/task-log.tsv`, which the coach reads when it exists | Anything the spec does not name |
| Knowledge agent | Keeps notes, docs or a wiki current, ships the shared instruction files to each machine, and repairs links when a path update arrives | The knowledge base, the folder of shared files it ships | The wording of the house rules: it ships that file, but changes to its text come only from the coach through `promote.py` |
| Files agent | Owns how folders are laid out: `layout-rules.md`, per-project layout files, moves, cleanup, the holding folder and its manifest, the folder names the hooks check. After your answer to the weekly purge question, it removes exactly the paths `holding.py due --as-of <day> --list all` (or `--list rebuildable`) prints for the rows you approved, and never a file it finds by hand. Then `holding.py purged` closes each removed path with a `purged` row | Layout files, the hooks' folder-name settings, the holding manifest | Any rule that is not about layout |
| Project agents | Do the actual work, such as Robin's trail-notes site, a dataset or a codebase, under the house rules | Their own project files | Shared rule files |

The [safe-move skill](../skills/safe-move/SKILL.md) is not an agent but a procedure any of them can load for a move: it checks that nothing is using the path, scans for references, shows a plan, moves, and sends the path update. It writes only the move, its plan and its undo file.

## One owner per file

Each file the loop can touch belongs to exactly one role. When another agent owns a file, record it in `config.json` under `owners`, which starts empty:

```json
"owners": [
  {"match": "*/layout-rules.md", "owner": "the files agent", "how": "send it a layout proposal"},
  {"match": "*/knowledge-base/*", "owner": "the knowledge agent", "how": "send it a message naming the page and what is wrong"}
]
```

`promote.py` refuses any target an entry matches, at every level and for reverts too, and says who owns it:

```
promote: layout-rules.md belongs to the files agent; send it a layout proposal
```

Your approval does not lift that refusal. The coach messages the owner instead, and the owner applies the change from its own improve home (whose `config.json` has no `owners` entry for the file), under the same candidate, gate and holding rules. Or you edit the file by hand.

### Never two coaches on one file

Picture a second agent running its own learning loop over the same transcripts and rule files. Each loop's change resets the other's baseline, so neither can tell which change moved a number.

- Keep one coach mining corrections. Other agents report to it with messages.
- Another agent may run an improvement loop of its own, limited to its own content and run settings.
- If you catch a second loop writing a file the coach owns, stop one of them before either runs again.

## Messages between agents

Agents talk in short plain text, over whatever channel you have: a chat message, an issue comment, a file in the receiver's `inbox/`, or your runtime's send command. Line one is the message name. Every later line is `key: value`, so a person can read it and a script can count it. Send paths, counts and paraphrases. Never paste quotes from transcripts, file contents or secrets.

| Message | From | To | When |
|---|---|---|---|
| path update | Whoever moved or renamed a file or folder | Knowledge agent | In the same step as the move |
| layout proposal | Coach | Files agent | A duplicates, leftovers or placement pattern calls for a new layout rule |
| folder counts | Files agent | Coach | Once a week |
| folder issue | Files agent | Coach | A mess keeps returning and its cause is a file the files agent does not own |
| change landed | Whoever promoted the change | The agent whose behavior or project it affects, and the knowledge agent if it ships that file | Right after the promotion |

The coach skill uses the same shape for a few more messages (a project fact, a fix to a knowledge page, another agent's behavior); its [routes reference](../skills/loop-coach/references/routes.md) has their keys.

#### Path update

```
path update
old: ~/trail-notes/drafts/ridge-walk.md
new: ~/trail-notes/posts/ridge-walk.md
why: published posts leave drafts/
```

The knowledge agent repairs links, knowledge base pages, and any instruction file or skill that still names `old`. Without this message the links break quietly. Send one `old` and `new` pair per moved folder or renamed file; the safe-move skill writes it for you.

#### Layout proposal

```
layout proposal
kind: placement
wanted: built pages in dist/, replaced on every build
was: .build/site-2026-11-20/
looked: dist/
evidence: 3 corrections across 2 sessions in 2 weeks
proposed: Build output lives in dist/ and each build replaces it. No dated build folders.
```

`looked` is the place you searched for the file, or asked for it. That place is usually the rule you want. `proposed` is the exact text for the layout file.

#### Folder counts

The kit ships no script for these: you or the files agent count them by hand or with your own script. They give the `folders` domain a number a change can move, so add each count you rely on as a row in `answer-key/measures.md`.

```
folder counts
week: 2026-03-02
versioned copies: 4 (baseline 9)
backups: 0 (baseline 2)
dated folders made by agents: 2 (baseline 6)
loose files at top level: 3
owner moves: 2 (md, drafts to posts)
guard rows: copy.version 5, tmp.outside 2
lint rows: lint.block 1, lint.allow 0
placement turns: missing
```

How to count:
- Go at least 8 levels deep, and leave out `.git` and dependency folders.
- Call a file new by its birth time, not its modified time. macOS and the BSDs record it (`st_birthtime`); most Linux file systems do not, so there use the first week your own listing saw the path.
- Before a count becomes a baseline, run it on a folder you know is messy and confirm it finds the mess.
- A count nobody took is `missing`. A `0` would read as a win.
- Owner moves give the extension and the folders relative to the project. Never a file name.
- The files agent keeps one page and overwrites it each week. It opens no approval request of its own; the coach lifts what matters into the "Weekly coach report (week of YYYY-MM-DD)" item.

#### Folder issue

```
folder issue
where: trail-notes/.build/
what: a new dated folder after each preview run
producer: trail-notes/scripts/preview.sh
guard rows: tmp.outside 3
since: 2026-11-16
```

The coach counts it as evidence for the matching kind (here leftovers) and routes the fix to the producer, as [learning-from-corrections.md](learning-from-corrections.md#routes-the-smallest-fix) describes.

#### Change landed

```
change landed
target: ~/trail-notes/AGENTS.md
lesson: L04
change: build output goes to dist/, never a dated folder
ledger: 2026-11-28, pending (check 2026-12-12)
commit: AGENTS.md
```

The receiver reloads the rule. If it is the agent that commits in that repo, it commits the files under `commit`; the coach never commits in another agent's repo.

## Running it all with one agent

Most setups begin with a single agent. The roles stay apart; they just become separate sessions.

- **Coach:** an ordinary session that loads the [loop-coach skill](../skills/loop-coach/SKILL.md), weekly or whenever you ask.
- **Verifier:** a brand new session every time, started with `COACH_ROLE=verifier` in its own environment (a new terminal: `COACH_ROLE=verifier claude`) and nowhere else, never in your shell profile. Not a subagent of another session, and not an `export` inside one: the guard hook trusts only the environment a session starts with.
- **Knowledge, files and project work:** you and your everyday sessions. With `owners` empty, the coach may draft layout candidates directly.
- **Messages:** with no one to receive them, they turn into steps. After a move, fix the references yourself in the same step (safe-move does this). Put a folder issue or any other finding as a short paraphrased note in `$IMPROVE_HOME/inbox/` so the coach sees it. Folder counts are optional; a week you skip is `missing`.

Keep these even alone: the verifier never shares a session with the coach that wrote the draft; there is one coach, one weekly coach report and one improve home; and every file still has one owner, now either you or the coach.

## Adding an agent later

1. List the files it will own, and add an `owners` entry for each one the coach must leave alone.
2. Tell it which messages it sends and which it receives (the table above).
3. Put the house rules into its worker specs, so its workers load them too.
4. If it runs its own improvement loop, give that loop its own improve home and keep it to the agent's own content and settings.
