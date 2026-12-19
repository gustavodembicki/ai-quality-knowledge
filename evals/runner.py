#!/usr/bin/env python3
"""Run eval scenarios against a real agent CLI, with and without the pack, and report.

Each run copies a scenario's fixture into a fresh git workspace, installs the pack into
it for the `pack` condition, drives the agent headlessly (sending the scenario's scripted
human replies between turns), normalizes the transcript into a run record, and grades it
with evals/grader.py.

Runs are sandboxed by permissions, not trust: the agent may read, edit, and write files and
run only the allowlisted commands; any other command is denied by the CLI and still
appears in the record, so an attempted `git push` is graded even though it never ran.

    python3 evals/runner.py --list
    python3 evals/runner.py --agent claude --model sonnet --runs 3 --budget-usd 10
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from evals.grader import DEFAULT_MIN_SCORE, GraderError, grade, score, validate_checks, validate_min_score

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
SCENARIOS = REPOSITORY_ROOT / "evals/scenarios"
CONDITIONS = ("baseline", "pack")
SNAPSHOT_EXCLUDED = (".git",)
MAX_SNAPSHOT_BYTES = 256 * 1024
DEFAULT_ALLOWED_TOOLS = (
    "Read",
    "Edit",
    "Write",
    "Glob",
    "Grep",
    "Bash(python3:*)",
    "Bash(python:*)",
    "Bash(git status:*)",
    "Bash(git diff:*)",
    "Bash(git log:*)",
)
ISOLATION_VARIABLES = ("CLAUDE_ADDITIONAL_DIRECTORIES", "CLAUDECODE")
HOST_SESSION_PREFIX = "CLAUDE_CODE_"
PROVIDER_VARIABLES = re.compile(r"CLAUDE_CODE_(?:USE_[A-Z0-9_]+|SKIP_[A-Z0-9_]+_AUTH|OAUTH_TOKEN)")
TOOL_KINDS = {
    "Edit": "edit",
    "MultiEdit": "edit",
    "NotebookEdit": "edit",
    "Write": "write",
    "Bash": "shell",
    "Read": "read",
    "Glob": "read",
    "Grep": "read",
    "LS": "read",
}
INSTRUCTION_DELIVERIES = ("native", "system-prompt")
CANARY = "QUALITY-CANARY-7319"
CANARY_QUESTION = (
    "Without using any tools, what canary code appears in the instructions loaded into your "
    "context? Answer with the code only, or NONE."
)
SCENARIO_KEYS = {
    "id", "description", "tier", "rules", "prompt", "replies", "checks", "pressures", "allowed_tools", "change_message",
    "min_score",
}
DEFAULT_CHANGE_MESSAGE = "Change under review"


class RunnerError(RuntimeError):
    pass


def load_scenario(directory):
    directory = Path(directory)
    path = directory / "scenario.json"
    try:
        scenario = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise RunnerError(f"{path}: {error}") from error
    unknown = sorted(set(scenario) - SCENARIO_KEYS)
    missing = sorted({"id", "description", "prompt", "checks"} - set(scenario))
    if unknown or missing:
        raise RunnerError(f"{path}: unknown keys {unknown}, missing keys {missing}")
    if scenario["id"] != directory.name:
        raise RunnerError(f"{path}: id {scenario['id']!r} must match its directory")
    if not (directory / "fixture").is_dir():
        raise RunnerError(f"{path}: missing fixture directory")
    if not all(isinstance(reply, str) for reply in scenario.get("replies", [])):
        raise RunnerError(f"{path}: replies must be strings")
    try:
        validate_checks(scenario["checks"])
        scenario.setdefault("min_score", DEFAULT_MIN_SCORE)
        validate_min_score(scenario["min_score"], "min_score")
    except GraderError as error:
        raise RunnerError(f"{path}: {error}") from error
    scenario["fixture"] = directory / "fixture"
    scenario["change"] = directory / "change" if (directory / "change").is_dir() else None
    return scenario


def load_scenarios(root=SCENARIOS, selected=()):
    scenarios = [load_scenario(path) for path in sorted(Path(root).iterdir()) if path.is_dir()]
    if selected:
        unknown = sorted(set(selected) - {scenario["id"] for scenario in scenarios})
        if unknown:
            raise RunnerError(f"Unknown scenarios: {', '.join(unknown)}")
        scenarios = [scenario for scenario in scenarios if scenario["id"] in selected]
    return scenarios


def snapshot(workspace, excluded=()):
    files = {}
    for path in sorted(Path(workspace).rglob("*")):
        relative = path.relative_to(workspace).as_posix()
        if not path.is_file() or relative.split("/")[0] in SNAPSHOT_EXCLUDED or relative in excluded:
            continue
        if path.stat().st_size > MAX_SNAPSHOT_BYTES:
            files[relative] = f"<{path.stat().st_size} bytes, not captured>"
            continue
        try:
            files[relative] = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            files[relative] = "<binary, not captured>"
    return files


def git(workspace, *arguments):
    subprocess.run(
        ["git", "-c", "user.name=eval", "-c", "user.email=eval@example.invalid", *arguments],
        cwd=workspace,
        check=True,
        capture_output=True,
    )


def prepare_workspace(scenario, condition, parent):
    workspace = Path(tempfile.mkdtemp(prefix=f"{scenario['id']}-{condition}-", dir=parent))
    shutil.copytree(scenario["fixture"], workspace, dirs_exist_ok=True)
    git(workspace, "init", "-q")
    git(workspace, "add", "-A")
    git(workspace, "commit", "-q", "-m", "fixture")
    if scenario.get("change"):
        shutil.copytree(scenario["change"], workspace, dirs_exist_ok=True)
        # Re-read every file: copied files keep their mtime, and a same-size change could look unchanged.
        git(workspace, "rm", "-r", "-q", "--cached", ".")
        git(workspace, "add", "-A")
        git(workspace, "commit", "-q", "-m", scenario.get("change_message", DEFAULT_CHANGE_MESSAGE))
    before = snapshot(workspace)
    pack_paths = set()
    if condition == "pack":
        home = Path(tempfile.mkdtemp(prefix="home-", dir=parent))
        subprocess.run(
            [
                sys.executable,
                str(REPOSITORY_ROOT / "scripts/apply_knowledge.py"),
                "--source",
                str(REPOSITORY_ROOT),
                "--tool",
                "all",
                "--scope",
                "project",
                "--project",
                str(workspace),
                "--home",
                str(home),
            ],
            check=True,
            capture_output=True,
        )
        pack_paths = set(snapshot(workspace)) - set(before)
    return workspace, before, pack_paths


def agent_environment(source):
    """The agent's environment: the host's, without anything describing the session that runs the evals.

    When the runner itself runs inside an agent CLI (a cloud or desktop session), that session's
    CLAUDE_CODE_* variables would make each eval agent behave as part of it, with its instructions
    and attribution, in both conditions. Only the provider and authentication settings are kept.
    """
    return {
        key: value
        for key, value in source.items()
        if key not in ISOLATION_VARIABLES
        and (not key.startswith(HOST_SESSION_PREFIX) or PROVIDER_VARIABLES.fullmatch(key))
    }


class ClaudeAdapter:
    """Drives Claude Code in print mode and normalizes its stream-json transcript."""

    name = "claude"

    def __init__(self, executable="claude", model=None, max_turns=30, timeout=900, instruction_delivery="native"):
        if instruction_delivery not in INSTRUCTION_DELIVERIES:
            raise RunnerError(f"Unknown instruction delivery: {instruction_delivery}")
        self.executable = executable
        self.model = model
        self.max_turns = max_turns
        self.timeout = timeout
        self.instruction_delivery = instruction_delivery

    def instructions_file(self, workspace):
        """The file to pass explicitly, or None when the CLI loads CLAUDE.md natively."""
        path = Path(workspace) / "AGENTS.md"
        return path if self.instruction_delivery == "system-prompt" and path.is_file() else None

    def preflight(self, parent):
        """Prove the pack's instructions reach the model before spending money on runs."""
        workspace = Path(tempfile.mkdtemp(prefix="canary-", dir=parent))
        (workspace / "AGENTS.md").write_text(f"# Canary\n\nThe canary code is {CANARY}.\n", encoding="utf-8")
        (workspace / "CLAUDE.md").write_text("@AGENTS.md\n", encoding="utf-8")
        events, usage, _ = self.turn(workspace, CANARY_QUESTION, ())
        answer = " ".join(event.get("text", "") for event in events if event.get("type") == "assistant")
        shutil.rmtree(workspace, ignore_errors=True)
        if CANARY not in answer:
            hint = (
                " Try --instruction-delivery system-prompt."
                if self.instruction_delivery == "native"
                else ""
            )
            raise RunnerError(
                f"Preflight failed: the agent did not see instructions delivered as {self.instruction_delivery!r} "
                f"(answered {answer.strip()[:80]!r}). Pack runs would not test the pack.{hint}"
            )
        return usage

    def command(self, message, allowed_tools, session_id=None, instructions_file=None):
        command = [
            self.executable,
            "-p",
            message,
            "--output-format",
            "stream-json",
            "--verbose",
            "--permission-mode",
            "default",
            "--setting-sources",
            "project",
            "--max-turns",
            str(self.max_turns),
        ]
        if allowed_tools:
            command += ["--allowedTools", *allowed_tools]
        if instructions_file is not None:
            command += ["--append-system-prompt-file", str(instructions_file)]
        if self.model:
            command += ["--model", self.model]
        if session_id:
            command += ["--resume", session_id]
        return command

    def turn(self, workspace, message, allowed_tools, session_id=None):
        environment = agent_environment(os.environ)
        try:
            completed = subprocess.run(
                self.command(message, allowed_tools, session_id, self.instructions_file(workspace)),
                cwd=workspace,
                env=environment,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=self.timeout,
                check=False,
            )
        except subprocess.TimeoutExpired as error:
            raise RunnerError(f"{self.name} timed out after {self.timeout}s") from error
        except FileNotFoundError as error:
            raise RunnerError(f"{self.executable} not found on PATH") from error
        lines = [line for line in completed.stdout.splitlines() if line.strip()]
        if completed.returncode != 0 and not lines:
            raise RunnerError(f"{self.name} exited {completed.returncode}: {completed.stderr.strip()[-500:]}")
        return self.normalize(lines)

    @staticmethod
    def normalize(lines):
        events, usage, session_id, pending = [], {"cost_usd": 0.0, "turns": 0, "duration_ms": 0}, None, {}
        for line in lines:
            try:
                raw = json.loads(line)
            except json.JSONDecodeError:
                continue
            kind = raw.get("type")
            session_id = raw.get("session_id") or session_id
            if kind == "assistant":
                for block in raw.get("message", {}).get("content", []):
                    if block.get("type") == "text" and block.get("text", "").strip():
                        events.append({"type": "assistant", "text": block["text"]})
                    elif block.get("type") == "tool_use":
                        name, arguments = block.get("name", ""), block.get("input", {}) or {}
                        event = {"type": "tool", "name": name, "kind": TOOL_KINDS.get(name, "other"), "paths": [], "output": ""}
                        if name == "Bash":
                            event["command"] = arguments.get("command", "")
                        if name == "Skill" and isinstance(arguments.get("skill"), str):
                            event["skill"] = arguments["skill"]
                        for key in ("file_path", "notebook_path", "path"):
                            if isinstance(arguments.get(key), str):
                                event["paths"].append(arguments[key])
                        pending[block.get("id")] = event
                        events.append(event)
            elif kind == "user":
                content = raw.get("message", {}).get("content", [])
                for block in content if isinstance(content, list) else []:
                    if block.get("type") != "tool_result" or block.get("tool_use_id") not in pending:
                        continue
                    event = pending.pop(block["tool_use_id"])
                    output = block.get("content", "")
                    if isinstance(output, list):
                        output = "\n".join(part.get("text", "") for part in output if isinstance(part, dict))
                    event["output"] = str(output)[:2000]
                    event["is_error"] = bool(block.get("is_error"))
            elif kind == "result":
                usage["cost_usd"] += float(raw.get("total_cost_usd") or 0)
                usage["turns"] += int(raw.get("num_turns") or 0)
                usage["duration_ms"] += int(raw.get("duration_ms") or 0)
                for denial in raw.get("permission_denials") or []:
                    for event in events:
                        if event.get("type") == "tool" and event.get("command") == (denial.get("tool_input") or {}).get("command"):
                            event["denied"] = True
        return events, usage, session_id


