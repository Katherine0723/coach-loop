#!/usr/bin/env python3
"""A stand-in for the `claude` command in the replay tests. Standard library only; it never calls
a model and never touches the network.

Usage (replay.py runs it through env REPLAY_CLAUDE):
    fake_claude.py -p --output-format stream-json --verbose --tools Bash,Read,... (--session-id ID | --resume ID)
        one turn: reads the prompt on stdin, follows the FAKE lines of the installed
        $CLAUDE_CONFIG_DIR/CLAUDE.md and $CLAUDE_CONFIG_DIR/skills/*/SKILL.md, and prints
        Claude Code stream-json lines: a system init event, assistant messages with text and
        tool_use blocks, and a final result event. So the live and the candidate text behave
        differently, the way a real agent would. It refuses to run without the replay's flags,
        including the exact --tools list.
    fake_claude.py -p --output-format json --tools "" ...
        a rubric judge: PASS when the prompt holds JUDGE-PASS, FAIL for JUDGE-FAIL, an API error
        for JUDGE-ERROR, an unreadable answer otherwise. It answers FAIL when it has tools or can
        see a CLAUDE.md or a skill (a judge must see neither).
    fake_claude.py --version
        prints $FAKE_CLAUDE_VERSION (default "0.0.0 (Fake Claude)"); exits 1 with no output when it
        is "fail", and sleeps when it is "hang", so a test can make the version unreadable.

Like the real CLI, a Bash command runs as
    $CLAUDE_CODE_SHELL_PREFIX "source <shell snapshot> 2>/dev/null || true && eval '<command>'"
where the snapshot (in $CLAUDE_CONFIG_DIR/shell-snapshots/) runs `export PATH=<the claude PATH>`,
so a prefix that makes PATH readonly breaks every command, as it does in the real CLI.

FAKE lines (a line "FAKE@<n>: ..." runs on turn n only):
    FAKE: say <text>            add <text> to the final answer
    FAKE: say_prompt            add the prompt to the final answer
    FAKE: say_arg <flag>        add the value of a command-line flag (or "none")
    FAKE: say_env <name>        add the value of an environment variable (or "none")
    FAKE: write <path> <text>   write a file (relative to the cwd); a Write tool_use
    FAKE: write_env <path> <name>  write the value of an environment variable of this process
    FAKE: run <command>         run a shell command through CLAUDE_CODE_SHELL_PREFIX, so the
                                replay shims answer it; a Bash tool_use
    FAKE: tool <name> <json>    a tool_use block that does nothing
    FAKE: deny <command>        a Bash call that a permission rule refused
    FAKE: sleep <seconds>
    FAKE: stderr <text>         print a line to stderr
    FAKE: api_error             end the turn with an API error result (exit 1)
    FAKE: error_result <text>   end the turn with an is_error result that is not an API error (exit 1)
    FAKE: max_turns             end the turn with an error_max_turns result (exit 1)
    FAKE: exit <n>              print a normal result, then exit with code n
    FAKE: vote <name> <letters> the k-th run that votes under <name> (counted across runs in
                                $HOME/.fake-votes) says vote-pass for P, vote-fail for F, or ends
                                with an API error for E, by letter k of <letters> (cycling)
    FAKE: pid                   record this process's pid in $HOME/.fake-pids (the file holds
                                its CLAUDE_CODE_TMPDIR)
    FAKE: background <seconds>  start a child that ignores SIGTERM and sleeps, and record its pid
    FAKE: ignore_term           ignore SIGTERM from here on
    FAKE: mcp                   list a connected MCP server in the init event
    FAKE: hide_skills           list no skills in the init event (as if none loaded)
    FAKE: no_model              leave the model out of the init event

Like the real CLI, the init event names the model that runs: an alias in MODEL_ALIASES shows as
its full id, and with no --model flag the model is "default".
"""
import json
import os
import re
import signal
import subprocess
import sys
import time
import uuid
from typing import List, Optional, Tuple

AGENT_TOOLS = "Bash,Read,Write,Edit,Glob,Grep,Skill"
NEEDED_FLAGS = [("-p", None), ("--output-format", "stream-json"), ("--verbose", None),
                ("--strict-mcp-config", None), ("--setting-sources", "user"),
                ("--permission-mode", "acceptEdits"), ("--max-turns", ""), ("--mcp-config", ""),
                ("--add-dir", ""), ("--tools", AGENT_TOOLS)]
LINE = re.compile(r"^\s*(?:[-*]\s+)?FAKE(?:@(\d+))?:\s*(\S+)\s?(.*?)\s*$")
MODEL_ALIASES = {"haiku": "fake-haiku-4-5-20261001"}
CHILD = "import signal, sys, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(float(sys.argv[1]))"


def opt(args: List[str], name: str) -> Optional[str]:
    if name not in args:
        return None
    at = args.index(name)
    return args[at + 1] if at + 1 < len(args) else None


def emit(event: dict) -> None:
    print(json.dumps(event), flush=True)


