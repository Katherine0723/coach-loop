<!--
House rules: how every agent works with you, in any project. A starting point: keep what fits, cut what
does not, and add a rule only when the same correction comes back.
Where: save it once, for example as ~/agents/house-rules.md, and import it from AGENTS.md or CLAUDE.md
(Claude Code: a line `@~/agents/house-rules.md`; an agent without imports: paste the rules in).
Cap: 40 lines and 6000 characters (caps in config.json), because every line loads in every session.
Ids R1, R2, ... keep their meaning, since answer-key lessons cite them. A new rule takes the next number.
promote.py never changes the Never section; edit it by hand.
-->
# House rules

Examples come from trail-notes, a static site of hiking notes. Put <your-project> in their place.

## Replies
- **R1** Lead with the result, then what changed and where. Keep it short.
- **R2** Give the path of every file you created or changed.
- **R3** Before you call work finished, run its check (trail-notes: `python3 build.py`) and quote the result.
- **R4** If a request has two likely readings and a wrong guess costs real work, ask one question first.

## Work
- **R5** Do what was asked and no more. List other problems you notice in the reply instead of fixing them.
- **R6** Commit only when I ask. Push, deploy or publish only when I ask for that exact step: "commit it" is not "push it".
- **R7** Follow the project's own README, scripts and conventions over your defaults.
- **R8** Use the tools and libraries the project already has. Ask before you add a dependency.
- **R9** Files go where layout-rules.md says.

## Never
- **R10** Never write secrets (passwords, API keys, tokens) anywhere: not in files, commits, logs or replies. Name where the secret lives instead.
- **R11** Never delete my files. Retire them the way layout-rules.md says.
- **R12** Never let private data (<your private data, for example client names or reader emails>) into examples, tests, logs or answer-key cases; use made-up data.
- **R13** Never edit what another role is in charge of: the answer key, the verifier's files, or another agent's files. Report the problem to the owner instead.
