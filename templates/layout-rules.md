<!--
Layout rules: the place each kind of file belongs, for all your agents and projects. A starting point: change it to fit your folders.
Where: save it once, for example as ~/agents/layout-rules.md, and import it from AGENTS.md or CLAUDE.md
next to house-rules.md. Cap: 25 lines and 4000 characters (caps in config.json).
Ids L1, L2, ... keep their meaning; a new rule takes the next number. If another agent owns this file, add
an owners entry in config.json; the coach then sends it findings instead of drafting changes.
-->
# Layout rules

Examples come from trail-notes (`~/projects/trail-notes/`). Put <your-project> in their place.

- **L1** Each project has one folder, such as `~/projects/<your-project>/`. New files go inside a project, never loose in `~` or a catch-all folder like `~/Downloads`.
- **L2** One current file per topic, changed in place. When a new version replaces a finished one, move the old file to the project's `superseded/` folder under its old name (`superseded/` keeps finished versions; anything retired or deleted goes to the holding folder, L6). No `-v2`, `_final` or `.bak` copies beside the current file.
- **L3** Source stays where the project keeps it (trail-notes: posts in `posts/`, photos in `images/`). Generated files go only in the build folder (`site/`).
- **L4** A job that runs again overwrites its own output folder. No dated or numbered copies such as `site-2026-11-20/` or `run2/`.
- **L5** Throwaway files a task makes (downloads, test output) go under `/tmp/agent-<task>/`, and the task cleans that folder up before it ends.
- **L6** To retire a file, move it into the holding folder, `~/.local/share/coach-loop/holding/`, and add a row to its `MANIFEST.tsv` in the same columns as the rows above it. Nothing is deleted. A finished version that a new one replaced goes to `superseded/` instead (L2).
- **L7** Move or rename with the safe-move skill, or by hand: list what links to the old path, move the file, then fix those links before you finish. Leave no copy or redirect page at the old path.
- **L8** File names: lower case and hyphens, no spaces. A dated file starts with YYYY-MM-DD, like `posts/2026-11-20-ridge-loop.md`.
