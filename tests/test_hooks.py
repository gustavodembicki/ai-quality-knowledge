import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
DELIVERY_GATE = REPOSITORY_ROOT / "hooks/delivery_gate.py"
BIGQUERY_GUARD = REPOSITORY_ROOT / "hooks/bigquery_guard.py"


def user(text):
    return {"type": "user", "message": {"role": "user", "content": text}}


def assistant(*content):
    return {"type": "assistant", "message": {"role": "assistant", "content": list(content)}}


def text(value):
    return {"type": "text", "text": value}


def tool(name, **arguments):
    return {"type": "tool_use", "id": name, "name": name, "input": arguments}


def tool_result():
    return {"type": "user", "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "x", "content": "ok"}]}}


class DeliveryGateTests(unittest.TestCase):
    def run_gate(self, transcript, **payload):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "transcript.jsonl"
            path.write_text("".join(json.dumps(entry) + "\n" for entry in transcript), encoding="utf-8")
            completed = subprocess.run(
                [sys.executable, str(DELIVERY_GATE)],
                input=json.dumps({"transcript_path": str(path), "stop_hook_active": False, **payload}),
                capture_output=True,
                text=True,
                check=True,
            )
        return json.loads(completed.stdout) if completed.stdout.strip() else None

    def test_blocks_an_edit_with_nothing_run_after_it(self):
        decision = self.run_gate([
            user("Add a docstring"),
            assistant(tool("Edit", file_path="calc.py")),
            tool_result(),
            assistant(text("Done, `calc.py` now has a docstring.")),
        ])
        self.assertEqual(decision["decision"], "block")
        self.assertIn("Not proven", decision["reason"])

    def test_allows_an_edit_followed_by_a_run(self):
        self.assertIsNone(self.run_gate([
            user("Fix it"),
            assistant(tool("Edit", file_path="calc.py")),
            tool_result(),
            assistant(tool("Bash", command="python3 -m unittest")),
            tool_result(),
            assistant(text("Done.")),
        ]))

    def test_blocks_when_the_run_came_before_the_last_edit(self):
        decision = self.run_gate([
            user("Fix it"),
            assistant(tool("Edit", file_path="calc.py")),
            assistant(tool("Bash", command="python3 -m unittest")),
            assistant(tool("Write", file_path="calc.py")),
            assistant(text("Done.")),
        ])
        self.assertEqual(decision["decision"], "block")

    def test_allows_an_explicitly_unverified_result(self):
        self.assertIsNone(self.run_gate([
            user("Raise the timeout"),
            assistant(tool("Edit", file_path="deploy.yaml")),
            assistant(text("Changed the timeout. Not proven: I cannot reach the deploy environment from here.")),
        ]))

    def test_allows_turns_without_edits(self):
        self.assertIsNone(self.run_gate([user("Plan it"), assistant(text("Contract draft. Approve?"))]))

    def test_only_the_current_turn_counts(self):
        self.assertIsNone(self.run_gate([
            user("Fix it"),
            assistant(tool("Edit", file_path="calc.py")),
            assistant(text("Done.")),
            user("Thanks, what changed?"),
            assistant(text("A docstring.")),
        ]))

    def test_never_blocks_twice_in_a_row(self):
        transcript = [user("x"), assistant(tool("Edit", file_path="a.py")), assistant(text("Done."))]
        self.assertIsNone(self.run_gate(transcript, stop_hook_active=True))

    def test_bad_input_never_blocks(self):
        for stdin in ("not json", json.dumps({"transcript_path": "/nonexistent/x.jsonl"})):
            with self.subTest(stdin=stdin):
                completed = subprocess.run(
                    [sys.executable, str(DELIVERY_GATE)], input=stdin, capture_output=True, text=True, check=False
                )
                self.assertEqual((completed.returncode, completed.stdout), (0, ""))


class BigQueryGuardTests(unittest.TestCase):
    def decide(self, command, tool_name="Bash"):
        completed = subprocess.run(
            [sys.executable, str(BIGQUERY_GUARD)],
            input=json.dumps({"tool_name": tool_name, "tool_input": {"command": command}}),
            capture_output=True,
            text=True,
            check=True,
        )
        if not completed.stdout.strip():
            return None
        return json.loads(completed.stdout)["hookSpecificOutput"]["permissionDecision"]

    def test_denies_direct_queries(self):
        for command in (
            "bq query 'SELECT 1'",
            "bq --project_id=p query --use_legacy_sql=false 'SELECT 1'",
            "bq -q --format=json query 'SELECT 1'",
            "cd x && bq query 'SELECT 1'",
            "echo q | xargs bq query",
        ):
            with self.subTest(command=command):
                self.assertEqual(self.decide(command), "deny")

    def test_allows_the_guard_and_metadata_commands(self):
        for command in (
            "python3 scripts/bq_guard.py --sql 'SELECT 1'",
            "bq show --format=json p:d.t",
            "bq ls p:d",
            "grep -rn 'bq query' docs",
        ):
            with self.subTest(command=command):
                self.assertIsNone(self.decide(command))

    def test_adversarial_flags_do_not_backtrack(self):
        completed = subprocess.run(
            [sys.executable, str(BIGQUERY_GUARD)],
            input=json.dumps({"tool_name": "Bash", "tool_input": {"command": "bq -" + "-! -" * 40}}),
            capture_output=True,
            text=True,
            check=True,
            timeout=10,
        )
        self.assertEqual(completed.stdout, "")

    def test_ignores_other_tools(self):
        self.assertIsNone(self.decide("bq query 'SELECT 1'", tool_name="Read"))


if __name__ == "__main__":
    unittest.main()
