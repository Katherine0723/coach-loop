#!/usr/bin/env python3
"""Create an improve home: the folder the coach, the verifier and promote.py share.

Usage:
    init.py [--home DIR]      (else env IMPROVE_HOME, else ./improve)

Creates LEVEL (every domain at 2), config.json, ledger.md (header only), answer-key/README.md
(the lesson format), answer-key/measures.md (the numbers a level-3 change must move; read-only
with the rest of the key), correction-phrases.tsv (the phrases find_corrections.py looks for;
add your own), skip-sessions.txt, and the empty folders answer-key/train, answer-key/holdout,
candidates, versions, rejected, inbox and replays (each with a .gitkeep). The files come from
../templates next to this script. It never overwrites a file: each path prints as
"created <path>" or "kept <path>", so running it again is safe. A new home is mode 700.
A kept config.json that is broken, or a link that points nowhere, is reported (exit 2).
At the end the config read_only paths (the answer key by default) are locked: every write bit
is removed. answer_key.py add and promote.py open the key for their own writes; to edit
measures.md by hand, follow the chmod steps in it.
"""
import os
import sys
from typing import List, Optional

sys.dont_write_bytecode = True
SCRIPT_DIR = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, SCRIPT_DIR)

import _common as c  # noqa: E402

SCRIPT = "init"
TEMPLATES = os.path.join(os.path.dirname(SCRIPT_DIR), "templates")
FILES = (  # (path in the improve home, template name)
    ("LEVEL", "LEVEL"),
    ("config.json", "config.json"),
    ("ledger.md", "ledger.md"),
    ("answer-key/README.md", "answer-key-README.md"),
    ("answer-key/measures.md", "measures.md"),
    ("correction-phrases.tsv", "correction-phrases.tsv"),
)
FOLDERS = ("answer-key/train", "answer-key/holdout", "candidates", "versions", "rejected", "inbox", "replays")


def parse(argv: List[str]) -> Optional[str]:
    home, args = None, list(argv)
    while args:
        arg = args.pop(0)
        if arg in ("-h", "--help"):
            print(__doc__)
            sys.exit(0)
        if arg == "--home":
            if not args:
                raise c.CoachError("--home needs a value")
            home = args.pop(0)
        elif arg.startswith("--home="):
            home = arg.split("=", 1)[1]
        else:
            raise c.CoachError(f"unknown argument {arg}; usage: init.py [--home DIR]")
    return home


def run(argv: List[str]) -> int:
    home = c.improve_home(parse(argv))
    c.refuse_test_home(home)
    sources = {name: os.path.join(TEMPLATES, name) for _path, name in FILES}
    missing = [p for p in sources.values() if not os.path.isfile(p)]
    if missing:
        raise c.CoachError(f"missing template {missing[0]}")
    if os.path.exists(home) and not os.path.isdir(home):
        raise c.CoachError(f"{home} exists and is not a folder")
    if os.path.isdir(home):
        print(f"kept {home}/")
    else:
        c.make_dirs(os.path.dirname(home))
        os.mkdir(home, 0o700)
        os.chmod(home, 0o700)
        print(f"created {home}/")
    for rel in FOLDERS:
        path = os.path.join(home, rel)
        if os.path.isdir(path):
            print(f"kept {path}/")
            continue
        c.make_dirs(path)
        c.write_text(os.path.join(path, ".gitkeep"), "")
        print(f"created {path}/")
    for rel, name in FILES:
        path = os.path.join(home, rel)
        if os.path.lexists(path):
            print(f"kept {path}")
            continue
        with open(sources[name], "rb") as fh:
            c.write_bytes(path, fh.read())
        print(f"created {path}")
    skip = os.path.join(home, "skip-sessions.txt")
    if os.path.lexists(skip):
        print(f"kept {skip}")
    else:
        c.write_text(skip, c.SKIP_HEADER)
        print(f"created {skip}")
    cfg = c.load_config(home)  # a kept config.json with a typo is reported now, not at the first promotion
    c.lock_read_only(cfg, home)  # the answer key starts locked: only answer_key.py and promote.py open it
    sys.stdout.flush()  # the hint comes last, after the created and kept lines, even through a pipe
    print(f"next: export IMPROVE_HOME={home} (and COACH_KIT, this clone), list the projects the coach may read in "
          "config.json \"transcripts\", then count your corrections: "
          "python3 \"$COACH_KIT/scripts/find_corrections.py\" --since 14d", file=sys.stderr)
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
