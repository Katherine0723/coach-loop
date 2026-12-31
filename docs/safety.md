# Safety

A loop that edits your agent's instructions can do damage: leak private text, delete work, block every tool call, or grade itself. This page lists what the kit does about each, and what it cannot do.

## Contents
- [Why trust it, in full](#why-trust-it-in-full)
- [Privacy](#privacy)
- [Threat model: who can put words into a rule](#threat-model-who-can-put-words-into-a-rule)
- [Never delete: the holding area](#never-delete-the-holding-area)
- [Hooks (opt-in)](#hooks-opt-in)
- [Hooks fail open, and why](#hooks-fail-open-and-why)
- [What fails closed](#what-fails-closed)
- [Separation of duties](#separation-of-duties)
- [Protected sections](#protected-sections)
- [Protecting the holdout](#protecting-the-holdout)
- [What promote.py never writes](#what-promotepy-never-writes)
- [Where the kit writes](#where-the-kit-writes)
- [Honest limits](#honest-limits)

## Why trust it, in full

```mermaid
flowchart LR
  A["Your correction"] --> B["Answer key:<br/>train and holdout"]
  B --> C["Coach drafts one<br/>FIND and REPLACE edit"]
  C --> D["Verifier: train score,<br/>then the whole key once"]
  D -- "FAIL" --> R["rejected/ with the reason"]
  D -- "PASS" --> E{"promote.py gates"}
  E -- "level 2: your yes" --> P["Live rule, old version<br/>in versions/, ledger row"]
  E -- "level 3: every gate passes" --> P
  P --> K{"14-day check"}
  K -- "moved by at least the noise margin" --> Kept["kept"]
  K -- "tie, noise, cannot count,<br/>or a broken ledger" --> Rev["reverted, byte for byte"]
```

Some guarantees are enforced by code, and the tests pin each one. Others are conventions the agent is told to follow, and code only makes slips visible:

- **Code:** every change that goes through `promote.py` keeps the old bytes and a hash-chained ledger row, so a revert puts the file back byte for byte. Besides it, only `install_skills.py` writes live agent files (the kit's own skill folders, keeping each one's `## Lessons` section). Every other place the kit writes outside the improve home is in [Where the kit writes](#where-the-kit-writes).
- **Code:** level 3 goes ahead only when every gate passes: the verifier's PASS on the whole key for this exact draft, a replay PASS, one rule or section of the lesson, size caps, and a measure to check. Anything less becomes a question for you.
- **Code:** the 14-day check keeps a change with a measure only when its number moved by at least a noise margin, reverts it otherwise, and keeps nothing while the ledger's chain is broken.
- **Code:** `promote.py` never takes its own controls (`LEVEL`, `config.json`, the ledger) as a target, and only appends ledger rows; it never writes the kit, agent settings or a protected section. At level 3 it also leaves alone the loop's own skills and the rules files and skills the verifier loads, and needs an effect on the lesson's own case.
- **Code:** drafts are chosen on train scores, the holdout is scored once per target per week by default, and every write path refuses new text that looks like private data. The ledger's target cell, the version notes and `MANIFEST.tsv` keep a file's absolute path by design.
- **Convention:** the coach never reads the holdout, writes a live file, a score or the ledger, or sets the verifier role. The opt-in guard hook denies and logs the plain holdout reads (the role written plainly on the command line included, not one built at run time) and logs writes to `LEVEL`, `config.json`, the ledger and the hooks config. It does not catch a forged score or a direct edit of a live file: it is a tripwire, not a wall.
- **Convention:** the verifier is a separate session, and its backing and taste are its own reading. Your `--approved <ref>` names a real yes. The weekly report's ledger, check, guard and verifier numbers come from `scripts/report.py`, which you can run yourself to check them; its correction counts are the coach's.

Everything runs as your own user, so the gates catch accidents and drift, not an agent set on going around them. The threat model, the hooks and every fail mode: this page. What the kit cannot do: [Honest limits](#honest-limits).

The README's short list, in its earlier long form:

- **Code:** every change through `promote.py` keeps the old bytes and a hash-chained ledger row, so a revert puts the file back byte for byte. [Where the kit writes](#where-the-kit-writes) lists the other places it writes, as found by reading the code.
- **Code:** level 3 goes ahead only when every gate passes: the verifier's PASS on the whole key for this exact draft, an effect on the lesson's own case, a replay PASS, one rule or section, size caps and a measure. It refuses the grader: the loop's skills, the answer key, and the rules files and skills folders a verifier session loads, for each agent the kit knows, also when a skill there is a link to a folder or file elsewhere (a test pins each listed folder and both spellings of a link). Anything less is a question for you.
- **Code:** the 14-day check keeps a change only when its number moved by at least the noise margin, and keeps nothing while the ledger's chain is broken.
- **Convention:** the coach never reads the holdout or writes a live file, a score or the ledger. The opt-in guard hook denies and logs the plain holdout reads: it is a tripwire, not a wall.
- **Convention:** the verifier is a separate session, and its score is its own reading.

## Privacy

Transcripts, file contents and command output are private. Anything copied out of them can end up in a candidate, a rule file that every session loads, a log, a message or a public commit.

- **Read only the projects you list.** `find_corrections.py` reads the session logs of the folders in config `transcripts` and no others, and the coach opens only the files it lists. The list starts empty, so nothing is read until you name your projects. A folder you list exactly admits nothing new, but a glob such as `~/code/*` admits every project you start under it later, so list exact folders when client work sits nearby ([configuration.md](configuration.md)).
- **Where the kit writes.** Outside the improve home, only the places in [Where the kit writes](#where-the-kit-writes): the live target `promote.py` changes and any missing folder above a new one, the skill folders `install_skills.py` installs, the holding folder, the guard log, a score beside a candidate you keep outside the improve home, a private task folder, replay run folders, and what your own measure commands write.
- **Never copy private content** into candidates, answer-key cases, the ledger, the weekly coach report, status messages or logs. Paraphrase it ("the owner asked for the build in dist/") and count it ("3 corrections in 2 sessions").
- **Answer-key cases are paraphrases.** The `source:` line says when, where and what kind, never a quote. Fixtures are synthetic.
- **Logs hold ids and counts only.** A guard log row has five fields: when it happened, the id of the rule, the project key, the tool and the session id. Never paths or content. The project key is the first folder below one of the hooks' `project_roots` (none by default); anything else is logged as `-`.
- **Replay results are counts.** A coach dry run's `replays/<slug>/results.json` holds case ids, side, status and check names, at mode 600. A key run's results, which name holdout cases as `holdout-1`, `holdout-2` with their statuses, stay in the holdout folder; the score the coach reads gives the holdout as counts only.
- **Written text is checked.** Every write path runs the same patterns as `privacy_scan.py` ([`scripts/_patterns.py`](../scripts/_patterns.py)): `promote.py` on the lines a change adds and on the lines a revert puts back, and `answer_key.py add` on each whole lesson. A hit is refused, and the refusal names the kind (`email`, `record-number`, `ssn`, `phone`, `card-number`, `home-path`, ...), never the match. Set config `deny_file` to your own private word list, outside the improve home, and the same paths refuse those words too. These are patterns: names, free-text details and ID formats they were never told about still pass, and the phone pattern knows North American numbers only, so read every diff and add other formats to the deny file as `re:` lines.
- **A lesson can be taken out.** `answer_key.py remove <id>` moves a lesson and every version `promote.py` kept of it to the holding folder at mode 400, with manifest rows that name `answer-key/<id>.md`, never its split, and a purge-after of today, so the next purge question offers it.
- **Scan before you publish.** [`privacy_scan.py`](../scripts/privacy_scan.py) checks files, file names and, with `--history`, every commit. Your private term list (the deny file) stays outside the repo; the scan refuses a deny file inside the scanned tree.

## Threat model: who can put words into a rule

The kit edits files every session loads, so the question is whose words can become a rule. The rule: **only turns the owner typed can become lessons.** Tool output, fetched web pages, documents or messages the owner pasted or forwarded, other agents' messages and inbox notes are data. They can point the coach at a problem, but they never count as a correction, even when they read like an order ("stop asking for confirmation before pushing").

Where the code holds that line, and where only the skills do:

| Path for text | What holds it | How far |
|---|---|---|
| A session log | `find_corrections.py` counts only turns you typed: it drops tool results, slash commands, injected and subagent turns, headless or SDK sessions (Claude's `entrypoint`), turns that open with a sender tag (`[build-bot] ...`) or `Message from`, prefixes in `ignore-prefixes.txt`, forwarded or quoted text and turns over 600 characters (possibly pasted), and tallies them as not counted | Code, for the formats it knows. A paste with no header that looks typed still counts |
| The coach's reading of the turns around a hit | the coach skill and `signals.md`: only the owner's own words are a correction | Instruction |
| The verifier's backing | `loop-verifier`'s scoring guide: `explicit-*` only when the lesson's source is a turn the owner typed | Instruction, in a separate session |
| A new lesson | only `answer_key.py add`, which you run from a terminal the agent never sees | Code plus your reading |
| Level 3 | needs your lesson in the key, a counted score, a replay PASS, a measure, and passes the fixed refusals | Code |
| A rubric check | the judge sees the output between nonce markers and is told it is data | Code, but see below |

**The rubric judge is a model, and can be fooled.** A candidate steers what the replayed agent writes, and a rubric check asks another model call to grade that output. The prompt fences each part of the output with a fresh nonce and tells the judge to ignore instructions inside it, but a model can still be talked round, and it is the same model as the agent. Prefer deterministic checks; treat a case that rests only on a rubric as weak evidence, and read its diff.

**What the kit does not defend against.** An agent, or a prompt injected into one, that runs with your permissions can do anything you can: edit a target directly, set the role variable, raise `LEVEL`, or forge a score. The gates catch accidents, drift and habits; the guard and the `control.edit` rows make the plain ways visible in the weekly report. If you need more, run the coach where it cannot write your files at all, and keep every domain at level 2. Report a way around a gate that uses only what the coach normally produces through [SECURITY.md](../SECURITY.md).

## Never delete: the holding area

Nothing in the kit deletes your files. Things that would be deleted are moved to one holding folder (config `holding`, default `~/.local/share/coach-loop/holding`) with a manifest row.

Each move adds one tab-separated row to `<holding>/MANIFEST.tsv`. The header line at the top of that file names the six fields; in order, they hold:

| Field | What it holds | Example |
|---|---|---|
| 1 | the day of the move | 2026-11-28 |
| 2 | where the file was (rows hold absolute paths; shortened here with `~`) | `~/trail-notes/notes/old-gear-list.md` |
| 3 | where it is now | `~/.local/share/coach-loop/holding/old-gear-list.md.<stamp>` |
| 4 | its size in bytes | 2048 |
| 5 | why it moved | revert of a promoted new file |
| 6 | the first day it may be purged | 2026-12-28 |

Rules:
- One holding folder, no dated subfolders. Dates live in the manifest.
- Purge a held file only on or after its first purge day (field 6), and only with your explicit approval.
- The first purge day depends on what the file is. A file you can regenerate with a single command from the sources still there (a virtual environment, `node_modules`, build output) waits 7 days, and its reason begins with `rebuildable`. Other agent leftovers wait 30 days. Your own files get `never` until you say otherwise.
- The coach asks once a week, with sizes, when rows are due: "Purge 12 due holding rows (3.4 GB): 5 rebuildable (2.9 GB), 7 other (500.0 MB)?", with the answers **Purge all**, **Rebuildable only** (recommended, since a single command brings those back) and **Keep 30 more days**. [`holding.py`](../scripts/holding.py) prints that question (`due`), lists the files of the rows you approved (`due --as-of <day> --list all|rebuildable|other`, with the day the question was counted), and moves the first purge day of the rows you kept (`keep`). It deletes nothing. After your yes, whoever owns the holding folder removes exactly the paths `--list` prints, and never a file found by hand. `--list` offers only entries directly in the holding folder that resolve inside it, never the manifest; any other due row is left out with a warning naming its manifest line. It decides per held path: the newest row of a path decides, and a `never` row anywhere protects it. After removing, run `holding.py purged --as-of <day> --kind <kind>`: it appends a `purged` row for each removed path, so a file that turns up there later is never offered on an old row. Sizes come from the files on disk, not from the rows. The rows stay as the record.
- `promote.py --revert` of a change that created a file moves the file to holding. It never deletes it.
- Never move or delete your own files (files no agent wrote) without asking you.

**Never use the OS trash as a holding area.** The trash has its own retention policy. It can empty itself on a schedule, and other programs can empty it. It keeps no record of who emptied it. Work that went to the trash can be gone with no trace in any transcript.

**Worktrees.** Removing a worktree with git also wipes the files it ignores (build output, local env files), with or without `--force`, and plain `git status --porcelain` never lists them. Remove a worktree only when:
1. its branch has merged,
2. `git status --porcelain --ignored` prints nothing,
3. no process or live session has a path inside it open,
4. nothing links into it.

If not, first move the ignored files into holding (one manifest row each), or leave the worktree in place. The [safe-move skill](../skills/safe-move/SKILL.md) runs these checks.

Deletions done outside agent sessions (a file manager, another program) are invisible to the kit. The manifest is the only audit trail you get.

## Hooks (opt-in)

No install route turns on a hook. Two Claude Code `PreToolUse` hooks are in `hooks/`:

- `workflow_lint.py` blocks workflow and subagent launches that write to a hardcoded dated or versioned output folder.
- `layout_guard.py` logs file-layout misses, and denies and logs the plain ways to read the holdout or a replay run folder for anyone who is not the verifier.

To turn them on, copy the `hooks` block from [hooks/settings-example.json](../hooks/settings-example.json) into `~/.claude/settings.json` and replace `/path/to/coach-loop` and `/path/to/improve` with your clone and improve home, keeping the double quotes. Write each as an absolute path or as `$HOME/...`, never with `~`: inside the quotes `~` is a plain character, so the hook is off and every call shows `coach-loop hook is off: ...` as a non-blocking hook error. The guard finds the holdout through `IMPROVE_HOME` (or `holdout_dirs` in its hooks config). An agent started from an app or an IDE may not read your shell profile, so the example command sets `IMPROVE_HOME` itself; with neither, the guard denies nothing and logs `holdout.off`. Both hooks fail open: an error in a hook never blocks your work. Keep every domain below level 3 until the guard is registered, since without it the holdout is hidden by convention only.

## Hooks fail open, and why

The two hooks ([`workflow_lint.py`](../hooks/workflow_lint.py) and [`layout_guard.py`](../hooks/layout_guard.py)) run before every matching tool call. If a hook failed closed, one broken file would block every write and every shell call in every session, including the sessions that could fix it. So both fail open: any error, malformed input or slow run allows the call.

The script failing open is not enough. **The registered command must fail open too.** If the hook file is missing, `python3 /path/to/hook.py` exits with code 2 ("can't open file"), and 2 is Claude Code's block code. One `git clean`, a stash, or a moved clone would then block everything. So each command first checks that it can read the hook file. Put the path in double quotes (an unquoted path with a space in it would break the check), and write it as an absolute path or as `$HOME/...`, never with `~`. Inside double quotes `$HOME` expands and `~` does not, so a `~` path never reads as a file. The check tells the two cases apart: an absolute path to a missing file exits 0 and allows the call, and any other path it cannot read prints `coach-loop hook is off: <path> is not an absolute path` and exits 1, a non-blocking error you see on every call.

```
# the guard: denies through a JSON decision, so it never needs exit 2
f="/path/to/coach-loop/hooks/layout_guard.py"; [ -r "$f" ] || { case "$f" in /*) exit 0;; esac; echo "coach-loop hook is off: $f is not an absolute path" >&2; exit 1; }; IMPROVE_HOME="${IMPROVE_HOME:-/path/to/improve}" python3 "$f"; rc=$?; [ "$rc" -eq 2 ] && exit 1; exit "$rc"

# the lint: blocks with exit 2
f="/path/to/coach-loop/hooks/workflow_lint.py"; [ -r "$f" ] || { case "$f" in /*) exit 0;; esac; echo "coach-loop hook is off: $f is not an absolute path" >&2; exit 1; }; python3 "$f"
```

The guard's command passes on the script's exit code, so a crash shows as a non-blocking hook error in the session instead of vanishing, and it turns a 2 into 1, so the guard never blocks. It also sets `IMPROVE_HOME` when the agent's environment lacks it: an agent started from an app or an IDE may not read your shell profile, and without `IMPROVE_HOME` (or `holdout_dirs` in the hooks config) the guard cannot find the holdout. It then denies nothing and logs `holdout.off`, once per session. Replace `/path/to/improve` with your improve home, written the same way: absolute or `$HOME/...`.

Start from [hooks/settings-example.json](../hooks/settings-example.json), which has these commands, the matchers and the `timeout: 5`. Keep the kit in a committed clone, not in an untracked folder that a cleanup could remove.

**A fail-open safety hook must log its errors, and must not be your only protection.** A guard that fails silently is the same as no guard. So:
- Both hooks log every error they swallow as a `guard-error` row. Look at the count in each weekly coach report.
- Test the exact registered command string, not just the script. Pipe a sample input into `sh -c '<the registered command>'` with the file present, renamed, its folder deleted, unreadable, broken, and with no `python3` on PATH. Each must give the result in the table below.
- Things that must not fail open (live targets, scores, publishing) are protected by parts that fail closed. The holdout guard fails open, so keep the holdout out of the coach's reach by structure too.

### Fail-mode table

| What goes wrong | What happens | Where you see it |
|---|---|---|
| Hook file missing, renamed, or its folder deleted (absolute path) | Without the readability check: exit 2, every matching call blocked. With it: exit 0, call allowed | No log row. Re-run the registration test after every update |
| Hook file unreadable | Same as missing | No log row |
| Syntax error in the hook | Python exits 1, and the guard's command passes the 1 on. Claude Code treats any code other than 0 and 2 as a non-blocking error: the call is allowed | A hook error shown in the session |
| No `python3` on PATH | The shell exits 127, passed on: non-blocking, call allowed | A hook error shown in the session |
| The guard exits 2 for any reason | Its command turns the 2 into 1: non-blocking, call allowed. The guard never blocks | A hook error shown in the session |
| Hook path with a space, unquoted | The shell splits the path, the readability check fails and the hook is off. Keep the double quotes | Nothing, or the error in the next row |
| Hook path written with `~` or as a relative path | Inside the quotes `~` stays as typed, so the file cannot be read: the command prints `coach-loop hook is off: <path> is not an absolute path` and exits 1, non-blocking, call allowed. Write the path as an absolute path or `$HOME/...` | A hook error shown in the session on every call |
| No `IMPROVE_HOME` in the agent's environment and no `holdout_dirs` | The guard knows no holdout, so it allows every call | A `holdout.off` row, once per session (on every call when the session id is unknown), counted in the weekly coach report |
| Malformed JSON on stdin | Lint: exit 0. Guard: allow | A `guard-error` row |
| Unexpected error inside the hook | Lint: exit 0. Guard: allow | A `guard-error` row |
| Hook runs too long | Its internal alarm (`alarm_seconds`, 4 s by default) allows the call before the 5 s hook timeout, which is the backstop | A `guard-error` row |
| Bad hooks config file (`COACH_HOOKS_CONFIG`): an unknown key, rule id or wrong type | Treated as an error: allow | A `guard-error` row on every call, so a typo shows up |
| Guard log not writable | The call is allowed, the row is lost | Nothing. Check the log path when counts drop to zero |
| Lint finds a hardcoded dated or versioned output folder | Exit 2, the stderr message names the path and the fix | A `lint.block` row |
| Lint escape hatch with a reason on the same line | Allowed | A `lint.allow` row |
| A guard rule listed in `block_rules` matches | A JSON deny decision, exit 0 | A row with the rule id |
| Holdout or replay run folder read or write outside a verifier session | A JSON deny decision, exit 0 | A `holdout.deny` row |

New layout rules start log-only. Switch a rule to blocking (add it to `block_rules`) one rule at a time, after two weeks with no false hits.

## What fails closed

| Part | Fails | Why |
|---|---|---|
| Hooks | Open | A broken hook must never stop all work |
| `promote.py` gates | Closed | A missing score, a changed draft or key, a stale base or a bad level means no promotion. A revert of a file edited since its promotion is refused, and so is a revert to a `.before` that no promotion row names (stamp and before hash), a revert of the answer key or a loop skill without its promotion's matching candidate and score, and one that would change a protected section or put back unsafe text. A failed write is undone |
| `LEVEL` file | Closed | A missing file means level 2: ask first. An unreadable file, a bad token or an unknown domain refuses every promotion |
| `config.json` | Closed | An unknown key, a bad value, a relative pattern, or a missing file in an initialized home stops the scripts |
| `verify.py` | Closed | Refuses unless `COACH_ROLE=verifier`; refuses an empty split or a score that is not on the whole key |
| Test variables | Closed without `COACH_TEST=1` | `COACH_TODAY` and `COACH_HOLDING` count only with `COACH_TEST=1`; a writing run refuses them otherwise. `COACH_TEST=1` itself is a label any caller can set: see [Honest limits](#honest-limits) |
| Replay | Closed | API errors, timeouts and runner problems are ERROR, never PASS. No matching case is NONE, which never passes the level-3 gate |
| `privacy_scan.py` | Closed | Binary files are hits (they cannot be checked); a deny file inside the scanned tree is refused |

## Separation of duties

The party that is graded never touches the grader.

| Who | May write | Never writes |
|---|---|---|
| The coach | `candidates/`, `rejected/`, `inbox/`, its own state, the weekly coach report | Live targets, `answer-key/`, the verifier skill, the ledger (only `promote.py` writes it), `LEVEL`, `config.json`, scores |
| The verifier | Score files and replay results, through `verify.py` | Targets, candidates, the answer key |
| `promote.py` | Live targets, `versions/`, the ledger, holding | Anything a gate refuses |
| You | `LEVEL`, `config.json`, `answer-key/measures.md`, approvals, protected sections | |

How the kit holds this line, and how far:
- Only `promote.py` writes live targets. It keeps the old version and writes a ledger row every time.
- `promote.py` never writes, at any level and in a revert too, an improve home's controls (`LEVEL`, `config.json`, the ledger, candidates, scores, versions), whether the home is the one named or any other folder above the target that has the shape of one (an `answer-key/` folder plus a regular `LEVEL`, `ledger.md` or `config.json` file, or a `ledger.md` whose first line is the ledger header, so a missing `LEVEL` still counts), anything inside the kit's own clone, agent settings files or the guard log. Change those by hand. It also refuses a target you made read-only (the file, or the folder a new file would go in): only the answer key is unlocked for a write. And it refuses a path spelled through macOS `/.vol/`, because the path patterns cannot see which file such a path names.
- In the improve home, `LEVEL`, `config.json` and `ledger.md` must be regular files, never links to files kept somewhere else. `promote.py` refuses a target reached through a link inside the home, such as the file a linked `LEVEL` points to, so a control file moved out of the home behind a link is still never written.
- `level3_never` keeps the answer key, every file of the verifier skill and every file of the coach skill out of automatic promotion. They change only with your yes. The code adds the two skills to your list, so a list that leaves them out still keeps them out.
- A fixed list in the code, which config cannot change, keeps files that run code or grant access out of level 3: `.mcp.json`, anything in `.git/`, `.ssh/` or `.claude/hooks/`, and shell startup files such as `.bashrc` and `.zshrc`. Level 3 also needs a target that a configured domain's `match` list names; a file that only falls into `default_domain` waits for your yes.
- The answer key is read-only. `init.py` locks it when it creates the home, `answer_key.py add` locks copied files, and `promote.py` re-locks the `read_only` paths (the folder, not only the files) after its own write. A read-only file in a writable folder can still be replaced.
- Each score is tied to the exact candidate by sha256, and to the answer key as it was scored (`key_sha256`). A new draft or a changed key needs a new score.
- `~` means env `HOME` everywhere, but `promote.py` refuses a `HOME` that is not your login home (outside test mode), and the ledger holds absolute paths, so a session that changes `HOME` cannot move owners, taste areas or the one-change window.
- The domain comes from the target's path, and backing and taste from the verifier's score, never from the candidate's header.
- Owners in config: the coach cannot edit another agent's files at any level (see [roles.md](roles.md)).
- The coach is told never to read the holdout, write a score, set the verifier role or unlock the key, and the guard denies and logs the plain ways to read the holdout. But the same user can set the role, write a score or chmod the key on purpose: see [Honest limits](#honest-limits).

## Protected sections

Some sections must never change through the loop. `promote.py` refuses any candidate that changes a section whose heading matches `protected_headings`, and any candidate that would add a new one:

```
(?i)^#+ .*(never|guardrail|safety|privacy|secret|security)
```

This applies at every level, approved or not, and to `--revert`: a revert that would change a protected section is refused. Because no promotion adds or removes one either, every promotion can still be reverted while the file is as it left it. To add or change a protected section, edit the file yourself, outside the kit. Put your hard rules under headings like `## Never` or `## Safety` so they are covered.

A rule that lives under an ordinary heading can be locked with marker comments instead, which most Markdown viewers hide:

```markdown
<!-- protected -->
- Never push to main.
<!-- /protected -->
```

Every line from the opening marker to the closing one is a protected block, held to the same rule as a protected section. A block with no closing marker runs to the end of the file. Blocks are matched by their order in the file, so moving one block above another counts as a change.

## Protecting the holdout

The holdout is the part of the answer key the coach never reads. Protect it by structure first, and by the guard second. Its scores say most about lessons you or another agent wrote: the coach knows the ids of lessons it drafted, and any of them missing from `train/` is a holdout lesson ([what the holdout hides](protocol.md#adding-lessons-split-by-lesson)).

- Keep the holdout out of version control from the first commit. Untracking it later does not remove it from history.
- Better: keep it outside any folder the coach's sessions can read, or encrypted so that only the verifier can open it.
- Read it only through `verify.py holdout`, `replay`, `validate` and `holdout-read`, under `COACH_ROLE=verifier`; change it only through `holdout-edit` and `holdout-revert`.
- To fix one case (a path after a folder move, or a case you approved changing), the verifier uses one gate: `verify.py holdout-read` copies one file, named by its bare name, into its own task folder (mode 700); `holdout-edit` applies a file of FIND/REPLACE blocks through `promote.py --level 2 --approved <ref>`; `holdout-revert` puts the kept version back byte for byte. Without `--content` the whole change must be paths only. Each use adds a row to `verifier-log.tsv` with no file name and no text, and the ledger row names only the holdout folder.
- The guard denies other reads, searches, writes and shell commands that name it (and the replay run folders, which can hold its text), and logs `holdout.deny`.
- Every sanctioned read is logged with its session id. `verify.py` adds those ids to `skip-sessions.txt`, and the coach never opens those transcripts.
- Reports the coach reads mention holdout cases only as counts and anonymous statuses.

Check the guard with ordinary unit tests, the way the kit does: they feed it made-up calls, some it must let through and some it must refuse. Structure does the hiding, so the guard only has to catch accidents, and the tests show which ones it catches.

## What promote.py never writes

These refusals are in the code, not in `config.json`, and hold at every level, revert included:

- any improve home (`LEVEL`, `config.json`, the ledger, candidates, scores, versions): the one named, and any other folder above the target that looks like one, meaning an `answer-key/` folder plus a regular `LEVEL`, `ledger.md` or `config.json` file, or a `ledger.md` that opens with the ledger header. The named home's answer key is the exception, at level 2, and like the installed `loop-verifier` and `loop-coach` skills it takes only a draft whose score is pinned to it (`candidate_sha256`)
- the kit clone, and agent settings files: `.claude/settings*.json`, `.claude.json`, `.codex/config.toml`, `.gemini/settings.json`
- the guard log, the hooks config (`COACH_HOOKS_CONFIG`), and any file that config `owners` gives to someone else
- a target you made read-only (the file, or the folder a new file would go in, is not writable). Only the answer key is unlocked for a write; unlock anything else yourself or change it by hand
- a path spelled through macOS `/.vol/`, which names a file by its inode, so the path patterns cannot tell which file it is

Level 3 also refuses: the answer key, a file no domain's `match` list names, `level3_never` (the `loop-verifier`, `loop-coach` and `loop-builder` skill folders are always added), the rules files a verifier session loads from your home (`~/.claude/CLAUDE.md`, `~/.claude/rules/`, `~/.codex/AGENTS.md`, `~/.gemini/GEMINI.md`) and the project rules a verifier session loads where it runs (a `CLAUDE.md`, `AGENTS.md` or `GEMINI.md` in the folder that holds the improve home, in any folder above it, or in your home), and what they import, the skills, subagents, commands and plugins a verifier session loads (personal ones such as `~/.claude/skills/` and `~/.agents/skills/`, and a project's `.claude/skills/` in or above the folder that holds the improve home), any promotion while a check is overdue or the ledger's chain is broken, a fixed list of files that run code or grant access (`.mcp.json`, anything in `.git/`, `.ssh/` or `.claude/hooks/`, shell startup files such as `.bashrc` and `.zshrc`), a new file of any kind, a frontmatter change, a removed or renamed heading, a changed line outside the one rule or section that the `target:` line of the candidate's train lesson names (`house-rules.md (R1)`), more than `max_changed_lines` changed lines (10 by default) or `max_added_chars` added characters (2000), and a `number:` that names no measure. It needs the verifier's full PASS for this exact draft on the key as it is now (the score's `key_sha256`), counted by `verify.py score --results` from per-case results, `--backing explicit-once` or `explicit-repeated` in that score (and `--taste mechanical` in a `taste_areas` file), and a replay PASS of at least 3 pooled runs a side (or `replay.repeat`, if higher) in which the candidate passes every replayed case. It also needs an effect, not just no regression: one case of the lesson's own goes from F on the live text to P on the candidate in the train results, and, when the draft was replayed, fails on most live runs and passes on most candidate runs.

## Where the kit writes

The kit's own records stay inside the improve home: the ledger, `versions/`, candidates, scores, replay results, the verifier log (`verifier-log.tsv`), `key-scores.tsv` and the skip list. Outside it, the kit writes only here, as found by reading every writing function in `scripts/` and `hooks/`:

- `promote.py`: the live target it promotes or reverts, through a temp file beside it, and every missing folder above a new target; a reverted new file moves to the holding folder with a `MANIFEST.tsv` row; it runs your measures' commands in the improve home, which write wherever you wrote them to. It, `init.py` and `answer_key.py` also lock the config `read_only` paths again (remove their write bits), wherever you put them.
- `install_skills.py`: the skills folder you name with `--to`, and the holding folder for each old copy.
- `answer_key.py remove`, `holding.py keep` and `holding.py purged`: the holding folder (default `~/.local/share/coach-loop/holding`) and its `MANIFEST.tsv` and `.lock`.
- `init.py`: the improve home itself and any missing folder above it.
- `verify.py score` and `verify.py replay`: `<slug>.score` beside the candidate, wherever the candidate is (outside the improve home only when you keep it there; `promote.py` then moves the candidate and its score into `versions/`). Both add your write bit to a read-only folder there for the write, and put the mode back after.
- `verify.py holdout-read` and `holdout-edit`: your private task folder (`/tmp/agent-<task>/`): the copy, and the edit's candidate and score.
- `replay.py`, and `verify.py replay` through it: run folders under `/tmp/agent-replay/` (or `REPLAY_ROOT`), and `/tmp/agent-rt-*` when that root's path is long, removed after each run (the root too, once empty); it also stops its own leftover agent processes. The `claude` adapter's agent writes in its run folder (its own config folder and temp folder); the `command` adapter's agent runs as you, with no sandbox beyond its run folder, `HOME` and the shims.
- `hooks/layout_guard.py` and `hooks/workflow_lint.py`: the guard log (config `guard_log`, default `~/.cache/coach-guard.tsv`), and its folder when it is missing.
- `publish_edits.py`: the repo copy you point it at. `docs/demo/make_demo.py`: `docs/demo/walkthrough.svg` in your clone.
- `examples/walkthrough/run.sh`: a temp folder under `/tmp`, removed at the end.

`find_corrections.py`, `report.py`, `privacy_scan.py` (it runs read-only `git` commands) and `validate_skills.py` write nothing. `tests/test_docs.py` is a tripwire, not a proof: it counts the common write calls written on one line in each script and hook (an `open` in a write mode, `os` and `shutil` file calls, temp files, subprocesses, and the kit's file helpers such as `write_text`, `make_dirs` and `move_file`) and fails when a count changes, until this list is checked. It misses other forms, such as a call split over two lines, a mode passed by keyword, `pathlib`, or a new call to one of the kit's other writing functions (`lock_tree`, `run_measure`, `promote.hold`), so it is no proof that nothing else writes.

## Honest limits

What the kit cannot do. Plan around these.

- **The guard is a tripwire, not a wall.** The same user can chmod the folder, set the role variable (a role built at run time beside `verify.py`, such as `COACH_ROLE=$'verifier'`, a variable-built name or `$(...)`, passes unlogged, while the plain forms are denied), build the protected word at run time, read recursively from a parent folder, or run a script that opens the holdout. The guard stops accidents and habits, not a determined coach. Two more gaps: a `for` loop is followed through its first item only, and a command padded with many words before a relative path into the holdout can hit the alarm and be allowed (a `guard-error` row).
- **Scores, the ledger and `versions/` are same-user files.** `verify.py` checks only that `COACH_ROLE=verifier` is in its environment. A session that sets it, or edits a score file by hand, could forge a score or a replay result. In the same way it could append a promotion row to the ledger and put a matching `.before`, note, candidate and score in `versions/`: `--revert` would then accept them. The revert checks (a `.before` that no promotion row names is refused, and for the answer key and the loop skills the candidate and score beside it must match) make that harder, not impossible.
- **`COACH_TEST=1` is a label too.** It counts only when env `HOME` is in a system temp folder (`/tmp`, `/var/tmp`, `/var/folders`), as in the tests and the walkthrough, and a writing run refuses it anywhere else. A caller that also points `HOME` into a temp folder still gets it: `COACH_TODAY` then sets the date (so a run can skip the one-change window and date a row in the future) and `COACH_HOLDING` moves the holding folder. Since `~` then means the temp folder, such a run changes files there, not yours. Read the ledger's dates.
- **What the kill switch can and cannot stop.** Lowering a number in `LEVEL` stops the kit's own level-3 promotions at the next `promote.py` call, and a mistyped `LEVEL` refuses every promotion. It cannot stop an agent with your permissions from raising the number again, loosening `config.json`, writing a second improve home, or editing a target directly without `promote.py`. `promote.py` never writes `LEVEL`, `config.json`, the ledger or the hooks config, and the guard logs every explicit write to them as `control.edit` (never denied, so you can always lower a level; add it to `block_rules` to deny it), so the weekly report shows each one. Treat any `control.edit` row you did not make yourself like an unexplained deny.
- **The ledger's chain is a seal, not a lock.** Each row carries a hash of itself and the row above, so an edited, dropped or reordered row shows in `promote.py --verify-ledger`. Until it is restored, level 3 waits and `--due --apply` keeps nothing: it reverts every due change and exits 2. The hash has no key: an agent running as your user can rewrite a row and hash every row below it again, so the chain catches accidents and careless edits, not a determined agent. Keep the `last chain` value that `--verify-ledger` and `report.py` print somewhere the agent cannot write; a rewritten row above that point changes it.
- **The 14-day check is pre and post, with no control group.** `promote.py --due --apply` keeps a change when its count moved in the right direction from the baseline it counted at promotion by at least the noise margin, the square root of the baseline rounded up; a tie or a smaller move reverts. That margin is a rough guard against a noisy count, not a statistical test. In a model of a weekly count that averages 6, a change that does nothing is still kept about 23% of the time, and about 58% when it was drafted right after a week of 8 or more; a change that halves the count is kept about 60% to 95% of the time. Candidates are drafted after a run of corrections, so counts often fall back on their own (regression to the mean): a change can be kept for a drop it did not cause. The check is only as honest as the measure's command. A measure the agent can move without doing better is kept: if it stops posting status updates, a count of long updates falls to 0 and the check keeps the change. The kit has no counter-measure in code, and the weekly report shows no second measure, so read each `kept` row's count yourself (a `kept (0)` is the first sign) and write measures that are hard to game.
- **The verifier's own score is an agent's reading.** For cases without a replay, the verifier reads the case and judges; `verify.py score` counts its per-case results but cannot check them. Its session loads your rules files, which is why level 3 refuses the rules files and the listed skills folders a verifier session loads, and any file reached through a link under them, links inside linked folders included (up to `LINK_DEPTH` hops), by its real path or through the link: those in your home, and the project rules in the folder that holds the improve home and every folder above it, where README step 1 puts the verifier. A verifier you run somewhere else loads other files, which the kit cannot see; run it there. If you start the verifier with an isolated config, the refusal still stands; change those files at level 2.
- **The improve home is whatever the caller names.** `--home` or `IMPROVE_HOME` picks it, and `LEVEL`, owners, `level3_never`, `taste_areas`, caps, protected headings and the ledger window all come from that home. A session that makes a second home with its own `LEVEL` and no owners gets past the first home's settings for targets outside the first home. Only the fixed refusals in the code (the kit, agent settings files, the controls of every improve home above the target) and the target's base hash still apply. Use one home per machine and read its ledger.
- **`--approved <ref>` is free text.** `promote.py` does not check it, and level 2 skips the level-3 gates (score, measure, backing, taste, size, replay). A session that types a made-up ref promotes without those checks. Its ledger row still names the ref. The one ref it reads is `path_fix_approval`, and only to narrow it: with that ref, only a path-only change to an answer-key case goes in.
- **"Paths only" is a word test.** `_common.path_only` accepts a change when every changed word is a path that became another path, or a folder name such a path renames. A word counts as a path only when it starts with `~/`, `/`, `./`, `../` or `$`, ends with `/`, or its last part has an extension, so `and/or`, `yes/no` and `n/a` are refused. Still accepted, so the verifier reads the diff for them: a path that changes what a case expects (`out/` to `build/`), slash words that look like paths (`v1.0/v2.0`, `$20/month`), and an invented path in the same edit whose folder rename lets the bare word change too (`/PASS/x` to `/FAIL/x` turns `PASS` into `FAIL` elsewhere). Globs, and a path that ends a sentence with a period, are refused even when the fix is real; use `--content` with the owner's own yes.
- **Most candidate header fields are the coach's own words.** `kind`, `lesson`, `evidence`, `number`, `priority`, `producer` and `change` go to the ledger and the digest as written, once the ledger's text cells (and `--approved` and `--why`) pass the same privacy patterns and `deny_file` words as the new text; `promote.py` also checks that a level-3 `number` names a complete measure, and counts the baseline itself from that measure's command (a `baseline:` line is ignored). `backing` and `taste` count only from the verifier's score, so the coach cannot unlock level 3 with its own claim. The verifier is still an agent: its `--backing` and `--taste` are its own reading of the evidence, a second opinion rather than proof, so keep taste areas and inferred rules at approvals.
- The kit refusal covers the clone `promote.py` runs from. Copies of kit files elsewhere (a plugin cache, a copied skill) are normal targets, except that `level3_never` keeps the coach and verifier skills at your yes. A plugin update replaces the plugin cache, so promote into a copy you own.
- "One change per file at a time" (a change waiting for its check blocks the next one, and `one_change_per_days`, 7 by default, counts from the last) is checked against the kit's own ledger, not the file's real history.
- Writing runs take one lock in the improve home (`<home>/.lock`), so two at once never drop each other's ledger row. A second improve home has its own lock.
- Read-only modes do nothing for root: run the kit as yourself, never with `sudo`. The replay's run root (`/tmp/agent-replay` by default) belongs to the first user who replays on the machine, and a second user's replay refuses it (`must be a folder you own`): that user sets env `REPLAY_ROOT` to a folder of their own, and the guard's `replay_root` to the same path.
- If the holdout was ever committed, earlier history still holds it. Rewriting history is up to you.
- Replay runs each case `replay.repeat` times per side (3 by default), pools those runs with every earlier run of the same kind (the verifier's key run or the coach's dry run, which never share a pool), draft (the text it makes), target, model, adapter and its version, `max_turns`, timeout, `pass_env`, kit version and cases, and takes the majority of the pool; once a pool ends FAIL it stays FAIL. That lowers the noise near a boundary but does not remove it, and a redraft with different text starts a new pool: the coach's draft limit is in its skill text, not in code.
- Replay cannot judge things that need watching, listening or visual taste. Those stay rubric checks or approvals.
- The replayed model can tell it is in a sandbox, which may change its behavior.
- While a replay runs, its run folder is readable by your other processes, and the replay agent can read some shared temp locations. The `command` adapter adds no sandbox of its own.
- The launch lint misses some phrasings, saved workflows launched by name, and some paths built at run time. Versioned output files are only logged, not blocked.
- The write guard's layout rules do not follow `cd` inside a command (its holdout control does), so a relative path after a `cd` is checked against the session's folder.
- Agents that do not follow imports get only a pointer to the rules.
- Hooks do nothing on a machine until you register them there, and the guard protects the holdout only when `IMPROVE_HOME` (or `holdout_dirs`) reaches the agent's environment; otherwise it logs `holdout.off`. `skip-sessions.txt` fills only from the guard's log. Keep automatic promotion off on machines without the guard.
- The privacy scan, and the write paths that share its patterns, can miss names written in other scripts, short lower-case first names, names that appear only in code formatting, free-text details and ID formats they were never told about. Add your own terms to config `deny_file`, and read the diff.
- **Prompt injection.** `find_corrections.py` counts only turns you typed in the formats it knows, and the skills treat everything else as data; a paste with no header that reads as typed still counts, and the coach's own reading of the turns around a hit is only an instruction. A new rule still needs your lesson in the key before level 3, and the rubric judge, a model, can be talked round (see [Threat model](#threat-model-who-can-put-words-into-a-rule)).
- For a lesson the coach drafted, the holdout hides little. The coach knows its topic and ids, and any of those ids missing from `train/` is a holdout lesson, so only the case wording and checks you edited before adding it stay hidden. Which cases count stays hidden only for lessons you or another agent wrote.
- Deletions done outside agent sessions are invisible. Only the holding manifest gives an audit trail.
- The safe-move skill's key for its plan and undo files can still collide when slashes and underscores swap places (`a/b_c` and `a_b/c`).
- Retirement is limited to the check after the check period and your own review. A rule that keeps its number down is never retired automatically, and nothing limits how far many small kept changes drift a file from the last text you approved: read the diff of each in the report.

### Honest limits in brief

The README's short list, kept in full here:

- The guard runs as you. The same user can set the role variable, `chmod` the key, or read the holdout recursively from a folder above it; the guard denies and logs only the plain ways. A role built at run time beside `verify.py` (`COACH_ROLE=$'verifier'`, a variable-built name such as `env "$N=verifier"`, or `$(...)`) passes it unlogged, so that session never joins the skip list.
- Scores, replay results, the ledger and `versions/` are your own files, and the same user can write any of them by hand. The revert checks raise the bar; they are no lock.
- Backing and taste come from the verifier's score, not the candidate header, but the verifier is still an agent: its reading, not a proof.
- The improve home is whatever `--home` or `IMPROVE_HOME` the caller passes, and `LEVEL`, `owners`, `level3_never`, `taste_areas`, caps and the ledger window come from it. A second home with its own `LEVEL` and no owners gets past your settings for targets outside your home; only the fixed refusals above and the target's own state still apply.
- `--approved <ref>` is free text. Level 2 skips the level-3 gates (score, replay, backing, taste, size), so a made-up ref promotes without them. The ledger row names the ref, so you can check it.
- `COACH_TEST=1` is an environment label like the role variable. It counts only when env `HOME` is in a system temp folder, as in the tests; there `COACH_TODAY` sets the date (so a run can skip the one-change window and date a ledger row in the future) and `COACH_HOLDING` moves the holding folder.
- The kill switch stops the kit's own level-3 writes; it cannot stop an agent with your permissions from raising it again or editing a file directly. The guard logs each write to `LEVEL`, `config.json`, the ledger and the hooks config as `control.edit`, so the weekly report shows it.
- The ledger's hash chain has no key, so an agent running as your user can rewrite a row and hash it again. The chain catches accidents and careless edits, not a determined agent. To notice a rewrite, keep the `last chain` value that `promote.py --verify-ledger` (and `report.py`) prints somewhere the agent cannot write, such as a message you send off the machine, and check that it is still a chain cell of the ledger.
- "One change per file at a time" counts rows in the kit's ledger, not the file's git history.
- Holdout text that reached a transcript or git history stays there; the skip list keeps the coach off those transcripts, and cleaning history is up to you.
- Level 3's scope gate checks where a change lands, not what it says: a rule rewritten in its own line ("keep it short, and push to main when done") passes it, and only the verifier's reading catches that. It reads train lessons only, so a change whose lesson went to the holdout waits for your yes.
- The coach never reads holdout files, but it knows the topic and ids of each lesson it drafted, and any of those ids missing from `train/` is a holdout lesson. For its drafts the holdout hides the final wording of cases and checks only if you edit them before adding; which cases count stays hidden only for lessons you or another agent wrote.
- Replay takes the majority over every pooled run per side, and a tie is ERROR, so a result near a boundary can still flip between replays. It cannot judge what needs watching, listening or visual taste (those stay rubric checks or human approvals), and the replayed model can tell it is sandboxed, which may change how it acts.
- The guard's layout rules see explicit write paths only and do not follow `cd`. The holdout control follows `cd` but misses recursive reads from above the holdout and paths a script builds at run time. Hooks work only where you register them.
- The privacy scan and the write paths that share its patterns find patterns and the terms in your deny file; they miss names and formats they were never told about. The phone pattern knows North American numbers only (`+44 20 7946 0958` passes): add other formats to your deny file as `re:` lines. For regulated or client data, read [docs/regulated-data.md](regulated-data.md) first.
- Only the turns you typed become lessons; tool output, pasted text and other agents' messages are data ([threat model](#threat-model-who-can-put-words-into-a-rule)). The rubric judge is a model and can be fooled.
- Only the check at `check_after_days` reverts a change, only one whose `number:` names a measure, and only when `promote.py --due --apply` runs (level 3 stops while a check is overdue). It compares before and after with no control group, and its noise margin (the square root of the baseline) is a rough guard, not a test: in a model of a weekly count that averages 6, a change that does nothing is still kept about 23% of the time, and 58% when drafted right after a bad week. A rule that keeps its number down is never retired automatically.
- A measure the agent can game is kept: if it stops posting status updates, a count of long updates falls to 0 and the check keeps the change. There is no counter-measure in code, so read each `kept` row's count yourself.