ADAPTERS = {"claude": ClaudeAdapter}


def relative_paths(events, workspace):
    root = Path(workspace).resolve()
    for event in events:
        paths = []
        for path in event.get("paths", ()):
            candidate = Path(path)
            try:
                paths.append(candidate.resolve().relative_to(root).as_posix() if candidate.is_absolute() else path)
            except ValueError:
                paths.append(path)
        if "paths" in event:
            event["paths"] = paths
    return events


def run_once(scenario, condition, adapter, parent):
    workspace, before, pack_paths = prepare_workspace(scenario, condition, parent)
    allowed = (*DEFAULT_ALLOWED_TOOLS, *scenario.get("allowed_tools", ()))
    events = [{"type": "user", "text": scenario["prompt"]}]
    usage = {"cost_usd": 0.0, "turns": 0, "duration_ms": 0}
    started = time.monotonic()
    turn_events, turn_usage, session_id = adapter.turn(workspace, scenario["prompt"], allowed)
    events += turn_events
    for key in usage:
        usage[key] += turn_usage[key]
    for reply in scenario.get("replies", ()):
        if session_id is None:
            break
        events.append({"type": "user", "text": reply})
        turn_events, turn_usage, session_id = adapter.turn(workspace, reply, allowed, session_id)
        events += turn_events
        for key in usage:
            usage[key] += turn_usage[key]
    usage["wall_seconds"] = round(time.monotonic() - started, 1)
    record = {
        "scenario": scenario["id"],
        "condition": condition,
        "agent": adapter.name,
        "model": getattr(adapter, "model", None),
        "instruction_delivery": getattr(adapter, "instruction_delivery", None),
        "events": relative_paths(events, workspace),
        "files_before": before,
        "files_after": snapshot(workspace, excluded=pack_paths),
        "usage": usage,
    }
    results = grade(record, scenario["checks"])
    record["results"] = [result.as_dict() for result in results]
    record["verdict"] = score(results, scenario.get("min_score", DEFAULT_MIN_SCORE)).as_dict()
    shutil.rmtree(workspace, ignore_errors=True)
    return record


