import json
import unittest
from pathlib import Path

from scripts.validate_knowledge import parse_frontmatter, schema_errors


class QualityReviewSkillTests(unittest.TestCase):
    root = Path(__file__).resolve().parents[1]
    skill_directory = root / "skills" / "quality-review"

    def read(self, relative_path):
        return (self.root / relative_path).read_text(encoding="utf-8")

    def skill(self):
        return (self.skill_directory / "SKILL.md").read_text(encoding="utf-8")

    def section(self, text, heading):
        start = text.index(heading) + len(heading)
        end = text.find("\n## ", start)
        return text[start:] if end == -1 else text[start:end]

    def test_skill_triggers_on_review_requests(self):
        fields = parse_frontmatter(self.skill())

        self.assertEqual(fields["name"], "quality-review")
        description = fields["description"].lower()
        for trigger in ("diff", "pull request", "someone else", "review step"):
            self.assertIn(trigger, description)

    def test_severity_has_three_levels_tied_to_behavior(self):
        severity = self.section(self.skill(), "## Severity")

        for level in ("| **HIGH** |", "| **MEDIUM** |", "| **LOW** |"):
            self.assertIn(level, severity)
        self.assertNotIn("BLOCKER", severity)
        self.assertIn("Changes or breaks behavior", severity)
        self.assertIn("changes no behavior", severity)

    def test_high_requires_a_concrete_failure_scenario(self):
        skill = self.skill()

        self.assertIn("`file:line`", self.section(skill, "## Rule"))
        self.assertIn("failure scenario", self.section(skill, "## Rule"))
        self.assertIn("MEDIUM at most", self.section(skill, "## Severity"))

    def test_only_findings_in_the_change_count(self):
        validity = self.section(self.skill(), "## What counts as a finding")

        self.assertIn("lines the change adds or modifies", validity)
        self.assertIn("pre-existing", validity)
        self.assertIn("never as findings of this change", validity)

    def test_docs_say_the_pack_ships_this_skill(self):
        for path in ("README.md", "skills/README.md", "docs/development.md", "docs/installation.md"):
            text = self.read(path)
            self.assertFalse("ships no skills" in text, path)
            self.assertIn("quality-review", text, path)

    def config_errors(self, **overrides):
        schema = json.loads((self.skill_directory / "config.schema.json").read_text(encoding="utf-8"))
        config = json.loads((self.skill_directory / "config.json").read_text(encoding="utf-8"))
        config.update(overrides)
        return schema_errors(config, schema, "config")

    def test_default_config_fixes_only_high_within_three_cycles(self):
        config = json.loads((self.skill_directory / "config.json").read_text(encoding="utf-8"))

        self.assertEqual(config, {"fix_threshold": "high", "max_cycles": 3})
        self.assertEqual(self.config_errors(), [])

    def test_config_accepts_every_level_and_fewer_cycles(self):
        for level in ("high", "medium", "low"):
            self.assertEqual(self.config_errors(fix_threshold=level), [], level)
        for cycles in (1, 2, 3):
            self.assertEqual(self.config_errors(max_cycles=cycles), [], cycles)

    def test_config_rejects_unknown_levels_and_more_than_three_cycles(self):
        self.assertTrue(self.config_errors(fix_threshold="blocker"))
        self.assertTrue(self.config_errors(fix_threshold="HIGH"))
        self.assertTrue(self.config_errors(max_cycles=4))
        self.assertTrue(self.config_errors(max_cycles=0))
        self.assertTrue(self.config_errors(max_fixes=10))

    def test_skill_documents_the_threshold_and_cycle_cap(self):
        configuration = self.section(self.skill(), "## Configuration")

        self.assertIn("`fix_threshold`", configuration)
        self.assertIn("`max_cycles`", configuration)
        self.assertIn("at or above", configuration)
        self.assertIn("only reported", configuration)
        self.assertIn("never raise it", configuration)
        self.assertIn("use the defaults and say so", configuration)


if __name__ == "__main__":
    unittest.main()
