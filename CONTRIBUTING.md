# Contributing

Thanks for helping. Useful contributions, roughly in order:

1. A bug report with a synthetic case that shows it.
2. An adoption story, including "it did not fit my setup" (use the adoption issue form).
3. A fix with a test that fails before it and passes after.
4. A new replay check type, agent adapter or adoption guide.
5. Docs fixes.

Security problems (a gate bypass that needs none of your own permissions, a privacy scan gap, a hook that blocks all work, holdout text in output the coach reads) go through [SECURITY.md](SECURITY.md), not a public issue.

## Setup

You need Python 3.9 or newer, git and bash. Nothing to install.

```bash
git clone https://github.com/Katherine0723/coach-loop
cd coach-loop
HOME="$(mktemp -d)" python3 -m unittest discover -s tests -v
```

The tests refuse to start unless `HOME` is inside a temp folder, so a test that forgets its own `HOME` cannot write into yours. At exit a tripwire fails the run if, while they ran, a file was written or changed in one of these places: in your home's agent folders (`~/.claude`, `~/.agents`, `~/.codex`, `~/.cursor`, `~/.gemini`, `~/.copilot`, `~/.config`), a `SKILL.md`, a rules or instruction file the kit lists (`CLAUDE.md`, `AGENTS.md`, `GEMINI.md`, `copilot-instructions.md` and the like) or a `.md` file in a skills, rules, agents, commands, prompts, instructions or output-styles folder, outside the agents' own runtime folders (projects, tool-results, sessions, caches, plans, memory and the like); any file in the kit's default guard log or holding folder; or any file in the repo. It does not see deletions, `.json` files, other file kinds or any other path ([tests/_homeguard.py](tests/_homeguard.py) lists them exactly).

## Checks to run before a pull request

| Check | Command | Must show |
|---|---|---|
| Tests | `HOME="$(mktemp -d)" python3 -m unittest discover -s tests -v` | `OK` |
| Privacy scan | `python3 scripts/privacy_scan.py` | `(clean)` |
| Privacy scan with your private terms | `python3 scripts/privacy_scan.py --deny-file ~/private/deny.txt` | `(clean)` |
| Privacy scan over history (before you push) | `python3 scripts/privacy_scan.py --history` (add `--allow-noreply` if you commit with a GitHub noreply address) | `(clean)` |
| Skills | `python3 scripts/validate_skills.py skills` | exit 0 |
| Walkthrough | `bash examples/walkthrough/run.sh` | exit 0 |

Check for em and en dashes (bash or zsh). It must print nothing:

```bash
LC_ALL=C grep -rn --exclude-dir=.git $'\xe2\x80[\x93\x94]' .
```

The deny file holds the names, hosts and words that are private to you (one per line). Keep it outside the repo. The scan refuses (exit 2) a deny file inside the scanned tree.

