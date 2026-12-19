import json
import re
import unittest
from pathlib import Path

from scripts.validate_knowledge import parse_frontmatter, schema_errors


STAGE_ROW = re.compile(r"^\| \d+ \| \*\*([a-z-]+)\*\* \| \[`(modules/[a-z-]+\.md)`\]\(\2\) \|", re.MULTILINE)


class QualityReviewSkillTests(unittest.TestCase):
    root = Path(__file__).resolve().parents[1]
    skill_directory = root / "skills" / "quality-review"

    def read(self, relative_path):
        return (self.root / relative_path).read_text(encoding="utf-8")

    def skill(self):
        return (self.skill_directory / "SKILL.md").read_text(encoding="utf-8")

    def module(self, name):
        return (self.skill_directory / "modules" / f"{name}.md").read_text(encoding="utf-8")

    def stages(self):
        return STAGE_ROW.findall(self.section(self.skill(), "## Stages"))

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

    def test_skill_orchestrates_stages_through_modules(self):
        stages = self.stages()

        self.assertIn(("severity", "modules/severity.md"), stages)
        for name, path in stages:
            self.assertEqual(path, f"modules/{name}.md")
            self.assertTrue((self.skill_directory / path).is_file(), path)
        self.assertIn("in order", self.section(self.skill(), "## Rule"))

    def test_every_module_is_a_listed_stage(self):
        listed = {path for _, path in self.stages()}
        present = {f"modules/{path.name}" for path in (self.skill_directory / "modules").glob("*.md")}

        self.assertEqual(present, listed)
        for path in present:
            self.assertTrue(self.read(f"skills/quality-review/{path}").startswith("# "), path)

    def test_severity_has_four_levels_tied_to_behavior(self):
        severity = self.section(self.module("severity"), "## Levels")
        levels = ("| **BLOCKER** |", "| **HIGH** |", "| **MEDIUM** |", "| **LOW** |")

        positions = [severity.index(level) for level in levels]
        self.assertEqual(positions, sorted(positions))
        self.assertIn("security breach, data loss, or unsafe release", severity)
        self.assertIn("Changes or breaks behavior", severity)
        self.assertIn("changes no behavior", severity)

    def test_blocker_and_high_require_a_concrete_failure_scenario(self):
        severity = self.module("severity")

        self.assertIn("`file:line`", self.section(severity, "## Rule"))
        self.assertIn("failure scenario", self.section(severity, "## Rule"))
        self.assertIn("MEDIUM at most", self.section(severity, "## Levels"))

    def test_only_findings_in_the_change_count(self):
        validity = self.section(self.module("severity"), "## What counts as a finding")

        self.assertIn("lines the change adds or modifies", validity)
        self.assertIn("pre-existing", validity)
        self.assertIn("never as findings of this change", validity)

    def test_docs_say_the_pack_ships_this_skill_as_the_exception(self):
        for path in ("README.md", "skills/README.md", "docs/development.md", "docs/installation.md"):
            text = self.read(path)
            self.assertFalse("ships no skills" in text, path)
            self.assertIn("quality-review", text, path)
        self.assertIn("the one exception", self.read("docs/development.md"))

    def profile(self):
        return json.loads((self.skill_directory / "config.json").read_text(encoding="utf-8"))

    def profile_errors(self, profile):
        schema = json.loads((self.skill_directory / "config.schema.json").read_text(encoding="utf-8"))
        return schema_errors(profile, schema, "profile")

    def test_default_profile_has_one_entry_per_stage_with_the_current_model(self):
        profile = self.profile()

        self.assertEqual(set(profile["modules"]), {name for name, _ in self.stages()})
        self.assertEqual(profile["modules"]["severity"], {"model": ""})
        self.assertEqual(profile["modules"]["summary"], {"enabled": True, "model": ""})
        self.assertEqual(profile["modules"]["output"], {"model": ""})
        self.assertEqual(self.profile_errors(profile), [])

    def test_profile_accepts_a_model_per_module(self):
        profile = self.profile()
        profile["modules"]["severity"]["model"] = "a-smaller-model"

        self.assertEqual(self.profile_errors(profile), [])

    def test_profile_rejects_unknown_modules_and_skipping_severity(self):
        unknown = self.profile()
        unknown["modules"]["lint"] = {"model": ""}
        skipped = self.profile()
        skipped["modules"]["severity"]["enabled"] = False
        wrong_type = self.profile()
        wrong_type["modules"]["severity"]["model"] = 3

        for profile in (unknown, skipped, wrong_type, {}):
            self.assertTrue(self.profile_errors(profile), profile)

    def test_skill_documents_the_profile(self):
        profile = self.section(self.skill(), "## Profile")

        self.assertIn("`config.json`", profile)
        self.assertIn("`modules.<stage>.model`", profile)
        self.assertIn("`modules.<stage>.enabled`", profile)
        self.assertIn("`severity` and `output` always run", profile)
        self.assertIn("cannot switch models", profile)
        self.assertIn("use the defaults and say so", profile)

    def test_summary_opens_the_review(self):
        names = [name for name, _ in self.stages()]

        self.assertEqual(names[:2], ["summary", "severity"])

    def test_summary_states_intent_change_size_and_risk_before_any_finding(self):
        summary = self.module("summary")
        note = self.section(summary, "## Write")

        self.assertIn("before looking for defects", self.section(summary, "## Rule"))
        for field in ("**Intent:**", "**Change:**", "**Size:**", "**Risk areas:**", "**Not covered:**"):
            self.assertIn(field, note)
        self.assertIn("(inferred)", note)
        self.assertIn("too large to read in full", self.section(summary, "## Stop and say so"))
        self.assertIn("a candidate finding", self.section(summary, "## Stop and say so"))
        self.assertIn("When the profile disables this stage", summary)

    def test_severity_starts_from_the_summary(self):
        self.assertIn("summary stage", self.section(self.module("severity"), "## Steps"))

    def test_summary_can_be_skipped_but_not_given_unknown_keys(self):
        skipped = self.profile()
        skipped["modules"]["summary"]["enabled"] = False
        unknown = self.profile()
        unknown["modules"]["summary"]["length"] = 5

        self.assertEqual(self.profile_errors(skipped), [])
        self.assertTrue(self.profile_errors(unknown))

    def report_template(self):
        template = self.section(self.module("output"), "## Template")
        return template[template.index("```markdown") + len("```markdown"):template.rindex("```")].strip("\n")

    def test_output_closes_the_review(self):
        self.assertEqual(self.stages()[-1], ("output", "modules/output.md"))

    def test_report_leads_with_a_verdict_and_how_sure_it_is(self):
        output = self.module("output")
        verdict = self.section(output, "## Verdict")

        positions = [verdict.index(name) for name in ("**Approve**", "**Approve with notes**", "**Request changes**")]
        self.assertEqual(positions, sorted(positions))
        self.assertIn("**Confidence:**", verdict)
        lines = self.report_template().splitlines()
        self.assertTrue(lines[0].startswith("**Verdict:"))
        self.assertTrue(lines[1].startswith("**Confidence:**"))

    def test_report_is_short_and_human(self):
        output = self.module("output")
        visible = self.report_template().split("<details>")[0].strip().splitlines()

        self.assertLessEqual(len(visible), 15)
        self.assertIn("at most 15 lines", self.section(output, "## Rule"))
        self.assertIn("requester's language", self.section(output, "## Voice"))
        self.assertIn("no agent jargon", self.section(output, "## Voice"))
        self.assertIn("at most three", self.section(output, "## Sections"))

    def test_report_never_hides_what_must_be_fixed(self):
        output = self.module("output")
        visible, collapsed = self.report_template().split("<details>", 1)

        self.assertIn("Never put BLOCKER or HIGH findings", self.section(output, "## Rule"))
        self.assertIn("**Must fix**", visible)
        self.assertIn("**Not checked:**", visible)
        self.assertNotIn("**HIGH**", collapsed)
        self.assertNotIn("**BLOCKER**", collapsed)
        self.assertIn("<summary>Summary and context</summary>", collapsed)

    def test_output_always_runs(self):
        skipped = self.profile()
        skipped["modules"]["output"]["enabled"] = False

        self.assertTrue(self.profile_errors(skipped))


if __name__ == "__main__":
    unittest.main()
