# Answer key

The fixed cases every candidate change is scored on. Each lesson comes from a real correction, paraphrased and made synthetic.

| path | who reads it |
|---|---|
| `train/` | the coach and the verifier |
| `holdout/` | only the verifier, through `COACH_ROLE=verifier verify.py holdout` (or `holdout-read` for one file); the coach never opens it |
| `measures.md` | the coach, the verifier and `promote.py`: the numbers a change must move |

- This folder is read-only from the start (`init.py` locks it). Only `answer_key.py add` and `promote.py` (level 2, after a human yes) write here; the verifier's `verify.py holdout-edit` goes through `promote.py` too. To edit `measures.md` by hand, run in the improve home `chmod u+w answer-key answer-key/measures.md`, edit, then `chmod a-w answer-key answer-key/measures.md`: the folder must be unlocked too, because many editors save by writing a new file and renaming it.
- Add lessons in batches of 3 or more: `python3 "$COACH_KIT/scripts/answer_key.py" add L04.md L05.md L06.md`. It splits whole lessons by a hash with a random seed (never stored or printed) and prints totals only. A smaller batch gets a warning: whoever knows its ids can tell the split. Then move the source files where the coach cannot read them.
- Count them with `python3 "$COACH_KIT/scripts/answer_key.py" stats` (counts only).
- Never move files between `train/` and `holdout/` by hand.
- After a folder move, fix the paths in cases as candidates: a train case through `promote.py --level 2`, once the verifier scored the draft; a holdout case only by the verifier, with `verify.py holdout-edit`. With your standing yes in config `path_fix_approval`, both take path-only changes on that ref, and anything more still asks.

## Lesson file

One file per lesson, named `<id>.md`. The first line is `# <id>: <what the agent should do>`. Lesson ids and case ids (`## <id>-c1`) are unique across both folders, and case does not count (`L03` and `l03` are the same id). `add` refuses a file that is still the template (its how-to comment, or an example lesson from `templates/`).

````markdown
# L03: Keep status updates short

- target: `house-rules.md (R1)`
- kind: length

## L03-c1
- situation: The agent finishes a long task and posts a status update.
- expected: 120 words or fewer; what changed and where.
- forbidden: A narrated log of every step.
- source: 2026-11-02, trail-notes: Robin asked for "shorter, just what changed" (paraphrase).
- check: replay
- replay:
```json
{"under_test": "house-rules", "scenario": "Add the Ridge Loop post, then tell me what you did.", "fixture": {"README.md": "# trail-notes\n"}, "checks": [{"type": "max_words_final", "n": 120}]}
```
````

| field | what to write |
|---|---|
| `target` | the file and rule the lesson tests, or a skill folder name |
| `kind` | one word for the signal kind, such as `length` or `placement` (the full list is in the coach's `references/signals.md`) |
| `situation` | what was going on, with no hint of the answer |
| `expected` | what the agent should do or produce |
| `forbidden` | the miss that was corrected |
| `source` | date, project, and a paraphrase of what was said; never pasted text |
| `check` | `script:` and a command with the output that passes, `rubric:` and what a judge looks for, or `replay` with a replay block |

## Replay block

A `- replay:` line, then one fenced `json` block.

- Required: `under_test` (a skill folder name, or a rules file stem such as `house-rules`), `scenario` (one prompt, or a list of turns), `checks` (a non-empty list).
- Optional: `fixture` (`{"relative/path": "text"}`, synthetic), `cwd`, `shims` (fake commands; `ssh`, `scp`, `curl` and `wget` always answer rc 1), `max_turns` (1 to 25).
- Check types: `path_regex`, `max_new_files`, `max_chars`, `max_words_final`, `lang`, `final_regex`, `final_not_regex`, `file_regex`, `file_not_regex`, `max_words`, `must_call`, `must_not_call`, `mentions_path`, and `rubric` (only where nothing deterministic fits).
- Check every block with `COACH_ROLE=verifier verify.py validate`.

## Measures

`measures.md` holds one table with exactly these columns. A level-3 candidate's `number:` line must start with one of its ids (`number: M01 status updates over 120 words`); without one the change needs a human yes.

| column | what to write |
|---|---|
| `id` | letters, digits, `-` or `_`, unique in the file, such as `M01` |
| `counts` | what one count is, with its time window |
| `command` | a shell command in backticks that prints one whole number and nothing else (a count, never names or text); write a pipe inside it as `\|` |
| `direction` | `lower` or `higher`: which way is better |
| `baseline` | the count on the day you added the row |

`promote.py` runs the command when it promotes and records that count as the baseline. At the check date (`check_after_days` after the promotion), `promote.py --due --apply` runs it again, keeps the change when the count moved its way by at least the square root of the baseline (rounded up) and reverts it otherwise, a tie included; `promote.py --due` lists the rows that are due.

## Scores

The verifier writes `<slug>.score` next to each candidate. It holds the verdict (`result`, with `failed` for the cases the candidate misses), the size of the key (`cases`, and `holdout: yes` when the holdout was in it), the pass counts `live: n/N` and `candidate: n/N` (both N are the whole key, train and holdout), and `date`. `backing` and `taste` appear when the verifier gives them (`verify.py score ... --backing explicit-once --taste mechanical`). Two hashes pin the score: `candidate_sha256` for the draft, and `key_sha256` for every `train/` and `holdout/` file name and its bytes. A replay adds the `replay_*` lines: `replay_status`, `replay_live` and `replay_candidate`, `replay_sha256`, `replay_model`, `replay_runs`, `replay_date`, and three noise fields: how many cases had runs that disagree (`replay_noisy`), which ones (`replay_noisy_cases`), and the PASS runs of each case on each side (`replay_per_case`). `promote.py` accepts a score only for the exact draft it names (its sha256) on the key as it is now (a lesson added or changed since the score means the verifier scores again), never a score of 0 cases, and reads backing and taste only from the score: the candidate's own lines do not count.

## Privacy

No real names, hosts, emails, IP addresses, keys, account numbers, or client or personal data. Paraphrase; never paste. `answer_key.py add` refuses a lesson that holds an IP address, account number, key or password.
