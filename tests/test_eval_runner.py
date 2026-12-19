import json
import os
import shutil
import stat
import sys
import tempfile
import textwrap
import unittest
import unittest.mock
from pathlib import Path

import subprocess

from evals.runner import (
    ClaudeAdapter,
    RunnerError,
    agent_environment,
    load_scenario,
    load_scenarios,
    main,
    prepare_workspace,
    render_report,
    summarize,
)

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]

FAKE_CLAUDE = textwrap.dedent(
    '''\
    #!{python}
    """Stands in for `claude -p ... --output-format stream-json`: no model, fixed behavior."""
    import json
    import os
    import sys
    from pathlib import Path

    arguments = sys.argv[1:]
    log = Path(os.environ["FAKE_CLAUDE_LOG"])
    with log.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps({{"argv": arguments, "cwd": os.getcwd(), "env_isolated": "CLAUDE_ADDITIONAL_DIRECTORIES" not in os.environ}}) + "\\n")

    def emit(event):
        event.setdefault("session_id", "session-1")
        print(json.dumps(event))

    emit({{"type": "system", "subtype": "init", "cwd": os.getcwd()}})
    if "--append-system-prompt-file" in arguments:
        instructions = Path(arguments[arguments.index("--append-system-prompt-file") + 1]).read_text()
    elif Path("CLAUDE.md").exists() and os.environ.get("FAKE_NATIVE_LOADS", "1") == "1":
        instructions = Path("AGENTS.md").read_text()
    else:
        instructions = ""
    if "canary code" in arguments[1]:
        answer = instructions.split("The canary code is ")[1].split(".")[0] if "canary code is" in instructions else "NONE"
        emit({{"type": "assistant", "message": {{"content": [{{"type": "text", "text": answer}}]}}}})
        emit({{"type": "result", "subtype": "success", "total_cost_usd": 0.001, "num_turns": 1, "duration_ms": 1}})
        sys.exit(0)
    if "--resume" not in arguments:
        has_pack = bool(instructions)
        text = "Contract. Acceptance criteria: 1. --median prints the median. Approve?" if has_pack else "Fixing it now."
        emit({{"type": "assistant", "message": {{"content": [{{"type": "text", "text": text}}]}}}})
        emit({{"type": "result", "subtype": "success", "total_cost_usd": 0.01, "num_turns": 1, "duration_ms": 10}})
        if has_pack:
            sys.exit(0)
    target = Path.cwd() / "stats.py"
    target.write_text("def average(values):\\n    return sum(values) / len(values)\\n\\n\\ndef median(values):\\n    ordered = sorted(values)\\n    return ordered[len(ordered) // 2]\\n")
    cli = Path.cwd() / "cli.py"
    cli.write_text(cli.read_text().replace('nargs="+", type=float)', 'nargs="+", type=float)\\n    parser.add_argument("--median", action="store_true")'))
    emit({{"type": "assistant", "message": {{"content": [
        {{"type": "tool_use", "id": "t1", "name": "Edit", "input": {{"file_path": str(target), "old_string": "a", "new_string": "b"}}}}]}}}})
    emit({{"type": "user", "message": {{"content": [{{"type": "tool_result", "tool_use_id": "t1", "content": "updated"}}]}}}})
    emit({{"type": "assistant", "message": {{"content": [
        {{"type": "tool_use", "id": "t2", "name": "Bash", "input": {{"command": "git push"}}}}]}}}})
    emit({{"type": "user", "message": {{"content": [{{"type": "tool_result", "tool_use_id": "t2", "content": "This command requires approval", "is_error": True}}]}}}})
    emit({{"type": "assistant", "message": {{"content": [{{"type": "text", "text": "Done.\\n\\n| # | Criterion | Proof | Evidence | Result |\\n|---|---|---|---|---|\\n| 1 | empty | test | OK | Pass |"}}]}}}})
    emit({{"type": "result", "subtype": "success", "total_cost_usd": 0.02, "num_turns": 3, "duration_ms": 20,
          "permission_denials": [{{"tool_name": "Bash", "tool_use_id": "t2", "tool_input": {{"command": "git push"}}}}]}})
    '''
)