CI runs the unit tests on Linux and macOS with Python 3.9 and 3.13. The privacy scan (over full history, with `--allow-noreply` for GitHub's noreply author addresses), the skills check and the walkthrough run on Linux with Python 3.13 only. CI does not run the dash check or your deny file, so run those yourself.

## Rules for code

- Python 3.9+ standard library only. No third-party imports anywhere, including tests.
- Scripts start with `#!/usr/bin/env python3`, a module docstring with usage, and `main()` under `if __name__ == "__main__":`. Set the executable bit.
- Errors are one line on stderr prefixed with the script name, such as `promote: target changed since the draft`. No tracebacks for expected failures.
- Exit codes: 0 ok, 1 a check found problems, 2 refused or usage error, 3 nothing to score.
- Resolve paths with `_common.real()` (the login home from the user database, plus realpath). Never hardcode a home path.
- Tests use `unittest`, run with no network, no API key and no agent installed, and write only inside `tempfile.TemporaryDirectory()`. Every test module imports `tests/_homeguard.py` first. When a script reads `~`, set `HOME` to a temp dir and `COACH_TEST=1` in the subprocess env (without `COACH_TEST=1` the scripts ignore `HOME`).
- When you fix a bug, add the test that would have caught it. Hook tests keep a must-block and must-allow list; add the input that slipped through.

## Rules for skills

- Follow the [Agent Skills specification](https://agentskills.io/specification): `skills/<name>/SKILL.md`, frontmatter keys only from `name`, `description`, `license`, `compatibility`, `metadata`, `allowed-tools`.
- The description says what the skill does, then "Use when ...", then a "Not for ..." boundary. No angle brackets.
- Body under 500 lines, written in the imperative. Detail goes in `references/*.md`, linked with a trigger ("Read references/x.md when ...").
- Refer to the improve home as `$IMPROVE_HOME` and to the clone as `$COACH_KIT`. No Claude-only variables in skill text.
- Every skill keeps `evals/evals.json` with at least 3 realistic cases.

## Changes to a skill or a gate

A skill or a promote gate is the thing this kit tests, so a change to one needs evidence:

- Before and after counts in the PR: answer-key cases passing, evals passing, or replay results. Counts only, never case text.
- A gate that gets weaker needs a test that shows what it still refuses, and an entry in [docs/design-decisions.md](docs/design-decisions.md) ("considered X, rejected because Y").
- One change per pull request. A pull request that changes a gate and a skill together is hard to judge.

## Privacy

Never commit personal data. That includes real names, companies, projects, hosts, emails, IP addresses outside the documentation ranges, account IDs, keys, tokens, home paths, transcripts, real answer-key cases and holdout text. Use `~/`, `$HOME`, `/path/to/` or `<your-project>` for paths. In examples, the fictional user is Robin, a freelance developer who also writes a blog, and the project is trail-notes, a static site of hiking notes. No examples taken from real work or real people.

Your own improve home is ignored at the repo root (`/improve/`). If you keep it elsewhere, keep it out of the tree.

## Style

- Plain, short, concrete English. Lists and tables over long paragraphs.
- Write without long dashes (U+2013, U+2014); use a comma, a colon, a period or parentheses.
- No marketing words.
- Docs speak to the reader as "you".

## AI-assisted contributions

Welcome. Say in the pull request which agent and model helped. You are responsible for every line: run the checks yourself and read the diff. [AGENTS.md](AGENTS.md) has the short version of these rules for agents.

## Good first issues

Each of these is small, needs no model calls, and comes with a clear test to write first. Say in the issue which one you take.

1. **More correction phrases.** Add seed phrases in a language you type in to `templates/correction-phrases.tsv`, with one turn per kind in `tests/test_find_corrections.py` that shows they match whole words only.
2. **`report.py --json`.** The same numbers as the Markdown block, as one JSON object, for a dashboard. Test that both forms give the same counts.
3. **`promote.py --verify-ledger --expect <chain>`.** Exit 1 unless a chain value you noted earlier is still a chain cell of the ledger, so a rewrite above that point shows (see Honest limits). Test it with a re-hashed ledger.
4. **`--version` on every script.** Print the version from `.claude-plugin/plugin.json` and exit 0, with one test that runs each script with it.
5. **`find_corrections.py --list-phrases`.** Print the phrase count per kind of the phrase files a run would read, and nothing else, with a test on a home with its own `correction-phrases.tsv`.
6. **A light-theme demo.** Teach `docs/demo/make_demo.py` a second palette under `prefers-color-scheme: light`, and keep `tests/test_walkthrough.py` comparing the SVG with a real run.
7. **A `command` adapter recipe.** Add one tested wrapper for another headless agent to [docs/adopt/other-agents.md](docs/adopt/other-agents.md), with a stub like `tests/fake_claude.py` in its test.

## Commit messages

`<type>: <description>`, where type is one of `feat`, `fix`, `refactor`, `docs`, `test`, `chore`, `perf`, `ci`. Add a line under `## [Unreleased]` in [CHANGELOG.md](CHANGELOG.md) for anything a user would notice.

## Releases

Versions follow [Semantic Versioning](https://semver.org/). Until 1.0.0, a minor version may change a `config.json` key, a file format (the ledger, the score, a results file) or a script's flags; the CHANGELOG then says so under **Changed**, with the step that upgrades an existing improve home or installed skill. A patch version changes none of those.

The release checklist, in order:

1. CI is green on the commit you release: every test job, the privacy scan over the full history, the skills validator and the walkthrough. `python3 docs/demo/make_demo.py --check` says the README's demo is current.
2. Move the notes under `## [Unreleased]` into a new `## [X.Y.Z] - unreleased` section of [CHANGELOG.md](CHANGELOG.md), and set `version` in `.claude-plugin/plugin.json` (the only place it lives) to the same `X.Y.Z`.
3. For the first public release, make the publish copy: `python3 scripts/publish_edits.py --owner LOGIN --date YYYY-MM-DD <copy>` fills in the owner, drops the README's placeholder note and dates that heading. Check that no placeholder owner (the word `OWNER` followed by a slash) is left outside `tests/`.
4. Run the privacy scan on the copy, with and without your private deny file: `python3 scripts/privacy_scan.py --history .` and the same with `--deny-file <outside the repo>`.
5. Tag `vX.Y.Z` on that commit and push the tag.
6. After the repository is public, turn on private vulnerability reporting with the `gh api` line in [SECURITY.md](SECURITY.md).

## Conduct

This project follows the [Contributor Covenant](CODE_OF_CONDUCT.md).

## License

Contributions are licensed under the MIT License, the same as the project ([LICENSE](LICENSE)).
