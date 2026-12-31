"""The walkthrough's README shows what run.sh prints, step for step, so the page never drifts from
the code (re-review R3). Values that change on every run (version stamps, the slug's hash, sha256s,
chain cells and run times) are masked on both sides before they are compared."""
import os
import re
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _homeguard  # noqa: E402,F401  (first: a temp HOME only, and the home watched)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WALK = os.path.join(ROOT, "examples", "walkthrough")
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import _common  # noqa: E402

MASKS = (
    (re.compile(r"\b\d{8}T\d{6}Z(?:-\d+)?\b"), "<stamp>"),
    (re.compile(r"(agents-house-rules-md-)[0-9a-f]{12}"), r"\1<hex>"),
    (re.compile(r"\b[0-9a-f]{64}\b"), "<sha256>"),
    (re.compile(r"\b[0-9a-f]{16}\b"), "<chain>"),
    (re.compile(r"\b\d+\.\d+s\b"), "<seconds>"),
)


def masked(text):
    for pattern, repl in MASKS:
        text = pattern.sub(repl, text)
    return text


def steps(text):
    """step number -> its transcript, from the first '== step N:' line to the next one."""
    out = {}
    for part in re.split(r"(?m)^(?===\s*step \d+:)", text):
        found = re.match(r"== step (\d+):", part)
        if found:
            out[int(found.group(1))] = part.rstrip("\n")
    return out


class WalkthroughTranscriptTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        env = {k: v for k, v in os.environ.items()
               if k not in ("IMPROVE_HOME", "COACH_ROLE", "COACH_TEST", "COACH_TODAY", "COACH_HOLDING", "KEEP")}
        cls.run_sh = subprocess.run(["bash", os.path.join(WALK, "run.sh")], capture_output=True, text=True, env=env,
                                    timeout=300)

    def test_every_transcript_block_in_the_readme_is_what_run_sh_prints(self):
        run = self.run_sh
        self.assertEqual(run.returncode, 0, run.stdout[-2000:] + run.stderr[-2000:])
        printed = steps(masked(run.stdout + run.stderr))
        with open(os.path.join(WALK, "README.md"), encoding="utf-8") as fh:
            readme = fh.read()
        blocks = [b for b in re.findall(r"(?ms)^```\n(== step \d+:.*?)\n```$", readme)]
        shown = {}
        for block in blocks:
            shown.update(steps(masked(block)))
        self.assertEqual(sorted(shown), sorted(printed), "the README shows a transcript for every step")
        for number in sorted(printed):
            with self.subTest(step=number):
                self.assertEqual(shown[number], printed[number])

    def test_the_readme_demo_is_this_run(self):
        """docs/demo/walkthrough.svg is made from run.sh's own output: remake it with
        docs/demo/make_demo.py whenever that output changes."""
        sys.path.insert(0, os.path.join(ROOT, "docs", "demo"))
        import make_demo
        self.assertEqual(self.run_sh.returncode, 0, self.run_sh.stderr[-2000:])
        with open(make_demo.OUT, encoding="utf-8") as fh:
            committed = fh.read()
        self.assertEqual(make_demo.svg(make_demo.frames(self.run_sh.stdout + self.run_sh.stderr)), committed,
                         "walkthrough.svg is out of date: run python3 docs/demo/make_demo.py")
        self.assertTrue(20 <= sum(make_demo.SECONDS) <= 30)
        with open(os.path.join(ROOT, "README.md"), encoding="utf-8") as fh:
            self.assertIn("docs/demo/walkthrough.svg", fh.read())

    def test_the_readme_hero_is_what_this_run_prints(self):
        """R5: every line of the README's before and after block comes from this run of run.sh,
        picked by make_demo.HERO; a hand edit or a change in what run.sh prints fails here."""
        sys.path.insert(0, os.path.join(ROOT, "docs", "demo"))
        import make_demo
        self.assertEqual(self.run_sh.returncode, 0, self.run_sh.stderr[-2000:])
        hero = make_demo.hero(self.run_sh.stdout + self.run_sh.stderr)
        with open(os.path.join(ROOT, "README.md"), encoding="utf-8") as fh:
            readme = fh.read()
        self.assertIn(hero, readme, "the README hero is out of date: paste what make_demo.py prints")
        self.assertLess(readme.index(hero), readme.index("docs/demo/walkthrough.svg"))
        self.assertIn("M01 moved from 7 to 0", hero)
        self.assertIn("M01 moved from 9 to 7", hero)
        old = hero.split("with the old rules, ")[1].split("with the new rule")[0]
        self.assertIn("Status update. I started by reading", old, "minor 6: the hero shows the old reply")
        frames = make_demo.frames(self.run_sh.stdout + self.run_sh.stderr)
        self.assertIn(len(frames), (4, 5))
        self.assertTrue(all(5 <= s <= 6 for s in make_demo.SECONDS))
        self.assertFalse(any(row.endswith("...") for _cap, rows in frames for row in rows))
        # the demo plays in order, and reduced motion pins the last frame, the kept one
        order = [cap for cap, _rows in frames]
        for n, word in enumerate(("correction", "first try", "reverted", "second try", "kept")):
            self.assertIn(word, order[n])
        self.assertIn("kept ", "\n".join(frames[-1][1]))
        svg = make_demo.svg(frames)
        pinned = f"translateY({-(len(make_demo.SECONDS) - 1) * make_demo.ROWS * make_demo.LINE_H}px)"
        self.assertIn("prefers-reduced-motion:reduce){.strip{animation:none;transform:" + pinned, svg)
        # the demo appears once on the README, below the hero and the try-it commands
        self.assertEqual(readme.count("docs/demo/walkthrough.svg"), 1)
        self.assertLess(readme.index("bash examples/walkthrough/run.sh\n```"), readme.index("docs/demo/walkthrough.svg"))
        self.assertIn("toy agent that is deterministic", readme)
        self.assertIn("Reproduce it with `bash examples/walkthrough/run.sh`", readme)

    def test_the_rule_edit_causes_the_count(self):
        """The demo's counts follow from the rule: the toy agent does run.sh's week of 9 tasks under each
        rules text, and M01's test (over 120 words) is applied to what it writes. The original rules give
        9 long updates; the first try, whose rule names post checks only, 7; the second try, 0; and the
        rules after the first try is reverted, 9 again."""
        import json
        sys.path.insert(0, WALK)
        with open(os.path.join(WALK, "run.sh"), encoding="utf-8") as fh:
            script = fh.read()
        first, second = re.findall(r"(?m)^=======\n(- \*\*H1\*\*.*)\n>>>>>>> REPLACE$", script)
        with open(os.path.join(WALK, "start", "agents", "house-rules.md"), encoding="utf-8") as fh:
            original = fh.read()
        with open(os.path.join(WALK, "start", "lessons", "L01.md"), encoding="utf-8") as fh:
            case = json.loads(re.search(r"```json\n(.*?)\n```", fh.read(), re.S).group(1))
        prompts = [f"Please draft a post about hike {n}." for n in range(1, 8)] + [case["scenario"]] * 2
        self.assertIn('prompt="Please draft a post about hike $n."', script)

        def long_updates(rules_text):
            count = 0
            with tempfile.TemporaryDirectory() as tmp:
                rules = os.path.join(tmp, "house-rules.md")
                with open(rules, "w", encoding="utf-8") as fh:
                    fh.write(rules_text)
                for n, prompt in enumerate(prompts):
                    work = os.path.join(tmp, f"task{n}")
                    for rel, body in case["fixture"].items():
                        os.makedirs(os.path.dirname(os.path.join(work, rel)), exist_ok=True)
                        with open(os.path.join(work, rel), "w", encoding="utf-8") as fh:
                            fh.write(body)
                    with open(os.path.join(tmp, "prompt"), "w", encoding="utf-8") as fh:
                        fh.write(prompt + "\n")
                    out = subprocess.run([sys.executable, os.path.join(WALK, "toy_agent.py"), "--prompt-file",
                                          os.path.join(tmp, "prompt"), "--work", work, "--instructions", rules],
                                         capture_output=True, text=True, check=True).stdout
                    count += len(out.split()) > 120
            return count

        live = "- **H1** Keep it short.\n"
        self.assertIn(live, original)
        self.assertEqual(long_updates(original), 9)
        self.assertEqual(long_updates(original.replace(live, first + "\n")), 7)
        self.assertEqual(long_updates(original.replace(live, second + "\n")), 0)
        self.assertEqual(long_updates(original), 9, "after the revert the rules are the original bytes again")
        printed = self.run_sh.stdout + self.run_sh.stderr
        self.assertIn("M01 moved from 9 to 7, less than the noise margin", printed)
        self.assertIn("M01 moved from 7 to 0, by at least the noise margin", printed)

    @staticmethod
    def no_agent_block():
        with open(os.path.join(ROOT, "docs", "protocol.md"), encoding="utf-8") as fh:
            readme = fh.read()
        return re.search(r"(?ms)^## One promotion with no agent.*?^```bash\n(.*?)^```$", readme).group(1)

    def run_block(self, block, test_mode=True, kit=ROOT):
        """Run the block the way a reader pastes it: plain bash, no -e. Returns the run and whether
        the block left its temp folder behind."""
        with tempfile.TemporaryDirectory() as tmp:
            env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": tmp, "TMPDIR": tmp,
                   "PYTHONDONTWRITEBYTECODE": "1"}
            if test_mode:
                env["COACH_TEST"] = "1"
            if kit:
                env["COACH_KIT"] = kit
            run = subprocess.run(["bash", "-c", block], capture_output=True, text=True, env=env, timeout=120)
            left = [n for n in os.listdir(tmp) if n.startswith("coach-demo.")]
        return run, left

    def test_the_readmes_no_agent_promotion_runs_and_ends_byte_for_byte(self):
        self.assertIn('mktemp -d "${TMPDIR:-/tmp}/coach-demo.XXXXXX"', self.no_agent_block())
        run, left = self.run_block(self.no_agent_block())
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        self.assertTrue(run.stdout.endswith("back to the original, byte for byte\n"), run.stdout)
        self.assertIn("> - **R1**", run.stdout, "the diff shows the promoted line")
        self.assertEqual(left, [])

    def test_the_no_agent_block_fails_when_any_promote_call_fails(self):
        """R2: a refused promote call must end the block with a nonzero exit and no success line."""
        block = self.no_agent_block()
        lines = [n for n, line in enumerate(block.splitlines()) if "scripts/promote.py" in line]
        self.assertEqual(len(lines), 3)
        for n in lines:
            broken = block.splitlines()
            broken[n] = broken[n].replace("promote.py", "promote.py --no-such-flag", 1)
            with self.subTest(call=n):
                run, left = self.run_block("\n".join(broken) + "\n")
                self.assertNotEqual(run.returncode, 0, run.stdout)
                self.assertNotIn("byte for byte", run.stdout)
                self.assertEqual(left, [], "the temp folder is removed on a failure too")

    def test_the_no_agent_block_fails_when_nothing_is_promoted(self):
        block = self.no_agent_block().replace(' --level 2 --approved demo "$C"', ' --check "$C"', 1)
        run, _ = self.run_block(block)
        self.assertNotEqual(run.returncode, 0, run.stdout)
        self.assertIn("nothing was promoted", run.stdout)
        self.assertNotIn("byte for byte", run.stdout)

    def test_the_no_agent_block_fails_on_a_refused_home_and_on_a_missing_kit(self):
        run, left = self.run_block(self.no_agent_block(), test_mode=False)
        self.assertNotEqual(run.returncode, 0, run.stdout)
        self.assertNotIn("byte for byte", run.stdout)
        self.assertEqual(left, [])
        run, _ = self.run_block(self.no_agent_block(), kit=None)
        self.assertNotEqual(run.returncode, 0, run.stdout)
        self.assertIn("COACH_KIT", run.stderr)

    def test_the_printed_cron_line_names_the_real_paths_and_makes_the_cache(self):
        """R3: the first loop and step 8 in protocol.md print the cron line from COACH_KIT and
        IMPROVE_HOME, and the printed line makes ~/.cache before it writes the log there."""
        with open(os.path.join(ROOT, "docs", "protocol.md"), encoding="utf-8") as fh:
            pages = re.findall(r'(?m)^\s*(echo "17 7 \* \* \* .*)$', fh.read())
        self.assertEqual(len(pages), 2, "the first loop and step 8 both print it")
        self.assertEqual(pages[0], pages[1], "they print the same line")
        with tempfile.TemporaryDirectory() as tmp:
            home = os.path.join(tmp, "h")
            os.mkdir(home)
            improve = os.path.join(tmp, "no such home")
            env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": home, "COACH_KIT": ROOT,
                   "IMPROVE_HOME": improve, "PYTHONDONTWRITEBYTECODE": "1"}
            printed = subprocess.run(["bash", "-c", pages[0]], capture_output=True, text=True, env=env).stdout
            self.assertIn(f'IMPROVE_HOME="{improve}"', printed)
            self.assertIn(f'"{ROOT}/scripts/promote.py"', printed)
            command = printed.split(" ", 5)[5]
            run = subprocess.run(["/bin/sh", "-c", command], capture_output=True, text=True,
                                 env={"PATH": env["PATH"], "HOME": home, "COACH_TEST": "1"})
            self.assertTrue(os.path.isdir(os.path.join(home, ".cache")))
            with open(os.path.join(home, ".cache", "coach-check.log"), encoding="utf-8") as fh:
                self.assertIn("no improve home", fh.read())
            self.assertIn("the daily check exited 2", run.stdout)

    def test_the_docs_name_the_ledger_columns_the_code_writes(self):
        with open(os.path.join(ROOT, "docs", "autonomy-levels.md"), encoding="utf-8") as fh:
            self.assertIn("(" + ", ".join(_common.LEDGER_KEYS) + ")", fh.read())
        with open(os.path.join(ROOT, "templates", "ledger.md"), encoding="utf-8") as fh:
            self.assertEqual(fh.read(), _common.LEDGER_HEADER)


if __name__ == "__main__":
    unittest.main()