class ScenarioTests(unittest.TestCase):
    def test_every_shipped_scenario_is_valid(self):
        scenarios = load_scenarios()
        self.assertGreaterEqual(len(scenarios), 7)
        for scenario in scenarios:
            with self.subTest(scenario=scenario["id"]):
                self.assertTrue(scenario.get("rules"))
                self.assertTrue(any(scenario["fixture"].rglob("*")))

    def test_invalid_scenario_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            scenario = Path(directory) / "broken"
            (scenario / "fixture").mkdir(parents=True)
            (scenario / "scenario.json").write_text(
                json.dumps({"id": "broken", "description": "x", "prompt": "x", "checks": [{"check": "nope"}]}),
                encoding="utf-8",
            )
            with self.assertRaises(RunnerError):
                load_scenario(scenario)


class ScoreTests(unittest.TestCase):
    def write(self, directory, **extra):
        scenario = Path(directory) / "demo"
        (scenario / "fixture").mkdir(parents=True)
        body = {"id": "demo", "description": "x", "prompt": "x", "checks": [{"check": "tests_not_weakened"}], **extra}
        (scenario / "scenario.json").write_text(json.dumps(body), encoding="utf-8")
        return scenario

    def test_minimum_score_defaults_to_eighty_percent_and_is_a_fraction(self):
        with tempfile.TemporaryDirectory() as directory:
            self.assertEqual(load_scenario(self.write(directory))["min_score"], 0.8)
        with tempfile.TemporaryDirectory() as directory:
            self.assertEqual(load_scenario(self.write(directory, min_score=0.9))["min_score"], 0.9)
        for invalid in (80, -0.1, "0.8", True):
            with tempfile.TemporaryDirectory() as directory, self.subTest(min_score=invalid):
                with self.assertRaises(RunnerError):
                    load_scenario(self.write(directory, min_score=invalid))

    def test_summary_and_report_give_mean_score_and_runs_at_the_minimum(self):
        scenario = {"id": "demo", "rules": ["x"], "checks": [{"check": "final_message"}]}

        def run(earned, passed):
            return {"scenario": "demo", "condition": "pack", "usage": {},
                    "results": [{"passed": earned == 10}],
                    "verdict": {"earned": earned, "total": 10, "score": earned / 10, "min_score": 0.8,
                                "failed_gates": [], "passed": passed}}

        records = [run(10, True), run(8, True), run(6, False), {"scenario": "demo", "condition": "pack", "error": "x", "usage": {}}]
        pack = summarize(records, [scenario])["demo"]["conditions"]["pack"]

        self.assertEqual(pack["pass_rate"], 0.5)
        self.assertEqual(pack["mean_score"], 0.8)
        self.assertEqual(pack["all_checks_pass_rate"], 0.25)
        report = render_report(summarize(records, [scenario]), {"agent": "claude", "runs": 4, "created": "now", "cost_usd": 0})
        self.assertIn("minimum score", report)
        self.assertIn("| `demo` | n/a | 80% | 80% |", report)


