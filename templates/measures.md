# Measures

The numbers a change is meant to move. A level-3 promotion needs a candidate whose `number:` line starts with an id from the table below (for example `number: M01 status updates over 120 words`); any other candidate waits for a human yes. When a change goes in, `promote.py` runs the row's command and records the count as the baseline. After `check_after_days` (14 by default), `promote.py --due --apply` runs it again and keeps the change only if the count moved in the row's direction by at least the noise margin, the square root of the baseline rounded up (from 9, to 6 or lower); anything else, a tie, a command that fails or prints more than one whole number included, reverts it. `promote.py --due` lists the ledger rows whose check date has come, with their measure id.

This file sits in the answer key, so it is read-only like the lessons: the coach reads it and never edits it. Add or change a row with an approved level-2 promotion, or by hand. The `answer-key/` folder is locked too, and many editors (and `sed -i`) save by writing a new file and renaming it, so unlock both, edit, then lock both again:

    chmod u+w answer-key answer-key/measures.md
    # edit answer-key/measures.md
    chmod a-w answer-key answer-key/measures.md

Run these in your improve home.

| id | counts | command | direction | baseline |
|---|---|---|---|---|

## How to write a row

| column | what to write |
|---|---|
| `id` | letters, digits, `-` or `_`, unique in this file, such as `M01` |
| `counts` | what one count is, in plain words, with its time window |
| `command` | a shell command in backticks that prints one whole number and nothing else: a count, never names, paths or text. Write a pipe inside it as `\|` |
| `direction` | `lower` when lower is better, `higher` when higher is better |
| `baseline` | the count on the day you added the row, for your reference: each promotion counts its own baseline when it goes in |

Only lines that start with `|` count as rows, so the example below (indented) is not one. Robin's row for the trail-notes status updates:

    | M01 | status updates over 120 words in the last 7 days | `python3 ~/bin/count-long-updates.py --days 7` | lower | 9 |