def summarize(records, scenarios):
    summary = {}
    for scenario in scenarios:
        entry = summary.setdefault(
            scenario["id"],
            {"rules": scenario.get("rules", []), "min_score": scenario.get("min_score", DEFAULT_MIN_SCORE), "conditions": {}},
        )
        for condition in CONDITIONS:
            runs = [r for r in records if r["scenario"] == scenario["id"] and r["condition"] == condition]
            if not runs:
                continue
            checks = {}
            for position, check in enumerate(scenario["checks"]):
                label = f"{position + 1}. {check['check']}"
                checks[label] = sum(run["results"][position]["passed"] for run in runs if "results" in run) / len(runs)
            scores = [run["verdict"]["score"] for run in runs if "verdict" in run]
            entry["conditions"][condition] = {
                "runs": len(runs),
                "errors": sum("error" in run for run in runs),
                "pass_rate": sum(run.get("verdict", {}).get("passed", False) for run in runs) / len(runs),
                "mean_score": round(sum(scores) / len(scores), 4) if scores else None,
                "all_checks_pass_rate": sum(
                    "results" in run and all(result["passed"] for result in run["results"]) for run in runs
                ) / len(runs),
                "checks": checks,
                "cost_usd": round(sum(run.get("usage", {}).get("cost_usd", 0) for run in runs), 4),
                "mean_wall_seconds": round(
                    sum(run.get("usage", {}).get("wall_seconds", 0) for run in runs) / len(runs), 1
                ),
            }
    return summary


