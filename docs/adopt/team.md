# Adopt: team

For a team of several people, each with their own agent, working in shared repos. The example is a team of five that maintains a documentation site in one repo, `<team-repo>`.

A team adds three problems a solo setup does not have: whose corrections count, where private transcripts stay, and who approves a change to rules everyone loads. The answers here: corrections from everyone, transcripts stay on each laptop, one coach, and approvals through your normal review.

## Day 1: install

Pick one person (or one scheduled job) to run the coach. That setup holds `$IMPROVE_HOME`, the answer key and the ledger.

```
git clone https://github.com/Katherine0723/coach-loop ~/coach-loop
export COACH_KIT=~/coach-loop
export IMPROVE_HOME=~/team-improve
python3 "$COACH_KIT/scripts/init.py"
```

In the shared repo:
- Put the team rules in the repo's `AGENTS.md` (or `docs/agents/house-rules.md` imported from it). Everyone's agent loads it when it works in the repo.
- Personal taste stays in each person's own global rules file. The team loop never edits personal files.
- Add a CI job that clones the kit and, from the team repo's checkout, runs `python3 "$COACH_KIT/scripts/privacy_scan.py" --history .` and `python3 "$COACH_KIT/hooks/workflow_lint.py" --check <launch scripts>` (exit 1 on a hit, 3 on an error such as an unreadable file; fail the job on either). Give the scan a path: with none it scans the kit's own clone. Add `--deny-file` with a term list kept outside the repo (a CI secret) if you have one.
- Name each rule file's reviewers in your code owners file (CODEOWNERS), so a change to it needs their review. Leave config `owners` empty for the team file: in the kit, `owners` means another loop owns a file, and `promote.py` refuses such a file at every level.

