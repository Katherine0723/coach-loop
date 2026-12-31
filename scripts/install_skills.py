#!/usr/bin/env python3
"""Install or upgrade the kit's skills in a skills folder, keeping the lessons promoted into them.

Usage:
    install_skills.py --to DIR [--only NAME ...] [--adopt] [--home DIR]

DIR is a skills folder: a project's own (<project>/.claude/skills/, the default the README uses,
so the skills load only in that project) or your personal one (~/.claude/skills/). Each kit skill:

  installed     not in DIR yet: its folder is copied, and its SKILL.md gains a frontmatter
                metadata block (kit: coach-loop, the kit's version and kit_sha256, the sha256 of
                its text above "## Lessons") that marks it as this kit's copy
  upgraded      the copy in DIR is this kit's (its metadata says so) and its text above
                "## Lessons" is still what was installed: the old folder moves to the holding
                folder with a MANIFEST.tsv row, the clone's folder is copied in, and the old
                "## Lessons" section (every lesson promote.py added) replaces the new one's
  up to date    nothing to do
  skipped       a folder of that name that is not this kit's copy (your own safe-move, say),
                or one this kit installed whose text above "## Lessons" changed since (a
                promotion or a hand edit outside Lessons): merge those by hand. --adopt treats a
                plain copy (no metadata, as `cp -R` made) as this kit's: it is held and replaced,
                and its "## Lessons" section is kept
  waits         a change to its SKILL.md still waits for its 14-day check in the improve home's
                ledger (--home, else IMPROVE_HOME): upgrade it after the check, since a revert
                refuses a file that changed since its promotion

It never deletes: everything it replaces goes to the holding folder (config holding of the
improve home, else ~/.local/share/coach-loop/holding). It prints one line per skill.
Exit codes: 0 ok (skips included), 2 refused or usage error.
"""
import datetime
import hashlib
import json
import os
import re
import shutil
import sys
from typing import Dict, List, Optional, Tuple

sys.dont_write_bytecode = True
SCRIPT_DIR = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, SCRIPT_DIR)

import _common as c  # noqa: E402

SCRIPT = "install_skills"
KIT = os.path.dirname(SCRIPT_DIR)
LESSONS_RE = re.compile(r"(?m)^## Lessons[ \t]*$")
FRONT_RE = re.compile(r"\A---[ \t]*\n(.*?)\n---[ \t]*\n", re.S)
USAGE = "usage: install_skills.py --to DIR [--only NAME ...] [--adopt] [--home DIR]"


def kit_version() -> str:
    with open(os.path.join(KIT, ".claude-plugin", "plugin.json"), encoding="utf-8") as fh:
        return str(json.load(fh).get("version", "0"))


def split_skill(text: str) -> Tuple[str, str, str]:
    """(frontmatter block with its --- lines, body above ## Lessons, the ## Lessons section on)."""
    match = FRONT_RE.match(text)
    front, rest = (match.group(0), text[match.end():]) if match else ("", text)
    lessons = LESSONS_RE.search(rest)
    return (front, rest[: lessons.start()], rest[lessons.start():]) if lessons else (front, rest, "")


def body_sha(body: str) -> str:
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def metadata(front: str) -> Dict[str, str]:
    """The block-style metadata keys of a frontmatter (two-space indented key: value lines)."""
    out, inside = {}, False
    for line in front.split("\n"):
        if re.match(r"^metadata:\s*$", line):
            inside = True
        elif inside and re.match(r"^  [A-Za-z_][\w-]*:", line):
            key, value = line.strip().split(":", 1)
            out[key] = value.strip().strip('"')
        elif inside and line.strip():
            inside = False
    return out


def with_metadata(front: str, sha: str) -> str:
    """The frontmatter with this kit's metadata block in place of any it had."""
    lines, out, skip = front.rstrip("\n").split("\n"), [], False
    for line in lines[:-1]:  # the closing --- goes back after the block
        if re.match(r"^metadata:\s*$", line):
            skip = True
            continue
        if skip and (line.startswith("  ") or not line.strip()):
            continue
        skip = False
        out.append(line)
    out += ["metadata:", "  kit: coach-loop", f'  version: "{kit_version()}"', f'  kit_sha256: "{sha}"', "---"]
    return "\n".join(out) + "\n"


def holding_for(home: str) -> str:
    import promote  # holding_dir: the same folder promote.py --revert holds files in
    return promote.holding_dir(c.load_config(home) if os.path.isdir(home) else dict(c.DEFAULTS), home)


def waiting(home: str, skill_md: str) -> bool:
    """True when a change to this SKILL.md still waits for its check in the home's ledger."""
    if not os.path.isfile(os.path.join(home, "ledger.md")):
        return False
    import promote
    target = c.canonical(skill_md)
    return any(promote.same_target(row, target) for row, _stamp, _check in promote.open_checks(c.ledger_entries(home)))