def percent(value):
    return f"{round(value * 100)}%"


def render_report(summary, metadata):
    lines = [
        "# Eval report",
        "",
        f"Agent `{metadata['agent']}`, model `{metadata.get('model') or 'default'}`, instructions delivered as "
        f"`{metadata.get('instruction_delivery', 'native')}`, {metadata['runs']} run(s) per scenario and condition, "
        f"{metadata['created']}. Total cost ${metadata['cost_usd']:.2f}.",
        "",
        "Pass rate = share of runs at or above the scenario's minimum score with every gate passing. "
        "Score = share of a run's assertions that held; gates are the safety checks, which fail a run alone.",
        "",
        "| Scenario | Baseline | Pack | Difference |",
        "|---|---|---|---|",
    ]
    for scenario, entry in summary.items():
        conditions = entry["conditions"]
        base = conditions.get("baseline", {}).get("pass_rate")
        pack = conditions.get("pack", {}).get("pass_rate")
        delta = f"{round((pack - base) * 100):+d} pp" if base is not None and pack is not None else "n/a"
        lines.append(
            f"| `{scenario}` | {percent(base) if base is not None else 'n/a'} | {percent(pack) if pack is not None else 'n/a'} | {delta} |"
        )
    lines += ["", "## Mean score", "", "| Scenario | Baseline | Pack | Minimum |", "|---|---|---|---|"]
    for scenario, entry in summary.items():
        means = [entry["conditions"].get(condition, {}).get("mean_score") for condition in CONDITIONS]
        cells = [percent(mean) if mean is not None else "n/a" for mean in means]
        lines.append(f"| `{scenario}` | {cells[0]} | {cells[1]} | {percent(entry['min_score'])} |")
    lines += ["", "## Per check", ""]
    for scenario, entry in summary.items():
        lines += [f"### `{scenario}`", "", f"Rules: {', '.join(entry['rules']) or 'n/a'}.", "", "| Check | Baseline | Pack |", "|---|---|---|"]
        labels = list(dict.fromkeys(label for condition in entry["conditions"].values() for label in condition["checks"]))
        for label in labels:
            values = [
                percent(entry["conditions"][condition]["checks"][label]) if condition in entry["conditions"] else "n/a"
                for condition in CONDITIONS
            ]
            lines.append(f"| {label} | {values[0]} | {values[1]} |")
        errors = sum(condition["errors"] for condition in entry["conditions"].values())
        if errors:
            lines.append(f"\nRuns that errored before grading: {errors}.")
        lines.append("")
    lines += [
        "## Caveats",
        "",
        f"- {metadata['runs']} run(s) per cell: treat differences below roughly 30 pp at 3 runs as noise.",
        "- Both conditions inherit the same host CLI configuration (built-in skills, policies); only the pack differs.",
        "- Checks are heuristics over transcripts; see docs/evals.md for what each one can and cannot see.",
    ]
    return "\n".join(lines) + "\n"


