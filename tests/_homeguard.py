"""Every test module imports this first. It refuses to run the tests unless HOME is inside a temp
folder. At exit it is a tripwire: it fails the run when, while the tests ran, a file was written or
changed (its mtime moved past the start) that is one of:
  - in the real login home's agent folders (AGENT_FOLDERS), a file named in KIT_NAMES (SKILL.md and
    the rules and instruction file names the kit lists), or a .md file in a folder named in KIT_DIRS
    (skills, rules, agents, commands, prompts, instructions, output-styles), outside the agents' own
    runtime folders (RUNTIME_DIRS: projects, tool-results, todos, sessions, caches, plans, memory...);
  - any file in the kit's own home paths (KIT_PATHS: the default guard log and holding folder);
  - any file in the repo, outside .git and __pycache__.
It does not see deletions, .json files, other file kinds, the agents' runtime folders, or any other
path on the machine."""
import atexit
import os
import pwd
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMP = ("/tmp", "/var/tmp", "/var/folders")  # /var/folders holds the per-user temp folders on macOS
AGENT_FOLDERS = (".claude", ".agents", ".codex", ".cursor", ".gemini", ".copilot", ".config")
KIT_PATHS = (".cache/coach-guard.tsv", ".local/share/coach-loop")
KIT_NAMES = {"SKILL.md", "CLAUDE.md", "CLAUDE.local.md", "AGENTS.md", "AGENTS.override.md", "GEMINI.md",
             "copilot-instructions.md", ".cursorrules", "house-rules.md", "layout-rules.md"}
KIT_DIRS = {"skills", "rules", "agents", "commands", "prompts", "instructions", "output-styles"}
RUNTIME_DIRS = {"projects", "tool-results", "todos", "sessions", "session-env", "shell-snapshots", "statsig",
                "debug", "ide", "paste-cache", "cache", "caches", "logs", "file-history", "backups", "chats",
                "plans", "memory", "skills-cursor", "plugins", "extensions"}
REPO_SKIP = {".git", "__pycache__"}


def temp_roots():
    roots = set(TEMP) | {tempfile.gettempdir()}
    if os.environ.get("TMPDIR"):
        roots.add(os.environ["TMPDIR"])
    return {os.path.realpath(r).rstrip(os.sep) for r in roots}


def under_temp(path):
    full = os.path.realpath(path)
    return any(full.startswith(root + os.sep) for root in temp_roots())


def kit_file(folder, name):
    """True for a file in an agent folder that a kit test could write."""
    return name in KIT_NAMES or (name.endswith(".md") and bool(KIT_DIRS & set(folder.split(os.sep))))


def changed_since(stamp, top, agent=False):
    """Files under top (or top itself) with an mtime past stamp; in an agent folder only kit_file
    ones, outside RUNTIME_DIRS."""
    out = []
    if os.path.isfile(top):
        return [top] if os.path.getmtime(top) > stamp else []
    for folder, dirs, names in os.walk(top):
        dirs[:] = [d for d in dirs if d not in (RUNTIME_DIRS if agent else REPO_SKIP)]
        for name in names:
            path = os.path.join(folder, name)
            if os.path.islink(path) or (agent and not kit_file(os.path.relpath(folder, top), name)):
                continue
            try:
                if os.path.getmtime(path) > stamp:
                    out.append(path)
            except OSError:
                continue
    return out


def changes(stamp, login):
    """Every watched file (see the module docstring) changed since stamp."""
    found = [p for rel in AGENT_FOLDERS if os.path.exists(os.path.join(login, rel))
             for p in changed_since(stamp, os.path.join(login, rel), agent=True)]
    found += [p for top in [os.path.join(login, rel) for rel in KIT_PATHS] + [ROOT] if os.path.exists(top)
              for p in changed_since(stamp, top)]
    return found


def watch(stamp, login):
    found = changes(stamp, login)
    if found:
        sys.stdout.flush()
        print("coach-loop tests: files outside the temp HOME changed during the run (a test wrote there?): "
              + ", ".join(sorted(found)[:20]), file=sys.stderr)
        sys.stderr.flush()
        os._exit(1)


HOME = os.environ.get("HOME", "")
if not (os.path.isabs(HOME) and under_temp(HOME)):
    print(f"coach-loop tests: HOME is {os.path.realpath(HOME) if HOME else '(unset)'}, not a temp folder, so no "
          'test runs; run them as HOME="$(mktemp -d)" python3 -m unittest discover -s tests', file=sys.stderr)
    sys.stderr.flush()
    os._exit(2)

if not getattr(sys, "_coach_homeguard", False):  # once per process, however many modules import it
    sys._coach_homeguard = True
    LOGIN = pwd.getpwuid(os.getuid()).pw_dir
    if not under_temp(LOGIN):
        atexit.register(watch, time.time(), LOGIN)
