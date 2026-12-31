# Worker spec template

Use this page when you write the spec a worker builds from. Copy the block below to `/tmp/agent-<task>/spec.md` and complete every section. Copy the goal and the done-means from the request without changing a word.

```markdown
# Spec: <short title>

Task: <id or link of the tracked task>
Project: <absolute or ~/ path>
Branch or worktree: <name>

## Goal
<the request, copied exactly>

## Done means
<the proof that it is finished, copied exactly>

## Context
- Instruction files: <where AGENTS.md, CLAUDE.md or your agent's equivalent live>
- Context page: <link or path>
- Commands: build `<cmd>`, test `<cmd>`, lint `<cmd>`
- Facts that matter: <owner, output folder, conventions>

## You may edit
- <files or folders>

## Do not touch
- <anything outside the task, files owned by other agents, live rule files, the answer key>
- Deleting is off the table. To remove something, move it into the holding folder and add a manifest row giving the day, the old place, the new place, the size, the reason and the first day it may be purged.
- Moves and renames go through the safe-move skill, and each one is listed in your report.

## Data safety
- Code, tests, commits, logs and messages carry no personal data, no customer data and no secret values. Tests run on made-up data.
- Scratch files go in one private folder for this task, /tmp/agent-<task>/ with mode 700 (the guard reports writes anywhere else under /tmp). Empty it before you report. Results never live in scratch.

## Machine limits
- At most <N> agents at a time, and one heavy run at a time (a full test suite, a replay, a large build). Runs that fit alone can run out of memory together.

## Evidence to return
- Each check you ran, with the command, its exit code and the output that matters (test counts, say).
- A summary of the diff: every file and what changed in it.
- The name of the branch or worktree.
- An honest list of whatever you could not check.

## Git
Push or open a PR only when the task asks for it. A PR you open stays yours until it is ready to merge.

## Lessons
<the builder skill's Lessons list, every line, unchanged>
```

## A goal and done-means, filled in

```markdown
## Goal
Add a tag filter to the hiking notes index of trail-notes.

## Done means
The index page shows a tag menu, and choosing a tag lists only the notes with that tag. The site build and the test suite pass.
```