def hold_folder(holding: str, folder: str, why: str) -> str:
    """Move a whole skill folder into the holding folder, with one MANIFEST.tsv row."""
    c.make_dirs(holding, unlock=False)
    with c.folder_lock(holding):
        dest = c.unique_path(os.path.join(holding, f"{os.path.basename(folder)}.{c.stamp_now()}"), "")
        manifest = os.path.join(holding, "MANIFEST.tsv")
        text = c.read_text(manifest) if os.path.isfile(manifest) else c.MANIFEST_HEADER
        if text and not text.endswith("\n"):
            text += "\n"
        size = sum(os.path.getsize(os.path.join(r, n)) for r, _d, ns in os.walk(folder) for n in ns)
        day = c.today()
        row = [day.isoformat(), folder, dest, str(size), why, (day + datetime.timedelta(days=30)).isoformat()]
        staged = c.stage_bytes(manifest, (text + "\t".join(row) + "\n").encode("utf-8"), unlock=False)
        try:
            shutil.move(folder, dest)
        except BaseException:
            c.remove_file(staged, unlock=False)
            raise
        c.commit_staged(staged, manifest, unlock=False)
    return dest


def install_one(name: str, dest_root: str, holding: str, home: str, adopt: bool) -> str:
    source = os.path.join(KIT, "skills", name)
    target = os.path.join(dest_root, name)
    new_text = c.read_text(os.path.join(source, "SKILL.md"))
    new_front, new_body, new_lessons = split_skill(new_text)
    if not os.path.exists(target):
        shutil.copytree(source, target, symlinks=True)
        c.write_text(os.path.join(target, "SKILL.md"), with_metadata(new_front, body_sha(new_body)) + new_body + new_lessons)
        return "installed"
    skill_md = os.path.join(target, "SKILL.md")
    if os.path.islink(target) or not os.path.isfile(skill_md):
        return "skipped: not a skill folder this kit installed; move it aside and run again"
    old_front, old_body, old_lessons = split_skill(c.read_text(skill_md))
    meta = metadata(old_front)
    if meta.get("kit") != "coach-loop" and not adopt:
        return "skipped: a folder of that name that is not this kit's copy (--adopt treats a plain copy as one)"
    if meta.get("kit") == "coach-loop" and meta.get("kit_sha256") != body_sha(old_body):
        return "skipped: its text above ## Lessons changed since it was installed; merge it by hand"
    if meta.get("kit") == "coach-loop" and old_body == new_body and meta.get("version") == kit_version():
        return "up to date"
    if waiting(home, skill_md):
        return "waits: a change to it waits for its check in the ledger; upgrade it after the check"
    held = hold_folder(holding, target, f"replaced by install_skills.py with the kit's {kit_version()}")
    shutil.copytree(source, target, symlinks=True)
    lessons = old_lessons or new_lessons
    c.write_text(skill_md, with_metadata(new_front, body_sha(new_body)) + new_body + lessons)
    kept = sum(1 for line in old_lessons.split("\n") if line.startswith("- "))
    return f"upgraded: {kept} lesson line(s) kept; the old folder is {c.display(held)}"


def run(argv: List[str]) -> int:
    args, to, only, adopt, home_arg = list(argv), None, [], False, None
    while args:
        arg = args.pop(0)
        if arg in ("-h", "--help"):
            print(__doc__)
            return 0
        if arg in ("--to", "--only", "--home"):
            if not args:
                raise c.CoachError(f"{arg} needs a value")
            value = args.pop(0)
            to, home_arg = (value, home_arg) if arg == "--to" else (to, value if arg == "--home" else home_arg)
            if arg == "--only":
                only.append(value)
        elif arg == "--adopt":
            adopt = True
        else:
            raise c.CoachError(USAGE)
    if not to:
        raise c.CoachError(USAGE)
    c.refuse_test_env()
    names = sorted(n for n in os.listdir(os.path.join(KIT, "skills"))
                   if os.path.isfile(os.path.join(KIT, "skills", n, "SKILL.md")))
    unknown = [n for n in only if n not in names]
    if unknown:
        raise c.CoachError(f"no kit skill {unknown[0]}; the kit has {', '.join(names)}")
    dest_root = c.real(to)
    if c.inside(dest_root, KIT):
        raise c.CoachError("install into your own skills folder, never into the kit clone")
    os.makedirs(dest_root, exist_ok=True)
    home = c.improve_home(home_arg)
    holding = holding_for(home)
    for name in only or names:
        print(f"{name}: {install_one(name, dest_root, holding, home, adopt)}")
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    try:
        return run(sys.argv[1:] if argv is None else argv)
    except c.CoachError as err:
        return c.fail(SCRIPT, str(err), err.code)
    except OSError as err:
        return c.fail(SCRIPT, c.os_error_text(err))


if __name__ == "__main__":
    sys.exit(main())