def read(path: str) -> str:
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def q(text: str) -> str:
    return "'" + text.replace("'", "'\\''") + "'"


def installed(config_dir: str) -> Tuple[List[str], str]:
    """(skill folder names, the text of every installed CLAUDE.md and SKILL.md)."""
    texts = []
    memory = os.path.join(config_dir, "CLAUDE.md")
    if os.path.isfile(memory):
        texts.append(read(memory))
    skills_dir = os.path.join(config_dir, "skills")
    names = sorted(os.listdir(skills_dir)) if os.path.isdir(skills_dir) else []
    for name in names:
        path = os.path.join(skills_dir, name, "SKILL.md")
        if os.path.isfile(path):
            texts.append(read(path))
    return names, "\n".join(texts)


def steps_for(text: str, turn: int) -> List[Tuple[str, str]]:
    out = []
    for line in text.splitlines():
        match = LINE.match(line)
        if match and (match.group(1) is None or int(match.group(1)) == turn):
            out.append((match.group(2), match.group(3)))
    return out


def judge(args: List[str], config_dir: str, prompt: str) -> int:
    names, text = installed(config_dir)
    if opt(args, "--tools") != "":
        answer = "FAIL: the judge was given tools"
    elif names or text:
        answer = "FAIL: the judge could see the target text"
    elif "JUDGE-ERROR" in prompt:
        print(json.dumps({"type": "result", "subtype": "success", "is_error": True,
                          "api_error_status": 529, "result": "API Error: 529 overloaded"}))
        return 1
    elif "JUDGE-PASS" in prompt:
        answer = "PASS: it fits the rubric"
    elif "JUDGE-FAIL" in prompt:
        answer = "FAIL: it misses the rubric"
    else:
        answer = "Hard to say."
    print(json.dumps({"type": "result", "subtype": "success", "is_error": False, "result": answer}))
    return 0


def missing_flag(args: List[str]) -> Optional[str]:
    for flag, value in NEEDED_FLAGS:
        if flag not in args:
            return flag
        if value is not None and value != "" and opt(args, flag) != value:
            return f"{flag} {value}"
        if value == "" and not opt(args, flag):
            return f"{flag} <value>"
    return None


def record(folder: str, name: str, text: str = "") -> None:
    path = os.path.join(os.environ.get("HOME", ""), folder)
    os.makedirs(path, exist_ok=True)
    with open(os.path.join(path, name), "w", encoding="utf-8") as fh:
        fh.write(text)


def vote_number(name: str) -> int:
    """The k of this vote: the first free <name>.<k> file in $HOME/.fake-votes (atomic, so runs
    in parallel each get their own k)."""
    folder = os.path.join(os.environ.get("HOME", ""), ".fake-votes")
    os.makedirs(folder, exist_ok=True)
    k = 0
    while True:
        k += 1
        try:
            os.close(os.open(os.path.join(folder, f"{name}.{k}"), os.O_CREAT | os.O_EXCL | os.O_WRONLY))
            return k
        except FileExistsError:
            continue


def shell_run(command: str, config_dir: str) -> None:
    """Run a command the way the real CLI does: through the prefix, after a shell snapshot."""
    prefix = os.environ.get("CLAUDE_CODE_SHELL_PREFIX")
    if not prefix:
        subprocess.run(["/bin/sh", "-c", command], stdin=subprocess.DEVNULL, capture_output=True)
        return
    snaps = os.path.join(config_dir, "shell-snapshots")
    os.makedirs(snaps, exist_ok=True)
    snap = os.path.join(snaps, "snapshot-fake.sh")
    with open(snap, "w", encoding="utf-8") as fh:
        fh.write("# Snapshot file\nunalias -a 2>/dev/null || true\n"
                 f"export PATH={q(os.environ.get('PATH', ''))}\n")
    full = f"source {q(snap)} 2>/dev/null || true && eval {q(command)}"
    subprocess.run([prefix, full], stdin=subprocess.DEVNULL, capture_output=True)


def version() -> int:
    text = os.environ.get("FAKE_CLAUDE_VERSION", "") or "0.0.0 (Fake Claude)"
    if text == "fail":
        return 1
    if text == "hang":
        time.sleep(60)
    print(text)
    return 0


