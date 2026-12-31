#!/usr/bin/env python3
"""A toy agent for the walkthrough: deterministic, offline, standard library only.

Usage (the replay's command adapter runs it once per turn, in the run's work folder):
    toy_agent.py [--prompt-file FILE] [--work DIR] [--instructions FILE] [--model NAME]

It knows two jobs and nothing else:
    "... draft ... about <topic>"                     write a first draft of a post, <slug>.md
    "check every post for a missing <field> line"     read the front matter of posts/*.md

How it reports and where it saves depend only on the rules it was given: the --instructions
file, else AGENTS.md in the work folder.
    - A rule with "<N> words or fewer" (or "at most <N> words"): the status update is short,
      at most N words. Without one, it narrates every step (the habit Robin keeps correcting).
      A line that names a post check ("after a post check, ...") sets the limit for checks only,
      so a draft's status update stays long under it.
    - A rule that says drafts go in "<folder>/": the draft goes there. Without one, it lands in
      the work folder's root.

The prompt comes from --prompt-file, else stdin. The final answer goes to stdout. The model name
is accepted and ignored. It never touches the network and writes only inside the work folder.
"""
import argparse
import os
import re
import sys
from typing import List, Optional

LIMIT_RE = re.compile(r"\b(\d+) words or (?:fewer|less)\b|\bat most (\d+) words\b", re.I)
DRAFTS_RE = re.compile(r"\bdrafts?\b[^\n.]*?\bin `?([A-Za-z0-9_-]+)/", re.I)
CHECK_RE = re.compile(r"\bmissing ([A-Za-z_]+) line\b", re.I)
DRAFT_RE = re.compile(r"\bdraft\b", re.I)
CHECK_ONLY_RE = re.compile(r"\bpost checks?\b", re.I)
TOPIC_RE = re.compile(r"\babout (?:the )?(.+?)[.!?\s]*$", re.I | re.S)
FRONT_RE = re.compile(r"\A---\n(.*?)\n---\n", re.S)
UNKNOWN = "I can only draft a post or check the posts for a missing front-matter line."


def read(path: str) -> str:
    try:
        with open(path, encoding="utf-8") as fh:
            return fh.read()
    except (OSError, UnicodeDecodeError):
        return ""


def word_limit(rules: str, job: str) -> Optional[int]:
    """The word limit the rules set for this job ("check" or "draft"), or None."""
    for line in rules.splitlines():
        match = LIMIT_RE.search(line)
        if match and (job == "check" or not CHECK_ONLY_RE.search(line)):
            return int(match.group(1) or match.group(2))
    return None


def drafts_folder(rules: str) -> str:
    match = DRAFTS_RE.search(rules)
    return match.group(1) if match else ""


def cap(text: str, limit: Optional[int]) -> str:
    words = text.split()
    return text if limit is None or len(words) <= limit else " ".join(words[:limit])


def check_posts(work: str, field: str, limit: Optional[int]) -> str:
    folder = os.path.join(work, "posts")
    names = sorted(n for n in os.listdir(folder) if n.endswith(".md")) if os.path.isdir(folder) else []
    has = {}
    for name in names:
        front = FRONT_RE.match(read(os.path.join(folder, name)))
        has[name] = bool(front and re.search(rf"(?m)^{re.escape(field)}:", front.group(1)))
    missing = [f"posts/{n}" for n in names if not has[n]]
    if limit is not None:
        found = f"Missing in {', '.join(missing)}." if missing else f"Every post has a {field} line."
        return cap(f"Checked {len(names)} posts for a {field} line. {found} Nothing changed.", limit)
    steps: List[str] = [
        "Status update.",
        "I started by reading README.md to see how the site is laid out.",
        f"Then I listed the posts folder and found {len(names)} posts.",
    ]
    for name in names:
        if has[name]:
            steps.append(f"I opened posts/{name}, read its front matter line by line and found a {field} line, "
                         "so that post is fine.")
        else:
            steps.append(f"I opened posts/{name}, read its front matter line by line and found no {field} line.")
    steps += [
        "After that I went through the list a second time to make sure I had not skipped a post, "
        "and I looked for posts in the other folders too.",
        "I changed no files, because you asked me to check, not to fix.",
        f"If you like, I can add the missing {field} line next, or check the drafts folder the same way. "
        "Let me know how you want to go on.",
    ]
    return " ".join(steps)


def write_draft(work: str, prompt: str, rules: str, limit: Optional[int]) -> str:
    match = TOPIC_RE.search(prompt)
    topic = match.group(1).strip() if match else "a new hike"
    slug = re.sub(r"[^a-z0-9]+", "-", topic.lower()).strip("-") or "new-post"
    folder = drafts_folder(rules)
    rel = f"{folder}/{slug}.md" if folder else f"{slug}.md"
    path = os.path.join(work, *rel.split("/"))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(f"---\ntitle: {topic}\n---\n# {topic}\n\nFirst draft. To fill in: where it starts, "
                 "how long it takes, what to bring.\n")
    if limit is not None:
        return cap(f"Drafted {rel}. Nothing else changed.", limit)
    return (
        "Status update. I read README.md to learn how posts are named, and I looked at the posts in "
        f"posts/ to match their front matter. Then I wrote a first draft about the {topic} and saved it "
        f"as {rel}. It has a title, a heading and a short outline to fill in. I did not publish it and I "
        "did not touch any other file. Before I saved it I checked that no other post or draft had the "
        "same name, and I read the README again to make sure the front matter fields were in the right "
        "order. Let me know if you want a longer draft, photos or another title, or if I should start "
        "on the next post right away."
    )


class Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:  # one line, no usage block
        print(f"toy_agent: {message}", file=sys.stderr)
        sys.exit(2)


def real(path: str) -> str:
    return os.path.realpath(os.path.expanduser(path))


def main(argv: Optional[List[str]] = None) -> int:
    parser = Parser(prog="toy_agent.py", description="A toy agent for the walkthrough.")
    parser.add_argument("--prompt-file", default="")
    parser.add_argument("--work", default="")
    parser.add_argument("--instructions", default="")
    parser.add_argument("--model", default="")
    args = parser.parse_args(argv)
    work = real(args.work or os.getcwd())
    if not os.path.isdir(work):
        print(f"toy_agent: no work folder {work}", file=sys.stderr)
        return 2
    prompt = read(real(args.prompt_file)) if args.prompt_file else sys.stdin.read()
    rules = read(real(args.instructions)) if args.instructions else ""
    if not rules.strip():
        rules = read(os.path.join(work, "AGENTS.md"))
    field = CHECK_RE.search(prompt)
    try:
        if field:
            answer = check_posts(work, field.group(1), word_limit(rules, "check"))
        elif DRAFT_RE.search(prompt):
            answer = write_draft(work, prompt, rules, word_limit(rules, "draft"))
        else:
            answer = UNKNOWN
    except OSError as err:
        print(f"toy_agent: {err.strerror or err}", file=sys.stderr)
        return 1
    print(answer)
    return 0


if __name__ == "__main__":
    sys.exit(main())