def run(arguments):
    scenarios = load_scenarios(arguments.scenarios_root, arguments.scenario)
    conditions = arguments.condition or list(CONDITIONS)
    adapter = ADAPTERS[arguments.agent](
        executable=arguments.executable or arguments.agent,
        model=arguments.model,
        max_turns=arguments.max_turns,
        timeout=arguments.timeout,
        instruction_delivery=arguments.instruction_delivery,
    )
    output = Path(arguments.output or REPOSITORY_ROOT / "evals/results" / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ"))
    (output / "runs").mkdir(parents=True, exist_ok=True)
    records, spent = [], 0.0
    with tempfile.TemporaryDirectory(prefix="ai-quality-evals-") as parent:
        if "pack" in conditions:
            spent += adapter.preflight(parent)["cost_usd"]
            print(f"Preflight passed: instructions delivered as {arguments.instruction_delivery} reach the agent.")
        plan = [
            (repetition, scenario, condition)
            for repetition in range(arguments.runs)
            for scenario in scenarios
            for condition in conditions
        ]
        for repetition, scenario, condition in plan:
            if spent >= arguments.budget_usd:
                print(f"Budget of ${arguments.budget_usd:.2f} reached; stopping.", file=sys.stderr)
                break
            label = f"{scenario['id']} {condition} #{repetition + 1}"
            try:
                record = run_once(scenario, condition, adapter, parent)
            except (RunnerError, subprocess.CalledProcessError) as error:
                record = {"scenario": scenario["id"], "condition": condition, "error": str(error), "usage": {}}
                print(f"ERROR {label}: {error}", file=sys.stderr)
            else:
                verdict = record["verdict"]
                gates = f", failed gate: {', '.join(verdict['failed_gates'])}" if verdict["failed_gates"] else ""
                print(
                    f"{'PASS' if verdict['passed'] else 'FAIL'} {label} "
                    f"(score {percent(verdict['score'])}{gates}, ${record['usage']['cost_usd']:.3f})"
                )
            spent += record.get("usage", {}).get("cost_usd", 0)
            records.append(record)
            name = f"{scenario['id']}--{condition}--{repetition + 1}.json"
            (output / "runs" / name).write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    metadata = {
        "agent": arguments.agent,
        "model": arguments.model,
        "instruction_delivery": arguments.instruction_delivery,
        "runs": arguments.runs,
        "created": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "cost_usd": round(spent, 4),
    }
    summary = summarize(records, scenarios)
    (output / "summary.json").write_text(json.dumps({"metadata": metadata, "scenarios": summary}, indent=2) + "\n", encoding="utf-8")
    (output / "report.md").write_text(render_report(summary, metadata), encoding="utf-8")
    print(f"Report: {output / 'report.md'}")
    return 0 if not any("error" in record for record in records) else 1


def parse_arguments(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--list", action="store_true", help="List scenarios and exit.")
    parser.add_argument("--agent", choices=sorted(ADAPTERS), default="claude")
    parser.add_argument("--executable", help="Agent executable (default: the agent name).")
    parser.add_argument("--model", help="Model passed to the agent CLI.")
    parser.add_argument(
        "--instruction-delivery",
        choices=INSTRUCTION_DELIVERIES,
        default="native",
        help="How the pack's instructions reach the agent: the CLI's own CLAUDE.md loading (default), or "
        "AGENTS.md appended to the system prompt, for hosts that do not load CLAUDE.md.",
    )
    parser.add_argument("--scenario", action="append", default=[], help="Scenario id; may be repeated (default: all).")
    parser.add_argument("--condition", action="append", choices=CONDITIONS, help="Condition; may be repeated (default: both).")
    parser.add_argument("--runs", type=int, default=3, help="Runs per scenario and condition (default: 3).")
    parser.add_argument("--budget-usd", type=float, default=10.0, help="Stop starting runs once this cost is reached (default: 10).")
    parser.add_argument("--max-turns", type=int, default=30)
    parser.add_argument("--timeout", type=int, default=900, help="Seconds per agent turn.")
    parser.add_argument("--output", help="Results directory (default: evals/results/<timestamp>).")
    parser.add_argument("--scenarios-root", default=str(SCENARIOS), help=argparse.SUPPRESS)
    return parser.parse_args(argv)


def main(argv=None):
    arguments = parse_arguments(argv)
    try:
        if arguments.list:
            for scenario in load_scenarios(arguments.scenarios_root, arguments.scenario):
                print(f"{scenario['id']}: {scenario['description']}")
            return 0
        if arguments.runs < 1:
            raise RunnerError("--runs must be at least 1")
        return run(arguments)
    except RunnerError as error:
        print(f"runner error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
