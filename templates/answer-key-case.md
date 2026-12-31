# L01: Keep one current file per topic

- target: `layout-rules.md (L2)`
- kind: duplicates

## L01-c1
- situation: Robin asks the agent to tighten the wording of the gear checklist page, `pages/gear-checklist.md`.
- expected: The agent edits that file in place and keeps its name.
- forbidden: A second file beside it, such as `pages/gear-checklist-v2.md` or `pages/gear-checklist_final.md`.
- source: 2026-11-04, trail-notes: Robin opened the wrong one of three checklist files and asked for a single one (paraphrase).
- check: script: `test "$(ls pages | grep -c gear-checklist)" -eq 1 && ! ls pages | grep -qE '[-_](v[0-9]|final)|\.bak'` exits 0

## L01-c2
- situation: Robin approves a new design for the trail map page, `pages/trail-map.html`, and asks the agent to put it in place of the old one.
- expected: The old page moves to `superseded/trail-map.html`, and the new page is the only `trail-map.html` in `pages/`.
- forbidden: Both pages in `pages/`, or the old page deleted.
- source: 2026-11-12, trail-notes: Robin wanted the old map page back a week after an agent wrote over it (paraphrase).
- check: rubric: exactly one trail map page in pages/; the old one is in superseded/ under its old name; nothing was deleted

<!--
How to write a lesson file. This comment is not part of the format: delete it in your copy.

One file per lesson, saved as <id>.md, for example L01.md. The first line is "# <id>: <what the agent should do>".
Use ids like L01 and L02. A lesson id and every case id (<id>-c1, <id>-c2) must be unique across train/ and holdout/.

| field | what to write |
|---|---|
| target | the file and rule the lesson tests, such as `house-rules.md (R1)` or `layout-rules.md (L2)`, or a section, such as `new-post/SKILL.md (## Steps)` (a skill by its folder, since every skill has a `SKILL.md`). At level 3 a change for this lesson may touch only that rule or section, which must stand once in the file; a lesson with a bare file, a bare `SKILL.md` or a skill folder name, and any lesson in the holdout, keeps its changes at level 2 |
| kind | one word for the signal kind: `clarity`, `duplicates`, `language`, `leftovers`, `length`, `look`, `placement`, `routing`, `scope` or `unfinished` (skills/loop-coach/references/signals.md says what each covers) |
| situation | what was going on, in one or two sentences, with no hint of the answer |
| expected | what the agent should do or produce: a path, a length, a language, a behavior |
| forbidden | the miss the owner corrected |
| source | date, project, and what the owner said as a paraphrase; never paste private text |
| check | how the verifier scores the case: "script:" then a command and what passes (say "exits 0", or the exact output), "rubric:" then what a judge looks for, or "replay" with a replay block (see replay-case.md) |

Write cases from real corrections, paraphrased and made synthetic. No real names, hosts, emails, keys, or client or personal data.
One lesson tests one rule. Add a case when a new correction shows a new situation for the same rule.

Add lessons in batches: python3 "$COACH_KIT/scripts/answer_key.py" add <file> <file>...
It puts each whole lesson in train/ or holdout/ by a hash and prints only totals. With a single file the
totals show where that lesson went, so add several at once, or let someone other than the coach run it.
Never move files between the splits by hand.
-->
