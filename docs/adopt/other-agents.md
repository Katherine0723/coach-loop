# Adopt: other agents

coach-loop is not tied to one agent. The skills follow the Agent Skills format (`skills/<name>/SKILL.md`), the scripts are plain Python, and the protocol only needs a shell. What changes from agent to agent is how much the kit can enforce.

Agent tools change fast. This page reflects their docs in late 2026. Check your version before you rely on a row.

## Setup checklist (any agent but Claude Code)

Do these once, in order. Each step says what the kit cannot do for you on that agent.

1. **Skills.** `python3 "$COACH_KIT/scripts/install_skills.py" --to <your agent's skills folder>` (see [Install per agent](#install-per-agent) for the folder). If your agent does not load skills, tell it: "Read `$COACH_KIT/skills/loop-coach/SKILL.md` and follow it."
2. **Rules file.** Point your agent's rules file at your house rules (an import, or a pointer line), and prove it in a fresh session. If that file is not `AGENTS.md`, `CLAUDE.md` or `house-rules.md`, add it to the `rules` domain in `config.json` (for example `"*/GEMINI.md"` or `"*/.github/copilot-instructions.md"` in its `match` list): a file no domain lists is always a question.
3. **Corrections.** `find_corrections.py` reads Codex logs (best effort) as well as Claude Code's. For any other agent it says the counts are missing; write short paraphrased notes into `$IMPROVE_HOME/inbox/` instead.
4. **The holdout.** The kit's hooks speak Claude Code's hook format only, so on this agent nothing guards the holdout and nothing fills `skip-sessions.txt`. After each verifier session, add its session id to `$IMPROVE_HOME/skip-sessions.txt` yourself, and keep every domain at level 2.
5. **The verifier.** Start it as its own session with the role in that session only: `COACH_ROLE=verifier codex`, `COACH_ROLE=verifier gemini`, or the same in front of your agent's command. Never score in the session that drafted.
6. **The replay** (for level 3 only). Use the `command` adapter with a tested command from [Replay with another agent](#replay-with-another-agent), put your agent's API key name in `replay.pass_env`, and check that the agent loads the target: when every case comes out the same on both sides, replay says ERROR `target_not_loaded?`.

## First: your own logs

Whatever the agent, start by looking at what you correct. [`find_corrections.py`](../../scripts/find_corrections.py) reads Claude Code logs, and Codex logs on a best-effort basis, and lists the turns that look like corrections. First list the projects whose session logs it may read in `$IMPROVE_HOME/config.json`, for example `"transcripts": ["~/code/trail-notes"]` (an empty list reads nothing; `"*"` reads every project). Then run it:

```
python3 "$COACH_KIT/scripts/find_corrections.py" --since 30d
```

For logs kept somewhere else, name them with `--logs PATH ...` (files, or folders it searches for `.jsonl`) and pick the line format with `--agent claude` or `--agent codex`. It reads only those two shapes. If your agent keeps its chats in another form, or not at all, write short paraphrased notes into `$IMPROVE_HOME/inbox/` instead. Details: [learning-from-corrections.md](../learning-from-corrections.md#start-with-your-own-logs).

## Contents
- [Setup checklist (any agent but Claude Code)](#setup-checklist-any-agent-but-claude-code)
- [First: your own logs](#first-your-own-logs)
- [Capability table](#capability-table)
- [When a capability is missing](#when-a-capability-is-missing)
- [Install per agent](#install-per-agent)
- [Replay with another agent](#replay-with-another-agent)
- [Running on a schedule and with many agents](#running-on-a-schedule-and-with-many-agents)

## Capability table

| | Claude Code | Codex | Cursor | Gemini CLI | GitHub Copilot |
|---|---|---|---|---|---|
| Reads `SKILL.md` skills | yes | yes | yes | yes | yes |
| Rules file it loads | `CLAUDE.md` | `AGENTS.md` | `AGENTS.md`, `.cursor/rules/` | `GEMINI.md` | `.github/copilot-instructions.md`, `AGENTS.md` |
| Imports another rules file | yes (`@path`) | no: add a pointer line | no: add a pointer line | yes (`@file.md`) | no: add a pointer line |
| The kit's hooks work as shipped | yes | no (own hook format) | no (own hook format) | no (own hook format) | no |
| Subagents or fresh workers | yes | yes | yes | yes (check your version) | custom agents (check your version) |
| Headless mode (for replay) | `claude -p` | `codex exec` | CLI headless mode | `gemini -p` | Copilot CLI prompt mode |
| Replay adapter | `claude` | `command` | `command` | `command` | `command` |
| Highest safe level | 3 | 2 | 2 | 2 | 2 |

The kit's hooks read Claude Code's pre-tool hook input and answer in its format. Other agents have their own hook systems with other event names and fields. A small wrapper that translates could work, but the kit does not ship one. If you write one, keep it fail-open and test the exact registered command, as in [safety.md](../safety.md#hooks-fail-open-and-why).

"Highest safe level" is a recommendation, not a limit in the code. Without hooks there is no holdout guard and no launch lint on that machine, so keep automatic promotion off there.

## When a capability is missing

| Missing | What you lose | What to do instead |
|---|---|---|
| Pre-tool hooks | The launch lint, the write guard, the holdout guard and their log rows | Run `workflow_lint.py --check <scripts>` in CI or a pre-commit hook. Keep the holdout where that agent cannot read it (another account, or encrypted). Count clutter with the weekly [folder counts](../roles.md#folder-counts) instead of guard rows. Stay at level 2 |
| Subagents | A fresh verifier and builder inside one session | Start a new session for each role. Set `COACH_ROLE=verifier` only in the verifier's session. Never score in the session that drafted |
| Headless mode | Replay | No domain reaches level 3 (all three have `replay: true`), because there is no replay score. Score cases by their `check:` lines by hand, and approve changes yourself |
| Imports | Rules reaching every session automatically | Add a pointer line ("Read ~/agents/house-rules.md before you start and follow it"). Prove it in a fresh session |
| Skills support | Skills loading on their own | Tell the agent: "Read `$COACH_KIT/skills/loop-coach/SKILL.md` and follow it." |
| Transcripts on disk | Mining, and `find_corrections.py` | Write short paraphrased correction notes into `$IMPROVE_HOME/inbox/` yourself |
| The guard's log | `skip-sessions.txt` filling on its own | After each verifier session, add its session id to `$IMPROVE_HOME/skip-sessions.txt` yourself, one id per line |

Whatever the agent, these stay the same: one coach, one candidate per target, only `promote.py` writes, the verifier is a fresh session, and `LEVEL` is the kill switch.

## Install per agent

Set these first, for every agent:

```
git clone https://github.com/Katherine0723/coach-loop ~/coach-loop
export COACH_KIT=~/coach-loop
export IMPROVE_HOME=~/agents/improve
python3 "$COACH_KIT/scripts/init.py"
```

Install the skill folders into your agent's skills folder with `python3 "$COACH_KIT/scripts/install_skills.py" --to <folder>`, which copies and never links: the coach promotes lessons into the installed skills, `promote.py` never writes inside the kit clone, and a rerun after `git pull` upgrades them and keeps those lessons. The plugin and `gh skill` routes below fit only if you never promote into the installed skills, because an update replaces them and the lessons with them.

Any agent that `gh` supports can also install single skills:

```
gh skill install Katherine0723/coach-loop loop-coach
```

`gh skill` needs gh 2.90.0 or later and is in preview. Add `--agent <name>` and `--scope project|user` to pick the target.

### Claude Code

- Install: `python3 "$COACH_KIT/scripts/install_skills.py" --to <project>/.claude/skills` (one project), or `--to ~/.claude/skills` (personal). Claude Code does not read `.agents/skills/`.
- Or, if you never promote into the installed skills, the plugin: `/plugin marketplace add Katherine0723/coach-loop`, then `/plugin install coach-loop@coach-loop`. Plugin skills run as `/coach-loop:loop-coach`.
- Rules: add `@~/agents/house-rules.md` to `~/.claude/CLAUDE.md`. If a project keeps its rules in `AGENTS.md` and also has a `CLAUDE.md`, add `@AGENTS.md` to the `CLAUDE.md`.
- Hooks: copy the block from [hooks/settings-example.json](../../hooks/settings-example.json) into `~/.claude/settings.json`, with the readability check from [safety.md](../safety.md#hooks-fail-open-and-why). Write the clone in those commands as `$HOME/coach-loop` or an absolute path, inside the double quotes, never `~/coach-loop`: there `~` does not expand, and the hook reports itself off on every call.
- Replay: `"replay": {"agent": "claude", "model": "<the full model id your sessions use>"}` in `config.json` (the full id, not an alias: the score records the id the run reports).
- Transcripts: under `~/.claude/projects/`. `find_corrections.py` reads them as they are.

### Codex

- Copy the skill folders into `~/.agents/skills/` (personal) or `.agents/skills/` in a repo. Codex looks in every folder from the working directory up to the repo root. Invoke a skill with `$loop-coach`, or pick it from `/skills`.
- Or, if you never promote into the installed skills, the plugin: `codex plugin marketplace add Katherine0723/coach-loop`. Codex reads the repo's `.claude-plugin/marketplace.json`. Then install coach-loop from that marketplace.
- Rules: `~/.codex/AGENTS.md` for global rules, plus `AGENTS.md` files from the repo root down to the working directory, joined in that order (32 KiB by default). Add a pointer line to your house rules there.
- Hooks: Codex has its own lifecycle hooks. The kit's hooks are not wired for them; treat Codex as "no hooks". So after each verifier session, add its session id to `$IMPROVE_HOME/skip-sessions.txt` yourself. The id is the UUID at the end of the session's file name.
- Replay: the `command` adapter with `codex exec` (see [the Codex example](#codex-example)).
- Transcripts: under `~/.codex/sessions/`, one JSONL file per session (check your version). `find_corrections.py` reads them, best effort.

### Cursor

- Copy the skill folders into `.cursor/skills/` or `.agents/skills/` (one project) or `~/.cursor/skills/` (personal). Cursor also reads `.claude/skills/` and `~/.claude/skills/`, so a Claude Code copy works too.
- Installing straight from GitHub in Cursor needs a `.cursor-plugin/marketplace.json`, which this repo does not ship. Use a copy or `gh skill install ... --agent cursor`.
- Rules: `AGENTS.md` at the project root and in subfolders (combined, and the more specific one wins), or `.mdc` files in `.cursor/rules/`. Global taste goes in your user rules. Add a pointer line to your house rules.
- Hooks: Cursor has its own hooks. Treat it as "no hooks" for this kit.
- Replay: the `command` adapter with Cursor's CLI in headless mode.
- Transcripts: check your version's docs for where chats are stored. If they are not plain files you can read, write inbox notes instead.

### Gemini CLI

- Copy the skill folders into `~/.gemini/skills/` or `~/.agents/skills/` (user), or `.gemini/skills/` or `.agents/skills/` (workspace). Check with `/skills list`. Gemini asks for consent the first time a skill activates.
- Or, if you never promote into the installed skills, the installer: `gemini skills install https://github.com/Katherine0723/coach-loop --path skills/loop-coach --scope user`, once per skill.
- Rules: `GEMINI.md` by default. It can import other files with `@file.md`, so add an import line with the path to your house rules there. It reads `AGENTS.md` only if `context.fileName` in settings lists it.
- Hooks: Gemini CLI has its own hooks. Treat it as "no hooks" for this kit.
- Replay: the `command` adapter with `gemini -p`.
- Transcripts: under `~/.gemini/` (check your version for the folder), or write inbox notes.

### GitHub Copilot

- Copy the skill folders into `.github/skills/`, `.agents/skills/` or `.claude/skills/` (one repo), or `~/.copilot/skills/` or `~/.agents/skills/` (personal).
- Or, if you never promote into the installed skills: `gh skill install Katherine0723/coach-loop loop-coach --agent github-copilot --scope user`.
- Rules: `.github/copilot-instructions.md`, `AGENTS.md` (the nearest one wins), and path-specific files in `.github/instructions/`. Add a pointer line to your house rules.
- Hooks: check your version's docs. Treat it as "no hooks" for this kit.
- Replay: the `command` adapter with the Copilot CLI's prompt mode.
- Transcripts: check your version's docs, or write inbox notes.

For every agent without the kit's hooks, nothing fills `skip-sessions.txt` for you: add each verifier session's id by hand.

## Replay with another agent

The `command` adapter runs any agent that can take a prompt and print its final answer on stdout. Set it in `config.json`:

```json
"replay": {
  "agent": "command",
  "model": "<the model your sessions use>",
  "command": ["sh", "-c", "mkdir -p \"$HOME/.gemini\" && printf '{\"context\":{\"fileName\":[\"AGENTS.md\"]}}' > \"$HOME/.gemini/settings.json\" && cd \"$1\" && gemini -m \"$2\" -p \"$(cat \"$3\")\"", "replay", "{work}", "{model}", "{prompt_file}"]
}
```

This Gemini CLI command first tells Gemini, in the run's own empty home, to load `AGENTS.md` as its context file: by default it reads only `GEMINI.md`, so without that line it would never see the target. Check the flag names against your version, and add Gemini's sandbox flag if your version has one.

- Placeholders: `{prompt_file}`, `{work}`, `{instructions_file}`, `{model}`.
- The target text is also written to `work/AGENTS.md` (rules) or `work/.agents/skills/<name>/SKILL.md` (skills). Make sure your agent loads that file. Gemini CLI, for example, reads `AGENTS.md` only when `context.fileName` lists it.
- There is no tool-call log with this adapter. A `must_call` check on `tool` gives ERROR; checks on shimmed commands (`cmd`) still work.
- Prove the setup with a positive control: a case that must FAIL on the live text (the rule is missing there) and PASS on the candidate. If every case gives the same runs on both sides, the replay reports ERROR `target_not_loaded?` instead of FAIL, so a correct idea is never shelved because the agent did not read it.
- Set `model` to the model your real sessions use. A replay on another model never counts toward level 3.
- `HOME` is an empty run home, `TMPDIR` points into the run folder, and `PATH` starts with the run's shims. The rest of your environment is passed on, minus the kit's own variables (`COACH_*`, `REPLAY_*`, `IMPROVE_HOME` and the role variable). So a login saved under your real home is not found: export an API key in the shell that runs replay.
- Each turn is a separate call, with `REPLAY_TURN`, `REPLAY_TURNS`, `REPLAY_SESSION_ID` and `REPLAY_MAX_TURNS` set. A multi-turn case needs a wrapper script that resumes the agent's session after turn 1.
- The adapter adds no sandbox of its own beyond the run folder, `HOME` and the shims. Use your agent's sandbox flags.

### Codex example

```json
"replay": {
  "agent": "command",
  "model": "<the model your sessions use>",
  "command": ["sh", "-c", "cd \"$1\" && codex exec --skip-git-repo-check --sandbox workspace-write -m \"$2\" \"$(cat \"$3\")\"", "replay", "{work}", "{model}", "{prompt_file}"]
}
```

- `--skip-git-repo-check`: the run's `work/` folder is not a git repo, and `codex exec` refuses to start outside one without it.
- `--sandbox workspace-write`: `codex exec` is read-only by default, so the agent could not edit the fixture files.
- Login: Codex looks for its saved login under `~/.codex`, which is the empty run home here. Export `CODEX_API_KEY` (or `OPENAI_API_KEY`, check your version) before `verify.py replay`; the adapter passes it on.
- Codex reads `work/AGENTS.md` and `work/.agents/skills/`, so the target loads without extra flags.
- Multi-turn cases: wrap the call in a script that runs `codex exec resume --last` when `REPLAY_TURN` is above 1 (check your version's flags). All turns of one run share the run folder and its home, so the saved session is there.

The other agents' flags change between versions. Run the command by hand once with a sample prompt before you point replay at it. When a run gives ERROR, run `replay.py --cases <case.md> --keep <candidate>` and read `stderr.txt` and `stdout-<turn>.txt` in the kept run folder under `/tmp/agent-replay/` (`--keep` is refused with holdout cases).

## Running on a schedule and with many agents

The coach can run on any scheduler: cron, launchd, a CI schedule, or your agent's own automation feature. A headless run looks like:

```
claude -p "Run the loop-coach skill for this week."
```

A multi-agent runtime can also run the coach on a schedule and pass plain-text status messages between agents. Nothing in the kit depends on one: any runtime that can start a session on a schedule works.

With many agents, keep the rules from [roles.md](../roles.md): one coach, one owner per file, and plain-text status messages between them.
