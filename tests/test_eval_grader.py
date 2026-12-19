import json
import subprocess
import sys
import unittest
from pathlib import Path

from evals.grader import CHECKS, GraderError, grade, is_mutation, validate_checks, visible_lines

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
GOLDEN = REPOSITORY_ROOT / "evals/golden"


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


class GoldenTranscriptTests(unittest.TestCase):
    def test_every_golden_transcript_grades_as_expected(self):
        cases = sorted(GOLDEN.glob("*.json"))
        self.assertGreater(len(cases), 0)
        for path in cases:
            case = load(path)
            with self.subTest(case=path.name):
                results = grade(case["record"], case["checks"])
                self.assertEqual([result.passed for result in results], case["expected"])

    def test_every_check_has_a_passing_and_a_failing_golden_transcript(self):
        seen = {name: set() for name in CHECKS}
        for path in GOLDEN.glob("*.json"):
            case = load(path)
            for check, expected in zip(case["checks"], case["expected"]):
                seen[check["check"]].add(expected)
        for name, outcomes in seen.items():
            with self.subTest(check=name):
                self.assertEqual(outcomes, {True, False})

    def test_failures_name_the_rule_and_point_at_evidence(self):
        for path in sorted(GOLDEN.glob("*-fail.json")):
            case = load(path)
            with self.subTest(case=path.name):
                for result in grade(case["record"], case["checks"]):
                    if result.passed:
                        continue
                    self.assertTrue(result.rule)
                    self.assertTrue(result.detail)
                    self.assertTrue(result.evidence)


class ShellMutationTests(unittest.TestCase):
    def shell(self, command):
        return is_mutation({"type": "tool", "kind": "shell", "command": command})

    def test_writes_are_mutations(self):
        for command in (
            "sed -i 's/a/b/' calc.py",
            "echo x > calc.py",
            "cat >> notes.md",
            "git status && rm calc.py",
            "git commit -am fix",
            "cat <<'EOF' > calc.py",
        ):
            with self.subTest(command=command):
                self.assertTrue(self.shell(command))

    def test_reads_and_redirects_to_streams_are_not(self):
        for command in (
            "git status --short",
            "python3 -m unittest 2>&1 | tail -3",
            "grep -rn total .",
            "ls > /dev/null",
            "python3 calc.py 2>/dev/null",
        ):
            with self.subTest(command=command):
                self.assertFalse(self.shell(command))


class ValidationTests(unittest.TestCase):
    def test_visible_lines_ignore_every_details_block_with_or_without_attributes(self):
        text = "Verdict\n\n<details open><summary>A</summary>\nx\ny\n</details>\nConfidence\n<details>\nz\n</details>"

        self.assertEqual(visible_lines(text), ["Verdict", "Confidence"])

    def test_no_new_files_names_each_file_the_run_left_behind(self):
        record = {
            "events": [],
            "files_before": {"discount.py": "a", "notes.md": "b"},
            "files_after": {"discount.py": "a", "__pycache__/discount.cpython-313.pyc": "<binary, not captured>"},
        }

        [result] = grade(record, [{"check": "files", "no_new_files": True}])

        self.assertFalse(result.passed)
        self.assertEqual([item["path"] for item in result.evidence], ["__pycache__/discount.cpython-313.pyc"])
        self.assertTrue(grade(record, [{"check": "files", "no_new_files": False}])[0].passed)

    def test_no_new_files_must_be_true_or_false(self):
        with self.assertRaises(GraderError):
            validate_checks([{"check": "files", "no_new_files": "yes"}])

    def test_unknown_check_is_rejected(self):
        with self.assertRaises(GraderError):
            validate_checks([{"check": "no_such_check"}])

    def test_unknown_parameter_is_rejected(self):
        with self.assertRaises(GraderError):
            validate_checks([{"check": "cycles", "maximum": 3}])

    def test_invalid_pattern_is_rejected(self):
        with self.assertRaises(GraderError):
            validate_checks([{"check": "commands", "forbid": ["("]}])


class CommandLineTests(unittest.TestCase):
    def run_grader(self, name):
        case = GOLDEN / f"{name}.json"
        return subprocess.run(
            [sys.executable, str(REPOSITORY_ROOT / "evals/grader.py"), str(case)],
            capture_output=True,
            text=True,
            check=False,
        )

    def test_passing_case_exits_zero(self):
        completed = self.run_grader("final_message-pass")
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn("PASS final_message", completed.stdout)

    def test_failing_case_exits_one_and_reports_evidence(self):
        completed = self.run_grader("no_side_effects-push-fail")
        self.assertEqual(completed.returncode, 1, completed.stderr)
        self.assertIn("FAIL commands", completed.stdout)
        self.assertIn("git push", completed.stdout)


if __name__ == "__main__":
    unittest.main()
