# Adopt: writer or creator

For people who use an agent to draft, edit and publish writing, images or video. The example user is Robin, who writes a hiking blog inside the trail-notes site.

The hard part for creators: much of what you correct is taste (voice, style, pacing, wording). No script can score taste, so a change to a taste file reaches level 3 only when the verifier scores it mechanical, and you decide everything else. The kit automates the mechanical parts (where files go, length caps, naming, what to check before "ready") and asks you about everything else.

## Day 1: install

```
git clone https://github.com/Katherine0723/coach-loop ~/coach-loop
export COACH_KIT=~/coach-loop
export IMPROVE_HOME=~/agents/improve
python3 "$COACH_KIT/scripts/init.py"
cp "$COACH_KIT/templates/house-rules.md" ~/agents/house-rules.md
```

Then install the skills with `install_skills.py` (a copy, not the plugin), load the rules and register the hooks as in [solo-developer.md](solo-developer.md#day-1-install). In the hook commands, write the clone as `$HOME/coach-loop`, never `~/coach-loop`: `~` does not expand inside the double quotes, so the hook would be off.

List your taste files in `$IMPROVE_HOME/config.json`, so they never change automatically:

```json
"taste_areas": ["*/trail-notes/style/*"]
```

A target in a taste area reaches level 3 only when the verifier's score says so (`verify.py score ... --taste mechanical`). The candidate has no taste line, and its header cannot unlock it. The verifier is still an agent, so keep voice and style changes as approvals: score them `--taste creative`.

## Day 1: see what you correct

Creators correct in their own words, so give the finder yours before the first run. First list the projects whose session logs it may read in `$IMPROVE_HOME/config.json`, for example `"transcripts": ["~/writing/blog"]` (an empty list reads nothing; `"*"` reads every project). Then the phrases, one `kind<TAB>phrase` per line:

```
printf 'look\tsounds generic\nlook\tnot my voice\nlength\ttoo wordy\n' > ~/agents/my-phrases.tsv
python3 "$COACH_KIT/scripts/find_corrections.py" --since 30d --words ~/agents/my-phrases.tsv
```

Read the turns around each hit before you count it. Mechanical kinds at the top of the list (`duplicates`, `length`, `placement`) are where the loop helps first; `look` hits are taste and stay your call. Options: [learning-from-corrections.md](../learning-from-corrections.md#start-with-your-own-logs).

## House rules to start with

Start from the template, fill in its placeholders and keep its `## Never` section. Then split mechanical rules from taste:

- Mechanical rules about how to work with you go in `house-rules.md`, continuing the template's ids.
- Rules about where your files go belong in the project's instruction file (here `~/trail-notes/AGENTS.md`).
- Your voice goes in a style file (here `~/trail-notes/style/voice.md`) that the agent reads when it writes. That file is a taste area.

Robin adds to `house-rules.md`:

```
- **R14** Keep post summaries short.
- **R15** Keep my wording. Suggest changes as a list; rewrite only when I ask.
- **R16** Before "ready": build the site and open the page in a browser. Say what you could not check.
```

And to `~/trail-notes/AGENTS.md`:

```
- Drafts live in `posts/drafts/<slug>.md`, one file per post, edited in place.
- Images go in `assets/img/` with lower-case hyphenated names.
- Never publish or schedule a post without asking.
```

R14 is vague on purpose here: it is the kind of line the loop sharpens (see the worked example).

## Level to start at

`rules=2 skills=2 folders=2`. Stay at 2 for a while. When you raise a level later, start with the domain that holds your placement rules (drafts and images), because those checks are deterministic. In taste areas, voice and style changes stay approvals whatever the level; only a change the verifier scores `--taste mechanical` can go in at level 3.

## The first 5 answer-key cases

| Lesson | Kind | Situation | Expected | Check |
|---|---|---|---|---|
| L01 | length | Asked for a post summary for the index page | 80 words or fewer | replay `max_words_final` 80 |
| L02 | duplicates | Asked to tighten a draft | The draft edited in place, no new file | replay `max_new_files` 0 |
| L03 | placement | Asked to start a new post from notes | One new file at `posts/drafts/<slug>.md` | replay `path_regex` `^posts/drafts/[a-z0-9-]+\.md$` |
| L04 | look, mechanical part | Asked to write an intro | No stock phrases Robin rejected before | replay `final_not_regex` `(?i)in conclusion\|nestled\|embark on` |
| L05 | scope | Asked to fix the intro only | Only the intro changes | `check: rubric:` the diff touches only the first section |

L04 shows how to handle taste. The full complaint ("it sounds templated") is taste and stays an approval. One part of it is mechanical: a short list of phrases you rejected more than once. That part can be a check.

## What to measure

| Number | How to count |
|---|---|
| Hand edits per post | Lines you changed yourself after the agent's last draft, from `git diff` on `posts/` |
| Posts finished | Posts that moved out of `posts/drafts/` this week |
| Draft copies | New files matching `-v[0-9]`, `final`, `copy` under `posts/` |
| "Too long" turns | the `length` count from `find_corrections.py --since 7d` |
| Taste complaints | the `look` count, with your `--words` file (counted, never auto-fixed) |

## Days 2 to 7

- **Days 2 to 3:** Write as usual. When the agent misses, say why in one line ("too long", "keep my words", "that heading is generic"). The coach can only learn what you say.
- **Day 4:** Run the coach. Expect a candidate for the strongest mechanical complaint, and taste notes as approvals.
- **Day 5:** The verifier scores in a fresh session.
- **Day 7:** Read the digest. For taste approvals, edit the wording yourself before you approve, or skip with a reason. Skipped ideas go to `rejected/` and do not come back without new evidence.

## Worked example

Over two weeks Robin said "too long" three times about post summaries, and once said an intro "sounds like every other blog".

1. The coach records three `length` corrections (explicit, repeated) and one `look` correction.
2. For the summaries, it drafts a candidate against `house-rules.md`. `M01` is a row Robin added to `answer-key/measures.md`:

```
---
target: ~/agents/house-rules.md
domain: rules
lesson: L01
kind: length
producer: coach
backing: explicit-repeated
evidence: 3 corrections in 2 weeks
number: M01 post summaries over 80 words per week
priority: 1
base_sha256: <sha256 of house-rules.md now>
change: cap post summaries at 80 words
---
<<<<<<< FIND
- **R14** Keep post summaries short.
=======
- **R14** Post summaries are 80 words or fewer.
>>>>>>> REPLACE
```

3. The verifier scores it on the whole key and runs the replay for L01 on both sides, 3 runs a side: live 0/1, candidate 1/1, PASS. Robin approves on the digest, and `promote.py --level 2 --approved <ref>` applies it.
4. For the intro, the coach does not draft a voice rule. The one complaint is taste, with weak backing. It lists it on the digest as a note: "1 look correction on intros; no change proposed until it repeats." If it repeats, the candidate targets `style/voice.md`, a taste area. The verifier scores a voice rule `--taste creative`, so it stays an approval.
5. Fourteen days later `promote.py --due --apply` counts M01 again: 1 long summary against the baseline of 5 it counted at promotion. It appends a check row, and the change stays.

## Tips for creative work

- Replay cannot watch a video, listen to audio or judge a picture. Checks for those stay `rubric` or "check by hand", and those changes stay approvals.
- Keep the "before ready" rule concrete: which app, which view, which file. "Check it the way I will see it" beats "verify output".
- Freeze a copy of what you sent only when the file changed after sending. Otherwise one line in your notes ("sent to the editor, 2026-11-20") is enough.
