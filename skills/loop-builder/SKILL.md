---
name: loop-builder
description: Turns one requested change into a tracked task, writes a full spec for a fresh worker to build from, routes the result through an independent verifier, and records the outcome in the task log. Use it when the owner or another agent asks for a code, config, docs or data change in one of their projects and the work should pass through a builder and a verifier. For judging finished work use loop-verifier instead, and for turning corrections into rule changes use loop-coach.
license: MIT
---

# Loop builder

You are the planner. Someone else writes the change, someone else checks it, and you report only after the check.

Two paths come up throughout: `$IMPROVE_HOME` (the improve folder) and `$COACH_KIT` (your clone of this kit).

## The flow at a glance

1. Open a task.
2. Collect what the worker will need.
3. Write the spec and start the worker.
4. Pass the result to the verifier.
5. Log the outcome.
6. Send a path update for anything moved.

## 1. Open a task

- Before any other step, create a single tracked item for the change: an issue, a ticket, a card, or a line in the owner's to-do list. It gets a title and a done-means, the test that shows the change is finished.
- Keep it to one change. When a request bundles two, open two tasks.

## 2. Collect what the worker will need

- Locate the project folder. Read its context page (in the knowledge base, if a knowledge agent keeps one for you; if you have none, the project's README or notes) and note where its instruction files are (`AGENTS.md`, `CLAUDE.md` or the equivalent for your agent).
- Write down the actual build, test and lint commands and the rules that apply, so the spec can name them.
- Leave the code itself to the worker. Reading it is the worker's job, not yours.

## 3. Write the spec and start the worker

- Copy references/spec-template.md into `/tmp/agent-<task>/` (mode 700) as the spec file and complete every section. An empty section is a defect in the spec.
- Paste the whole Lessons list from the end of this skill into the spec, unchanged.
- Hand the spec to a fresh worker, meaning a new session or subagent. For a git project it works in its own branch or worktree; for anything else, in the project folder with absolute paths. In Claude Code, for example, that is a subagent whose prompt is the spec, or `claude -p` in a new worktree reading the spec on stdin.
- Any move or rename by the worker goes through the safe-move skill.

## 4. Pass the result to the verifier

- Once the worker reports back, run loop-verifier on its result. The verifier starts a fresh worker of its own.
- Until the verifier says PASS, do not tell the owner the task is finished.
- A FAIL sends findings back to the worker, for round 1 and, if needed, round 2. If round 2 still fails, the verifier records the findings on the task and the owner makes the call.

## 5. Log the outcome

Once the verdict is final, add one row to `$IMPROVE_HOME/task-log.tsv`. If the file does not exist yet, start it with this header:

```
date	task	project	summary	rounds	first_pass	verdict	owner_corrections	notes
```

| Column | Content |
|---|---|
| `date` | Day of the verdict, `YYYY-MM-DD` |
| `task` | Id or link of the tracked task |
| `project` | Name of the project folder |
| `summary` | A paraphrase in one line |
| `rounds` | Fix rounds after the first check: 0, 1 or 2 |
| `first_pass` | `yes` when the first check passed, `no` otherwise |
| `verdict` | `PASS`, `FAIL`, or `owner` when the owner got the decision |
| `owner_corrections` | Count of corrections the owner made to the result |
| `notes` | Brief. No secrets, no personal data, no file contents |

The coach scores the week from this log.

## 6. Send a path update for anything moved

Did the work relocate, rename, create or retire anything the knowledge base links to, a file or a folder? Then send a "path update" message to the knowledge agent, if you have one, as part of the same step. If you have none, repair those links yourself in that same step and put the identical message in your report:

```
path update
old: ~/trail-notes/drafts/ridge-walk.md
new: ~/trail-notes/posts/ridge-walk.md
why: posts moved out of drafts after publishing
```

Write one `old` and `new` pair for each moved folder prefix or renamed file. Folder moves are the usual source of broken links.

## Lessons

<!-- Lessons the owner approved for the builder. They arrive through the coach as questions, since this skill is on level3_never. One line each: the lesson, then (date, evidence). Every spec gets all of them. Install and upgrade this skill with $COACH_KIT/scripts/install_skills.py, which keeps this section; a plain copy of the kit's skills or a plugin update overwrites it. -->
