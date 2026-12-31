# Routes: where each fix belongs

Open this before you choose a target. A fix goes to the smallest change that is loaded at the place the miss happened.

## Routing table

| The fix is about | Target | Form |
|---|---|---|
| How the owner likes to work everywhere: language, length, reporting, plain words | The shared rules file that every session imports (`house-rules.md`), never a file that only one machine reads | Candidate |
| Something true on one machine only | That machine's local rules file, imported there alone | Candidate |
| A project fact (build command, folder, owner, host) | The project's instruction file (`AGENTS.md`, `CLAUDE.md` or the agent's own equivalent) | Candidate, plus a `Project fact` message to the knowledge agent |
| A miss that a skill caused | The `SKILL.md` a session really loads (follow links with `realpath`) | Candidate |
| A miss from a third-party skill, whose next update would wipe your edit | A scoped line in the shared rules ("With the deploy skill: ..."), or a small companion skill of the owner's that loads beside it | Candidate. A new companion skill always goes to the owner |
| A hardcoded path in a launch script, task prompt or renderer | That script or prompt, the producer itself | Candidate, or a message to its owner |
| Placement, layout, folder names, cleanup, exceptions for one project | The files agent, which owns `layout-rules.md` and each project's layout file | A layout proposal. Draft a layout candidate yourself only when there is no files agent and `owners` has no entry for the file |
| Links, notes or pages that still name a path after a move | The knowledge agent | A path update with the old and new path |
| What a knowledge-base page says, and fixes to it | The knowledge agent | A `Page correction` message |
| How another agent behaves | That agent, which edits its own rules | A `Behavior finding` with the exact text you propose |
| A tool or the environment failed | A separate list in the weekly coach report | No candidate |
| The loop's own controls: `LEVEL`, `config.json`, the ledger, the kit clone, an agent settings file (permissions, hooks, tools) | The owner | A report item with the exact text you propose. `promote.py` refuses all of these at any level |

## How to choose

- **Fix what produced the miss.** A narrow instruction beats a broad rule. When a task prompt, project file, skill or script names the wrong path, a general rule somewhere else will lose to it. Correct the producer first, and write a general rule only when no single producer exists.
- **Hunt for contradictions.** After a shared rule changes, look through project instruction files, skills and scripts for lines that say the opposite. Each one counts as a producer in the evidence and gets routed on its own.
- **Show that it loads.** A rule in a file that no session imports does nothing. Before drafting, confirm the target loads where the miss happened, with a fresh session or with the replay's start-up event. Never route to a convention that nothing reads.
- **Owners come first.** A target that matches an entry in config `owners` is refused at every level, so send that owner the message its entry names.
- **Folders belong to the files agent.** It decides. The wording of a layout standard, and output paths in skills and scripts, may reach level 3 through its own loop. Moving existing files to fit a new rule is always a question for the owner, one per change, naming the projects and the file counts.
- **Retire as well as add.** A rule that points at a path that no longer exists, or that newer corrections contradict, gets a candidate that deletes or rewrites it.
- **Move it to a choke point.** If a lesson has failed twice as plain text, propose a hook, a lint or a gate. Text alone drifts back. Registering a hook edits an agent settings file, so that proposal always goes to the owner.
- **There is one coach.** Project agents, the files agent and the knowledge agent send their findings to you as status messages, a folder issue for example. Each agent's own loop handles only its own content and run settings.

## Messages

A message is a subject line followed by `key: value` lines. Paths, counts and paraphrases only.

A layout proposal, from you to the files agent:

```
layout proposal
kind: placement
wanted: built pages in dist/, overwritten each build
was: .build/site-2026-11-20/
looked: dist/
evidence: 3 corrections in 2 sessions, 2 weeks
proposed: Build output goes in dist/, overwritten each build. No dated build folders.
```

A change landed message, from whoever promoted the change to the agent it affects:

```
change landed
target: ~/trail-notes/AGENTS.md
lesson: L04
change: build output goes to dist/, never a dated folder
ledger: 2026-11-28, pending (check 2026-12-12)
commit: AGENTS.md
```

The others use these keys:

| Subject | Keys |
|---|---|
| `Project fact` | `file`, `fact`, `evidence` |
| `Page correction` | `page`, `wrong`, `session`, `date` |
| `Behavior finding` | `agent`, `proposed` (the exact text), `evidence` |
| path update | `old`, `new`, `why` |
