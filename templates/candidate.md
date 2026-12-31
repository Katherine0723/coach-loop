---
target: ~/agents/house-rules.md
domain: rules
lesson: L03
kind: length
producer: coach
backing: explicit-repeated
evidence: 3 corrections in 2 weeks
number: M01 status updates over 120 words per week
priority: 1
base_sha256: 6157e073e6d13734b460b2e181fa1055c5cfb7d8899567c72f8de7507046d2d9
change: cap status updates at 120 words
---
<<<<<<< FIND
- **R1** Lead with the result, then what changed and where. Keep it short.
=======
- **R1** Lead with the result, then what changed and where. Keep it short: a status update is 120 words or fewer.
>>>>>>> REPLACE

<!--
How to read a candidate. This comment is not part of the format, and promote.py ignores it.

Each target file gets one candidate, and the coach leaves the target itself alone. Name the file after the
target's slug, the name promote.py uses for the target's versions folder (the target's path plus a short
hash, so it differs per machine). Print it, never work it out by hand:
  SLUG=$(python3 "$COACH_KIT/scripts/_common.py" --slug ~/agents/house-rules.md)
This file is then $IMPROVE_HOME/candidates/$SLUG.candidate.md, its score is $SLUG.score next to it, and old
versions go to $IMPROVE_HOME/versions/$SLUG/.

The header starts on line 1 and ends at the second "---". Keep each value on one line.

| key | meaning |
|---|---|
| target | the live file to change; a leading ~ is your home |
| domain | the domain config.json gives the target (house-rules.md is in rules by default); promote.py refuses a mismatch, so leave it out if unsure |
| lesson | the answer-key lesson the change answers |
| kind | one word for the signal kind: clarity, duplicates, language, leftovers, length, look, placement, routing, scope or unfinished |
| producer | who drafted it: coach, or your name for a change you wrote yourself |
| backing | the coach's reading of the evidence: explicit-once, explicit-repeated or inferred. The verifier checks it and records its own value in the score, and level 3 goes by the score |
| evidence | how many signals, over what time |
| number | what the change should move, starting with a measure id from answer-key/measures.md (level 3 needs one). promote.py runs that measure's command when it promotes and records the count as the baseline; there is no baseline line. Leave it out when nothing can be counted: the ledger then says n/a and the change is never reverted on its own. After check_after_days, promote.py --due --apply counts again and reverts the change if the number did not move |
| undoes | only in an undo: the version stamp of a live change to the target that this candidate takes back; level 2 only |
| priority | 1 is the most important candidate this week; the weekly coach report asks about at most 3 |
| base_sha256 | the sha256 of the target when the coach drafted it, or none for a new file; promote.py refuses if the target changed since |
| change | one line for the ledger and the weekly coach report |

There is no taste line. For a target in taste_areas, the verifier's score says whether the change is
mechanical or creative, and only a mechanical one can reach level 3.

Under the header come one or more FIND and REPLACE blocks. Each FIND text must appear exactly once in the
target. An empty FIND with base_sha256 set to none creates a new file. Keep the changed lines at 10 or fewer
(max_changed_lines in config.json) and the added text at 2000 characters or fewer (max_added_chars). The verifier writes its score next to the candidate; editing the
candidate afterwards makes the score stale (candidate_sha256 no longer matches).

In this example base_sha256 is the hash of templates/house-rules.md as shipped, so it applies to an unchanged copy:
  mkdir -p ~/agents
  cp "$COACH_KIT/templates/house-rules.md" ~/agents/house-rules.md
  SLUG=$(python3 "$COACH_KIT/scripts/_common.py" --slug ~/agents/house-rules.md)
  cp "$COACH_KIT/templates/candidate.md" "$IMPROVE_HOME/candidates/$SLUG.candidate.md"
  python3 "$COACH_KIT/scripts/promote.py" --check "$IMPROVE_HOME/candidates/$SLUG.candidate.md" ~/agents/house-rules.md
The hash of any target: python3 -c 'import hashlib,sys; print(hashlib.sha256(open(sys.argv[1],"rb").read()).hexdigest())' <target>
-->
