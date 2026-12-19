import unittest
from pathlib import Path

from scripts.validate_knowledge import parse_frontmatter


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


if __name__ == "__main__":
    unittest.main()
