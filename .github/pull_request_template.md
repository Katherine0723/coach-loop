## What changed

<!-- One change per pull request. Say what changed and why, in a few lines. Link the issue if there is one. -->

## Tests run

Paste the `Ran N tests` line and the result line (`OK`, or `FAILED (...)`) of `HOME="$(mktemp -d)" python3 -m unittest discover -s tests` on `main` and on your branch, so the reviewer sees the change in the count:

| | `Ran N tests` | Result |
|---|---|---|
| Before (`main`) | | |
| After (this branch) | | |

- [ ] The suite ends with `OK` on your branch
- [ ] `python3 scripts/validate_skills.py skills` exits 0 (if a skill changed)
- [ ] `bash examples/walkthrough/run.sh` exits 0 (if a script, template or the walkthrough changed)
- [ ] A new or changed test covers this change (for a bug fix: the test that would have caught it)

## Privacy scan

- [ ] `python3 scripts/privacy_scan.py` ends with `(clean)`
- [ ] I also ran it with my private `--deny-file` (kept outside the repo), or I have none
- [ ] No em or en dashes: `LC_ALL=C grep -rn --exclude-dir=.git $'\xe2\x80[\x93\x94]' .` prints nothing
- [ ] No personal data, transcripts, real answer-key cases, holdout text or home paths

## Skill or gate changes

<!-- Fill this in if the change touches a skill, a promote gate, the verifier or a replay check. Counts only, never case text. Delete it otherwise. -->

| Measure | Before | After |
|---|---|---|
| Answer-key score (`live` and `candidate` lines of the score file) | | |
| Skill evals passing (`evals/evals.json`) | | |
| Replay (`replay_live`, `replay_candidate`, `replay_status`) | | |

## AI help

<!-- Which agent and model helped, if any, for example "Codex with <model>" or "none". -->
