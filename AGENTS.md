# AGENTS.md

Instructions for AI agents working on this repo. Humans: see [CONTRIBUTING.md](CONTRIBUTING.md), which has the same rules in more detail.

coach-loop is a dependency-free kit: skills in `skills/`, Python scripts in `scripts/`, opt-in Claude Code hooks in `hooks/`, docs in `docs/`, starting files in `templates/`, and a toy run in `examples/walkthrough/`.

## Commands

Run all of these from the repo root before you say a change is done:

```bash
HOME="$(mktemp -d)" python3 -m unittest discover -s tests -v   # must end with OK; a real HOME is refused
python3 scripts/privacy_scan.py                # must end with (clean)
python3 scripts/validate_skills.py skills      # must exit 0
bash examples/walkthrough/run.sh               # must exit 0
LC_ALL=C grep -rn --exclude-dir=.git $'\xe2\x80[\x93\x94]' .   # em or en dashes: must print nothing
```

If you were given a private deny file, also run `python3 scripts/privacy_scan.py --deny-file <path>` with a path outside the repo. Never copy the deny file or its terms into the repo.

## Never commit personal data

- No real names of people, companies, employers, projects, hosts or tools (well-known public agents such as Claude Code or Codex are fine). Use role names: the coach, the verifier, the builder, the knowledge agent, the files agent, project agents.
- No emails (except `@example.com`, `.org`, `.net`), IP addresses outside 192.0.2.x, 198.51.100.x and 203.0.113.x, account IDs, keys or tokens.
- No paths from a real machine. Never `/Users/<name>/` or `/home/<name>/`. Use `~/`, `$HOME`, `/path/to/` or `<your-project>`.
- No transcripts, real answer-key cases or holdout text, not even as test fixtures.
- Examples use the fictional user Robin (a freelance developer who also writes a blog) and the project trail-notes (a static site of hiking notes). No examples taken from real work or real people.
- Never commit an improve home. `/improve/` at the root is ignored.

## Code rules

- Python 3.9+ standard library only, in scripts and tests.
- Scripts: `#!/usr/bin/env python3`, a module docstring with usage, `main()` under `if __name__ == "__main__":`, executable bit set.
- Errors: one line on stderr prefixed with the script name (`promote: <reason>`). No tracebacks for expected failures.
- Exit codes: 0 ok, 1 a check found problems, 2 refused or usage error, 3 nothing to score.
- Paths: `_common.real()` (login home plus realpath). No hardcoded home.
- Tests: `unittest`, no network, no API key, no agent installed, files only in `tempfile.TemporaryDirectory()`. Set `HOME` to a temp dir and `COACH_TEST=1` in the subprocess env when a script reads `~`. Every test module imports `tests/_homeguard.py` first: it refuses a HOME outside a temp folder, and at exit a tripwire fails the run on a kit file (`SKILL.md`, a listed rules or instruction name) written in the home's agent folders, or any file written in the repo (the exact list is in its docstring).
- A bug fix comes with the test that would have caught it.

## Style rules

- Write without long dashes (U+2013, U+2014); use a comma, a colon, a period or parentheses. The dash check in Commands must print nothing.
- Plain, short, concrete English. No marketing words.
- Docs use "you". SKILL.md bodies use the imperative.
- Skill frontmatter: only `name`, `description`, `license`, `compatibility`, `metadata`, `allowed-tools`. Body under 500 lines. Use `$IMPROVE_HOME` and `$COACH_KIT`, never Claude-only variables.

## File ownership

Keep a change inside one area. If you must touch another area, say so in the pull request.

| Area | Owns | Notes |
|---|---|---|
| `scripts/_common.py` | config defaults, candidate parsing, the unsafe-text pattern | the one source for defaults; docs refer to it |
| `scripts/promote.py` | every write to a live target, and the ledger row for it | the only writer of promoted changes; besides it, only `scripts/install_skills.py` writes live agent files (the installed skill folders). Every write outside the improve home is in docs/safety.md "Where the kit writes"; a new one goes there. `tests/test_docs.py` counts the common one-line write calls as a tripwire, not a proof |
| `scripts/verify.py`, `scripts/answer_key.py` | holdout access, the train and holdout split, the score file | `verify.py` runs for the verifier role only; `answer_key.py` prints totals only |
| `scripts/report.py` | the weekly report's numbers block | read-only; the coach pastes it verbatim |
| `scripts/holding.py` | the weekly purge question and the purge day of held rows | it deletes nothing; `keep` writes only field 6 of each due path's newest row, and `purged` only appends rows |
| `scripts/replay.py`, `scripts/replay_cases.py` | replay runs and check types | |
| `scripts/privacy_scan.py`, `.github/workflows/ci.yml` | the leak scan and CI | |
| `hooks/` | the two hooks and `settings-example.json` | opt-in; never add `hooks/hooks.json` (a plugin auto-enables it) |
| `skills/`, `.claude-plugin/`, `scripts/validate_skills.py` | skills, evals, plugin manifests | the version lives only in `plugin.json` |
| `docs/`, `templates/`, `examples/` | docs, starting files, the walkthrough | |

A change to a skill or a promote gate needs before and after counts (answer-key cases passing, evals passing) in the pull request. Counts only, never case text.

## Do not add

- A `CLAUDE.md` at the root (a plugin root `CLAUDE.md` is not loaded, and plugin validation warns). This file is the instructions.
- A `bin/` folder at the root.
- Telemetry of any kind.
- Third-party dependencies.

## Git

Do not commit or push unless the person you work for asks. Commit messages: `<type>: <description>` with type `feat`, `fix`, `refactor`, `docs`, `test`, `chore`, `perf` or `ci`. Fill in [the pull request template](.github/pull_request_template.md), including which agent and model helped.
