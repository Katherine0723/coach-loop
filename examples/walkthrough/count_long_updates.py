#!/usr/bin/env python3
"""The walkthrough's measure M01: how many status updates in ~/trail-notes/updates/ dated in the
last --days days (by the YYYY-MM-DD at the start of the file name) run over 120 words. It prints
one whole number and nothing else, as every measure command must. Toy data, standard library only.

Usage: count-long-updates.py [--days 7]
Today is env COACH_TODAY when it is set (the walkthrough's clock), else the real date.
"""
import datetime
import os
import sys

WORDS = 120


def main(argv):
    days = int(argv[argv.index("--days") + 1]) if "--days" in argv else 7
    raw = os.environ.get("COACH_TODAY", "")
    today = datetime.date.fromisoformat(raw) if raw else datetime.date.today()
    since = (today - datetime.timedelta(days=days - 1)).isoformat()
    folder = os.path.join(os.path.expanduser("~"), "trail-notes", "updates")
    count = 0
    for name in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
        if name.endswith(".md") and since <= name[:10] <= today.isoformat():
            with open(os.path.join(folder, name), encoding="utf-8") as fh:
                count += len(fh.read().split()) > WORDS
    print(count)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