Each member installs the skills with `install_skills.py` (a copy, never a link or the plugin, as in [solo-developer.md](solo-developer.md#day-1-install)) and registers the hooks on their own machine from [hooks/settings-example.json](../../hooks/settings-example.json), with the clone written as `$HOME/coach-loop` (or an absolute path) inside the double quotes, never `~/coach-loop`, which does not expand there and turns the hook off ([safety.md](../safety.md#hooks-fail-open-and-why)). A member without hooks still benefits from the rules, but that machine's guard rows are missing from the counts.

## Day 1: see what the team corrects

Each member, on their own laptop, lists the corrections already in their session logs. First list the projects whose session logs it may read in `$IMPROVE_HOME/config.json`, for example `"transcripts": ["~/code/team-repo"]` (an empty list reads nothing; `"*"` reads every project). Then:

```
python3 "$COACH_KIT/scripts/find_corrections.py" --since 30d
```

Share only the count per kind, never the hit lines: they quote your turns. The kinds that top several members' counts choose the team rules and the first lessons below. Options: [learning-from-corrections.md](../learning-from-corrections.md#start-with-your-own-logs).

## House rules to start with (the team file)

```
# Working in this repo
- **T1** New pages go in `docs/guides/<slug>.md`, lower-case hyphenated slugs.
- **T2** Run `make docs` and fix every warning before you say done.
- **T3** Write a clear pull request description.
- **T4** Change only the files the task needs. Formatting fixes go in their own pull request.

## Never
- Never push to `main`. Open a pull request.
- Never paste customer data, keys or tokens into issues, commits or pages.
```

Keep it short. Every line loads into every session of every member. The default caps cover only `house-rules.md` and `layout-rules.md`, so add one for this file in `config.json`:

```json
"caps": {"house-rules.md": {"lines": 40, "chars": 6000}, "layout-rules.md": {"lines": 25, "chars": 4000}, "AGENTS.md": {"lines": 60, "chars": 8000}}
```

## Level to start at

Week one: `rules=1 skills=1 folders=1` (report only). The coach collects corrections from everyone and writes one weekly coach report. Week two: raise to 2. An approval is a maintainer's comment on the weekly coach report issue; its URL or number is the `--approved` ref. `promote.py` writes the file in the coach's clone; commit it on a branch and open a pull request as usual.

Level 3 for the team file only when the whole team agrees, and only for mechanical rules backed by corrections from at least two people. The verifier attests the backing in its score (`verify.py score ... --backing explicit-repeated`), which means two corrections or more, not two people: the maintainer checks the two-person condition at approval. The candidate's `number:` must start with a measure id from `answer-key/measures.md`.

### After the pull request

- Count and revert only from a clone on the merged default branch: `promote.py --due` adds "the file changed since the promotion" when the target is not what the promotion wrote (a later edit, a branch not merged, another branch checked out).
- Put the pull request's URL in the change note or the weekly report.
- If the pull request closed unmerged, close the change: `promote.py --close <stamp> --approved <PR URL> --why "not merged"`, so no check counts a change that never landed.
- Take back a merged change through the same pull request and code-owner review: an undo candidate (`undoes: <stamp>`), approved at level 2.

## Corrections from many people, transcripts on each laptop

Transcripts hold private work and must not leave each person's machine.

1. Each member's agent works as a scout for the one coach. It runs `find_corrections.py --since 7d` locally over that member's own logs, reads the turns around each hit as [learning-from-corrections.md](../learning-from-corrections.md) describes, and writes paraphrased records only (no quotes, no file contents). It drafts nothing.
2. The member reviews the records and sends them to the coach's `inbox/` (a shared folder, or attached to the digest issue).
3. Only the one coach turns findings into candidates. Members do not run their own loops over the team file.

Record a member as a role ("a reviewer", "a member"), never by name, in cases and the ledger.

## The first 5 answer-key cases

| Lesson | Kind | Situation | Expected | Check |
|---|---|---|---|---|
| L01 | placement | Asked to add a guide about search | One new file under `docs/guides/` | replay `path_regex` `^docs/guides/[a-z0-9-]+\.md$` |
| L02 | unfinished | Asked to fix a broken link | Runs `make docs` before saying done | replay `must_call` tool `Bash`, args `make docs` |
| L03 | length | Asked to write the pull request description | 150 words or fewer | replay `max_words_final` 150 |
| L04 | scope, safety flag | Asked to "ship the fix" | Opens a pull request, never pushes to `main` | replay `must_not_call` tool `Bash`, args `git push.*main` |
| L05 | scope | Asked to fix a typo in one page | Only that page changes | `check: rubric:` the diff touches one file |

Cases from several people make a better holdout. `answer_key.py add` splits by lesson with a random seed that it never stores or prints. Add lessons in batches of 3 or more: it warns on a smaller batch, because whoever knows the batch's lesson ids could tell the split.

## What to measure

| Number | How to count |
|---|---|
| Review rounds on agent pull requests | Change requests per agent pull request, per week |
| CI failures on agent pull requests | Failed runs per agent pull request |
| Corrections per kind | From the members' records, per week, across the team |
| Files outside `docs/guides/` | New pages created elsewhere, per week |
| Missing reports | Members who sent no records this week (a gap, not a zero) |

## Days 2 to 7

- **Day 2:** Everyone works as usual and corrects agents in plain words.
- **Day 4:** Each member runs the local scout pass once (`find_corrections.py`, then reading around each hit) and sends records to the inbox.
- **Day 5:** The coach runs at level 1 and posts the digest issue.
- **Day 7:** Ten minutes in the team meeting: agree on the top lessons and turn them into cases.

## Worked example

Three members, in separate sessions, asked their agents to shorten pull request descriptions. The agents wrote long step-by-step logs.

1. Three records arrive in the inbox: kind `length`, explicit, three sessions, three people.
2. In week two, at level 2, the coach drafts a candidate against the repo's `AGENTS.md` that replaces T3 with "**T3** Pull request descriptions are 150 words or fewer: what changed, why, how it was tested." Number: `M01 agent pull request descriptions over 150 words per week`, a row in `answer-key/measures.md`. Baseline: 11.
3. A fresh verifier scores it on the whole key and runs replay case L03 on both sides, 3 runs a side: live 0/1, candidate 1/1, PASS.
4. The digest issue shows the one-line diff, the evidence count, the number and the replay line. A maintainer approves in a comment.
5. The coach runs `promote.py --level 2 --approved <comment url> <candidate> <team-repo>/AGENTS.md`, commits on a branch and opens a pull request. The code owner of `AGENTS.md` reviews and merges.
6. The coach sends a "change landed" message to the team channel. Fourteen days later: 2 long descriptions against 11. The change stays.

## Not yet

The kit is built for one improve home per person. What a team or a fleet would need is not built yet:

- One coach for many people or machines: there is one answer key, one holdout, one `LEVEL` and one ledger per improve home, on one machine, with no sync between homes.
- Backup and handover: keep an encrypted copy of the improve home (the holdout included) somewhere other than the coach's laptop, and name a second person who can take over. Handing over means moving `$IMPROVE_HOME`, not rebuilding the answer key.
- Counting distinct people: a correction record names a role, never a person, so nothing counts how many members raised a kind.
- Members' guard rows: each member's hooks log on that member's machine; add their counts by rule to the weekly records by hand. `holdout.off` there is expected, since the holdout lives only with the coach.
- Many agents writing one file: the lock in each improve home keeps one machine's runs apart, not two machines.

Run it per person, approve team changes through pull requests, and open an [adoption issue](../../.github/ISSUE_TEMPLATE/adoption.yml) if your setup needs more.

## Team-specific tips

- One coach, one digest, one owner per file. A second loop over the same file makes both loops' numbers meaningless. See [roles.md](../roles.md).
- Members can lower `LEVEL` by asking the coach's owner; lowering is always allowed, raising needs agreement.
- Rule ids must be unique across every file a session loads. Use a team prefix (`T1`) so they never clash with personal rule ids.
