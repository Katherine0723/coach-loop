# Configuration

Three things configure the kit: `config.json` and `LEVEL` in the improve home, and environment variables. The hooks read one more JSON file of their own.

## Contents
- [Install routes](#install-routes)
  - [Upgrading](#upgrading)
- [Files at a glance](#files-at-a-glance)
- [config.json](#configjson)
  - [All keys](#all-keys)
  - [Patterns](#patterns)
  - [domains](#domains)
  - [caps and size](#caps-and-size)
  - [owners](#owners)
  - [Protection: protected_headings, level3_never, taste_areas, read_only](#protection-protected_headings-level3_never-taste_areas-read_only)
  - [Paths: holding, guard_log, role_env](#paths-holding-guard_log-role_env)
  - [replay](#replay)
- [The LEVEL file](#the-level-file)
- [measures.md](#measuresmd)
- [Environment variables](#environment-variables)
- [Hooks config](#hooks-config)

## Install routes

Install the skill folders (`loop-coach`, `loop-verifier`, and if you want them `loop-builder` and `safe-move`) with `python3 "$COACH_KIT/scripts/install_skills.py" --to <folder>`. A project's own skills folder (such as `<project>/.claude/skills/`) keeps them to that project; a personal one loads them in every session:

| Agent | Personal skills folder |
|---|---|
| Claude Code | `~/.claude/skills/` |
| Codex | `~/.agents/skills/` |
| Cursor | `~/.cursor/skills/` (it reads `~/.claude/skills/` too) |
| Gemini CLI, GitHub Copilot | `~/.gemini/skills/` or `~/.copilot/skills/`, or `~/.agents/skills/` for either |

The Claude Code plugin (`/plugin marketplace add Katherine0723/coach-loop`, then `/plugin install coach-loop@coach-loop`) and `gh skill install Katherine0723/coach-loop loop-coach` (once per skill; gh 2.90.0 or later, in preview) fit only if you never promote into the installed skills, because an update replaces them and the lessons with them. The skills call the scripts in your clone through `$COACH_KIT`, so keep the clone and both exports.

### Upgrading

`git pull` updates the scripts; the installed skills stay as they were. Run `install_skills.py --to <folder>` again. For each skill this kit installed, it holds the old folder in the holding folder, copies the new one, and puts the old `## Lessons` section back, so every lesson promoted into it stays. It skips a folder that is not this kit's copy (your own `safe-move`, say), a copy changed outside `## Lessons` since it was installed (merge that by hand), and a skill whose last change still waits for its 14-day check (upgrade it after the check). A copy made with a plain `cp -R` before this tool existed upgrades with `--adopt`. A plain `cp -R` of the kit's skills over your installed ones loses their lessons. Read [CHANGELOG.md](../CHANGELOG.md) for what changed; a change to `config.json` keys or the ledger format says so there.

## Files at a glance

| File | Where | Created by |
|---|---|---|
| `config.json` | `$IMPROVE_HOME/config.json` | `init.py`, copied from [`templates/config.json`](../templates/config.json). Then yours to edit. |
| `LEVEL` | `$IMPROVE_HOME/LEVEL` | `init.py`, copied from [`templates/LEVEL`](../templates/LEVEL) (every domain at 2). |
| `measures.md` | `$IMPROVE_HOME/answer-key/measures.md` | `init.py`, copied from [`templates/measures.md`](../templates/measures.md). You add the rows. |
| `correction-phrases.tsv` | `$IMPROVE_HOME/correction-phrases.tsv` | `init.py`, copied from [`templates/correction-phrases.tsv`](../templates/correction-phrases.tsv). `find_corrections.py` looks for these phrases, one `kind<TAB>phrase` per line (a home without one uses the kit's copy): add your own, in any language. |
| hooks config | any JSON file, named by `COACH_HOOKS_CONFIG` | you, only if you register the hooks |
| `skip-sessions.txt` | `$IMPROVE_HOME/skip-sessions.txt` | `init.py`; `verify.py` adds each session that saw holdout text. Add `project:<glob>` lines yourself to keep a whole project's logs out of `find_corrections.py` (a client's, say). |
| `ignore-prefixes.txt` | `$IMPROVE_HOME/ignore-prefixes.txt` | you, optional: one prefix per line (case ignored). `find_corrections.py` treats a turn that starts with one as an agent's, never a correction: your scheduler's prompts, for example. |
| `coach-state.json` | `$IMPROVE_HOME/coach-state.json` | the coach skill, on its first run: read positions and counts per kind |
| `task-log.tsv` | `$IMPROVE_HOME/task-log.tsv` | the builder skill, one row per task (optional) |
| `inbox/lessons/` | `$IMPROVE_HOME/inbox/lessons/` | the coach skill: lesson drafts you add with `answer_key.py add` |
| `verifier-log.tsv` | `$IMPROVE_HOME/verifier-log.tsv` | `verify.py`, one row per `holdout-read`, `holdout-edit` and `holdout-revert` (time, use, approval ref, result), mode 600, never a file name or text |

`LEVEL`, `config.json` and `ledger.md` must be regular files inside the home. Do not replace one with a link to a file kept elsewhere: `promote.py` refuses any target reached through a link inside the home, so the linked file is never written, and the home's other refusals ([safety.md](safety.md#separation-of-duties)) still hold.

## config.json

Every key is optional. Defaults live in `scripts/_common.py`, and the values on this page are those defaults; if the two ever disagree, the code wins. Print the merged config of a home with `python3 "$COACH_KIT/scripts/_common.py" --home "$IMPROVE_HOME"`.

- **An unknown key is an error**, so a typo stops the scripts (`config.json: unknown key 'cap'`, exit 2) instead of being ignored. A bad value stops them the same way.
- **A missing `config.json` in an initialized home is an error** (`config.json: missing in an initialized improve home; ...`), and so is a link to a file that does not exist. Your owners, caps and never lists must not quietly stop applying. Run `init.py` again to restore the default, then re-apply your changes.
- A top-level key you set **replaces** its default as a whole. A `domains` list you write is the whole list, so copy the default entries you want to keep.
- Keys inside `replay` are merged one by one, so `{"replay": {"model": "..."}}` keeps every other replay default.

The default file, written compactly:

```json
{
  "domains": [
    {"name": "skills",  "match": ["*/SKILL.md"], "replay": true},
    {"name": "folders", "match": ["*/layout-rules.md", "*/.claude/rules/layout.md"], "replay": true},
    {"name": "rules",   "match": ["*/AGENTS.md", "*/CLAUDE.md", "*/house-rules.md"], "replay": true}
  ],
  "default_domain": "rules",
  "caps": {"house-rules.md": {"lines": 40, "chars": 6000}, "layout-rules.md": {"lines": 25, "chars": 4000}},
  "max_changed_lines": 10,
  "max_added_chars": 2000,
  "one_change_per_days": 7,
  "check_after_days": 14,
  "protected_headings": "(?i)^#+ .*(never|guardrail|safety|privacy|secret|security)",
  "owners": [],
  "level3_never": ["{home}/answer-key/*", "*/skills/loop-verifier/*", "*/skills/loop-coach/*",
                   "*/skills/loop-builder/*"],
  "taste_areas": [],
  "read_only": ["{home}/answer-key"],
  "path_fix_approval": "",
  "deny_file": "",
  "transcripts": [],
  "holding": "~/.local/share/coach-loop/holding",
  "role_env": "COACH_ROLE",
  "guard_log": "~/.cache/coach-guard.tsv",
  "replay": {"agent": "claude", "model": "", "command": [], "max_cases": 6, "timeout": 600,
             "max_turns": 25, "jobs": 2, "repeat": 3, "pass_env": []}
}
```

### All keys

| Key | Type | Default | What it does |
|---|---|---|---|
| `domains` | list of objects | `skills`, `folders`, `rules`, all with replay on | Sorts targets into domains by path. First match wins. |
| `default_domain` | string | `"rules"` | The domain of a target that matches no entry. Such a target is level 2 at most, whatever `LEVEL` says. If the name is not listed in `domains`, it needs a replay (fail closed). |
| `caps` | object | `house-rules.md` 40 lines, 6000 chars; `layout-rules.md` 25 lines, 4000 chars | Size caps by target file name (hard gate 6). |
| `max_changed_lines` | integer | `10` | Largest level-3 change: the larger of added and removed lines in a unified diff. |
| `max_added_chars` | integer | `2000` | Largest level-3 addition: the characters on the added lines of the diff, so a few very long lines cannot slip past the line cap. |
| `one_change_per_days` | integer | `7` | Hard gate 7: after a change to a target, the next one waits this many days. Before that, a change still waiting for its check blocks the next one whatever this says. A reverted or undone change, and revert, check, close and undo rows, do not count. Answer-key targets are exempt. |
| `check_after_days` | integer | `14` | Days until the ledger's `pending (check <date>)`, when `promote.py --due --apply` counts the measure again and keeps or reverts the change. |
| `protected_headings` | regex | see the default file | Headings whose sections must stay unchanged (hard gate 4). |
| `owners` | list of objects | `[]` | Targets another agent owns. Refused at every level. |
| `level3_never` | list of patterns | the answer key, the verifier, coach and builder skills | Targets that never go in at level 3. |
| `taste_areas` | list of patterns | `[]` | Creative areas. Level 3 only when the verifier scores the change `--taste mechanical`. |
| `read_only` | list of paths | `["{home}/answer-key"]` | Paths `init.py` locks (removes write bits) when it creates the home, and `promote.py` and `answer_key.py` lock again after each write. |
| `path_fix_approval` | string | `""` (none) | Your standing yes for path-only fixes in answer-key cases after a folder move: the reference of the place you gave it (an issue, a message). `promote.py --level 2 --approved <this ref>` takes only a train or holdout case file and only a change `_common.path_only` reads as paths, and `verify.py holdout-edit` refuses `--content` with it. Anything else needs its own yes. Empty turns it off. |
| `deny_file` | path | `""` (none) | Your own private word list, in the format of `privacy_scan.py --deny-file` (one entry per line: a word or phrase, `=Word` for case-sensitive, `re:<regex>`). `promote.py` (gate 5 and its revert) and `answer_key.py add` refuse text that holds an entry, as they refuse the built-in patterns. It must sit outside the improve home, which the coach reads; one that cannot be read refuses every write. |
| `transcripts` | list of folders | `[]` (none) | The projects whose session logs `find_corrections.py` and the coach read: folders such as `"~/agents"` or `"~/code/*"` (a glob), each with every folder below it, or `"*"` for all. A log counts for the folder its session started in (the first `cwd` it names, else its Claude Code project folder name, which admits it only when it spells a listed folder exactly, not a folder below it, and never through a glob entry: only a glob-free folder or `"*"` admits a log that names no working folder). Empty reads nothing: `find_corrections.py` exits 1 and says how to set it. It is an allow list: a folder you list exactly admits nothing new, so a project you start later stays unread until you add it, but a glob (or `"*"`) admits every new project it matches, so list exact folders for client work; and it lives here because the coach never writes `config.json`. `project:<glob>` lines in `skip-sessions.txt` still skip within it. |
| `holding` | path | `"~/.local/share/coach-loop/holding"` | Where reverted created files are moved, with a `MANIFEST.tsv` row. `holding.py due` counts its due rows for the weekly purge question. |
| `role_env` | string | `"COACH_ROLE"` | Name of the variable `verify.py` checks for `verifier`. |
| `guard_log` | path | `"~/.cache/coach-guard.tsv"` | The hooks' TSV log. `verify.py` reads its `holdout.read` rows to fill `skip-sessions.txt`. |
| `replay` | object | see [replay](#replay) | The replay runner. |

Some numbers and lists are fixed in code, not config: how long a file `promote.py --revert` holds waits before it may be purged (30 days), the never-level-3 list of files that run code or grant access (see [Protection](#protection-protected_headings-level3_never-taste_areas-read_only)), `replay.repeat` and `max_turns` at most 25, and a judge call's timeout (300 seconds at most). The 7-day wait for rebuildable files you hold is a convention in the safe-move skill and [safety.md](safety.md#never-delete-the-holding-area), not code. Two more limits live in the coach skill's text (`skills/loop-coach/SKILL.md`), not in code or config: the draft limits (10 drafts per target in one run, and the coach gives up after 2 drafts running that score no better) and at most 3 approval questions per digest.

### Patterns

Every pattern (`domains[].match`, `owners[].match`, `level3_never`, `taste_areas`, `read_only`) is an `fnmatch` pattern on the target's **absolute real path**, after symlinks are resolved (on macOS, a `/System/Volumes/Data/...` spelling counts as the same path without that prefix, and a `/.vol/...` spelling is refused at every level, because it names a file by inode and no pattern can see which file that is).

- A pattern must start with `/`, `~`, `{home}` or `*`. Anything else is an error, because a relative pattern would match nothing. `holding` and `guard_log` must start with `/`, `~` or `{home}`.
- `*` also matches `/`, so `*/SKILL.md` matches a `SKILL.md` at any depth.
- `{home}` expands to the improve home's real path. `~` means env `HOME` in every script and hook, the same rule everywhere. `promote.py`, whose gates match `~` patterns, refuses to run when `HOME` is not your login home (the user database's), so a sandbox, cron job or caller that changes `HOME` cannot move your patterns or the ledger window. Only test mode (`COACH_TEST=1` with a temp `HOME`) lifts that.
- An `owners`, `level3_never`, `taste_areas` or `read_only` pattern also matches everything below it, so a folder pattern covers the files in it. A `domains[].match` pattern matches the path itself only: to put a folder's files in a domain, end the pattern with `/*`.
- Matching ignores case and Unicode normalization. That only ever matches more, which is the safe side on file systems that ignore case.

| Pattern | Matches |
|---|---|
| `*/SKILL.md` | every skill file, anywhere |
| `~/agents/house-rules.md` | that one file |
| `*/trail-notes/style/*` | everything under any `trail-notes/style/` folder |
| `{home}/answer-key/*` | the answer key of this improve home |

### domains

Each entry has:

| Field | Type | Meaning |
|---|---|---|
| `name` | string | The domain name used in `LEVEL`. |
| `match` | list of patterns | Targets in this domain. |
| `replay` | boolean, default `false` | A level-3 promotion here needs a replay PASS on the pinned model. |

By default every `SKILL.md` is `skills`, the layout files are `folders`, and `AGENTS.md`, `CLAUDE.md` and `house-rules.md` are `rules`. Any other target falls to `default_domain`, which is also `rules`. All three need a replay for level 3. So `rules=0` in `LEVEL` stops changes to every rules file, `AGENTS.md` included.

Robin adds a `blog` domain for the style notes of trail-notes, and lists it as a taste area. The list replaces the default, so it repeats the three default entries:

```json
{
  "domains": [
    {"name": "skills",  "match": ["*/SKILL.md"], "replay": true},
    {"name": "folders", "match": ["*/layout-rules.md", "*/.claude/rules/layout.md"], "replay": true},
    {"name": "rules",   "match": ["*/AGENTS.md", "*/CLAUDE.md", "*/house-rules.md"], "replay": true},
    {"name": "blog",    "match": ["*/trail-notes/style/*"]}
  ],
  "taste_areas": ["*/trail-notes/style/*"]
}
```

Then `LEVEL` gets `blog=1`. A configured domain you leave out of `LEVEL` runs at 2.

### caps and size

`caps` maps a target's file name (case ignored) to `{"lines": N, "chars": N}`. A promotion that would push the file past either cap is refused at every level, so a new rule has to replace an old one. Cap every rules file that loads in every session: each line costs context in every session.

```json
"caps": {
  "house-rules.md": {"lines": 40, "chars": 6000},
  "layout-rules.md": {"lines": 25, "chars": 4000},
  "AGENTS.md": {"lines": 80, "chars": 10000}
}
```

`max_changed_lines` and `max_added_chars` cap level-3 changes only. Larger changes become approvals.

### owners

Each entry has `match` (a pattern), `owner` (a role) and, optionally, `how` (what to do instead). A matching target is refused at every level, reverts included, with the file's name:

```
promote: layout-rules.md belongs to the files agent; send it a 'layout proposal' message
```

The default is `[]`. Add an entry when another agent owns a file, so two loops never edit it. The owner then applies the change from its own improve home, whose config has no such entry, or by hand:

```json
"owners": [
  {"match": "*/layout-rules.md", "owner": "the files agent", "how": "send it a 'layout proposal' message"},
  {"match": "*/trail-notes/notes-index.md", "owner": "the knowledge agent", "how": "add a note to its inbox"}
]
```

### Protection: protected_headings, level3_never, taste_areas, read_only

| Key | Effect | When to add to it |
|---|---|---|
| `protected_headings` | A Python regex matched against heading lines. The section under a matching heading must stay unchanged, at every level. Answer-key files are exempt. | You keep hard rules under a heading the default misses, such as `## Do not`. |
| `level3_never` | Matching targets are refused at level 3 and become approvals. Answer-key files and the verifier, coach and builder skills are refused at level 3 whatever this list says. | Files that grade or gate the loop, or anything you always want to see first. |
| `taste_areas` | Matching targets reach level 3 only when the verifier's score says `taste: mechanical`. The candidate's own header does not count. | Style, tone, wording: anything a deterministic check cannot judge. |
| `read_only` | Write bits are removed by `init.py`, and again after each promotion and each `answer_key.py add`. Lock folders, not only files: a read-only file in a writable folder can still be replaced. | Grader files and the answer key. |

Some targets are refused at every level whatever the config says: anything inside the improve home except `answer-key/` (LEVEL, config, ledger, candidates, scores, versions), anything inside the kit's own clone, agent settings files (`*/.claude/settings*.json`, `*/.claude.json`, `*/.codex/config.toml`, `*/.gemini/settings.json`), the hooks config (`COACH_HOOKS_CONFIG`) and the guard log. Change those by hand.

A fixed list in `promote.py` (`VERIFIER_RULES`) keeps the rules files a verifier session loads from your home out of level 3: `~/.claude/CLAUDE.md`, `~/.claude/rules/*`, `~/.codex/AGENTS.md`, `~/.gemini/GEMINI.md`, and every file one of them imports with `@path` (up to 5 hops). A second list (`PROJECT_RULES`) adds the project rules a verifier session loads where it runs: `CLAUDE.md`, `CLAUDE.local.md`, `.claude/CLAUDE.md`, `.claude/rules/`, `AGENTS.md`, `AGENTS.override.md` and `GEMINI.md` in the folder that holds the improve home, in every folder above it, and in your home, with their imports. They steer the grader. Two more lists (`VERIFIER_SKILLS` and `PROJECT_SKILLS`) keep out every file under the skills, subagent, command, plugin and other instruction folders a verifier session loads, for each agent the kit knows: personal ones in your home (`~/.claude/skills/`, `~/.claude/agents/`, `~/.claude/commands/`, `~/.claude/plugins/`, `~/.agents/skills/`, `~/.codex/skills/`, `~/.cursor/skills/`, `~/.gemini/skills/`, `~/.copilot/skills/` and others), and project ones (`.claude/skills/`, `.agents/skills/`, `.cursor/rules/`, `.github/skills/`, `.github/instructions/` and others) in the folder that holds the improve home, every folder above it, and your home. A link under one of them counts too, and so does a link inside a linked folder (followed hop by hop up to `LINK_DEPTH` in `promote.py`, each real folder once, so a cycle ends; the tests check two levels and a cycle): a target whose real path is any such link's real target, or under it, is refused by either spelling. So at level 3 the `skills` domain changes only skills of projects the verifier does not run in. Another fixed list (`LEVEL3_NEVER`) keeps files that run code or grant access out of level 3, whatever `level3_never` says: `*/.mcp.json`, `*/.git/*`, `*/.ssh/*`, `*/.claude/hooks/*`, and the shell startup files `.bashrc`, `.zshrc`, `.profile`, `.bash_profile`, `.zprofile`, `.bash_login`, `.zshenv` and `.zlogin`. They can still go in with your yes at level 2.

```json
"protected_headings": "(?i)^#+ .*(never|guardrail|safety|privacy|secret|security|do not)"
```

### Paths: holding, guard_log, role_env

- `holding`: one folder with no dated subfolders. `{home}` and `~` expand. Each move adds a `MANIFEST.tsv` row that says when it moved, from where, to where, how big it was, why, and the earliest day it may be purged (30 days on). Nothing is deleted. Never point it at the OS trash, which has its own retention and no audit trail. If you move it, set the hooks' `name_ok_roots` and `skip_roots` to the new path too.
- `guard_log`: TSV rows with five fields: when, the id of the rule, the project key, the tool and the session id. Never paths or content.
- `role_env`: change it only if `COACH_ROLE` clashes with something in your environment. Set the hooks' `role_env` to the same name.

### replay

| Key | Default | Meaning |
|---|---|---|
| `agent` | `"claude"` | The adapter: `claude` (Claude Code headless) or `command` (any agent with a command line). |
| `model` | `""` | The full model id your real sessions use. Only a replay on this model counts for level 3. Empty means no replay counts. The score records the model that ran: for `claude`, the id Claude Code reports at the start of the run, so an alias such as `haiku` shows as its full id and never matches an alias here. |
| `command` | `[]` | For the `command` adapter: an argv list with `{prompt_file}`, `{work}`, `{instructions_file}` and `{model}` placeholders. |
| `max_cases` | `6` | Cases per side. Cases dropped by the cap, or left out for invalid blocks, give PARTIAL. |
| `timeout` | `600` | Seconds per run. A timeout is ERROR, never FAIL. |
| `max_turns` | `25` | Turns per run (1 to 25). |
| `jobs` | `2` | Replay runs at the same time. |
| `repeat` | `3` | Runs per case and side in one replay (1 to 25). A rerun adds its runs to the earlier runs of the same run kind (the verifier's key run or the coach's dry run, which pool apart), draft, target, model, adapter and its version, `max_turns`, timeout, `pass_env`, kit version and cases, and a side's status is the one more than half of every pooled run shares; a tie is ERROR. Level 3 needs at least 3 pooled runs, or this many if it is higher. `verify.py replay` runs at least 3 per side whatever this says, and it refuses `--repeat` below 3. |
| `pass_env` | `[]` | Extra environment variable names the `claude` adapter passes to Claude Code, beside its built-in login list. Names of this kit (`COACH_*`, `REPLAY_*`, `IMPROVE_HOME`, the role variable) are refused. |

Claude Code, pinned to the model of your real sessions:

```json
"replay": {"agent": "claude", "model": "<the full model id your sessions use>"}
```

**Login for each adapter.**

- `claude`: the Claude Code process keeps your real `HOME` but gets its own `CLAUDE_CONFIG_DIR` (`<run>/claude`), so a login saved with `/login` may not carry over. The sure way is a login in environment variables. The process gets `ANTHROPIC_API_KEY`, `CLAUDE_CODE_OAUTH_TOKEN` (from `claude setup-token`), Bedrock (`AWS_*`, `CLAUDE_CODE_USE_BEDROCK`) and Vertex variables, proxy variables, `PATH`, and the names in `pass_env`. Nothing else from your environment. The agent's own shell commands run with `HOME` set to the run's empty `home/`.
- `command`: your whole environment passes on, minus this kit's variables (`COACH_*`, `REPLAY_*` other than the turn variables below, `IMPROVE_HOME`, the role variable). `HOME` is replaced by the run's empty `home/`, so a login saved under your home is not found. Give the agent an API key variable instead, or point it at its config folder with its own variable. There is no sandbox beyond the run folder: sandbox the agent with its own flags or your wrapper.

Any other agent, through its non-interactive mode. Codex, for example (the replay work folder is not a git repo, and edits need a writable sandbox):

```json
"replay": {
  "agent": "command",
  "model": "<the model your sessions use>",
  "command": ["sh", "-c", "cd \"$1\" && codex exec --skip-git-repo-check --sandbox workspace-write -m \"$2\" \"$(cat \"$3\")\"",
              "replay", "{work}", "{model}", "{prompt_file}"]
}
```

More examples, and what each agent needs: [adopt/other-agents.md](adopt/other-agents.md#replay-with-another-agent). With `command`, the target text is also written to `work/AGENTS.md` (rules files) or `work/.agents/skills/<name>/SKILL.md` (skills), and the final answer is the command's stdout. The walkthrough in [`examples/walkthrough/`](../examples/walkthrough/) uses this adapter with a toy agent.

## The LEVEL file

`$IMPROVE_HOME/LEVEL` is one line of `domain=level` pairs, separated by spaces (more lines and `#` comments are allowed):

```
rules=2 skills=2 folders=2
```

| Value | Meaning |
|---|---|
| `0` | off: every promotion refused, reverts still work |
| `1` | report only: the coach writes no candidates; `--approved` changes you wrote are allowed |
| `2` | approve: every promotion needs `--approved <ref>` |
| `3` | automatic through every gate; otherwise an approval |

- Each token must be `<domain>=<0 to 3>` with no spaces. Anything else refuses every promotion: `LEVEL: cannot read 'rules'; write domain=level pairs with no spaces, such as rules=2 skills=0 (levels 0 to 3)`.
- A name that is not a configured domain refuses too (`LEVEL names 'rulez', which is not a domain in config.json; fix or remove it`). Names ignore case.
- A missing file, or a configured domain left out, means 2.
- A domain written twice takes the lower value.
- Lowering a number is the kill switch. It applies from the next `promote.py` call.

What each level does, and when level 3 is safe: [autonomy-levels.md](autonomy-levels.md).

## measures.md

`$IMPROVE_HOME/answer-key/measures.md` holds the numbers a change is meant to move, one row per measure. It sits in the answer key, so it is read-only like the lessons: the coach reads it and never edits it.

```
| id | counts | command | direction | baseline |
|---|---|---|---|---|
| M01 | status updates over 120 words in the last 7 days | `python3 ~/bin/count-long-updates.py --days 7` | lower | 9 |
```

- Only rows under that exact header, on lines that start with `|`, count.
- `command` prints one whole number and nothing else. Write a pipe inside it as `\|`, or keep it inside backticks.
- `direction` is `lower` or `higher`. `baseline` is a number.
- A level-3 candidate's `number:` must start with a complete row's id (`number: M01 status updates over 120 words`). Without one, the change needs your yes.
- `promote.py` runs the row's command when it promotes and records the count as the baseline; a command that fails, runs past 120 seconds or prints anything but one whole number is a refusal. `promote.py --due` lists the changes whose check date has come, with their measure id: `due 2026-12-12: ~/agents/house-rules.md, measure M01, baseline 9 (lower is better; changed 2026-11-28: cap status updates at 120 words); old versions in <home>/versions/<slug>`, or `nothing due`. `promote.py --due --apply` runs the command again and keeps or reverts each one.

## Environment variables

| Variable | Read by | Default | Meaning |
|---|---|---|---|
| `IMPROVE_HOME` | every script, the guard hook | `./improve` | The improve home. Order: `--home DIR`, then `IMPROVE_HOME`, then `./improve`. The guard hook uses it for its default `holdout_dirs`. |
| `COACH_KIT` | the skills, the examples | (none) | Where you cloned this repo. Skills call `python3 "$COACH_KIT/scripts/promote.py"`. Scripts find their own templates without it. |
| `COACH_ROLE` | `verify.py`, the guard hook | (unset) | Must be `verifier` for `verify.py` and for holdout reads through the guard. Set it only in the verifier's own session. The name comes from `role_env`. |
| `COACH_HOOKS_CONFIG` | both hooks | (built-in defaults) | Path to the [hooks config](#hooks-config) JSON file. |
| `COACH_TEST` | every script | (unset) | `1` lets `COACH_TODAY`, `COACH_HOLDING` and env `HOME` (for `~`) count, and only while `HOME` is in a system temp folder (`/tmp`, `/var/tmp`, `/var/folders`); a writing run refuses it anywhere else. For tests and the walkthrough only. It is a label any caller can set, not a lock: see [safety.md](safety.md#honest-limits). |
| `COACH_TODAY` | scripts that write a date | today | `YYYY-MM-DD`, only with `COACH_TEST=1`. Without it, `promote.py --level 2`, `--level 3` and `--revert`, and `verify.py score` and `replay`, refuse to run (`COACH_TODAY is set, but is for tests only ...`). `promote.py --check` and `--due` ignore it. |
| `COACH_HOLDING` | `promote.py --revert` | `holding` | Overrides the holding folder, only with `COACH_TEST=1`. Refused the same way otherwise. |
| `REPLAY_MODEL` | `replay.py`, `verify.py replay` | `replay.model` | Overrides the replay model for cheap test runs. The summary's `replay_model` is the model that ran, and `results.json` also keeps `model_requested`, the name asked for. Such a replay never counts for level 3. |
| `REPLAY_CLAUDE` | the `claude` adapter | `claude` | The binary to run. The tests point it at `tests/fake_claude.py`. |
| `REPLAY_TIMEOUT` | `replay.py` | `replay.timeout` | Seconds per run. Overrides the config value, mainly for tests. |
| `REPLAY_ROOT` | `replay.py` | `/tmp/agent-replay` | Where run folders are made: the tests, or a second user on a machine where another user owns the default. Each `claude` run's `CLAUDE_CODE_TMPDIR` is `rt-<random>` in this root, or `/tmp/agent-rt-<random>` when the root's path is too long for Claude Code. |

The `command` adapter also sets these for the agent it runs, so a wrapper script can tell turns apart: `REPLAY_TURN` (1, 2, ...), `REPLAY_TURNS` (the total), `REPLAY_SESSION_ID` (one id per run), `REPLAY_MAX_TURNS`, and `REPLAY_JUDGE=1` on a rubric judge call.

Keep `guard_log` the same in `config.json` and in the hooks config: the hooks write the log and `verify.py` reads it to fill `skip-sessions.txt`. If the two paths differ, the skip list silently stops growing.

A typical setup in your shell profile:

```sh
export COACH_KIT="$HOME/code/coach-loop"
export IMPROVE_HOME="$HOME/agents/improve"
```

Never export `COACH_ROLE=verifier` in your profile: every session, the coach's included, would then count as the verifier.

The improve home is whichever one the caller names with `--home` or `IMPROVE_HOME`, and `LEVEL`, `owners`, `level3_never`, `taste_areas`, `caps` and the ledger window all come from that home. A second home with its own `LEVEL` and empty `owners` gets past this one's settings for targets outside this home; only the refusals fixed in code still apply, and they refuse a target inside any improve home. `COACH_TEST=1` is the same kind of label: it counts only with `HOME` in a system temp folder, and there a caller who sets it can move the date. See [safety.md](safety.md#honest-limits).

## Hooks config

The hooks (`hooks/workflow_lint.py` and `hooks/layout_guard.py`) are opt-in. Register them yourself from [`hooks/settings-example.json`](../hooks/settings-example.json). Both read one JSON file named by `COACH_HOOKS_CONFIG`, and each accepts the other's keys. A key you leave out keeps the default in the `DEFAULTS` block at the top of the hook. An unknown key, an unknown rule id or a wrong type is logged as a `guard-error` row.

Both hooks fail open: any error, bad input, a bad config or their internal alarm (`alarm_seconds`, under the 5 second hook timeout) allows the call. When the guard knows no holdout folder (no `holdout_dirs` and no `IMPROVE_HOME` in the agent's environment), it denies nothing and logs `holdout.off` once per session (on every call when the session id is unknown); the example command sets `IMPROVE_HOME` for an agent started outside your shell.

| Key | Hook | Default | Meaning |
|---|---|---|---|
| `lint_tools` | lint | `["Workflow", "Task", "Agent"]` | Tools whose scripts and prompts are linted at launch. |
| `round_parents` | lint | `review`, `reviews`, `scratch`, `tmp`, `temp`, `out`, `output`, `outputs`, `build`, `builds`, `backup`, `backups`, `reports`, `rounds`, `assets` | A dated or versioned folder below one of these, or below a hidden folder (`.build`, `.scratch`, `.agent`), is blocked. Anywhere else, a bare date folder (`2026-11-20/`) and a version or final name (`mock-v3/`, `deck_final/`, `round2/`) are blocked too. |
| `companion_parents` | lint | `["assets"]` | Exception: a dated file's own figure folder next to it. |
| `skip_roots` | lint | `/tmp/agent-`, `/private/tmp/agent-`, `~/.local/share/coach-loop/holding/` | Never blocked. |
| `local_roots` | lint | `~`, `/tmp`, `/private/tmp`, `/var/folders/`, `/Volumes/` | Paths on this machine. Other absolute paths (a cluster, a share) are not checked. |
| `root_dirs` | guard | `[]` | A new file or folder directly in one of these is `root.loose`. |
| `tmp_roots` | guard | `["/tmp", "/private/tmp"]` | A write under these, outside `tmp_ok`, is `tmp.outside`. |
| `tmp_ok` | guard | `["/tmp/agent-", "/private/tmp/agent-"]` | Scratch that is fine. |
| `name_ok_roots` | guard | `["~/.local/share/coach-loop/holding"]` | The copy rules (`copy.*`) skip these. |
| `name_ok_parts` | both | `/superseded/`, `/.venv/`, `/site-packages/`, `/node_modules/` | Path parts the copy and version rules skip. |
| `block_rules` | guard | `[]` | Rule ids that deny instead of only logging. |
| `holdout_dirs` | guard | `$IMPROVE_HOME/answer-key/holdout` when `IMPROVE_HOME` is set, else none | Folders only the verifier may read or write. |
| `replay_root` | guard | `"/tmp/agent-replay"` | Replay run folders, guarded like the holdout because a killed replay can leave case text there. `null` turns it off. |
| `role_env` | guard | `"COACH_ROLE"` | The variable whose value `verifier` may read the holdout. Keep it equal to `role_env` in `config.json`. |
| `project_roots` | both | `[]` | The log's project key is the first folder below one of these; else `-`. |
| `guard_log` | both | `~/.cache/coach-guard.tsv` | Where block, allow, holdout and error rows go. Keep it equal to `guard_log` in `config.json`. |
| `alarm_seconds` | both | `4` | The internal timeout. |

The guard's layout rule ids are `copy.version`, `copy.final`, `copy.before`, `copy.pre`, `copy.bak`, `tmp.outside`, `stub.redirect` and `root.loose`. Its other log rows are `holdout.deny`, `holdout.read`, `holdout.off` and `guard-error`; the lint writes `lint.block`, `lint.allow` and `guard-error`. Every layout rule starts log-only. Robin's hooks config, with two rules moved to blocking after two weeks with no false hits:

```json
{
  "root_dirs": ["~/projects", "~/code"],
  "project_roots": ["~/code"],
  "block_rules": ["stub.redirect", "copy.bak"],
  "holdout_dirs": ["~/agents/improve/answer-key/holdout"]
}
```

The lint's escape hatch is a line `# coach: allow-dated <reason>` (or `// coach: allow-dated <reason>`) in the launched script. The reason is required, on the same line, and the call is logged as `lint.allow`.
