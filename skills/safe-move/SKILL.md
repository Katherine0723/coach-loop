---
name: safe-move
description: Relocates or renames a file or folder while keeping everything that refers to it working. Confirms nothing is using the path, searches for each spelling of it, gets a plan approved, moves with mv and never copies, repairs references in the same step, sends a path update, verifies the result and watches for drift afterwards. Use it whenever an agent moves or renames a file or folder, cleanups and renames the owner already did by hand included. Not for renaming symbols in code, and not for deleting files.
license: MIT
---

# Safe move

A move counts as done when:

- every reference to the old path now names the new one,
- every file arrived, and the counts at the new place match the plan,
- the old path stays empty in the weeks after.

A broken move gives no warning when it happens, so the steps below look for the damage on purpose. Tools: a POSIX shell, `git`, `grep` or `rg`, and `lsof`.

## When to ask first

| Case | What you do |
|---|---|
| A file an agent created in this same session | Go ahead with this skill, no question needed |
| The owner's files, another agent's files, or anything a live session has open | Ask before moving, and show the plan from step 4 |
| A tracked file renamed as part of a code change | Scan for the old path, fix what you find in that same change, and send a path update when a hit lives outside the repo |
| A move the owner already made by hand | Do steps 3, 6, 7 and 8 for it. Never move it back, and never leave a link at the old place |

Some paths never move: anything a live session or running server depends on, an agent tool's own config folders, the shared rules folder and the root of the knowledge base (imports, links and hooks fail there without a sound), and folders that belong to other people. Point a link at those instead.

Messages, plans and logs hold paths and counts. File contents never go in them.

## Step 1: pin the two paths and the run

Shell variables are gone after each call, so start every call with this block. A check that is happy with empty output learns nothing when its input is wrong, so bad input has to stop the call.

```sh
FROM=/abs/path/now; TO=/abs/path/next; RUN=YYYY-MM-DD
case $RUN in ""|YYYY-MM-DD) echo "halt: set RUN to today's date, with -2, -3 for a later run that day" >&2; exit 1;; esac
for p in "$FROM" "$TO"; do
  case $p in
    ""|/abs/path/now|/abs/path/next) echo "halt: fill in FROM and TO first" >&2; exit 1;;
    /) echo "halt: the root folder is off limits" >&2; exit 1;;
    */|*//*|*/./*|*/../*|*/.|*/..) echo "halt: tidy $p (no trailing slash, no //, no . or ..)" >&2; exit 1;;
    /*) ;;
    *) echo "halt: $p has to begin with /" >&2; exit 1;;
  esac
done
if [ ! -e "$FROM" ] && [ ! -e "$TO" ]; then echo "halt: FROM and TO are both missing" >&2; exit 1; fi
TAG=$(printf %s "${FROM#"$HOME"/}" | tr -c 'A-Za-z0-9._-' '_')
WORK=/tmp/agent-move-$TAG
mkdir -p "$WORK" && chmod 700 "$WORK"
```

`TAG` is built from the whole path rather than the last part, so two folders that happen to share a name get separate plans and separate undo logs.

## Step 2: is anything using it?

Look, but do not act: no killing, no signals, no typing into another program.

```sh
lsof -n 2>/dev/null | awk -v p="$FROM" 'index($0, p) {print $2, $1}' | sort -u   # pid and name of anything working or reading inside
find "$FROM" -type f -mmin -60 ! -path '*/.git/*' 2>/dev/null | head -5           # files written within the hour
```

Treat the path as in use when any of these is true:

- a process has its working folder, or an open file, under it;
- a file in it changed during the past hour;
- an agent session made a tool call that named it in the past 48 hours;
- an editor or notes app has a tab open on something inside;
- a terminal app is set to reopen a pane there.

When it is in use, say which process or session holds it and ask the owner to close it. Once they say it is closed, run this step again.

## Step 3: find every reference

A path gets written in many ways. Search for all of them.

| Spelling | Example with `FROM=$HOME/trail-notes/drafts` |
|---|---|
| absolute | `/path/to/you/trail-notes/drafts` |
| with the home shortcut | `~/trail-notes/drafts` and `$HOME/trail-notes/drafts` |
| from the project or repo root | `drafts/` |
| from the notes or knowledge-base root | `trail-notes/drafts` |
| the plain name, when a file is renamed | `ridge-walk.md` (scripts glue paths together from pieces) |

```sh
{ printf '%s\n' "$FROM"
  case $FROM in "$HOME"/*) printf '%s\n' "~/${FROM#"$HOME"/}" "\$HOME/${FROM#"$HOME"/}";; esac
} > "$WORK/spellings.txt"
# then add by hand: the repo-relative and notes-relative spellings, plus the plain name for a renamed file
rg -n -F --hidden --no-ignore -f "$WORK/spellings.txt" -g '!.git' -g '!node_modules' -g '!*.log' -g '!holdout' ROOT1 ROOT2 > "$WORK/hits.txt"
cut -d: -f1 "$WORK/hits.txt" | sort -u | wc -l      # how many files mention it
```

