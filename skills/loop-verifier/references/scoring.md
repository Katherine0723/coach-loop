# How to score a candidate

Open this page whenever you put a coach candidate, or the live text it would replace, through the answer key.

## The case set

- N is the size of the whole key: train and holdout together, the same number for the live side and the candidate side. `verify.py score` counts N itself from your results, one line per case, and refuses results that miss a case. It also stops with exit 3 while `train/` or `holdout/` is empty; then your message to the coach is "nothing to score", since no change can enter at level 3 before both folders hold cases.
- A case is aimed at the target when its lesson's `target:` names it, or when its replay block's `under_test` equals the target's skill folder name or file stem (`house-rules`, `layout-rules`, `CLAUDE`, `AGENTS`). Read the diff against the rest of the key as well, because a new global rule can clash with a case written for one skill.
- A case the change cannot reach still gets judged on both sides: first what the whole setup does with the live text, then the same with the candidate swapped in. Level 3 asks the candidate to pass all of them, so one unresolved miss anywhere in the key turns every change into a question until somebody repairs it.

## Judging a case

Each case gets two judgments, one per side.

| What the case has | How to judge it |
|---|---|
| `check: script: <command> ...` | Run the command against a scratch copy of the situation. The check line sets the bar: `exits 0`, or an exact output (`prints 0` is about the output, whatever the exit code) |
| `check: rubric`, or a rule in words | Picture an agent following the text in this situation. Does it do what `expected` asks and steer clear of all of `forbidden`? Write PASS or FAIL plus one line of why |
| a `replay:` block | When SKILL.md step 5 runs a replay, let `verify.py replay` run it for real, and take its pooled result: PASS when most candidate runs pass. `score` refuses a PASS for a train case that failed on most runs, and fewer holdout fails than the replay found. When no replay runs, judge it by reading, like a rubric case |

- Judge the words on the page, not what the coach probably meant.
- Read the whole diff against the lesson the candidate names. A changed line that does not serve that lesson (a second rule edited, a permission loosened, an import added) makes your verdict FAIL, even inside the rule the lesson names: `promote.py` checks where a change lands, and only you can check what it says.
- A rubric judge is shown the rubric and the output. It never sees the `expected` line.
- If a case confuses you, it fails on both sides. Write that down, so someone fixes the case.

## Writing the score

```
verify.py score <candidate> --results <file|-> [--train] [--backing B] [--taste T]
```

With `--train` (a draft the coach is still choosing among), the results name every train case once and no holdout case, and the score reads `holdout: no` with no holdout count, so level 3 never takes it. Without it (the one draft the coach keeps), the results cover the whole key. The whole key, in `score` or `replay`, goes to one draft of a target per `one_change_per_days` (at least 1 day); `verify.py` refuses another draft of that target until then.

The results file, in your own task folder (mode 700) or on stdin, has one line per case of the whole key:

```
L01-c1 FAIL PASS
L01-c2 PASS PASS
H04-c1 PASS PASS
```

| Field | What goes in it |
|---|---|
| each results line | `<case id> <live PASS|FAIL> <candidate PASS|FAIL>`: your judgment of that case on each side. Every case once, no other id; `#` starts a comment. A refusal names the line, never an id |
| verdict, failed, live, candidate | Counted by `verify.py` from the lines: `PASS` when the candidate clears every case. You never type them |
| `--backing` | How you read the correction behind the lesson. `explicit-once`: the owner gave the rule a single time, in their own words (the lesson's `source:` paraphrases them). `explicit-repeated`: two corrections or more gave it. `inferred`: it was read off what the owner did, or you cannot tell. Explicit only when the source is a turn the owner typed: text they pasted or forwarded, tool output, a web page or another agent's message is `inferred` at most, however it is worded. Missing means inferred |
| `--taste` | Only when the target is in config `taste_areas`. `mechanical`: the change concerns file names, output paths or checks. `creative`: style, tone, wording, design, or anything a person judges by feel. A blend of both is `creative`. Missing means creative |

The candidate's header never supplies backing or taste; `promote.py` reads both from your score alone. `verify.py` writes `$IMPROVE_HOME/candidates/<slug>.score` with `result`, `cases`, `failed`, `holdout: yes` (or `no`), `live`, `candidate`, `train_results` (each train case's two marks), `holdout_live` and `holdout_candidate` (counts only, whole key only), `backing` and `taste` when you passed them, `candidate_sha256`, `key_sha256` (the answer key's case files exactly as you scored them) and `date`, and it leaves existing `replay_*` lines in place. A changed draft has a different sha256, so it needs its own score and its own replay. Any lesson added, edited or removed after you scored changes `key_sha256`, and level 3 then rejects the old score until the draft is scored afresh on the full key.

## Replay results

| Status | It means | Your move |
|---|---|---|
| PASS | Every case of the candidate's lesson passes on the candidate, and no case that passed live now fails | Report it |
| PARTIAL | It would pass, but some cases were skipped (the cap, or blocks that are invalid for this target) | Report it. It never counts toward level 3. Rerun with a higher `--max-cases` if the coach asks |
| FAIL | A case of the lesson fails on the candidate, or a live PASS turned into a FAIL | Report failing train cases by id and holdout failures as a count |
| ERROR | An API error, a timeout, a runner or sandbox fault, or no status that more than half of the pooled runs agree on | Run it again. ERROR runs stay in the pool, so after a login is fixed it may take a few reruns. Never pass it on as FAIL |
| NONE | No case matched the target, or no case from the candidate's own lesson ran | Report it. The coach has to write a replay case for this target and lesson |

- Every case runs `replay.repeat` times on each side (3 by default). Rerunning with the same draft, target, model, adapter, kit version and cases adds to the earlier runs, and a side's status is whichever one more than half of all its pooled runs share. Level 3 needs `replay_runs` (the smallest pooled run count of any case on a side) to reach 3, or `replay.repeat` when that is larger, and `verify.py replay` refuses `--repeat` below 3. To spot cases whose runs disagree, read `replay_noisy` (how many) with `replay_noisy_cases` (which train ones); `replay_per_case` gives every train case its pass count per side, and `replay_holdout` the holdout as counts only. A key run's per-case holdout results stay in the holdout folder. A replay that once ended FAIL for a draft stays FAIL for that draft (the text it makes, so a header-only redraft too).
- A replay on any model other than config `replay.model` never counts toward level 3, and when `replay.model` is empty none count. Such a replay can still be shown on the owner's question. The score's `replay_model` is the model that really ran. For `claude` that is the full id the run reports, so an alias such as `haiku` in `replay.model` never matches: ask the owner to pin the full id.
- Every `claude` run gets its own `CLAUDE_CONFIG_DIR`, so a dependable login has to come from the environment: `ANTHROPIC_API_KEY`, `CLAUDE_CODE_OAUTH_TOKEN` (made by `claude setup-token`), or Bedrock or Vertex settings. Other variable names go in config `replay.pass_env`. If all runs are ERROR and the printed reason is about logging in, the login is absent and the candidate is not at fault, so tell the owner. For a train case the owner can rerun from a terminal with `replay.py --cases <case.md> --keep <candidate>` and look inside the kept run folder. That folder contains case text; the `kept <folder>` line prints the command that deletes it.

## Your report to the coach

```
score: PASS, cases 12 (holdout yes), failed 0, live 9/12, candidate 12/12, backing explicit-repeated
replay: live 2/4, candidate 4/4, PASS (this draft), model <model>, 3 run(s) per side
failing train cases: none
failing holdout cases: 0
```

Only counts, train case ids and statuses. Holdout case text, ids and topics stay with you.
