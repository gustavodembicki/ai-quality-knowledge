import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1] / "skills" / "quality-review"


class ReviewProfileTests(unittest.TestCase):
    """The resolver runs from an installed copy of the skill, with no access to this repository."""

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        root = Path(self.directory.name)
        self.skill = root / "installed" / "quality-review"
        shutil.copytree(SKILL, self.skill, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        self.project = root / "project"
        self.project.mkdir()

    def tearDown(self):
        self.directory.cleanup()

    def defaults(self):
        return json.loads((self.skill / "config.json").read_text(encoding="utf-8"))

    def write_project_profile(self, text):
        path = self.project / ".ai-quality" / "review-profile.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def resolve(self, *arguments):
        result = subprocess.run(
            [sys.executable, "-I", str(self.skill / "scripts" / "profile.py"), "--project", str(self.project), *arguments],
            capture_output=True,
            text=True,
            cwd=self.project,
        )
        return result.returncode, json.loads(result.stdout), result.stderr

    def test_without_a_project_profile_the_defaults_apply(self):
        code, output, _ = self.resolve()

        self.assertEqual(code, 0)
        self.assertEqual(output["profile"], self.defaults())
        self.assertEqual(output["sources"], ["skill defaults"])

    def test_project_profile_overrides_only_the_keys_it_sets(self):
        self.write_project_profile('{"modules": {"severity": {"model": "a-smaller-model"}}}')

        code, output, _ = self.resolve()

        self.assertEqual(code, 0)
        self.assertEqual(output["profile"]["modules"]["severity"], {"model": "a-smaller-model"})
        self.assertEqual(output["sources"], ["skill defaults", ".ai-quality/review-profile.json"])

    def test_empty_project_profile_keeps_the_defaults(self):
        self.write_project_profile("{}\n")

        code, output, _ = self.resolve()

        self.assertEqual(code, 0)
        self.assertEqual(output["profile"], self.defaults())

    def test_invalid_project_profile_falls_back_to_defaults_and_says_why(self):
        cases = {
            '{"modules": {"lint": {"model": ""}}}': "modules.lint is not allowed",
            '{"modules": {"severity": {"enabled": false}}}': "modules.severity.enabled is not allowed",
            '{"modules": {"severity": {"model": 3}}}': "modules.severity.model must be of type string",
            "{not json": "invalid JSON",
        }
        for text, reason in cases.items():
            with self.subTest(text=text):
                self.write_project_profile(text)

                code, output, errors = self.resolve()

                self.assertEqual(code, 2)
                self.assertEqual(output["profile"], self.defaults())
                self.assertEqual(output["sources"], ["skill defaults"])
                self.assertIn(".ai-quality/review-profile.json", errors)
                self.assertIn(reason, errors)

    def test_invalid_skill_config_stops_with_no_profile(self):
        (self.skill / "config.json").write_text('{"modules": {}}', encoding="utf-8")

        code, output, errors = self.resolve()

        self.assertEqual(code, 3)
        self.assertIsNone(output["profile"])
        self.assertIn("config.json: profile.modules.severity is required", errors)

    def test_skill_documents_the_project_profile(self):
        skill = (self.skill / "SKILL.md").read_text(encoding="utf-8")
        profile = skill[skill.index("## Profile"):]

        self.assertIn("`.ai-quality/review-profile.json`", profile)
        self.assertIn("python3 scripts/profile.py --project", profile)
        self.assertIn("| 2 |", profile)
        self.assertIn("python3 scripts/profile.py --project", skill[skill.index("## Rule"):skill.index("## Stages")])


if __name__ == "__main__":
    unittest.main()
