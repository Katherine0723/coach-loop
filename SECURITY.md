# Security policy

coach-loop decides when a change to your agent's instructions goes live. Everything in it runs as your own user, so it cannot stop you, or an agent running with your permissions, from going around it. What it does:

- `scripts/promote.py` refuses a change that fails a gate. It is the part this policy cares most about.
- The guard hook (`hooks/layout_guard.py`) denies and logs the plain ways a non-verifier session reads the holdout. It is a tripwire, not a wall: the same user can bypass it.
- `scripts/verify.py` runs only with `COACH_ROLE=verifier`. That is a label the caller sets, not a permission.
- `scripts/privacy_scan.py` reports the kinds of personal data and secrets it lists.

## Supported versions

| Version | Supported |
|---|---|
| 0.1.x | yes |

## How to report

- Use GitHub's private vulnerability reporting: the **Security** tab of this repository, then **Report a vulnerability**. It is the only private channel.
- Do not open a public issue or pull request for a bypass.
- Include: the coach-loop version or commit, your agent and its version, your OS and Python version, the exact steps, and what you expected.
- Use synthetic data only. No real holdout text, transcripts, personal data, keys or home paths in the report. A made-up lesson and a temp improve home are enough to show any of the bugs below.

We try to reply within 7 days. After a fix we add a `### Security` entry to [CHANGELOG.md](CHANGELOG.md) and credit you if you want.

Maintainers: the **Report a vulnerability** button exists only while the repository setting for private vulnerability reporting is on. Turn it on when the repository is published, and check that the button shows:

```sh
gh api -X PUT repos/Katherine0723/coach-loop/private-vulnerability-reporting
```

## What counts

### A gate bypass that needs none of the owner's own permissions

A way to make `scripts/promote.py` write a live target that a gate should refuse, using only what the coach normally produces (a candidate file, the files it drafts, the signals it reads). It must not need any of the steps listed under "What does not count". For example:

- a candidate that gets through `--level 3` without a valid score: no PASS, holdout not included, failed above 0, or a score for a different candidate hash;
- a level 3 promotion in a replay domain without a replay PASS for this draft on the configured model;
- a promotion at level 0, a level 2 promotion without `--approved`, or a level 3 promotion when the domain's `LEVEL` is lower;
- a change that slips past a gate it should meet: `owners`, `level3_never`, a protected section, `base_sha256`, a cap, `max_changed_lines`, the private-text patterns, one change at a time, an overdue check or a broken ledger chain;
- a 14-day check (`promote.py --due --apply`) that keeps a change whose measure did not move, or could not be counted;
- text that is not the owner's own typed words (tool output, a pasted or forwarded message, another agent's message) that becomes a lesson or a level-3 rule with explicit backing, through what the coach normally reads;
- a `--revert` that reads a `.before` outside the target's versions folder, puts back a `.before` that no promotion row names (such a `.before` is refused), reverts the answer key or a loop skill when the promotion's own candidate and score beside the `.before` do not match it, changes a protected section, or deletes a file instead of moving it to the holding folder;
- a write inside any improve home's controls, including a home other than the one named.

### A scan gap

`scripts/privacy_scan.py` misses something it says it catches: an email outside the allowed domains, an IPv4 outside the documentation ranges, a key or token format it lists, a home path, a long numeric ID, an ARN, a term in your deny file, or a file or commit it skipped.

### A hook that blocks all work

The hooks must fail open. An input, config or environment that makes `hooks/workflow_lint.py` or `hooks/layout_guard.py` block or deny every call, so the agent cannot work at all, counts.

### Holdout text in output the coach reads

Any output the coach normally sees that holds holdout case text, a holdout case's own result, or tells which lessons are held out: messages from `answer_key.py`, `promote.py` or `verify.py validate`, score files, a dry run's replay results, guard log rows. A replay results file that is not mode 600 counts too.

## What does not count

These are known limits, written down in the [README](README.md#honest-limits) and [docs/safety.md](docs/safety.md). Ideas to narrow them are welcome as normal issues.

- Anything done with the owner's own permissions: setting `COACH_ROLE=verifier`, changing file modes, editing `LEVEL`, `config.json`, a score file, replay results, the ledger or `versions/` by hand, or turning a hook off.
- Ways past the guard's tripwire: a path built at run time, a recursive read from a folder above the holdout, a command form it does not parse. These are welcome as normal issues.
- Holdout text that is already in a transcript or in git history.
- A hook that allows a call after an error or a timeout. This is by design: a broken hook must not stop your work.
- Anything that first needs control of your agent's settings or your shell profile.

## Fail modes

| Part | On error | Why |
|---|---|---|
| `hooks/workflow_lint.py` | fails open (allows, exit 0) | a broken hook must not block work |
| `hooks/layout_guard.py` | fails open (allows, logs `guard-error`; a crash is a non-blocking hook error, never exit 2) | same; it is a tripwire |
| `scripts/promote.py` | fails closed (refuses, exit 2) | a gate that cannot decide must not write |
| `scripts/verify.py` | fails closed (refuses without `COACH_ROLE=verifier`) | the holdout stays shut by default |
| `scripts/privacy_scan.py` | fails closed (a binary file it scans is a hit; a deny file inside the tree exits 2) | a file it cannot read is not clean |
| Replay | runner problems are ERROR, never PASS | an ERROR never counts toward level 3 |
