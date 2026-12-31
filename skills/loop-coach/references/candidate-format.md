# Candidate format

Open this when you write a candidate or check one. A candidate proposes one change to one target: a header, then FIND and REPLACE blocks written against the target's text as it was when you drafted. It never holds a full copy of the target.

## A worked example

```
---
target: ~/agents/house-rules.md
domain: rules
lesson: L03
kind: length
producer: coach
backing: explicit-repeated
evidence: 3 corrections in 2 weeks
number: M01 status updates over 120 words in the last 7 days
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

## Header lines

| Line | Content |
|---|---|
| `target` | The live file, written as `~/...` or as an absolute path |
| `domain` | Optional. When present it has to equal the domain config gives the target's path (in the default config `house-rules.md`, `AGENTS.md` and `CLAUDE.md` are `rules`). Leave it out when in doubt |
| `lesson` | The answer-key lesson id the change serves, such as `L03`. At level 3 it must be a train lesson, and the change may touch only the rule or section that lesson's `target:` line names (`house-rules.md (R1)`); a line anywhere else makes it a question |
| `kind` | One signal kind word from references/signals.md, such as `length` or `placement`. Never `revert`, `check`, `close` or `undo`: only `promote.py` writes those rows |
| `producer` | `coach` |
| `backing` | Your own reading: `explicit-once`, `explicit-repeated` or `inferred`. Level 3 ignores it and uses the backing the verifier writes into the score |
| `evidence` | Counts only (corrections, sessions, weeks). When you redraft a rejected idea, say "newer evidence" |
| `number` | What the change should move: a measure id from `$IMPROVE_HOME/answer-key/measures.md`, then that measure's words. Level 3 requires it. Without one, leave the line out; the change becomes a question and its ledger row reads `n/a`. No `baseline` line: `promote.py` counts the baseline itself with the measure's command when it promotes |
| `undoes` | Only in an undo: the version stamp (`<stamp>` of `<stamp>.before`) of a live change to this target that the candidate takes back from the file as it is now. Always a question (level 2) |
| `priority` | 1 goes first. Safety lessons are always 1 |
| `base_sha256` | The sha256 of the target you drafted against, or `none` for a new file |
| `change` | One line saying what changes |

No header line can mark a change as mechanical. For a target in `taste_areas` the verifier scores it `--taste mechanical` (file names, output paths, checks) or `creative`, and only the mechanical kind can reach level 3.

To get a sha256: `shasum -a 256 <target>`, `sha256sum <target>`, or `python3 -c 'import hashlib,sys; print(hashlib.sha256(open(sys.argv[1],"rb").read()).hexdigest())' <target>`.

The check date counts with the measure's own command, so the number you pick is the number you will be judged on. `measures.md` is not yours to edit; when nothing fits, suggest a measure in the weekly coach report.

## FIND and REPLACE rules

- A FIND block has to match the target exactly once, whitespace and all. Take the lines from the file itself, not from memory.
- Use as many blocks as the change needs, but keep the total small: for level 3, no more than `max_changed_lines` changed lines (10 by default) and `max_added_chars` added characters (2000 by default).
- An empty FIND together with `base_sha256: none` makes a new file. A new file of any kind is always a question.
- Some targets are refused at every level: a file in the improve home other than the answer key, a file in the kit clone, and an agent settings file (`.claude/settings*.json`, `.claude.json`, `.codex/config.toml`, `.gemini/settings.json`).
- Protected sections (headings that match `protected_headings`) are off limits: a candidate may not edit, add or remove one. A level-3 candidate also keeps every heading as it is.
- Swap an old rule out rather than adding one more. The shared rules file has a cap, so a new rule should push a weaker one out.

## File name and slug

- The candidate lives at `$IMPROVE_HOME/candidates/<slug>.candidate.md`, so its slug is the file name minus `.candidate.md`.
- It is the same slug `promote.py` uses for `versions/<slug>/`. Print it rather than working it out:
  ```sh
  python3 "$COACH_KIT/scripts/_common.py" --slug <target>
  ```
  The output is a readable part (the target's real path minus your home folder, lower case, each run of other characters turned into `-`, 67 characters at most), a `-`, and 12 hex characters hashed from the path. For `~/agents/house-rules.md` it looks like `agents-house-rules-md-<12 hex>`; the hex part differs on every machine.
- The slug also names `rejected/<slug>.md` and the score `candidates/<slug>.score`, which keeps every draft and every turned-down idea for a target side by side.
- A new draft overwrites the candidate file and needs a score of its own.

## Body and frontmatter together

When a change touches the body of a file and its frontmatter (the `---` block at the top), make two candidates. The first changes only the body and can go in at level 3. The second changes only the frontmatter and always goes to the owner; its `base_sha256` is the hash of the file after the first change, so the two apply in sequence.

## Checklist before the verifier sees it

- The idea is not in `rejected/<slug>.md`, or there is newer evidence and `evidence:` says so.
- `base_sha256` equals the target's sha256 right now.
- The file name is the slug that `_common.py --slug` prints for this target.
- `number:` starts with an id that exists in `measures.md`, or you mean the change as a question.
- The added lines carry no file contents, personal or customer data, secrets, host names or account numbers.
- Every FIND block occurs exactly once in the current target.

## The rejected log

Each losing draft or skipped idea is one line in `$IMPROVE_HOME/rejected/<slug>.md`:

```
- 2026-11-28: no better than live on 2 drafts in a row (cap status updates at 120 words)
- 2026-12-12: number did not move, reverted (cap status updates at 120 words)
```