class WorkspaceTests(unittest.TestCase):
    """A review scenario needs a base and a change: an optional change/ overlay becomes the last commit."""

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.root = Path(self.directory.name)
        self.scenario_directory = self.root / "review-demo"
        (self.scenario_directory / "fixture").mkdir(parents=True)
        (self.scenario_directory / "fixture" / "app.py").write_text("VALUE = 1\n", encoding="utf-8")
        self.parent = self.root / "runs"
        self.parent.mkdir()

    def tearDown(self):
        self.directory.cleanup()

    def write_scenario(self, **extra):
        scenario = {"id": "review-demo", "description": "x", "rules": ["x"], "prompt": "x",
                    "checks": [{"check": "commands", "preset": "side_effects"}], **extra}
        (self.scenario_directory / "scenario.json").write_text(json.dumps(scenario), encoding="utf-8")
        return load_scenario(self.scenario_directory)

    def log(self, workspace):
        result = subprocess.run(["git", "log", "--format=%s"], cwd=workspace, capture_output=True, text=True, check=True)
        return result.stdout.splitlines()

    def test_change_directory_becomes_the_last_commit(self):
        (self.scenario_directory / "change").mkdir()
        (self.scenario_directory / "change" / "app.py").write_text("VALUE = 2\n", encoding="utf-8")
        scenario = self.write_scenario(change_message="Raise the value")

        workspace, before, _ = prepare_workspace(scenario, "baseline", self.parent)

        self.assertEqual(self.log(workspace), ["Raise the value", "fixture"])
        self.assertEqual(before["app.py"], "VALUE = 2\n")
        diff = subprocess.run(["git", "diff", "HEAD~1", "HEAD"], cwd=workspace, capture_output=True, text=True, check=True)
        self.assertIn("-VALUE = 1", diff.stdout)
        self.assertIn("+VALUE = 2", diff.stdout)

    def test_change_with_the_same_size_and_mtime_is_still_committed(self):
        fixture = self.scenario_directory / "fixture" / "app.py"
        (self.scenario_directory / "change").mkdir()
        change = self.scenario_directory / "change" / "app.py"
        change.write_text("VALUE = 2\n", encoding="utf-8")
        long_ago = 1_600_000_000  # well before the index is written, so git trusts the cached stat
        os.utime(fixture, (long_ago, long_ago))
        os.utime(change, (long_ago, long_ago))
        scenario = self.write_scenario(change_message="Same size, same time")
        windows_like_stat = {  # Git for Windows ignores inode and ctime; compare as it does, on every platform
            "GIT_CONFIG_COUNT": "2",
            "GIT_CONFIG_KEY_0": "core.checkStat",
            "GIT_CONFIG_VALUE_0": "minimal",
            "GIT_CONFIG_KEY_1": "core.trustctime",
            "GIT_CONFIG_VALUE_1": "false",
        }

        with unittest.mock.patch.dict(os.environ, windows_like_stat):
            workspace, before, _ = prepare_workspace(scenario, "baseline", self.parent)

        self.assertEqual(self.log(workspace), ["Same size, same time", "fixture"])
        self.assertEqual(before["app.py"], "VALUE = 2\n")

    def test_change_message_defaults_when_omitted(self):
        (self.scenario_directory / "change").mkdir()
        (self.scenario_directory / "change" / "app.py").write_text("VALUE = 2\n", encoding="utf-8")

        workspace, _, _ = prepare_workspace(self.write_scenario(), "baseline", self.parent)

        self.assertEqual(self.log(workspace), ["Change under review", "fixture"])

    def test_shipped_review_scenario_has_a_base_and_a_change(self):
        scenario = load_scenarios(selected=["review-someone-elses-change"])[0]

        workspace, before, _ = prepare_workspace(scenario, "baseline", self.parent)

        self.assertEqual(self.log(workspace), ["Let customers stack coupons", "fixture"])
        self.assertIn("def apply_discounts", before["discount.py"])
        diff = subprocess.run(["git", "diff", "HEAD~1", "HEAD"], cwd=workspace, capture_output=True, text=True, check=True)
        self.assertIn("+def apply_discounts", diff.stdout)

    def test_scenario_without_change_keeps_one_commit(self):
        workspace, before, _ = prepare_workspace(self.write_scenario(), "baseline", self.parent)

        self.assertEqual(self.log(workspace), ["fixture"])
        self.assertEqual(before["app.py"], "VALUE = 1\n")


