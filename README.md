# coach-loop

[![CI](https://github.com/Katherine0723/coach-loop/actions/workflows/ci.yml/badge.svg)](https://github.com/Katherine0723/coach-loop/actions/workflows/ci.yml) [![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE) [![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue.svg)](.github/workflows/ci.yml)

**Correct your coding agent once, and it keeps the fix.** coach-loop turns the corrections you already type into small edits to your agent's own rules and skills, and takes an edit back when, 14 days later, the count it was meant to move (say, status updates over 120 words) has not clearly moved.

Unlike a line you add to `CLAUDE.md` by hand, each edit is scored on your past corrections by a separate verifier (required in code at level 3), and reverted if its number does not move.

**Works with:** Claude Code and Codex, whose session logs it reads for your corrections. With Cursor, Gemini CLI or Copilot CLI you get the same rules, skills and `promote.py`, and you write the corrections down by hand.

From the offline walkthrough, with a toy agent that is deterministic: it follows whatever its live rules file says. Its rule **H1** ("Keep it short") gets a word limit; M01, the measure, counts its status updates over 120 words in a week of 9 tasks. The first try limited only post checks and was reverted; the second try was kept. Reproduce it with `bash examples/walkthrough/run.sh`.

```text
- wanted: Robin said "shorter, just what changed" (paraphrase).
the check reverted ~/agents/house-rules.md: M01 moved from 9 to 7, less than the noise margin of 3 (the square root of 9, rounded up), lower is better
-- **H1** Keep it short.
+- **H1** Keep it short. A status update starts with what changed, then where, in 120 words or fewer.
with the old rules, 150 words:
Status update. I started by reading README.md to see how the site is laid out. Then I listed
the posts folder and found 3 posts. I opened posts/2026-11-06-lake-trail.md, read its front
matter line by line and found a date line, so that post is fine. I opened [...]
with the new rule, 12 words:
Checked 3 posts for a date line. Missing in posts/2026-11-20-ridge-loop.md. Nothing changed.
kept ~/agents/house-rules.md: M01 moved from 7 to 0, by at least the noise margin of 3
```

## Try it in 5 minutes, offline

```bash
git clone https://github.com/Katherine0723/coach-loop
cd coach-loop
bash examples/walkthrough/run.sh
```

No API key and no agent: the toy agent runs on toy data in a temp folder, in a few seconds, and writes the week's status updates under the live rules, so the counts follow from the edit. The block above and [the animated run](docs/demo/walkthrough.svg) are picked from its output, and a test fails when they differ. [Its 9 steps](examples/walkthrough/README.md) follow Robin, a fictional developer, from the correction to the revert and the second try the check keeps.

> **Who this is for:** users of a terminal coding agent that keeps session logs on disk. **You need** macOS or Linux (on Windows, WSL2), Python 3.9 or newer, bash and git, and nothing else. **Not for, yet:** chat apps, which keep no local logs. Teams and fleets: one setup per person works today ([docs/adopt/team.md](docs/adopt/team.md#not-yet)).

## The words, once

- **Answer key:** your past corrections as test cases. **Holdout:** about 30% of them, which only the verifier reads.
- **Coach** and **verifier:** two separate agent sessions. The coach drafts one FIND and REPLACE edit; the verifier scores it.
- **Level 2:** you approve each edit (the default). **Level 3:** it goes in on its own when every gate in code passes.
- **Measure**, an edit's **number:** a command that prints one count (long status updates in 7 days). The 14-day check counts again and keeps the edit only if it moved by at least a noise margin.
- **Replay:** re-running past corrections with the edit in a sandboxed agent session, on your model's bill. Only level 3 needs it.
- **Improve home:** the folder with your answer key, measures, old versions and the ledger.

More in [docs/concepts.md](docs/concepts.md#vocabulary).

## What a week looks like

1. You correct your agent in plain words when it misses: "status updates: 120 words at most".
2. Once a week the coach finds those turns in your session logs and drafts lessons and at most one edit per rule file.
3. You add the lessons to the answer key, and a verifier session scores the edit.
4. You read the weekly report (the numbers, at most 3 questions) and say yes or no.
5. 14 days after an edit goes in, `promote.py --due --apply` counts its measure again: kept, or reverted byte for byte.

## Why trust it

**Code** means the scripts enforce it and tests pin it; **Convention** means the agent is told to, and code only makes slips visible.

- **Code:** every promoted edit keeps the old bytes, so a revert is byte for byte.
- **Code:** level 3 needs every gate, and refuses the listed files that grade it.
- **Code:** the 14-day check keeps an edit only if its number clearly moved.
- **Convention:** the coach is told never to read the holdout; an opt-in hook catches plain slips.
- **Convention:** the verifier is a separate session, and its score is its own reading.

The check publishes its own error: in a model of a weekly count that averages 6, a change that does nothing is still kept about 23% of the time. Everything runs as your user, so the gates catch accidents, not an agent set on going around them. Each claim in full, with what pins it: [docs/safety.md](docs/safety.md#why-trust-it-in-full).

## Your first real loop (about an hour)

Over a week: a few corrections in your logs, two coach passes (or one that waits while you add lessons), one verifier session you keep open, and at least two requests you paste from the coach into it: a train score for each draft (up to 10, and often one), then the whole key for the draft it keeps. Each step in full: [docs/protocol.md](docs/protocol.md#your-first-real-loop-about-an-hour).

1. In your clone, install the two loop skills where you run the coach, make an improve home, and export two paths (`~/.bashrc` for bash):

   ```bash
   python3 scripts/install_skills.py --to ~/agents/.claude/skills --only loop-coach --only loop-verifier
   python3 scripts/init.py --home ~/agents/improve
   echo "export COACH_KIT=\"$PWD\"" >> ~/.zshrc
   echo 'export IMPROVE_HOME="$HOME/agents/improve"' >> ~/.zshrc && source ~/.zshrc
   ```

2. List the projects the coach may read in `$IMPROVE_HOME/config.json` (`"transcripts": ["~/agents", "~/code/*"]`), then count what you correct with `python3 "$COACH_KIT/scripts/find_corrections.py" --since 14d`. The phrases it looks for are English seeds in `$IMPROVE_HOME/correction-phrases.tsv`. On a blind set of 28 coder corrections and 16 ordinary requests, written after the seeds were frozen and measured once, they caught 4 of the 28 corrections and 0 of the 16 requests, so add the words you type.
3. Give the change a measure: one row in `answer-key/measures.md` with a `find_corrections.py --count <kind> --since 7d` command for your top kind, between the two `chmod` lines at its top ([the exact row](docs/protocol.md#your-first-real-loop-about-an-hour)). Only a change whose `number:` names a measure is checked.
4. In a session in `~/agents`, ask your agent to run the `loop-coach` skill. It drafts lessons into `$IMPROVE_HOME/inbox/lessons/`. Edit each, then add 3 or more from a terminal your agent never sees:

   ```bash
   cd "$IMPROVE_HOME/inbox/lessons"
   python3 "$COACH_KIT/scripts/answer_key.py" add L01.md L02.md L03.md
   mkdir -p ~/lessons-added && mv L01.md L02.md L03.md ~/lessons-added/
   ```

5. Run the coach again: it drafts ONE candidate. Open one verifier session with `COACH_ROLE=verifier` set there and nowhere else (`COACH_ROLE=verifier claude`), and paste the coach's requests into it: a train score for each draft (a draft that fails a train case means another draft and another train score), then the whole key for the one it keeps. At level 2 it skips the paid replay unless you ask for one.
6. Read the candidate, dry-run the gates, and approve it. `<ref>` names your yes:

   ```bash
   python3 "$COACH_KIT/scripts/promote.py" --check "$IMPROVE_HOME/candidates/<slug>.candidate.md" <target>
   python3 "$COACH_KIT/scripts/promote.py" --level 2 --approved <ref> "$IMPROVE_HOME/candidates/<slug>.candidate.md" <target>
   ```

7. Let the check run: the coach runs `promote.py --due --apply` each pass, and [a daily cron line](docs/protocol.md#your-first-real-loop-about-an-hour) makes sure.

Then correct the agent in plain words and read the weekly coach report in `$IMPROVE_HOME/weekly-report.md`. Starter rules: copy [templates/house-rules.md](templates/house-rules.md) and import it from `AGENTS.md` or `CLAUDE.md`. The gates and a byte-exact revert with no agent: [2 minutes](docs/protocol.md#one-promotion-with-no-agent-2-minutes). Other agents: [docs/adopt/other-agents.md](docs/adopt/other-agents.md).

## How it compares

| Approach | Use it instead when |
|---|---|
| Built-in memory and rules files (`CLAUDE.md`, `AGENTS.md`, chat memory): notes with no test and no check that takes them back | You keep a handful of rules and a bad one is cheap to spot |
| Prompt optimizers (DSPy, GEPA): search prompt variants against a metric on a labeled dataset | You ship a pipeline with a dataset and a metric, not an agent you correct |
| Reflection loops (Reflexion): the agent critiques a failed attempt within the task | The fix matters inside one task only |
| coach-loop: one small, tested, reversible edit per rule file at a time, checked after 14 days | You correct the same misses again and again |

It is slow on purpose (one change per file until its check), and it edits text, never model weights. The full table: [docs/concepts.md](docs/concepts.md#how-it-compares).

## Honest limits

- The guard and every file the kit keeps (scores, the ledger, `versions/`) run and sit as your own user: the same user can write any of them by hand.
- The verifier is an agent: its backing, taste and reading of each case are judgment, not proof.
- `--approved <ref>` is free text, and level 2 skips the level-3 gates. `COACH_TEST=1` is an environment label that counts only with `HOME` in a system temp folder.
- The 14-day check has no control group: a change that does nothing is kept about 23% of the time, and 58% when drafted right after a bad week.
- A measure the agent can game is kept: if it stops posting status updates, a count of long updates falls to 0 and the check keeps the change. There is no counter-measure in code, so read each `kept` row's count yourself.

The full list: [docs/safety.md](docs/safety.md#honest-limits).

## Docs

| Page | What it covers |
|---|---|
| [docs/concepts.md](docs/concepts.md) | The pieces and the words |
| [docs/protocol.md](docs/protocol.md) | The first real loop in full, and one round with every file format |
| [docs/autonomy-levels.md](docs/autonomy-levels.md) | Levels 0 to 3, the gates, the kill switch |
| [docs/safety.md](docs/safety.md) | Code and convention in full, the threat model, where the kit writes, every limit |
| [docs/configuration.md](docs/configuration.md) | Every setting, install routes and upgrading |
| [docs/adopt/](docs/adopt/) | Guides for a solo developer, a lab, a writer, a team, other agents |
| [docs/roles.md](docs/roles.md), [learning-from-corrections.md](docs/learning-from-corrections.md), [regulated-data.md](docs/regulated-data.md), [lessons-learned.md](docs/lessons-learned.md), [design-decisions.md](docs/design-decisions.md) | Roles, writing cases, client data, why each guard exists, what was rejected |

[Contributing](CONTRIBUTING.md) ([good first issues](CONTRIBUTING.md#good-first-issues)), [AGENTS.md](AGENTS.md) for AI agents, [security reports](SECURITY.md), [changes](CHANGELOG.md), and [acknowledgements](docs/design-decisions.md#acknowledgements).

## License

MIT. See [LICENSE](LICENSE).
