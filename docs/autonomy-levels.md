# Autonomy levels

Each domain runs at its own level, set in one file. Raising a level lets the loop do more on its own; lowering it is the kill switch.

## Contents
- [The four levels](#the-four-levels)
- [Levels are per domain](#levels-are-per-domain)
- [The level-3 gates](#the-level-3-gates)
- [When level 3 is safe](#when-level-3-is-safe)
- [When to drop back](#when-to-drop-back)
- [Going up](#going-up)
- [How the loop works](#how-the-loop-works)

## The four levels

Levels 1 to 3 follow the framing of the video credited in [concepts.md](concepts.md#credit). This kit adds level 0.

| Level | Name | The coach | `promote.py` | You |
|---|---|---|---|---|
| 0 | off | Does nothing in the domain. | Refuses every promotion. `--revert` still works. | Undo anything you want by hand. |
| 1 | report only ("you suggest") | Reports misses, numbers and ideas in the weekly coach report. Writes no candidates. | Refuses `--level 3`. Allows `--level 2 --approved <ref>` for a change you wrote. | Write the change yourself, and run it through `promote.py` so it is versioned and on the ledger. |
| 2 | approve ("the AI suggests, you approve") | Drafts candidates; the verifier scores them. Each becomes an approval question. | Promotes only with `--approved <ref>`. | Say yes or no in the weekly coach report. |
| 3 | automatic ("it improves itself, behind gates") | Drafts and checks. | Promotes when every gate passes. If a level-3 gate fails, the candidate becomes an approval instead. | Read the digest: what went in and why, the numbers, and "Undo any of this week's changes?". |

Every promotion keeps the old version and writes a ledger row. After `check_after_days` (14 by default), `promote.py --due --apply` counts its number again and reverts it in code when the number did not move by at least the noise margin (the square root of the baseline, rounded up) or cannot be counted. While the ledger's hash chain is broken it keeps nothing: it reverts every due change and exits 2 until you restore the ledger. Level 3 refuses every promotion while a check is a day or more overdue, so a check that never runs stops the loop. At level 0 the coach does nothing in the domain, but `promote.py --revert` still works when you run it. A revert puts back only a version a promotion kept: the `.before` must match a ledger row that a promotion wrote (that row's stamp and the sha256 of the text before), so a `.before` that no promotion row names, or a revert's own, is refused at every level. For the answer key and the loop skills, the promotion's candidate and score must also sit beside the `.before` and match it. A revert is refused if the target changed since the promotion, if it would change a protected section or put back unsafe text, and, like every promotion, if the target is inside an improve home (except the answer key of the home it runs with). No promotion may add or remove a protected section, so that check does not block undoing a promotion on a file nobody touched since. The ledger, `versions/` and scores are files the same user can write, so these checks raise the bar; they are not a lock.

Level 3 never means "no checks", but the checks are not a lock. The coach is told not to read the holdout, write a score or edit the gates and the answer key. The guard denies and logs the plain ways to read the holdout. `promote.py` refuses a target inside any improve home it finds, the kit, an agent settings file or the guard log (it writes `answer-key/` of its own home, and only at level 2), and it takes the result, backing and taste only from the score file beside the candidate. Not reading the holdout is not the same as not knowing it: the coach knows the ids of every lesson it drafted, and those missing from `train/` are holdout lessons, so for those the holdout hides only the case wording and checks you changed before adding them ([what the holdout hides](protocol.md#adding-lessons-split-by-lesson)). The same user can bypass all of this: set the role variable, write a score file, chmod the key or edit a file by hand. The improve home, with its `LEVEL`, owners and never lists, is whichever one the caller names, and the backing and taste are attested by the verifier, which is still an agent: see [Honest limits](safety.md#honest-limits).

## Levels are per domain

`$IMPROVE_HOME/LEVEL` holds one line of `domain=level` pairs:

```
rules=2 skills=2 folders=2
```

- A missing file, or a configured domain left out, means 2. A fresh install asks first everywhere.
- A token that is not `domain=level` with no spaces, or a name that is not a configured domain, refuses every promotion until you fix it. A typo in the kill switch never falls back to "go".
- A domain written twice takes the lower value. Names ignore case.
- The domain of a target comes from its path, through `domains` in `config.json` (first match wins, else `default_domain`, which never goes past level 2). A candidate's own `domain:` line cannot change it; a mismatch is refused.
- Each improve home has its own `LEVEL`, so each machine can run at its own level.

Robin, for example, lets layout rules go in automatically, approves changes to skills and house rules, and keeps the blog voice at report only:

```
rules=2 skills=2 folders=3 blog=1
```

(`blog` is a domain Robin added in `config.json`; see [configuration.md](configuration.md#domains). `folders=3` works because the layout file has no `owners` entry and the key has replay cases whose `under_test` is `layout-rules`.)

## The level-3 gates

A level-3 promotion first passes [hard gates](protocol.md#hard-gates) 1 to 9 (control surface and owners, target and base hash, blocks, protected sections, unsafe text, caps, one change per period, domain, level). Then every one of these:

| Gate | Refuses when |
|---|---|
| domain level | the domain's level in `LEVEL` is not 3 |
| configured domain | no domain's `match` list names the target, so it only falls into `default_domain`: such a file is level 2 at most |
| new file or skill shape | the target is new or empty (any file, not only a `SKILL.md`: a new `CLAUDE.md` or `AGENTS.md` is loaded by every session below it), or any file's frontmatter (the `---` block: name, description, tools) changes |
| headings | any heading is removed or renamed |
| answer key | the target is in `answer-key/`: those files change only with your yes |
| never at level 3 | the target matches `level3_never` (by default the answer key and every file of the verifier, coach and builder skills; the three skills are added in code even when your list leaves them out), or the fixed lists in the code that config cannot change: the rules files a verifier session loads from your home (`~/.claude/CLAUDE.md`, `~/.claude/rules/`, `~/.codex/AGENTS.md`, `~/.gemini/GEMINI.md`), the project rules a verifier session loads where it runs (a `CLAUDE.md`, `AGENTS.md` or `GEMINI.md` in the folder that holds the improve home or above it), and every file they import with `@path`, since they steer the grader; the skills, subagents, commands and plugins a verifier session loads, since it may use one while it scores (any file under a personal skills folder such as `~/.claude/skills/`, `~/.agents/skills/`, `~/.cursor/skills/`, `~/.gemini/skills/` or `~/.copilot/skills/`, or a project's `.claude/skills/`, `.agents/skills/` or `.github/skills/` in the folder that holds the improve home, above it, or in your home; the full list is `VERIFIER_SKILLS` and `PROJECT_SKILLS` in `promote.py`); and files that run code or grant access (`*/.mcp.json`, `*/.git/*`, `*/.ssh/*`, `*/.claude/hooks/*` and shell startup files such as `.bashrc`, `.zshrc` and `.profile`) |
| ledger | the ledger's hash chain is broken (`promote.py --verify-ledger`), or a check is a day or more overdue (`promote.py --due --apply` has not run) |
| scope | the lesson the candidate names (`lesson:`) is not a train lesson (a holdout lesson counts as unknown, so `--check` tells nothing about it), its `target:` line names another file (a path compares in full, `new-post/SKILL.md` by its last parts, a bare `SKILL.md` never) or no rule or section (`house-rules.md (R1)`, `new-post/SKILL.md (## Steps)`), that rule or section does not stand exactly once in the file before and after, or a changed line falls outside it (a rule's list item or heading with its lines, or a section); the lines outside print one per line |
| size | changed lines (the larger of added and removed in a unified diff) are more than `max_changed_lines` (10 by default), or the added lines hold more than `max_added_chars` characters (2000 by default) |
| measure | `number:` does not start with the id of a complete row in `answer-key/measures.md` |
| score | no score file, a score not counted from per-case results (`verify.py score --results`, which writes `train_results`), or not all of: `result: PASS`, `failed: 0`, `holdout: yes`, `cases` above 0, live and candidate both out of all `cases`, the candidate passing every case |
| this draft | the `candidate_sha256` in the score differs from the sha256 the candidate has now ("the score is for another draft") |
| same key | the score's `key_sha256` is missing or is not the answer key's sha256 now ("the answer key changed since this score"): a lesson added, edited or removed after the score needs a new score |
| backing | the score has no `backing: explicit-once` or `explicit-repeated` from `verify.py score --backing`. The candidate's own `backing:` line does not count. |
| taste | the target matches `taste_areas` and the score has no `taste: mechanical` from `verify.py score --taste` |
| replay | in a domain with `"replay": true`: `replay_status` is not PASS, `replay_sha256` is not the candidate's sha256, `replay_candidate` has a total of 0 or is not every replayed case, `replay_runs` (every pooled run of this draft) is below 3 or below `replay.repeat`, or `replay_model` (the model that ran, as the run reported it) is not the non-empty `replay.model` from `config.json` |
| effect | no train case of the lesson the candidate names goes from F on the live text to P on the candidate in `train_results` (live 2/2 against candidate 2/2 shows no effect), or, when this draft was replayed (`replay_sha256` matches), no case of that lesson fails on most live runs and passes on most candidate runs in `replay_per_case`. No regression is not enough at level 3: the change must show an effect on its own lesson |

A failed level-3 gate does not throw the idea away. The coach puts it in the weekly coach report as an approval question, and you decide. A failed hard gate (1 to 9) is a refusal at every level.

Check a candidate against all of them without writing anything:

```sh
python3 "$COACH_KIT/scripts/promote.py" --check --level 3 <candidate> <target>
```

## When level 3 is safe

Turn a domain to 3 only when every box is ticked for that domain, on that machine.

- [ ] **Enough cases in train and holdout.** `answer_key.py stats` shows cases on both sides. The score refuses an empty split, but a handful of cases is not enough. A rule of thumb: at least 10 lessons, so the holdout holds about 3.
- [ ] **Replay cases for the lessons.** The targets you expect changes to have cases whose `under_test` names them. Without them every replay is NONE, and NONE is an approval. `verify.py validate` reports no problems.
- [ ] **A replay model equal to real sessions.** `replay.model` in `config.json` is the full id of the model your real sessions use, not an alias such as `haiku`. A replay on a cheaper model never counts.
- [ ] **Repeated replays.** Level 3 needs at least 3 pooled runs per side whatever `replay.repeat` says, and a rerun adds to the pool instead of replacing it, so one lucky run cannot pass a case. The coach's dry runs (`replay.py --cases`) go to a pool of their own and never count. Raise `replay.repeat` for a noisy case.
- [ ] **Caps.** Every rules file that loads in every session has a `caps` entry, so a new rule has to replace an old one.
- [ ] **Protected sections.** Your "Never", safety, privacy and secrets headings match `protected_headings`. Check by running `--check` on a candidate that touches one: it must be refused.
- [ ] **Explicit backing.** The candidates you expect come from corrections you stated, and the verifier scores them `--backing explicit-once` or `explicit-repeated`. Inferred rules and creative taste stay approvals.
- [ ] **The measurement exists.** Each number has a row in `answer-key/measures.md` whose command prints a count only, has been checked once against a place you know is bad, and has a baseline. Without one, `promote.py` refuses level 3 and the later check cannot revert anything.
- [ ] **The holdout is hidden.** The guard hook is registered on this machine, the holdout was never in version control, and the coach uses `skip-sessions.txt`. Some lessons are ones you wrote or rewrote yourself, and you edited the coach's drafts before adding them.
- [ ] **One improve home.** Every session on this machine uses the same `IMPROVE_HOME`. `promote.py` refuses a target inside any improve home, but a second home has its own `LEVEL`, owners and never lists for targets outside it.
- [ ] **Owners and locks.** Files other agents own are in `owners`; the answer key is in `read_only`.
- [ ] **The rule loads.** A fresh session shows the target's text is actually loaded. A rule that loads nowhere is still a draft.
- [ ] **You read the digest.** Level 3 reports every change. If nobody reads it, nobody notices a bad one. Its numbers block comes from `scripts/report.py`, which counts from the ledger, `versions/` and the logs, not from the coach. Now and then run `python3 "$COACH_KIT/scripts/report.py" --home "$IMPROVE_HOME" --since 7d` yourself and compare it with the report: the oversight comes from you being able to check, not from the coach pasting it.

## When to drop back

| Sign | Drop to |
|---|---|
| The later check reverted two changes in a row in this domain | 2, until you know why |
| A replay result flips between runs for the same draft | 2, until the case is fixed |
| You switched the model your real sessions use | 2, until `replay.model` is updated and replays re-run |
| A new machine, or hooks not registered here | 2 on that machine |
| The holdout may have leaked (a `holdout.deny` row you can't explain, the coach quoted a case, a session read it outside `verify.py`) | 2, then add fresh holdout lessons |
| The answer key was reset or rebuilt | 2 |
| A change surprised you | 2 or lower now, ask questions after |
| You stopped reading the digest | 2 (approvals wait; nothing changes on its own) |
| You want nothing to change at all for a while | 0 |

To drop back, edit `LEVEL`, or tell your agent "put skills back to level 2". It takes effect on the next `promote.py` call. Nothing already promoted is undone; use the ledger and `promote.py --revert` for that.

## Going up

- Raise one domain at a time, and watch two weekly coach reports before the next.
- Start where checks are deterministic (language, length, file placement), not where taste decides.
- Keep creative areas in `taste_areas`. A mechanical rule there needs the verifier to score it `--taste mechanical`; anything else stays an approval.
- The guard hooks follow the same idea: each layout rule starts log-only. Add it to `block_rules` (see [configuration.md](configuration.md#hooks-config)) only after two weeks with no false hits.

## How the loop works

| Piece | What it does | Where it lives |
|---|---|---|
| Generator | The agent doing your work, plus a builder role that hands it work with a full spec. | your agent, `skills/loop-builder` |
| Verifier | An independent checker that scores work and proposed changes on the answer key. About 30% of the key is a holdout only the verifier reads. | `skills/loop-verifier`, `scripts/verify.py`, `scripts/answer_key.py`, `scripts/replay.py` |
| Coach | Reads the misses and writes ONE candidate per target file as FIND and REPLACE blocks. It never edits a live file. | `skills/loop-coach` |
| Autonomy levels | One number per domain: 0 off, 1 report only, 2 you approve, 3 automatic through hard gates. Lowering a number is the kill switch. | `$IMPROVE_HOME/LEVEL`, `scripts/promote.py` |

`LEVEL` is one line such as `rules=2 skills=2 folders=2`; a missing file or domain means 2, and a token that is not `<domain>=<0 to 3>` for a known domain makes `promote.py` refuse every promotion until you fix it. In the default `config.json` (first match wins), every `SKILL.md` is `skills`, `layout-rules.md` and `.claude/rules/layout.md` are `folders`, and `AGENTS.md`, `CLAUDE.md` and `house-rules.md` are `rules`, so `rules=0` stops changes to all three. A file no `match` list names falls to `default_domain` (`rules`) and always needs your yes. All three domains have `replay: true`, so level 3 also needs a replay PASS.

Of the kit's parts, only `promote.py` writes live files; the coach is told never to. Each promotion keeps the old text in `versions/` and appends a ledger row (date, kind, by, target, change, measure, baseline, result, chain). The ledger only grows, and each row's chain cell hashes it with the row above, so `promote.py --verify-ledger` shows an edited or dropped row. Writing runs take one lock in the improve home, so two at once never lose a row. A revert puts back only a version a promotion kept (for the answer key and the loop's own skills, its candidate and score must match too), refuses unsafe text, and never needs to touch a protected section, since no promotion may change one. It never deletes: a file the promotion created moves to the holding folder (`holding`, default `~/.local/share/coach-loop/holding`) with a `MANIFEST.tsv` row.

Level 3 needs a measure. Write one row per measure in `$IMPROVE_HOME/answer-key/measures.md` (an id, what it counts, a command that prints the count, a direction, a baseline), and start a candidate's `number:` with that id (`number: M01 status updates over 120 words`). The file and its folder are read-only: unlock, edit and lock again with the two `chmod` lines at the top of the file ([templates/measures.md](../templates/measures.md)). `promote.py` runs the measure's command when it promotes and records that count as the baseline (the candidate never sets it). `promote.py --due` lists the changes whose check date has come (on a broken chain, from the version notes, with a warning and exit 1); `promote.py --due --apply` counts each again, keeps it when the number moved its way by at least the noise margin (the square root of the baseline, rounded up: 9 must fall to 6) and reverts it otherwise, a tie included, and when it cannot count. While the ledger's hash chain is broken it keeps nothing: it reverts every due change and exits 2. A change waiting for its check blocks the next change to that file, and level 3 stops while any check is overdue.

`verify.py replay` runs your agent headless on each replay case, with the live text and with the candidate, `replay.repeat` times a side (3 by default). A rerun adds to the pool of earlier runs with the same draft (the text it makes) and setup, and the majority over every pooled run decides; once a draft's replay ended FAIL it stays FAIL, so a rerun never turns a FAIL into a PASS. Set `replay.model` to the full model id your sessions use; while it is empty, no replay counts for level 3, and an alias such as `haiku` never matches. The `claude` adapter runs with its own `CLAUDE_CONFIG_DIR`, so a login saved with `/login` may not carry over: put the login in the environment (`ANTHROPIC_API_KEY`, `CLAUDE_CODE_OAUTH_TOKEN` from `claude setup-token`, or Bedrock or Vertex settings) and name any other login variable in `replay.pass_env`. Other agents use the `command` adapter. To debug, `scripts/replay.py --cases <train case.md> --keep <candidate>` keeps the run folder; it holds case text, so remove it when you are done.