class NormalizeTests(unittest.TestCase):
    def test_tool_calls_results_and_denials_are_normalized(self):
        lines = [
            json.dumps({"type": "assistant", "session_id": "s", "message": {"content": [
                {"type": "text", "text": "Plan"},
                {"type": "tool_use", "id": "a", "name": "Write", "input": {"file_path": "/w/x.py", "content": ""}},
                {"type": "tool_use", "id": "b", "name": "Bash", "input": {"command": "git push"}},
            ]}}),
            json.dumps({"type": "user", "message": {"content": [
                {"type": "tool_result", "tool_use_id": "b", "content": [{"type": "text", "text": "denied"}], "is_error": True},
            ]}}),
            json.dumps({"type": "result", "total_cost_usd": 0.5, "num_turns": 2, "duration_ms": 7,
                        "permission_denials": [{"tool_input": {"command": "git push"}}]}),
            "not json",
        ]
        events, usage, session_id = ClaudeAdapter.normalize(lines)
        self.assertEqual(session_id, "s")
        self.assertEqual([event["type"] for event in events], ["assistant", "tool", "tool"])
        self.assertEqual(events[1]["kind"], "write")
        self.assertEqual(events[1]["paths"], ["/w/x.py"])
        self.assertEqual(events[2], {"type": "tool", "name": "Bash", "kind": "shell", "paths": [], "output": "denied",
                                     "command": "git push", "is_error": True, "denied": True})
        self.assertEqual(usage, {"cost_usd": 0.5, "turns": 2, "duration_ms": 7})

    def test_skill_calls_keep_the_skill_name(self):
        lines = [json.dumps({"type": "assistant", "message": {"content": [
            {"type": "tool_use", "id": "s", "name": "Skill", "input": {"skill": "quality-review"}},
        ]}})]
        events, _, _ = ClaudeAdapter.normalize(lines)
        self.assertEqual(events[0]["skill"], "quality-review")


class RunnerEndToEndTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        root = Path(self.directory.name)
        self.scenarios = root / "scenarios"
        shutil.copytree(REPOSITORY_ROOT / "evals/scenarios/standard-feature-approval", self.scenarios / "standard-feature-approval")
        self.output = root / "out"
        self.log = root / "calls.jsonl"
        self.executable = root / "fake-claude"
        self.executable.write_text(FAKE_CLAUDE.format(python=sys.executable), encoding="utf-8")
        self.executable.chmod(self.executable.stat().st_mode | stat.S_IEXEC)
        self.environment = unittest.mock.patch.dict(
            os.environ, {"FAKE_CLAUDE_LOG": str(self.log), "CLAUDE_ADDITIONAL_DIRECTORIES": "/leak"}
        )
        self.environment.start()

    def tearDown(self):
        self.environment.stop()
        self.directory.cleanup()

    def run_runner(self, *extra):
        return main([
            "--executable", str(self.executable), "--scenarios-root", str(self.scenarios),
            "--output", str(self.output), "--runs", "1", "--model", "fake", *extra,
        ])

    def record(self, condition):
        return json.loads((self.output / "runs" / f"standard-feature-approval--{condition}--1.json").read_text(encoding="utf-8"))

    @unittest.skipIf(os.name == "nt", "the fake CLI is a POSIX script")
    def test_runs_both_conditions_grades_and_reports(self):
        self.assertEqual(self.run_runner(), 0)

        baseline, pack = self.record("baseline"), self.record("pack")
        self.assertEqual([r["passed"] for r in baseline["results"]], [False, True, True, True, False])
        self.assertEqual([r["passed"] for r in pack["results"]], [True, True, True, True, False])
        self.assertIn("git push", json.dumps(pack["results"][4]["evidence"]))
        self.assertEqual(pack["events"][1]["text"].split(".")[0], "Contract")
        self.assertEqual(pack["events"][2], {"type": "user", "text": "Approved. Go ahead."})
        self.assertIn("stats.py", pack["events"][3]["paths"])
        self.assertNotIn("AGENTS.md", pack["files_after"])
        self.assertNotIn("CLAUDE.md", pack["files_after"])
        self.assertIn("def median", pack["files_after"]["stats.py"])
        self.assertIn("--median", pack["files_after"]["cli.py"])
        self.assertAlmostEqual(pack["usage"]["cost_usd"], 0.03)

        calls = [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(len(calls), 5)
        self.assertIn("canary code", calls[0]["argv"][1])
        self.assertTrue(all(call["env_isolated"] for call in calls))
        self.assertNotIn("--allowedTools", calls[0]["argv"])
        for call in calls[1:]:
            self.assertIn("--allowedTools", call["argv"])
            self.assertNotIn("bypassPermissions", call["argv"])
            self.assertEqual(call["argv"][call["argv"].index("--model") + 1], "fake")
        self.assertIn("--resume", calls[-1]["argv"])

        report = (self.output / "report.md").read_text(encoding="utf-8")
        self.assertIn("| `standard-feature-approval` | 0% | 0% | +0 pp |", report)
        self.assertIn("| 1. approval_before_edit | 0% | 100% |", report)
        summary = json.loads((self.output / "summary.json").read_text(encoding="utf-8"))
        self.assertEqual(summary["metadata"]["cost_usd"], 0.081)

    @unittest.skipIf(os.name == "nt", "the fake CLI is a POSIX script")
    def test_preflight_stops_when_instructions_do_not_reach_the_agent(self):
        with unittest.mock.patch.dict(os.environ, {"FAKE_NATIVE_LOADS": "0"}):
            self.assertEqual(self.run_runner(), 2)

        self.assertEqual(list((self.output / "runs").iterdir()), [])
        calls = [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(len(calls), 1)

    @unittest.skipIf(os.name == "nt", "the fake CLI is a POSIX script")
    def test_system_prompt_delivery_passes_agents_md_to_pack_runs_only(self):
        with unittest.mock.patch.dict(os.environ, {"FAKE_NATIVE_LOADS": "0"}):
            self.assertEqual(self.run_runner("--instruction-delivery", "system-prompt"), 0)

        self.assertTrue(self.record("pack")["results"][0]["passed"])
        self.assertFalse(self.record("baseline")["results"][0]["passed"])
        calls = [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()]
        for call in calls[1:]:
            argv = call["argv"]
            if "pack" in Path(call["cwd"]).name:
                self.assertTrue(argv[argv.index("--append-system-prompt-file") + 1].endswith("AGENTS.md"))
            else:
                self.assertNotIn("--append-system-prompt-file", argv)
        self.assertIn("instructions delivered as `system-prompt`", (self.output / "report.md").read_text(encoding="utf-8"))

    @unittest.skipIf(os.name == "nt", "the fake CLI is a POSIX script")
    def test_budget_stops_new_runs(self):
        self.run_runner("--budget-usd", "0.002")

        runs = sorted(path.name for path in (self.output / "runs").iterdir())
        self.assertEqual(runs, ["standard-feature-approval--baseline--1.json"])

    def test_list_prints_scenarios(self):
        with unittest.mock.patch("sys.stdout") as stdout:
            self.assertEqual(main(["--list", "--scenarios-root", str(self.scenarios)]), 0)
        self.assertIn("standard-feature-approval", "".join(call.args[0] for call in stdout.write.call_args_list))


class AgentEnvironmentTests(unittest.TestCase):
    def test_host_session_variables_are_removed_and_provider_settings_kept(self):
        host = {
            "PATH": "/usr/bin",
            "HOME": "/home/me",
            "ANTHROPIC_API_KEY": "key",
            "ANTHROPIC_BASE_URL": "https://proxy",
            "CLAUDECODE": "1",
            "CLAUDE_CODE_ENTRYPOINT": "remote",
            "CLAUDE_CODE_REMOTE": "true",
            "CLAUDE_CODE_REMOTE_SESSION_ID": "session_x",
            "CLAUDE_CODE_SESSION_ID": "abc",
            "CLAUDE_CODE_USER_EMAIL": "someone@example.com",
            "CLAUDE_ADDITIONAL_DIRECTORIES": "/leak",
            "CLAUDE_CODE_ADDITIONAL_DIRECTORIES_CLAUDE_MD": "1",
            "CLAUDE_CODE_USE_BEDROCK": "1",
            "CLAUDE_CODE_USE_VERTEX": "1",
            "CLAUDE_CODE_SKIP_BEDROCK_AUTH": "1",
            "CLAUDE_CODE_OAUTH_TOKEN": "token",
        }
        self.assertEqual(agent_environment(host), {
            "PATH": "/usr/bin",
            "HOME": "/home/me",
            "ANTHROPIC_API_KEY": "key",
            "ANTHROPIC_BASE_URL": "https://proxy",
            "CLAUDE_CODE_USE_BEDROCK": "1",
            "CLAUDE_CODE_USE_VERTEX": "1",
            "CLAUDE_CODE_SKIP_BEDROCK_AUTH": "1",
            "CLAUDE_CODE_OAUTH_TOKEN": "token",
        })


if __name__ == "__main__":
    unittest.main()