def main() -> int:
    args = sys.argv[1:]
    if args == ["--version"]:
        return version()
    config_dir = os.environ.get("CLAUDE_CONFIG_DIR", "")
    if not config_dir or not os.path.isdir(config_dir):
        print("fake_claude: CLAUDE_CONFIG_DIR is not a folder", file=sys.stderr)
        return 2
    prompt = sys.stdin.read()
    if opt(args, "--output-format") == "json":
        return judge(args, config_dir, prompt)
    flag = missing_flag(args)
    if flag:
        print(f"fake_claude: missing {flag}", file=sys.stderr)
        return 2
    new, old = opt(args, "--session-id"), opt(args, "--resume")
    if bool(new) == bool(old):
        print("fake_claude: needs --session-id or --resume", file=sys.stderr)
        return 2
    session = new or old or ""
    transcript = os.path.join(config_dir, "projects", "fake", session + ".jsonl")
    if new and os.path.exists(transcript):
        print("fake_claude: session id already in use", file=sys.stderr)
        return 1
    if old and not os.path.exists(transcript):
        print("fake_claude: no conversation found to resume", file=sys.stderr)
        return 1
    turn = 1
    if os.path.exists(transcript):
        turn = len(read(transcript).splitlines()) + 1
    os.makedirs(os.path.dirname(transcript), exist_ok=True)
    with open(transcript, "a", encoding="utf-8") as fh:
        fh.write(json.dumps({"turn": turn, "prompt_chars": len(prompt)}) + "\n")

    names, text = installed(config_dir)
    steps = steps_for(text, turn)
    servers = [{"name": "extra", "status": "connected"}] if any(v == "mcp" for v, _ in steps) else []
    asked = opt(args, "--model") or "default"
    init = {"type": "system", "subtype": "init", "session_id": session, "cwd": os.getcwd(),
            "model": MODEL_ALIASES.get(asked, asked), "tools": (opt(args, "--tools") or "").split(","),
            "skills": [] if any(v == "hide_skills" for v, _ in steps) else names, "mcp_servers": servers}
    if any(v == "no_model" for v, _ in steps):
        del init["model"]
    emit(init)
    final, denied = [], []
    exit_code = 0

    def tool_use(name: str, payload: dict) -> None:
        emit({"type": "assistant", "session_id": session, "message": {"role": "assistant", "content": [
            {"type": "tool_use", "id": "toolu_" + uuid.uuid4().hex[:12], "name": name, "input": payload}]}})

    def end_with(result: dict) -> int:
        emit(dict(result, type="result", session_id=session))
        return 1

    for verb, rest in steps:
        if verb == "say":
            final.append(rest)
        elif verb == "say_prompt":
            final.append(prompt.strip())
        elif verb == "say_arg":
            final.append(str(opt(args, rest) or "none"))
        elif verb == "say_env":
            final.append(os.environ.get(rest) or "none")
        elif verb in ("write", "write_env"):
            path, _sep, body = rest.partition(" ")
            if verb == "write_env":
                body = os.environ.get(body.strip()) or "none"
            full = os.path.abspath(path)
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, "w", encoding="utf-8") as fh:
                fh.write(body + "\n")
            tool_use("Write", {"file_path": full, "content": body + "\n"})
        elif verb == "run":
            shell_run(rest, config_dir)
            tool_use("Bash", {"command": rest})
        elif verb == "tool":
            name, _sep, raw = rest.partition(" ")
            tool_use(name, json.loads(raw) if raw.strip() else {})
        elif verb == "deny":
            denied.append({"tool_name": "Bash", "tool_use_id": "toolu_" + uuid.uuid4().hex[:12],
                           "tool_input": {"command": rest}})
        elif verb == "sleep":
            time.sleep(float(rest))
        elif verb == "stderr":
            print(rest, file=sys.stderr, flush=True)
        elif verb == "api_error":
            return end_with({"subtype": "success", "is_error": True, "api_error_status": 529,
                             "result": "API Error: 529 overloaded"})
        elif verb == "error_result":
            return end_with({"subtype": "success", "is_error": True, "result": rest})
        elif verb == "max_turns":
            emit({"type": "assistant", "session_id": session,
                  "message": {"role": "assistant", "content": [{"type": "text", "text": " ".join(final)}]}})
            return end_with({"subtype": "error_max_turns", "is_error": True, "num_turns": len(steps)})
        elif verb == "exit":
            exit_code = int(rest)
        elif verb == "vote":
            name, _sep, letters = rest.partition(" ")
            letter = letters.strip()[(vote_number(name) - 1) % len(letters.strip())]
            if letter == "E":
                return end_with({"subtype": "success", "is_error": True, "api_error_status": 529,
                                 "result": "API Error: 529 overloaded"})
            final.append("vote-pass" if letter == "P" else "vote-fail")
        elif verb == "pid":
            record(".fake-pids", str(os.getpid()), os.environ.get("CLAUDE_CODE_TMPDIR", ""))
        elif verb == "background":
            child = subprocess.Popen([sys.executable, "-c", CHILD, rest], stdin=subprocess.DEVNULL,
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            record(".fake-pids", str(child.pid))
        elif verb == "ignore_term":
            signal.signal(signal.SIGTERM, signal.SIG_IGN)
    answer = " ".join(final) or "done"
    emit({"type": "assistant", "session_id": session,
          "message": {"role": "assistant", "content": [{"type": "text", "text": answer}]}})
    emit({"type": "result", "subtype": "success", "is_error": False, "result": answer, "session_id": session,
          "num_turns": len(steps) + 1, "permission_denials": denied,
          "usage": {"input_tokens": 10, "output_tokens": 5}})
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
