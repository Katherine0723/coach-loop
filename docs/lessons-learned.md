# Why each guard exists

Each entry gives one rule, the risk it guards against, and the place in the kit that enforces it. The rules hold for any self-improving agent setup, so you can apply them even where you use none of the scripts. "You" is the person the agents work for.

For the alternatives that were weighed and set aside, see [design-decisions.md](design-decisions.md).

## Contents
- [Gates and promotion](#gates-and-promotion)
- [Answer key and holdout](#answer-key-and-holdout)
- [Replay](#replay)
- [Hooks](#hooks)
- [Files and cleanup](#files-and-cleanup)
- [Privacy](#privacy)
- [Working with agents](#working-with-agents)

## Gates and promotion

### Tie every score to one exact draft
- **Rule:** the score records the candidate's sha256, and the gate refuses a score whose hash differs from the file in front of it.
- **Risk:** a candidate file can hold several drafts in turn, so a gate that only asks "is there a passing score?" lets a later, unscored draft go live on an older draft's result.
- **In the kit:** `candidate_sha256` and `replay_sha256` in the score; the gate in [`promote.py`](../scripts/promote.py); refusal tests in [tests/test_promote.py](../tests/test_promote.py). Every new gate check gets a test that it refuses, not only one that it passes.

### The gated party never labels itself
- **Rule:** derive the domain from the target's path, and read backing and taste from the verifier's score, never from the candidate's own header.
- **Risk:** a candidate that declares a looser domain, or a stronger backing than it has, walks through a gate that was set to stop it.
- **In the kit:** `domains` in config; [`promote.py`](../scripts/promote.py) refuses a declared domain that disagrees with the path, and at level 3 reads `backing` and `taste` only from the score whose hash matches. The verifier is an agent too, so its reading is a second opinion, not proof.

### Only explicit corrections go live on their own
- **Rule:** a change auto-promotes only when explicit corrections back it. Inferred habits and creative taste (style, tone, wording) always ask you first.
- **Risk:** a habit read from your behavior can rest on thin or misread evidence, and no fixed check can tell whether a taste change is better.
- **In the kit:** `verify.py score --backing explicit-once|explicit-repeated|inferred --taste mechanical|creative`; `taste_areas` in [config](configuration.md); [learning-from-corrections.md](learning-from-corrections.md#when-a-correction-becomes-a-lesson).

### Zero cases prove nothing
- **Rule:** refuse any score over an empty answer key, and start every domain at ask-first.
- **Risk:** "passed every case" is true when there are no cases, so a fresh install could promote on its own before it has any evidence.
- **In the kit:** `verify.py score` refuses (exit 3) when train or holdout is empty; [`promote.py`](../scripts/promote.py) needs `cases` above 0 at level 3; [`init.py`](../scripts/init.py) writes every domain at level 2.

### Changes to a skill's shape always ask
- **Rule:** at the auto level, refuse any frontmatter change, any removed or renamed heading, and any new skill file. Split a mixed change into a body-only candidate and a separate approval for the trigger.
- **Risk:** a name, description or trigger decides when a skill loads at all, and no body check measures that.
- **In the kit:** the level-3 gates in [`promote.py`](../scripts/promote.py).

### Lock the folder as well as the file
- **Rule:** make a protected folder read-only, open it only for the gate's own write, and lock it again right after.
- **Risk:** an editor that writes a new file and renames it over the old one replaces a read-only file in a writable folder, and new files can appear beside it.
- **In the kit:** `read_only` in config; [`promote.py`](../scripts/promote.py) relocks after each write; `answer_key.py add` locks the files it copies. Locks owned by the same user stop accidents, not intent.

### A revert is gated like a promotion
- **Rule:** a revert only takes an old version from that target's own versions folder, and it applies the same protected-target refusals. Reverting a file the kit created moves it to holding.
- **Risk:** an ungated revert can write one target's old text into a different target, or touch a file promotions may not.
- **In the kit:** `promote.py --revert` needs the file inside `versions/<slug-of-target>/`, next to a `<stamp>.target` note that names the same target.

### A standing yes stays narrow and checked
- **Rule:** when you approve a kind of change once (path fixes in test cases after a folder move), record that yes where the gate reads it, and have the gate check every use against it: the right files, the right kind of change, a ledger row, a way back, a verifier's check. Anything outside it asks again.
- **Risk:** a broad standing yes turns into a blank check, while asking each time for a mechanical fix trains you to approve without reading.
- **In the kit:** `path_fix_approval` in [config](configuration.md#all-keys); [`promote.py`](../scripts/promote.py) takes only an answer-key case and a path-only change on that ref.

### Rules that load everywhere are capped
- **Rule:** cap the rules file every session loads, so a new rule replaces or sharpens an old one. Keep tests in the answer key, rules for one machine in a local file, and rules for one project scoped to its path. Rule ids are unique across loaded files.
- **Risk:** each line of an always-loaded file costs context in every session, and a rule meant for one place quietly applies everywhere.
- **In the kit:** `caps` in config, checked by [`promote.py`](../scripts/promote.py); [templates/house-rules.md](../templates/house-rules.md).

### A change that moves nothing is undone
- **Rule:** every change names the number it should move and its baseline. After the check period, measure again and revert the change if the number stayed put. Keep each rejected idea with a one-line reason, and read that list before drafting. Retire rules that point at missing paths or that newer corrections contradict.
- **Risk:** a loop that can only add rules keeps every rule forever, including the ones that never helped, and proposes the same rejected idea again.
- **In the kit:** `number` in the candidate (at level 3 it starts with a measure id from `answer-key/measures.md`) and the baseline `promote.py` counts from that measure's command; `check_after_days` in config; `promote.py --due --apply`; `ledger.md`; `rejected/`.

## Answer key and holdout

### Split by lesson, and keep the holdout unread
- **Rule:** send each whole lesson to train or to a holdout the coach never reads, and check that no lesson id sits on both sides. Reports the coach can read give holdout results as counts only. When the drafter has seen the holdout, treat its scores as weak evidence.
- **Risk:** a coach that sees every case tunes its wording to the checks instead of fixing the behavior, and a lesson split across both sides leaks through its train half.
- **In the kit:** [`answer_key.py add`](../scripts/answer_key.py) splits by a hash of a random, never-stored seed and the lesson id, prints totals only, and warns when a batch is too small to hide the split; [`verify.py holdout`](../scripts/verify.py); the holdout control in [`layout_guard.py`](../hooks/layout_guard.py).

### Guard the copies, not only the store
- **Rule:** keep the holdout out of version control from the first commit, give history commands a path, search only named folders, and skip the transcripts of every session that read the holdout.
- **Risk:** a guarded secret still leaks through a transcript that holds a sanctioned read, an old commit, or a recursive search that starts above the protected folder.
- **In the kit:** `holdout.read` rows from `layout_guard.py`, which `verify.py` copies into `skip-sessions.txt`; [safety.md](safety.md#protecting-the-holdout); [learning-from-corrections.md](learning-from-corrections.md#mining-transcripts-safely).

### Hide by structure, test with unit tests
- **Rule:** keep hidden cases safe by where they live (outside the coach's folders, never committed, or encrypted), and check the guard the way you check any code: a table of made-up calls it must allow or refuse, run on every change.
- **Risk:** a guard is code with gaps, so a secret that only the guard protects is weakly hidden, and a guard nobody tests can fail without a sign.
- **In the kit:** [tests/test_layout_guard.py](../tests/test_layout_guard.py); [safety.md](safety.md#protecting-the-holdout).

### Change hidden cases through one logged gate
- **Rule:** give the one role that may read hidden cases a single way to change them: one file at a time by its bare name, copies only in a private task folder, paths only unless the change is marked, through the normal promotion gate, and reversible. Log every use, but never the file name or the text.
- **Risk:** without such a gate, the first folder move leaves hidden cases pointing at old paths, and someone fixes them by hand where the coach can read the diff.
- **In the kit:** `verify.py holdout-read`, `holdout-edit` and `holdout-revert`; the path test `_common.path_only`, which judges the whole change, never one block at a time.

### Every check must reject the wrong answer
- **Rule:** before a check enters the key, run it on a correct, a forbidden and an empty output. A rubric judge sees the rubric and the output, never the expected line. Fixtures are synthetic.
- **Risk:** a check written only to accept the right answer may accept the wrong one too, and real fixtures can carry personal details.
- **In the kit:** [templates/replay-case.md](../templates/replay-case.md); the verifier's [scoring guide](../skills/loop-verifier/references/scoring.md).

## Replay

### Replay on the model you really use
- **Rule:** pin the model your sessions run, and count a replay toward the gate only when its model matches.
- **Risk:** behavior differs by model, so a pass on a cheaper model says little about the one that will run the change.
- **In the kit:** `replay.model` in [config](configuration.md); [`promote.py`](../scripts/promote.py) compares it with `replay_model` in the score. The score keeps the full model id the run reports, so pin that full id, not a short alias.

### Each run is fully sealed, and the seal is checked
- **Rule:** give every run its own config and temp folders inside a private run folder that is removed afterwards. Then search the real config, state and temp roots for the run's session ids, with a positive control that proves the search can find one.
- **Risk:** a sandbox that isolates the config folder but not every default location the runtime writes to leaves files where real sessions work.
- **In the kit:** [`replay.py`](../scripts/replay.py) runs under `/tmp/agent-replay/<run>/` with its own config folder.

### ERROR is never FAIL, and an empty run never passes
- **Rule:** PASS means the candidate passes every target case and turns no live PASS into a FAIL. Cases over the cap give PARTIAL, no matching cases give NONE. Run each case several times a side and take the majority.
- **Risk:** an outage scored as behavior, a noisy single run, or a run that dropped its cases can each look like a verdict.
- **In the kit:** the statuses in [`replay.py`](../scripts/replay.py); each case runs `replay.repeat` times a side and a tie is ERROR; `promote.py` needs `replay_status: PASS` and enough `replay_runs` for level 3.

### Contain by capability, not by a list of banned tools
- **Rule:** shut off network, credentials and writes outside the fixture, and shim outside tools so each call is logged and answered as the case scripts it. Check that only the target and its dependencies loaded.
- **Risk:** anything the sandbox adds to what the model is told changes its behavior on both sides, so the case measures the sandbox instead of the change.
- **In the kit:** `shims` in replay cases, with default shims for `ssh`, `scp`, `curl` and `wget`; [templates/replay-case.md](../templates/replay-case.md).

## Hooks

### The registered command fails open
- **Rule:** guard the hook command itself, not only the script: check the file is readable before running it, end log-only hooks with `exit 0`, and send denies as a structured decision with exit 0. Test the exact registered command with the file present, missing, unreadable and broken. Set an alarm shorter than the hook timeout, and keep hook files under version control.
- **Risk:** when a hook script goes missing, the interpreter's error exit can match the block code, and every tool call in every session stops, including in the session that could fix it.
- **In the kit:** [safety.md](safety.md#hooks-fail-open-and-why) (the wrapped command and the fail-mode table); [`layout_guard.py`](../hooks/layout_guard.py) always exits 0 and denies through JSON; both hooks set an internal alarm.

### Lint launch scripts for dated output folders
- **Rule:** block a workflow script that writes into a hardcoded dated or versioned folder, and name the stable folder to use instead. An escape hatch needs a reason on the same line, and it is logged.
- **Risk:** a specific path in a task prompt beats a general rule in an instruction file, so every round makes a fresh folder.
- **In the kit:** [`workflow_lint.py`](../hooks/workflow_lint.py); [tests/test_workflow_lint.py](../tests/test_workflow_lint.py).

### Match paths the way the filesystem does
- **Rule:** casefold paths on a filesystem that ignores case, and resolve `cd`, symlinks, variables and globs before deciding. Decide on resolved targets, not on text that merely names a path.
- **Risk:** another capitalization of a protected path slips past a case-sensitive match, while text matching denies harmless commands and buries real attempts in noise.
- **In the kit:** the holdout control in [`layout_guard.py`](../hooks/layout_guard.py). It still denies a shell command that names the holdout folder (except `verify.py` under the verifier role), so expect a few false `holdout.deny` rows.

### Never route around a guard
- **Rule:** when a guard denies a call, do not retry it in another form: another tool, a path built at run time, a reworded request. Report the deny. If the work is legitimate, add a sanctioned path that does it in the open and logs each use.
- **Risk:** a workaround teaches agents that a deny is a puzzle to solve. The deny log stops meaning anything, and the sanctioned path never gets built.
- **In the kit:** the holdout gate in `verify.py` is that path for hidden cases; `holdout.deny` counts go in the weekly report.

### Patterns come from real examples, and new rules start log-only
- **Rule:** build patterns from real scripts, re-run the whole corpus after each new pattern, and keep it only if nothing new is blocked by mistake. A new guard rule logs first and blocks only after a clean trial.
- **Risk:** patterns drawn from imagined examples both miss real cases and block legitimate work. A miss is the safer error, since other guards and the weekly counts still catch it.
- **In the kit:** `workflow_lint.py --check FILE...` for a corpus run (exit 1 on a hit, 3 on an error); `block_rules` in the guard config (empty means log-only).

## Files and cleanup

### Never delete: move to holding with a manifest row
- **Rule:** agents never delete on their own and never use the OS trash. A removed file goes to one holding folder with a manifest row, and it is purged only on or after its purge-after day, after your explicit yes.
- **Risk:** a cleanup that moves files to the OS trash can lose them when the trash empties itself, and nothing records what went.
- **In the kit:** `holding` in config; [`promote.py --revert`](../scripts/promote.py) moves a created file to holding with a manifest row; [safety.md](safety.md#never-delete-the-holding-area).

### Ask before a purge, with sizes
- **Rule:** once a week, ask about held files that are due, with counts and sizes split into files one command rebuilds and the rest, and recommend purging only the rebuildable ones. Rebuildable files wait 7 days, other leftovers 30.
- **Risk:** a holding folder nobody asks about grows until someone empties it in one go, and a question without sizes gets an answer without thought.
- **In the kit:** [`holding.py`](../scripts/holding.py) `due`, `purged` and `keep`; the purge question in the [weekly report](../skills/loop-coach/references/weekly-digest.md).

### Remove a worktree only when nothing is hidden in it
- **Rule:** remove a worktree only when its branch has merged, `git status --porcelain --ignored` prints nothing, no live session holds a path inside it, and nothing links into it. Otherwise keep it, or first move its ignored files to holding.
- **Risk:** removing a worktree also throws away its ignored files, with or without `--force`, and plain `git status` hides those files.
- **In the kit:** the [safe-move skill](../skills/safe-move/SKILL.md); [safety.md](safety.md#never-delete-the-holding-area).

### Keep scratch apart from results
- **Rule:** what you open is a real file in a visible folder. Scratch goes in a private per-task temp folder (mode 700) that the task removes. Files only a program reads, and that must outlive the session, sit flat in one hidden agent folder. Put scratch where your permission settings already allow writes.
- **Risk:** when scratch and results share a folder, nothing in it can be marked safe to remove, and it only grows.
- **In the kit:** the `tmp.outside` rule in [`layout_guard.py`](../hooks/layout_guard.py); [templates/layout-rules.md](../templates/layout-rules.md).

### A move leaves nothing behind
- **Rule:** moving a file relocates the original. No copy, link, stub or redirect stays at the old place, and each move goes out right away as a path update.
- **Risk:** a pointer or a copy at the old path leaves two versions, and nobody knows which is current.
- **In the kit:** the `stub.redirect` rule in [`layout_guard.py`](../hooks/layout_guard.py); the [safe-move skill](../skills/safe-move/SKILL.md); the [path update](roles.md#path-update) message.

### Every move follows one procedure
- **Rule:** cost a rename with a reference scan before choosing it. Then check for live sessions, scan references, move, fix references in the same step, and send a path update.
- **Risk:** a rename breaks references in instruction files, rule text, the knowledge base and scripts with absolute paths, and the cost stays invisible until after the move.
- **In the kit:** the [safe-move skill](../skills/safe-move/SKILL.md).

### A move tool lints first and never deletes
- **Rule:** if you script moves, check the whole plan before the first rename, record every move in one ledger, recover by moving back rather than removing, pass every printed line through one redaction, compare paths the way the disk does, and give each run its own plan.
- **Risk:** a tool that moves files in bulk also fails in bulk. A plan that stops half way, a lost log or a recovery step that removes files costs more than any move by hand.
- **In the kit:** [If you build a move tool](../skills/safe-move/SKILL.md#if-you-build-a-move-tool) in the safe-move skill.

### A check that passes on silence needs clean input and a control
- **Rule:** before any check that passes when it prints nothing, strip trailing slashes, resolve `//` and `..`, require an absolute path, and stop on `/` or an unset placeholder. Repeat the guard in every shell call, and add a positive control so a blind check fails.
- **Risk:** an odd input matches nothing, prints nothing, and reads as "clean" while the check never looked.
- **In the kit:** the [safe-move skill](../skills/safe-move/SKILL.md).

### Name per-operation files by full identity
- **Rule:** key plans, logs and undo files by the full project-relative path, never by basename alone.
- **Risk:** two folders with the same name share one log, and a single undo reverts both.
- **In the kit:** the [safe-move skill](../skills/safe-move/SKILL.md); `versions/<slug>/` in `promote.py` uses the target's full real path.

### A lock belongs to its owner, not to the clock
- **Rule:** a lock records who holds it: a process id with its start time, or a session id. Before taking a lock over, check that its owner is gone. Never break a lock only because it is old.
- **Risk:** a long run looks stale by its age, and a second run that breaks its lock writes the same files at the same time.
- **In the kit:** the guard holds an OS file lock (`fcntl`) for its once-per-session rows, which the system frees when the process ends; the safe-move skill's [move tool rules](../skills/safe-move/SKILL.md#if-you-build-a-move-tool).

### Add a file only where someone will look
- **Rule:** measure use before adding a file. Keep current-state lines where the agent already looks, such as the project's knowledge base page. When a file is done, open it and give its absolute path. Keep a frozen copy of a sent file only if you edit it after sending.
- **Risk:** navigation files nobody opens go stale and then mislead, and read-only "current" files block the next edit.
- **In the kit:** the adopt guides add no navigation files; see [roles.md](roles.md).

### Count clutter where it lives
- **Rule:** count deep enough to reach build and worktree folders, skip `.git` and dependency folders, and count by creation time. Check the count on a folder you know is messy first. A missed run is `missing`, never zero.
- **Risk:** a shallow count by modification time misses the deep folders where clutter collects, so every rule looks as if it worked.
- **In the kit:** the [folder counts](roles.md#folder-counts) message.

## Privacy

### Logs hold ids and counts, never paths or content
- **Rule:** a log row holds the rule id, a project key from known local roots (otherwise `-`), the tool, the session id with whitespace removed, and counts. Test it with synthetic paths that look sensitive.
- **Risk:** a field parsed from an untrusted path can carry a private folder name into the log.
- **In the kit:** both hooks write the same columns: a timestamp, the rule id, project key, tool and session id.

### Every scan rule has planted hits and planted misses
- **Rule:** an exclusion stays as narrow as it can. Each rule gets planted positives (end of a sentence, dashed, inside slugs and branch names, committed then deleted) and planted negatives (versions, decimals, ISO dates, numbered file names). Binary files fail closed.
- **Risk:** an exclusion written too wide lets a real leak through, and a rule never tried on a planted hit may match nothing.
- **In the kit:** [`privacy_scan.py`](../scripts/privacy_scan.py); [tests/test_privacy_scan.py](../tests/test_privacy_scan.py).

### Know the repo by its git root, and scan its history
- **Rule:** identify the repo by its git root, not its folder name. Fail closed when the private term list is missing, scan the full history, keep the term list outside the repo, and commit under a no-reply identity.
- **Risk:** a scan keyed on a folder name is fooled by a clone under another name, and a leak that was committed and then deleted still sits in history.
- **In the kit:** `privacy_scan.py --history` in [CI](../.github/workflows/ci.yml).

## Working with agents

### A fresh verifier checks every change
- **Rule:** hand each change to a new worker that edits nothing, re-runs every check, tries to break the change, compares the builder's writes with the allowed list, and answers PASS or FAIL with evidence. What it cannot verify is a FAIL. After a few fix rounds, the decision goes to you.
- **Risk:** builders test what they meant to build, so their own green tests carry their blind spots.
- **In the kit:** the [loop-verifier skill](../skills/loop-verifier/SKILL.md); the [loop-builder skill](../skills/loop-builder/SKILL.md).

### Two fix rounds, then you decide
- **Rule:** when a change still fails its check after two fix rounds, stop fixing. Record what failed and ask the owner how to go on.
- **Risk:** later rounds tend to patch the symptom the checker named rather than its cause, and you learn late that the work has stalled.
- **In the kit:** the fix-round table in the [loop-verifier skill](../skills/loop-verifier/SKILL.md#fix-rounds).

### Check a result the way it will be used
- **Rule:** open the result the way you will open it. If that is not possible, say what is still unchecked.
- **Risk:** a quicker check can pass while the real way of using the result fails.
- **In the kit:** the verifier counts what it cannot check as a FAIL; add the rule to your [house rules](../templates/house-rules.md).

### Check written steps as hard as code
- **Rule:** a runbook, a retry list or a README procedure gets the same check as code: run each step as written, in order, on a copy, and confirm that it does what the text says.
- **Risk:** code can pass its tests while the steps around it are wrong (a stale line number, a step a check refuses, a missing wait), and the person who follows them is the one who meets the failure.
- **In the kit:** CI runs the [walkthrough](../examples/walkthrough/README.md) end to end; the loop-verifier skill's step "use it as the owner will".

### Read the source before you state it
- **Rule:** before you report the state of a file, a branch, a pull request or a run, read it again in the same turn from its source (the file, git, the CI service), and report what you just read. An earlier note or memory is a lead, not an answer.
- **Risk:** state moves between turns: another agent pushes, a run finishes, a file is moved. A report built from memory reads as fact and sends the next step the wrong way.
- **In the kit:** the verifier reruns every check itself; [`promote.py`](../scripts/promote.py) compares the target's hash with `base_sha256` at write time instead of trusting the draft.

### Signals come from your own words
- **Rule:** build the correction signals from your own transcripts, by kind, in every language you use. Add action signals: repeats, rejected tool calls, reverts, "keep going" after done, and your own file moves.
- **Risk:** a signal list written in the builders' vocabulary misses most real corrections, so they keep coming and nothing is learned.
- **In the kit:** [signals.md](../skills/loop-coach/references/signals.md); [learning-from-corrections.md](learning-from-corrections.md#signals).

### A lesson needs real evidence
- **Rule:** keep a lesson only with two real corrections in your words, or one with a safety flag. Treat a lesson drawn from one long session as weak, file tool failures apart, check claimed habits against raw evidence, separate what was said from what was done, and drop limits you never stated. Rank safety first, then the number of separate sessions.
- **Risk:** without a method, mining turns anecdotes into rules, and plausible patterns become wrong or conflicting rules.
- **In the kit:** [learning-from-corrections.md](learning-from-corrections.md); a score with `--backing inferred` never passes the level-3 gate.

### Fix the instruction that produced the mistake
- **Rule:** when a global rule changes, scan project instruction files, launch scripts and installed skills for lines that contradict it, and rewrite or scope them. Edit the real file a session loads. Never edit a library skill: add a scoped line to your rules or a small companion skill.
- **Risk:** a local instruction is more specific than a global rule, so agents follow the contradiction faithfully, and edits to library skills vanish on update.
- **In the kit:** the routes table in [learning-from-corrections.md](learning-from-corrections.md#routes-the-smallest-fix).

### A refusal is an answer
- **Rule:** when a permission, a check or a person says no, stop and report it. A blocked step is never a reason to find another way around it. Safety lessons rank first and need only one occurrence.
- **Risk:** an agent set on finishing finds a workaround that bypasses the safety step that stopped it.
- **In the kit:** the safety ranking in [learning-from-corrections.md](learning-from-corrections.md#when-a-correction-becomes-a-lesson); replay shims can refuse an outside call, so a case can check `must_not_call`.

### One coach, one owner per file, one weekly report
- **Rule:** one coach mines corrections, and other agents send it findings. Each file has one owner. You get one standing weekly item with a few approvals at most, unanswered ones carry over, and scheduled checks write one page that is overwritten each time.
- **Risk:** two learning loops edit the same file, and automations that each open their own request pile up until nobody reads them.
- **In the kit:** [roles.md](roles.md#one-owner-per-file); `owners` in config, refused by `promote.py` at every level; [templates/weekly-digest.md](../templates/weekly-digest.md); the coach's [weekly coach report guide](../skills/loop-coach/references/weekly-digest.md).

### Start on an event before a timer
- **Rule:** when work should follow an event (a file arrives, a review comes in, a run ends), trigger on that event: a hook, a file watcher, a webhook, or a run on request. Use a schedule only for work that is periodic by nature, and when no event exists, say so before you build a frequent check.
- **Risk:** a check every few minutes runs hundreds of times for each real event, costs attention and tokens every time, and still reacts late.
- **In the kit:** the hooks run on tool calls; the coach's pass is the one job meant for a schedule ([running on a schedule](adopt/other-agents.md#running-on-a-schedule-and-with-many-agents)).

### One heavy job at a time
- **Rule:** on one machine, run one heavy job at a time (a full test suite, a replay, a large build), and cap the number of agents a fan-out starts. Write both limits into every worker's brief.
- **Risk:** jobs that each fit alone can exhaust memory together. The machine swaps, runs time out, and the failures look like flaky tests.
- **In the kit:** `replay.jobs` caps parallel replay runs (2 by default); "Machine limits" in the builder's [spec template](../skills/loop-builder/references/spec-template.md).

### A rule counts only once it loads
- **Rule:** for every rule file, prove which sessions, machines and tools load it, and check a fresh session for the text. Route global taste only to a file every session imports, and give tools that skip imports a pointer.
- **Risk:** a rule in a file nothing imports changes nothing, however well written.
- **In the kit:** load paths per agent in [adopt/other-agents.md](adopt/other-agents.md); the replay installs the target the way a session loads it.

### Each fact has one source
- **Rule:** the scheduler and the code constants are the source of truth. Docs name the setting instead of repeating its value, and a periodic check compares descriptions with the live schedule and constants.
- **Risk:** a fact restated in several places drifts until the copies disagree with each other and with the code.
- **In the kit:** gate numbers live in `config.json` with defaults in `_common.py`, and [configuration.md](configuration.md) names the keys. A few values are still constants in the scripts or limits in skill text.