- Search roots: your projects, the notes or knowledge-base folder, every agent's instruction files and skill folders, shell startup files, scheduler configs (cron, launchd, systemd) and editor settings. Without `rg`, use `grep -rnF -f "$WORK/spellings.txt" --exclude-dir=.git --exclude-dir=node_modules --exclude-dir=holdout ROOT1 ROOT2`.
- Leave the answer key's hidden cases out, as both commands do: they sit in a folder named `holdout`, and a scan that prints their lines puts them in your session, where the coach may later read it. Only the verifier looks there (step 6).
- Throw away a hit when the path carries on with a letter, a digit, `-` or `_` right after it: `drafts-old` is not `drafts`.
- Text search misses some links. Also look for symlinks that land inside `FROM` (list them with `find ROOT -type l` and compare each one's `realpath`), redirect pages, git repos and linked worktrees inside it (`git -C REPO worktree list`), `.git` pointer files and remotes aimed into it, and scripts that locate files from their own position (`../..`, or `dirname` applied twice).
- Show the scan can see. Add one spelling you know is used somewhere and confirm it turns up. A scan that has never found anything proves nothing.
- Keep the counts. Hits under `$FROM/` travel with the folder. Hits elsewhere belong to whoever owns those files (step 6).

## Step 4: plan, then ask

- Save the plan as a new file for this run, `STATE_FOLDER/plan-$TAG-$RUN.tsv` (RUN from step 1), and never add rows to an older plan: its finished rows name sources that are gone. `STATE_FOLDER` must outlive this session: use the files agent's own folder, or else the project's hidden agent folder. The plan's columns, in this order:

  ```
  action	source	destination	files	bytes	reason
  ```

  `action` is one of `mv`, `holding`, `wait`, `ask` or `keep`.
- Each file belongs to one row, and one only. The file and byte totals must equal `find "$FROM" -type f | wc -l` and `du -sk "$FROM"`.
- Send the plan path to the knowledge agent if there is one, so it can count the pages and links the move affects. When there is no knowledge agent, count the notes and knowledge-base links to `$FROM` yourself and write that number into the plan.
- Show the owner the plan path, the top level as it is and as it will be, whoever holds the path now, and a single numbered list of questions, each with the default you recommend.
- Work on one project at a time. An approval given hours or days ago is stale: redo steps 2 to 4.

## Step 5: move

- Repeat step 2 just before moving. A path that became busy since the plan stays at `wait`.
- Check the whole plan before the first `mv`, reading its rows in the order they will run: each source exists, each destination is free or emptied by an earlier row, no row sits inside another row's source, no two rows share a destination, and no row touches a path that never moves. If one row fails, move nothing and fix the plan.
- Move with this helper and nothing else. It refuses to overwrite, makes parent folders, confirms the result and appends each move to the undo log:

```sh
LOG=STATE_FOLDER/undo-$TAG-$RUN.tsv
touch "$LOG" && chmod 600 "$LOG"
move_one() {
  src=${1%/}; dst=${2%/}
  if [ -e "$dst" ] || [ -L "$dst" ]; then echo "halt: $dst is already there" >&2; return 1; fi
  mkdir -p "$(dirname "$dst")" || return 1
  mv -n "$src" "$dst" || return 1
  if [ -e "$src" ] || [ ! -e "$dst" ]; then echo "halt: $src did not arrive at $dst" >&2; return 1; fi
  printf '%s\t%s\n' "$src" "$dst" >> "$LOG"
}
```

- Use `mv`, never `cp`. The one exception is a frozen copy of a file that already went out to someone. Leave no symlink, stub or redirect page where the file used to be, and keep away from the OS trash.
- Removing something means moving it with `move_one` into the holding folder (`holding` in `$IMPROVE_HOME/config.json`, default `~/.local/share/coach-loop/holding`) and adding one row to its `MANIFEST.tsv`, in the column order its header line gives: the day, the old location, the new location, the size in bytes, the reason, and the first day it may be purged: 7 days out for a rebuildable file (a virtual environment, `node_modules`, build output), with a reason that starts with `rebuildable`; 30 days out for other agent leftovers; `never` for the owner's files. The coach's weekly report asks before anything is purged.
- Git: move a linked worktree with `git worktree move`. After you move a repo, run `git -C "$TO" worktree repair` with each of its linked worktrees.
- Remove a worktree only when four things hold: its branch is merged, `git -C WT status --porcelain --ignored` is empty, no process uses it, and nothing links into it. Ignored files count, because `git worktree remove` takes them along; put them in holding with manifest rows first, or leave the worktree be. Then run `git worktree remove WT`, never with `--force`.
- Before any `chmod`, write the current modes down so an undo can put them back.
- To undo, walk the log from its last row to its first and move each destination back to its source with `move_one`.

## Step 6: repair references and send the path update

None of this waits for a later step: it is part of the move, and the report comes after.

- Repair the references that are yours: any line naming the path in the moved project's instruction files, links inside the moved folder (relative links are better), paths hardcoded in scripts, and git remotes (`git remote set-url`).
- If there is a knowledge agent, send it a path update with one `old` and `new` pair for each moved folder prefix or renamed file. If there is none, repair the notes and knowledge-base links yourself and list each `file:line` you changed in your report, under the same message:

```
path update
old: ~/trail-notes/drafts/
new: ~/trail-notes/posts/
undo: <path of the undo log>
why: published notes leave drafts
```

- Every other owner of a hit gets their own `file:line` list (skills, memory files, scheduled jobs, other agents' files). Records stay as written: never edit logs, manifests or another agent's reports.
- Answer-key cases that name the old path are test cases, not records. Fix them as candidates: a train case through `promote.py --level 2` once the verifier scored the draft, a holdout case only by the verifier: send it the old and new path pair, and it finds the cases with `verify.py holdout` and fixes each with `verify.py holdout-edit`. When the owner gave a standing yes for path fixes (config `path_fix_approval`), use that ref for path-only fixes; anything more asks the owner again.
- A running session keeps the paths it loaded. Give the owner a list of sessions to relaunch from the new place: every holder from step 2, and every session that loaded a file you changed.
- With a knowledge agent, the move is finished when it confirms its links are repaired. When there is no knowledge agent, the move is finished when your report lists every notes and knowledge-base link you repaired.

## Step 7: verify

Before you call it finished, every item here must hold:

- For each row of the undo log, the source is gone and the destination exists. This prints nothing when all is well:
  ```sh
  while IFS="$(printf '\t')" read -r src dst; do
    [ -e "$src" ] && echo "still there: $src"; [ -e "$dst" ] || echo "missing: $dst"
  done < "$LOG"
  ```
- Files now at the new place, plus the holding rows, add up to the file count in the plan.
- Rerun the step 3 scan: the only hits left are records and paths the plan marked `keep`.
- `git worktree list --porcelain` has no `prunable` line.
- You opened each moved current file and gave the owner its absolute new path.
- The scratch folder is gone: `rm -r "$WORK"`.

## Step 8: watch for drift

Put one row per moved prefix (date, FROM, TO) on the files agent's watch list, or on your own list when there is no files agent. At every weekly check, test each row:

- `FROM` is still absent. A resumed session can recreate the old path from what it remembers.
- A scan for `FROM` finds only records.
- No tool call has named `FROM` since the move.
- `TO` has gained no version copies (`_v2`, `-final`, `.bak`) and no dated folders.

When a check fails, trace who wrote it and fix the cause (a skill default, a launch script, an instruction file, a memory line) rather than the files. Drop the row after a clean week with no holders left.

## If you build a move tool

The shell pieces above are enough for a move now and then. When moves are frequent, a small tool pays for itself. These are the rules a tool needs, each learned from a check that failed without it:

- **Lint the plan before any move.** Read the rows in run order and check them all first, as in step 5. A plan refused whole is easy to fix; a run that stops half way leaves files in two places.
- **Keep one ledger.** A tool that moves often needs one append-only record: a row with the run id before each rename, marked done after it. Undo, resume and the drift watch all read that file, so they never disagree about what moved.
- **Recover without deleting.** After a crash, compare the ledger with the disk. A row started but not marked done means looking at both paths. Put files back with the same move helper and a plan of its own, and send leftovers to holding with a manifest row. A recovery step that says `rm` will one day remove the only copy.
- **Redact every printed line.** If some folders hold names that must not leave the machine (customer names, people's names, account ids), pass every line the tool prints, and every file it writes for people, through one redaction function, messages from git and other programs included. Test it with a planted fake name, then search all output for it.
- **Compare paths as the disk does.** On a disk that ignores case, `Notes/` and `notes/` are one folder: casefold and normalize Unicode before comparing, move a case-only rename in two steps through a temporary name, and stop when a plan spells a path differently from the disk.
- **Check a lock by its owner.** A lock records who holds it: a process id with its start time, or a session id. Take it over only when that owner is gone. A long move looks stale by its age, and breaking its lock on a timeout lets two runs move the same files.
- **Write one plan per run.** A new run gets a new plan file, as in step 4. A reused plan mixes two runs in one undo, and its finished rows fail the lint.

## Lessons

<!-- Lessons the owner approved for the move tool. One line each: the lesson, then (date, evidence). Install and upgrade this skill with $COACH_KIT/scripts/install_skills.py, which keeps this section; a plain copy of the kit's skills or a plugin update overwrites it. -->
