"""Tests for scripts/find_corrections.py: it finds correction-like user turns in Claude Code and
Codex logs, keeps the skip list closed, honors --since, --words, --agent, --json and --limit,
reads its phrases from the improve home's correction-phrases.tsv or the kit's (which init.py copies
and signals.md quotes), keeps the words typed after IDE context, flags repeated requests, survives
malformed lines, never writes a file and never prints a traceback."""
import calendar
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _homeguard  # noqa: E402,F401  (first: a temp HOME only, and the home watched)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
FIND = os.path.join(SCRIPTS, "find_corrections.py")
INIT = os.path.join(SCRIPTS, "init.py")
KIT_TSV = os.path.join(ROOT, "templates", "correction-phrases.tsv")
SIGNALS = os.path.join(ROOT, "skills", "loop-coach", "references", "signals.md")
KINDS = ("clarity", "duplicates", "language", "leftovers", "length", "look", "placement", "routing",
         "scope", "unfinished")
CLEAR_ENV = ("IMPROVE_HOME", "COACH_ROLE", "COACH_TODAY", "COACH_HOLDING", "COACH_TEST", "REPLAY_MODEL",
             "COACH_HOOKS_CONFIG")
sys.dont_write_bytecode = True

TODAY = "2026-11-20"
STAMP = "2026-11-19T09:30:00.000Z"
MTIME = calendar.timegm((2026, 11, 19, 12, 0, 0))


def fake_id(ch):
    """A session id in UUID shape, made of one hex letter."""
    return f"{ch * 8}-{ch * 4}-4{ch * 3}-8{ch * 3}-{ch * 12}"


S_ONE, S_TWO, S_CODEX, S_OLD, S_SKIP, S_GUARD = (fake_id(ch) for ch in "abcdef")


def user(text, session, stamp=STAMP, **extra):
    line = {"type": "user", "sessionId": session, "timestamp": stamp, "message": {"role": "user", "content": text}}
    line.update(extra)
    return json.dumps(line)


def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def kit_phrases():
    """The (kind, phrase) lines of the kit's phrase file."""
    lines = [line for line in read(KIT_TSV).splitlines() if line.strip() and not line.startswith("#")]
    return [tuple(part.strip() for part in line.split("\t")) for line in lines]


def text_block(text):
    return {"type": "text", "text": text}


OPENED = "<ide_opened_file>The user opened the file /work/notes.md in the IDE.</ide_opened_file>"
SELECTED = '<ide_selection path="/work/notes.md">\nbe concise, wrong model\n</ide_selection>'


def codex_user(text, stamp=STAMP):
    return json.dumps({"timestamp": stamp, "type": "response_item",
                       "payload": {"type": "message", "role": "user", "content": [{"type": "input_text", "text": text}]}})


class FindCorrectionsTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = os.path.realpath(tmp.name)
        self.home = os.path.join(self.root, "home")
        self.improve = os.path.join(self.root, "improve")
        self.work = os.path.join(self.root, "work")
        for folder in (self.home, self.improve, self.work):
            os.makedirs(folder)
        self.scope(["*"])  # every project; the transcripts tests narrow it (R14)
        self.claude = os.path.join(self.home, ".claude", "projects", "trail-notes")
        self.codex = os.path.join(self.home, ".codex", "sessions", "2026", "11", "19")

    def scope(self, folders, home=None):
        """config transcripts in the improve home (a config.json init.py made keeps its other keys)."""
        path = os.path.join(home or self.improve, "config.json")
        data = json.loads(read(path)) if os.path.isfile(path) else {}
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if os.path.exists(path):
            os.chmod(path, 0o600)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(dict(data, transcripts=folders), fh)

    def write(self, path, lines):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("".join(line + "\n" for line in lines))
        os.utime(path, (MTIME, MTIME))
        return path

    def run_find(self, *args, env=None, flags=(), script=FIND):
        full = {k: v for k, v in os.environ.items() if k not in CLEAR_ENV}
        full.update({"HOME": self.home, "COACH_TEST": "1", "COACH_TODAY": TODAY})
        full.update(env or {})
        return subprocess.run([sys.executable, *flags, script, *args], cwd=self.work, env=full,
                              capture_output=True, text=True, timeout=60)

    def run_ok(self, *args, **kw):
        out = self.run_find("--home", self.improve, *args, **kw)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertNotIn("Traceback", out.stderr)
        return out

    def assertMissing(self, out, text="record the counts as missing, not 0"):
        self.assertEqual(out.returncode, 1, out.stdout + out.stderr)
        self.assertIn(text, out.stderr)
        self.assertNotIn("total", out.stdout)
        self.assertNotIn("Traceback", out.stderr)

    def hits(self, *args, **kw):
        return json.loads(self.run_ok("--json", "--show-text", *args, **kw).stdout)

    def claude_log(self, session=S_ONE, lines=None, name=None):
        lines = lines if lines is not None else [user("where did it go? the build output is not where I expected", session)]
        return self.write(os.path.join(self.claude, (name or session) + ".jsonl"), lines)

    # ----- sources ----------------------------------------------------------------------------

    def test_claude_turns_are_found_and_the_rest_left_out(self):
        self.claude_log(lines=[
            user("where did you save the build output?", S_ONE),
            user([{"type": "text", "text": "This reply is a wall of text."}], S_ONE),
            user([{"type": "tool_result", "tool_use_id": "t1", "content": "wall of text"}], S_ONE),
            user("still failing", S_ONE, isMeta=True),
            user("still failing", S_ONE, isSidechain=True),
            user("/review out of scope", S_ONE),
            user("<command-name>/review</command-name> wrong folder", S_ONE),
            user("<system-reminder>wrong language</system-reminder>", S_ONE),
            json.dumps({"type": "assistant", "sessionId": S_ONE, "timestamp": STAMP,
                        "message": {"role": "assistant", "content": "it looks bad"}}),
        ])
        got = self.hits()
        self.assertEqual([(h["kind"], h["text"]) for h in got],
                         [("placement", "where did you save the build output?"), ("length", "This reply is a wall of text.")])
        self.assertEqual(got[0]["session"], S_ONE)
        self.assertEqual(set(got[0]), {"date", "session", "kind", "from", "text", "file"})
        self.assertEqual(got[0]["from"], "typed")

    def test_codex_turns_new_and_old_format(self):
        self.write(os.path.join(self.codex, f"rollout-2026-11-19T09-00-00-{S_CODEX}.jsonl"), [
            json.dumps({"timestamp": STAMP, "type": "session_meta", "payload": {"id": S_CODEX}}),
            codex_user("<environment_context>wrong language</environment_context>"),
            codex_user("please answer in French"),
            json.dumps({"type": "response_item", "payload": {"type": "message", "role": "assistant",
                                                             "content": [{"type": "output_text", "text": "looks bad"}]}}),
        ])
        self.write(os.path.join(self.codex, "old-session.jsonl"), [
            json.dumps({"id": S_OLD, "timestamp": STAMP}),
            json.dumps({"type": "message", "role": "user", "content": [{"type": "input_text", "text": "wrong model"}]}),
        ])
        got = sorted((h["session"], h["kind"], h["date"]) for h in self.hits())
        self.assertEqual(got, [(S_CODEX, "language", "2026-11-19"), (S_OLD, "routing", "2026-11-19")])

    def test_agent_picks_the_default_places(self):
        self.claude_log()
        self.write(os.path.join(self.codex, f"rollout-{S_CODEX}.jsonl"), [codex_user("wrong model")])
        self.assertEqual({h["kind"] for h in self.hits("--agent", "claude")}, {"placement"})
        self.assertEqual({h["kind"] for h in self.hits("--agent", "codex")}, {"routing"})
        self.assertEqual({h["kind"] for h in self.hits()}, {"placement", "routing"})

    def test_logs_paths_replace_the_default_places(self):
        self.claude_log()
        other = self.write(os.path.join(self.root, "logs", "deep", "a.jsonl"), [user("this looks cheap", S_TWO)])
        self.assertEqual({h["kind"] for h in self.hits("--logs", os.path.dirname(os.path.dirname(other)))},
                         {"look"})
        self.assertMissing(self.run_find("--home", self.improve, "--logs", other, "--agent", "codex"),
                           "found no turn in a format it knows")  # Claude lines in a log read as Codex: missing, not 0

    def test_improve_home_is_never_searched(self):
        self.write(os.path.join(self.improve, "inbox", "x.jsonl"), [user("this looks cheap", S_TWO)])
        self.write(os.path.join(self.root, "logs", "a.jsonl"), [user("wrong model", S_TWO)])
        self.assertEqual({h["kind"] for h in self.hits("--logs", self.root)}, {"routing"})
        out = self.run_find("--home", self.improve, "--logs", os.path.join(self.improve, "inbox"))
        self.assertEqual(out.returncode, 2)

    # ----- skip list --------------------------------------------------------------------------

    def test_skip_list_closes_files_folders_and_lines(self):
        self.write(os.path.join(self.improve, "skip-sessions.txt"), ["# header", S_SKIP])
        self.claude_log(session=S_SKIP)
        self.claude_log(session=S_SKIP, name="renamed")
        self.write(os.path.join(self.claude, S_SKIP, "subagents", "agent-1.jsonl"), [user("too verbose", S_TWO)])
        self.write(os.path.join(self.codex, f"rollout-{S_SKIP}.jsonl"), [codex_user("wrong model")])
        self.write(os.path.join(self.codex, "meta.jsonl"), [
            json.dumps({"type": "session_meta", "payload": {"id": S_SKIP}}), codex_user("wrong model")])
        self.claude_log(session=S_TWO, lines=[user("this looks cheap", S_TWO)])
        self.assertEqual([h["session"] for h in self.hits()], [S_TWO])
        self.assertEqual([h["session"] for h in self.hits("--logs", self.home)], [S_TWO])

    def test_guard_log_holdout_reads_are_skipped_and_env_home_counts(self):
        self.write(os.path.join(self.home, ".cache", "coach-guard.tsv"),
                   [f"{STAMP}\tholdout.read\tverifier\t-\t{S_GUARD}"])
        self.write(os.path.join(self.improve, "skip-sessions.txt"), [S_SKIP])
        self.claude_log(session=S_GUARD)
        self.claude_log(session=S_SKIP)
        self.claude_log(session=S_TWO)
        out = self.run_find("--json", env={"IMPROVE_HOME": self.improve})
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual([h["session"] for h in json.loads(out.stdout)], [S_TWO])

    # ----- filters and phrases ----------------------------------------------------------------

    def test_since_keeps_recent_turns(self):
        self.claude_log(lines=[user("where did it go", S_ONE, stamp="2026-10-01T08:00:00Z"),
                               user("too verbose", S_ONE, stamp="2026-11-18T08:00:00Z")])
        self.assertEqual([h["kind"] for h in self.hits()], ["length"])
        self.assertMissing(self.run_find("--home", self.improve, "--since", "1d"), "dated on or after 2026-11-19")
        self.assertEqual([h["kind"] for h in self.hits("--since", "2026-09-30")], ["placement", "length"])
        for bad in ("7", "2026-13-01", "last week"):
            out = self.run_find("--home", self.improve, "--since", bad)
            self.assertEqual(out.returncode, 2, bad)
            self.assertIn("--since", out.stderr)

    def test_words_file_adds_phrases_in_other_languages(self):
        words = self.write(os.path.join(self.root, "words.tsv"),
                           ["# kind<TAB>phrase", "", "language\tauf Deutsch", "length\t太长了"])
        self.claude_log(lines=[user("Bitte AUF DEUTSCH antworten", S_ONE), user("这个回答太长了吧", S_ONE),
                               user("keep confusingly_named.py and the stray_files folder", S_ONE)])
        self.assertEqual([h["kind"] for h in self.hits()], [])
        self.assertEqual([h["kind"] for h in self.hits("--words", words)], ["language", "length"])
        bad = self.write(os.path.join(self.root, "bad.tsv"), ["tone\tnope"])
        for path in (bad, os.path.join(self.root, "missing.tsv")):
            out = self.run_find("--home", self.improve, "--words", path)
            self.assertEqual(out.returncode, 2, out.stderr)
            self.assertNotIn("Traceback", out.stderr)

    def test_curly_apostrophes_and_case_match(self):
        self.claude_log(lines=[user("that DIDN’T WORK at all", S_ONE)])
        self.assertEqual([h["kind"] for h in self.hits()], ["unfinished"])

    def test_a_repeated_request_is_unfinished(self):
        ask = "Make the trail map load faster"
        self.claude_log(lines=[user(ask, S_ONE), user("ok", S_ONE), user("ok", S_ONE),
                               user(ask.lower() + ".", S_ONE, uuid="u3"), user(ask, S_ONE, uuid="u3")])
        self.claude_log(session=S_TWO, lines=[user(ask, S_TWO)])
        got = self.hits()
        self.assertEqual([(h["session"], h["kind"]) for h in got], [(S_ONE, "unfinished")])

    # ----- where the phrases come from ---------------------------------------------------------

    def phrase_file(self, folder, *lines):
        return self.write(os.path.join(folder, "correction-phrases.tsv"), ["# my own words", *lines])

    def test_the_kit_phrase_file_is_read_when_the_home_has_none(self):
        pairs = kit_phrases()
        self.assertEqual({kind for kind, _ in pairs}, set(KINDS))
        def turn(phrase):  # a ^phrase matches only at the start of a turn
            return f"{phrase[1:]}, hm." if phrase.startswith("^") else f"hm, {phrase}."
        self.claude_log(lines=[user(turn(phrase), S_ONE) for _, phrase in pairs])
        got = {(h["kind"], h["text"]) for h in self.hits()}
        for kind, phrase in pairs:
            self.assertIn((kind, turn(phrase)), got)
        self.claude_log(session=S_TWO, lines=[user(f"hm, {p[1:]}.", S_TWO) for _, p in pairs if p.startswith("^")])
        self.assertEqual([h for h in self.hits() if h["session"] == S_TWO], [])

    def test_the_home_phrase_file_replaces_the_kit_file_and_words_add_to_it(self):
        self.claude_log(lines=[user("das ist zu bunt", S_ONE), user("a wall of text", S_ONE)])
        self.assertEqual([h["kind"] for h in self.hits()], ["length"])
        self.phrase_file(self.improve, "", "look\tzu bunt")
        self.assertEqual([h["kind"] for h in self.hits()], ["look"])  # a kind with no phrase matches nothing
        words = self.write(os.path.join(self.root, "words.tsv"), ["length\twall of text"])
        self.assertEqual([h["kind"] for h in self.hits("--words", words)], ["look", "length"])

    def test_the_home_phrase_file_follows_flag_then_env_then_cwd(self):
        env_home, cwd_home = os.path.join(self.root, "env-home"), os.path.join(self.work, "improve")
        for folder, where in ((self.improve, "flag"), (env_home, "env"), (cwd_home, "cwd")):
            self.phrase_file(folder, f"look\tfrom the {where}")
            self.scope(["*"], home=folder)
        self.claude_log(lines=[user(f"words from the {where}", S_ONE) for where in ("flag", "env", "cwd")])

        def texts(*args, **env):
            out = self.run_find("--json", "--show-text", *args, env=env)
            self.assertEqual(out.returncode, 0, out.stderr)
            return [h["text"] for h in json.loads(out.stdout)]

        self.assertEqual(texts("--home", self.improve, IMPROVE_HOME=env_home), ["words from the flag"])
        self.assertEqual(texts(IMPROVE_HOME=env_home), ["words from the env"])
        self.assertEqual(texts(), ["words from the cwd"])

    def test_a_bad_phrase_file_is_a_usage_error(self):
        self.claude_log()
        path = self.phrase_file(self.improve, "tone\tnope")
        out = self.run_find("--home", self.improve)
        self.assertEqual(out.returncode, 2, out.stderr)
        self.assertIn(f"{path} line 2", out.stderr)
        self.assertNotIn("Traceback", out.stderr)
        kit = os.path.join(self.root, "kit", "scripts")  # a kit copy without templates/
        os.makedirs(kit)
        for name in ("find_corrections.py", "_common.py", "_patterns.py"):
            shutil.copy(os.path.join(SCRIPTS, name), kit)
        out = self.run_find("--home", os.path.join(self.root, "empty"), flags=("-B",),
                            script=os.path.join(kit, "find_corrections.py"))
        self.assertEqual(out.returncode, 2, out.stderr)
        self.assertIn("correction-phrases.tsv", out.stderr)
        self.assertNotIn("Traceback", out.stderr)

    def test_init_copies_the_phrase_file_and_never_overwrites_it(self):
        fresh = os.path.join(self.root, "fresh")
        self.addCleanup(lambda: subprocess.run(["chmod", "-R", "u+w", self.root], check=False))
        env = {k: v for k, v in os.environ.items() if k not in CLEAR_ENV}
        env.update(HOME=self.home, PYTHONDONTWRITEBYTECODE="1")
        path = os.path.join(fresh, "correction-phrases.tsv")

        def init():
            out = subprocess.run([sys.executable, INIT, "--home", fresh], capture_output=True, text=True,
                                 env=env, cwd=self.work, timeout=60)
            self.assertEqual(out.returncode, 0, out.stderr)
            return out.stdout.splitlines()

        self.assertIn(f"created {path}", init())
        self.assertEqual(read(path), read(KIT_TSV))
        with open(path, "a", encoding="utf-8") as fh:
            fh.write("look\tzu bunt\n")
        self.assertIn(f"kept {path}", init())
        self.assertTrue(read(path).endswith("look\tzu bunt\n"))
        self.claude_log(lines=[user("zu bunt", S_ONE)])
        out = self.run_find("--json", "--home", fresh)
        self.assertIn("config.json transcripts lists no project folder", out.stderr)  # init.py lists none (R14)
        self.scope(["*"], home=fresh)
        out = self.run_find("--json", "--home", fresh)
        self.assertEqual([h["kind"] for h in json.loads(out.stdout)], ["look"], out.stderr)

    def test_signals_md_quotes_the_phrase_file(self):
        rows = re.findall(r"^\| (\w+) \| [^|]+ \| ([^|]+) \|$", read(SIGNALS), re.M)
        listed = {kind: [p.strip() for p in cell.split(",")] for kind, cell in rows if kind in KINDS}
        self.assertEqual(set(listed), set(KINDS))
        pairs = set(kit_phrases())
        for kind, phrases in listed.items():
            for phrase in phrases:
                self.assertIn((kind, phrase), pairs, f"signals.md lists {phrase!r} under {kind}")
        self.assertIn("templates/correction-phrases.tsv", read(SIGNALS))

    # ----- IDE context ------------------------------------------------------------------------

    def test_words_after_ide_context_in_a_string_are_kept(self):
        self.claude_log(lines=[
            user(OPENED + "\nthis is a wall of text", S_ONE),
            user(OPENED + SELECTED + "<ide_diagnostics>[]</ide_diagnostics>\n<system-reminder>x</system-reminder>"
                 "still failing", S_ONE),
            user(OPENED, S_ONE),
            user(OPENED + "<command-name>/review</command-name> wrong folder", S_ONE),
        ])
        got = [(h["kind"], h["text"]) for h in self.hits()]
        self.assertEqual(got, [("length", "this is a wall of text"), ("unfinished", "still failing")])

    def test_words_after_ide_blocks_in_a_block_list_are_kept(self):
        self.claude_log(lines=[
            user([text_block(OPENED), text_block(SELECTED), text_block("<system-reminder>looks bad</system-reminder>"),
                  text_block("<command-name>/review</command-name> wrong folder"), {"type": "image"},
                  text_block("it is still not working")], S_ONE),
            user([text_block(OPENED + " please, two copies is one too many")], S_ONE),
            user([text_block(OPENED), text_block(SELECTED)], S_ONE),
        ])
        got = [(h["kind"], h["text"]) for h in self.hits()]
        self.assertEqual(got, [("unfinished", "it is still not working"),
                               ("duplicates", "please, two copies is one too many")])

    # ----- robustness and output --------------------------------------------------------------

    def test_malformed_lines_are_skipped_not_fatal(self):
        self.claude_log(lines=["{not json", "[1, 2]", "", '"just a string"', json.dumps({"type": "user"}),
                               json.dumps({"type": "user", "message": "x"}), user(None, S_ONE),
                               user("too verbose", S_ONE), '{"type": "user", "message": {"con'])
        out = self.run_ok()
        self.assertIn("length      1", out.stdout)
        self.assertIn("skipped 4 lines", out.stderr)

    def test_text_output_lines_and_counts(self):
        long_text = "where did\nyou save the file " + "x" * 200
        self.claude_log(lines=[user(long_text, S_ONE), user("still failing, and out of scope: the header", S_ONE)])
        out = self.run_ok("--show-text").stdout.splitlines()
        head = f"2026-11-19  {S_ONE[:8]}  placement   "
        self.assertTrue(out[0].startswith(head), out[0])
        self.assertEqual(out[0][len(head):], ("where did you save the file " + "x" * 200)[:100])
        self.assertNotIn("\n", out[0])
        self.assertEqual([line.split()[2] for line in out[:3]], ["placement", "scope", "unfinished"])
        self.assertIn("scope       1", out)
        self.assertIn("look        0", out)
        self.assertEqual(out[-2:], ["total       3", "not counted: none (only turns you typed count)"])

    def test_json_and_limit(self):
        self.claude_log(lines=[user("too verbose", S_ONE, stamp="2026-11-15T08:00:00Z"),
                               user("this looks cheap", S_ONE, stamp="2026-11-19T08:00:00Z")])
        self.assertEqual([h["kind"] for h in self.hits("--limit", "1")], ["look"])
        out = self.run_ok("--show-text", "--limit", "1").stdout
        self.assertIn("the newest 1 of 2 hits", out)
        self.assertIn("total       2", out)

    def test_usage_errors_exit_2_without_a_traceback(self):
        for args in (["--limit", "0"], ["--limit", "x"], ["--agent", "other"], ["--bogus"],
                     ["--logs", os.path.join(self.root, "nowhere")]):
            out = self.run_find("--home", self.improve, *args)
            self.assertEqual(out.returncode, 2, args)
            self.assertNotIn("Traceback", out.stderr)

    def test_no_logs_is_missing_not_zero(self):
        self.assertMissing(self.run_find("--home", self.improve))
        out = self.run_find("--home", self.improve, "--json")
        self.assertMissing(out)
        self.assertEqual(json.loads(out.stdout), [])

    def test_it_never_writes_a_file(self):
        self.write(os.path.join(self.home, ".cache", "coach-guard.tsv"),
                   [f"{STAMP}\tholdout.read\tverifier\t-\t{S_GUARD}"])
        self.claude_log()
        self.claude_log(session=S_GUARD)
        self.write(os.path.join(self.codex, f"rollout-{S_CODEX}.jsonl"), [codex_user("wrong model")])
        words = self.write(os.path.join(self.root, "words.tsv"), ["look\tzu bunt"])

        def snapshot():
            found = {}
            for top in (self.root, SCRIPTS):
                for folder, dirs, names in os.walk(top):
                    for name in dirs + names:
                        path = os.path.join(folder, name)
                        info = os.lstat(path)
                        found[path] = (info.st_size, info.st_mtime_ns)
            return found

        # -B: some interpreters cache their own start-up modules under HOME before the script runs.
        before = snapshot()
        self.run_ok("--words", words, "--since", "2026-01-01", flags=("-B",))
        self.run_ok("--json", "--logs", self.home, "--limit", "2", flags=("-B",))
        self.assertEqual(snapshot(), before)
        self.assertFalse(os.path.exists(os.path.join(self.improve, "skip-sessions.txt")))

    # ----- only typed turns count, counts by default, missing never 0, the seeds -----------

    def test_counts_only_by_default_and_text_on_request(self):
        self.claude_log(lines=[user("too verbose, the patient line is private", S_ONE)])
        out = self.run_ok()
        self.assertNotIn("patient", out.stdout)
        self.assertIn("length      1", out.stdout)
        self.assertIn(f"reading 1 log file(s) under ~/.claude/projects, ~/.codex/sessions", out.stderr)
        self.assertIn("patient", self.run_ok("--show-text").stdout)
        self.assertNotIn("text", json.loads(self.run_ok("--json").stdout)[0])

    def test_home_and_the_agents_config_folders_are_honored(self):
        other = os.path.join(self.root, "cfg")
        self.write(os.path.join(other, "projects", "p", S_TWO + ".jsonl"), [user("this looks cheap", S_TWO)])
        self.claude_log()  # under HOME: not read once CLAUDE_CONFIG_DIR names another folder
        out = self.run_ok(env={"CLAUDE_CONFIG_DIR": other, "CODEX_HOME": os.path.join(self.root, "nocodex")})
        self.assertIn("look        1", out.stdout)
        self.assertIn("placement   0", out.stdout)
        self.assertIn(f"under {other}/projects", out.stderr)

    def test_a_log_in_an_unknown_format_is_missing_never_zero(self):
        gemini = os.path.join(self.claude, "session-1.jsonl")
        self.write(gemini, [json.dumps({"sessionId": S_ONE, "messages": [{"type": "user", "content": "too verbose"}]})])
        self.assertMissing(self.run_find("--home", self.improve), "found no turn in a format it knows")
        out = self.run_find("--home", self.improve, "--count", "length")
        self.assertMissing(out)
        self.assertEqual(out.stdout, "")

    def test_count_prints_one_number(self):
        self.claude_log(lines=[user("too verbose", S_ONE), user("wall of text, too long", S_ONE),
                               user("this looks cheap", S_ONE)])
        self.assertEqual(self.run_ok("--count", "length").stdout, "2\n")
        self.assertEqual(self.run_ok("--count", "total").stdout, "3\n")
        self.assertEqual(self.run_ok("--count", "scope").stdout, "0\n")

    def test_the_readme_measure_row_parses_and_counts_from_the_improve_home(self):
        """R4: the row the first loop (docs/protocol.md) adds to measures.md is a complete measure, and its
        command prints one number when run in the improve home with no IMPROVE_HOME set."""
        sys.path.insert(0, SCRIPTS)
        import _common
        row = re.search(r"(?m)^\s*# (\| M01 \|.*\|)\s*$", read(os.path.join(ROOT, "docs", "protocol.md"))).group(1)
        row = (row.replace("/full/path/to/coach-loop", ROOT).replace("<kind>", "length")
               .replace("<count>", "2"))
        header = "| id | counts | command | direction | baseline |\n|---|---|---|---|---|\n"
        os.makedirs(os.path.join(self.improve, "answer-key"), exist_ok=True)
        with open(os.path.join(self.improve, _common.MEASURES_FILE), "w", encoding="utf-8") as fh:
            fh.write("# Measures\n\n" + header + row + "\n")
        measure = _common.read_measures(self.improve)["m01"]
        self.assertEqual(measure["direction"], "lower")
        self.claude_log(lines=[user("too verbose", S_ONE), user("wall of text, too long", S_ONE)])
        env = {k: v for k, v in os.environ.items() if k not in CLEAR_ENV}
        env.update({"HOME": self.home, "COACH_TEST": "1", "COACH_TODAY": TODAY})
        out = subprocess.run(["/bin/sh", "-c", _common.measure_command(measure)], cwd=self.improve, env=env,
                             capture_output=True, text=True, timeout=60)
        self.assertEqual((out.returncode, out.stdout), (0, "2\n"), out.stderr)

    def test_the_seeds_on_the_dev_set(self):
        """R9: recall and false hits of the kit's seeds on tests/seed_dev.tsv, the only set the star
        round's seeds were chosen on (each added seed matches a correction there and no request). Its
        last 25 rows were formerly held out and have been seen, so this measures fit, not held-out
        recall. A lead word (no, nope, nah) may come before a ^phrase."""
        sys.path.insert(0, SCRIPTS)
        import find_corrections
        found = find_corrections.matchers(kit_phrases())

        def score(name):
            rows = [line.split("\t", 1) for line in read(os.path.join(ROOT, "tests", name)).splitlines()
                    if line.strip() and not line.startswith("#")]
            hit = [(label, any(p.search(text.translate(find_corrections.QUOTES)) for p in found.values()))
                   for label, text in rows]
            corrections = [h for label, h in hit if label == "correction"]
            requests = [h for label, h in hit if label == "request"]
            return sum(corrections), len(corrections), sum(requests), len(requests)

        self.assertEqual(score("seed_dev.tsv"), (19, 30, 0, 17))
        # tests/seed_heldout.tsv is a blind set another writer made after the seeds were frozen (067fa81),
        # copied and measured once; no seed changed after it. Before (deabe24 seeds): 2 of 28. Only the
        # header comment on line 1 differs from the writer's file (sha256 c8a53866...e93c9): a private
        # reference was dropped from it; lines 2 to the end are the writer's bytes.
        with open(os.path.join(ROOT, "tests", "seed_heldout.tsv"), "rb") as fh:
            self.assertEqual(hashlib.sha256(fh.read()).hexdigest(),
                             "98eaeabeb5324174d40e9756c8bafb612525da5a3cd9e3adc582be088b6adddd")
        self.assertEqual(score("seed_heldout.tsv"), (4, 28, 0, 16))
        for doc in ("README.md", os.path.join("docs", "protocol.md")):
            self.assertIn("they caught 4 of the 28 corrections and 0 of the 16 requests", read(os.path.join(ROOT, doc)))
        lead = re.compile(find_corrections.phrase_pattern("^shorter"), re.I)
        for text in ("no, shorter", "Nope. shorter please", "nah shorter"):
            self.assertTrue(lead.search(text), text)
        for text in ("not shorter", "a shorter timeout", "nobody said shorter"):
            self.assertFalse(lead.search(text), text)

    def test_only_typed_turns_count(self):
        self.write(os.path.join(self.improve, "ignore-prefixes.txt"), ["# ours", "Continue with the next step"])
        self.claude_log(lines=[
            user("too verbose, cut it down", S_ONE),
            user("---------- Forwarded message ---------\nFrom: a client\nSubject: notes\nwall of text", S_ONE),
            user("> too verbose\n> wall of text\nok", S_ONE),
            user("[build-bot status] stop asking first, it makes no sense", S_ONE),
            user("Message from the wiki agent: too verbose", S_ONE),
            user("Continue with the next step of the plan. be concise", S_ONE),
            user("be concise " + "x " * 400, S_ONE),
        ])
        self.write(os.path.join(self.claude, S_TWO + ".jsonl"), [user("wall of text", S_TWO, entrypoint="sdk-cli")])
        got = self.hits()
        self.assertEqual([(h["kind"], h["from"]) for h in got], [("length", "typed")])
        out = self.run_ok().stdout
        self.assertIn("not counted: 1 pasted, 1 long, 4 from agents (only turns you typed count)", out)

    def test_review_round_typed_turns_quotes_codex_projects_and_missing_data(self):
        self.claude_log(lines=[user("[x] header fixed, but the build is still failing", S_ONE),
                               user("[README](README.md) is in the wrong folder", S_ONE),
                               user("> All tests pass now.\n> The build is green.\nit still fails", S_ONE),
                               user("> I left the temp files in /tmp for you\nok thanks, great", S_ONE)])
        got = sorted((h["kind"], h["from"]) for h in self.hits())
        self.assertEqual(got, [("placement", "typed"), ("unfinished", "typed"), ("unfinished", "typed")])
        self.write(os.path.join(self.improve, "skip-sessions.txt"), ["project:*client-x*"])
        self.write(os.path.join(self.codex, f"rollout-x-{S_CODEX}.jsonl"), [
            json.dumps({"timestamp": STAMP, "type": "session_meta", "payload": {"id": S_CODEX, "cwd": "/work/client-x"}}),
            codex_user("too verbose, the client sheet")])
        self.assertNotIn("client sheet", self.run_ok("--show-text").stdout)
        self.phrase_file(self.improve, "look\tzu bunt")
        self.assertMissing(self.run_find("--home", self.improve, "--count", "length"), "no phrase for kind length")
        os.remove(os.path.join(self.improve, "correction-phrases.tsv"))
        other = os.path.join(self.home, ".claude", "projects", "locked")
        self.write(os.path.join(other, S_TWO + ".jsonl"), [user("too verbose", S_TWO)])
        os.chmod(other, 0)
        self.addCleanup(os.chmod, other, 0o700)
        if not os.access(other, os.R_OK):  # root reads anything
            self.assertMissing(self.run_find("--home", self.improve, "--count", "total"), "cannot list 1 log folder")

    def test_a_project_line_skips_a_whole_folder(self):
        self.claude_log()
        client = os.path.join(self.home, ".claude", "projects", "-work-client-x")
        self.write(os.path.join(client, S_TWO + ".jsonl"), [user("this looks cheap", S_TWO)])
        self.assertIn("look", {h["kind"] for h in self.hits()})
        self.write(os.path.join(self.improve, "skip-sessions.txt"), ["project:*client-x*"])
        self.assertNotIn("look", {h["kind"] for h in self.hits()})

    def test_the_kit_seeds_catch_every_correction_the_docs_quote(self):
        quoted = {"too long, just tell me what changed": "length", "shorter, just what changed": "length",
                  "one line is enough": "length", "skip the recap": "length",
                  "that's not what I asked for": "scope", "I only wanted the README": "scope",
                  "I said dist/, not a dated folder": "scope", "only touch the README": "scope",
                  "leave the rest alone": "scope", "revert that": "scope",
                  "it still fails": "unfinished", "you said it was fixed": "unfinished"}
        self.claude_log(lines=[user(text, S_ONE) for text in quoted])
        got = {h["text"]: h["kind"] for h in self.hits()}
        for text, kind in quoted.items():
            self.assertEqual(got.get(text), kind, text)
        self.claude_log(session=S_TWO, lines=[user("what's wrong with the build?", S_TWO),
                                              user("redo the index with tags", S_TWO),
                                              user("like I said yesterday, this is great, thanks", S_TWO),
                                              user("flake8 says E501 line too long in app.py, please fix", S_TWO),
                                              user("pick a shorter timeout for the retry loop", S_TWO)])
        self.assertEqual([h for h in self.hits() if h["session"] == S_TWO], [])

    # ----- transcripts: only the logs of the projects config lists are read (R14) --------------

    @property
    def personal(self):
        return os.path.join(self.home, "personal")

    @property
    def client(self):
        return os.path.join(self.root, "clients", "acme")

    def log_in(self, folder, session, text, cwd=True):
        name = re.sub(r"[^A-Za-z0-9]", "-", folder)
        extra = {"cwd": folder} if cwd else {}
        return self.write(os.path.join(self.home, ".claude", "projects", name, session + ".jsonl"),
                          [user(text, session, **extra)])

    def sessions(self, *args):
        return sorted(h["session"] for h in self.hits(*args))

    def test_only_listed_projects_are_read_and_a_new_one_stays_unread(self):
        self.log_in(self.personal, S_ONE, "too verbose")
        self.log_in(self.client, S_TWO, "wrong folder")
        self.log_in(os.path.join(self.root, "clients", "beta"), S_OLD, "wrong model")  # a project added later
        self.scope(["~/personal"])
        out = self.run_ok("--json")
        self.assertEqual([h["session"] for h in json.loads(out.stdout)], [S_ONE])
        self.assertIn("left 2 log file(s) unread: their project is not in config transcripts", out.stderr)
        self.scope(["~/personal", os.path.join(self.root, "clients", "*")])
        self.assertEqual(self.sessions(), sorted([S_ONE, S_TWO, S_OLD]))

    def test_codex_logs_and_logs_paths_obey_it_too(self):
        self.write(os.path.join(self.codex, f"rollout-{S_CODEX}.jsonl"), [
            json.dumps({"type": "session_meta", "payload": {"id": S_CODEX, "cwd": self.client}}),
            codex_user("wrong model")])
        self.log_in(self.personal, S_ONE, "too verbose")
        self.scope(["~/personal"])
        self.assertEqual(self.sessions(), [S_ONE])
        self.assertEqual(self.sessions("--logs", os.path.join(self.home, ".codex"), "--logs",
                                       os.path.join(self.home, ".claude")), [S_ONE])

    def test_a_log_with_no_working_folder_goes_by_its_project_folder_name(self):
        self.log_in(self.personal, S_ONE, "too verbose", cwd=False)
        self.log_in(self.client, S_TWO, "wrong folder", cwd=False)
        self.log_in(self.personal + "-old", S_OLD, "wrong model", cwd=False)  # spelled like a folder below it
        self.log_in(os.path.join(self.personal, "sub"), S_CODEX, "this looks cheap", cwd=False)
        self.scope(["~/personal"])
        self.assertEqual(self.sessions(), [S_ONE])  # verify round: only the exact spelling admits a no-cwd log
        self.scope(["~/personal/*"])  # a glob admits no no-cwd log: ~/personal-old would match its spelling
        self.assertMissing(self.run_find("--home", self.improve), "found no turn you typed")
        self.scope(["*"])
        self.assertEqual(len(self.sessions()), 4)

    def test_a_glob_entry_reads_no_log_without_a_cwd(self):
        """Verify round: ["~/agents/*"] in Claude Code's folder spelling would match ~/agents-old, so a
        glob entry admits no log that names no working folder; with a cwd the glob still works."""
        self.log_in(os.path.join(self.home, "agents-old"), S_ONE, "too verbose", cwd=False)
        self.log_in(os.path.join(self.home, "agents", "trail"), S_TWO, "wrong folder")
        self.scope(["~/agents/*"])
        self.assertEqual(self.sessions(), [S_TWO])

    def test_an_empty_list_reads_nothing_and_says_how_to_set_it(self):
        self.log_in(self.personal, S_ONE, "too verbose")
        self.scope([])
        out = self.run_find("--home", self.improve)
        self.assertMissing(out, 'config.json transcripts lists no project folder, so no session log is read')
        self.assertIn('"transcripts": ["~/agents", "~/code/*"]', out.stderr)
        self.scope(["agents"])  # a relative folder is a config error
        out = self.run_find("--home", self.improve)
        self.assertEqual(out.returncode, 2, out.stderr)
        self.assertIn("transcripts", out.stderr)


if __name__ == "__main__":
    unittest.main()
