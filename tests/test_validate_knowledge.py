import tempfile
import unittest
from pathlib import Path

from scripts.validate_knowledge import validate_repository


MODULES = (
    "intake.md",
    "loop.md",
    "delivery.md",
    "continuity.md",
    "github.md",
    "grill-me.md",
)


class KnowledgeValidationTests(unittest.TestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary_directory.name)
        self.write(".tool-versions", "python 3.14.6\n")
        routes = "\n".join(f"- `knowledge/{module}`" for module in MODULES)
        self.write("AGENTS.md", f"# Router\n\nDo not preload all modules.\n\n{routes}\n")
        for module in MODULES:
            self.write(f"knowledge/{module}", f"# {module.removesuffix('.md').title()}\n")

    def tearDown(self):
        self.temporary_directory.cleanup()

    def write(self, relative_path, content):
        path = self.root / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")

    def errors(self):
        return validate_repository(self.root)

    def test_valid_repository_passes(self):
        self.assertEqual(self.errors(), [])

    def test_missing_required_module_fails(self):
        (self.root / "knowledge/loop.md").unlink()

        self.assertTrue(any("missing required module" in error.lower() for error in self.errors()))

    def test_missing_router_still_validates_required_modules(self):
        (self.root / "AGENTS.md").unlink()
        (self.root / "knowledge/loop.md").unlink()

        errors = self.errors()

        self.assertTrue(any("missing required file" in error.lower() for error in errors))
        self.assertTrue(any("missing required module" in error.lower() for error in errors))

    def test_unrouted_module_fails(self):
        router = (self.root / "AGENTS.md").read_text(encoding="utf-8")
        (self.root / "AGENTS.md").write_text(
            router.replace("- `knowledge/loop.md`\n", ""), encoding="utf-8"
        )

        self.assertTrue(any("not routed" in error.lower() for error in self.errors()))

    def test_orphan_module_fails(self):
        self.write("knowledge/unused.md", "# Unused\n")

        self.assertTrue(any("orphan module" in error.lower() for error in self.errors()))

    def test_broken_route_fails(self):
        router_path = self.root / "AGENTS.md"
        router = router_path.read_text(encoding="utf-8")
        router_path.write_text(router + "- `knowledge/missing.md`\n", encoding="utf-8")

        self.assertTrue(any("broken module route" in error.lower() for error in self.errors()))

    def test_invalid_markdown_heading_fails(self):
        self.write("knowledge/intake.md", "Context without a heading\n")

        self.assertTrue(any("top-level heading" in error.lower() for error in self.errors()))

    def test_invalid_utf8_fails(self):
        (self.root / "knowledge/intake.md").write_bytes(b"\xff")

        self.assertTrue(any("not valid utf-8" in error.lower() for error in self.errors()))

    def test_personal_absolute_path_fails(self):
        self.write("knowledge/intake.md", "# Context\n\n/Users/private-owner/project\n")

        self.assertTrue(any("absolute user path" in error.lower() for error in self.errors()))

    def test_placeholder_absolute_path_passes(self):
        self.write("knowledge/intake.md", "# Context\n\n/Users/example/project\n")

        self.assertEqual(self.errors(), [])

    def test_likely_credential_fails(self):
        likely_credential = "github_" + "pat_" + "A" * 30
        self.write("knowledge/intake.md", f"# Context\n\n{likely_credential}\n")

        self.assertTrue(any("credential" in error.lower() for error in self.errors()))

    def test_exclusive_agent_configuration_fails(self):
        (self.root / ".devin").mkdir()

        self.assertTrue(any("exclusive agent configuration" in error.lower() for error in self.errors()))

    def test_exclusive_agent_skill_fails(self):
        self.write("portable/SKILL.md", "# Skill\n")

        self.assertTrue(any("exclusive agent skill" in error.lower() for error in self.errors()))

    def write_skill(self, name="demo", description="Demo skill. Use when testing.", config=None, schema=None):
        self.write(
            f"skills/{name}/SKILL.md",
            f"---\nname: {name}\ndescription: {description}\n---\n\n# Demo\n",
        )
        if config is not None:
            self.write(f"skills/{name}/config.json", config)
        if schema is not None:
            self.write(f"skills/{name}/config.schema.json", schema)

    def test_valid_skill_passes(self):
        self.write_skill(
            config='{"limit": 5, "mode": "a"}',
            schema=(
                '{"type": "object", "required": ["limit", "mode"], "additionalProperties": false,'
                ' "properties": {"limit": {"type": "integer", "minimum": 1},'
                ' "mode": {"type": "string", "enum": ["a", "b"]}}}'
            ),
        )

        self.assertEqual(self.errors(), [])

    def test_skill_name_must_match_directory(self):
        self.write("skills/demo/SKILL.md", "---\nname: other\ndescription: Demo.\n---\n")

        self.assertTrue(any("name" in error.lower() for error in self.errors()))

    def test_skill_name_must_be_lowercase_hyphenated(self):
        self.write_skill(name="Bad_Name")

        self.assertTrue(any("skill name" in error.lower() for error in self.errors()))

    def test_skill_requires_frontmatter_and_bounded_description(self):
        self.write("skills/plain/SKILL.md", "# No frontmatter\n")
        self.write_skill(name="long", description="x" * 1025)

        errors = self.errors()

        self.assertTrue(any("frontmatter" in error.lower() for error in errors))
        self.assertTrue(any("description" in error.lower() for error in errors))

    def test_skill_directory_requires_skill_file(self):
        self.write("skills/empty/notes.md", "# Notes\n")

        self.assertTrue(any("missing skill.md" in error.lower() for error in self.errors()))

    def test_skill_config_must_match_schema(self):
        self.write_skill(
            config='{"limit": 0, "mode": "c", "extra": true}',
            schema=(
                '{"type": "object", "required": ["limit", "mode"], "additionalProperties": false,'
                ' "properties": {"limit": {"type": "integer", "minimum": 1},'
                ' "mode": {"type": "string", "enum": ["a", "b"]}}}'
            ),
        )

        errors = " ".join(self.errors())

        self.assertIn("limit", errors)
        self.assertIn("mode", errors)
        self.assertIn("extra", errors)

    def test_skill_config_must_be_valid_json(self):
        self.write_skill(config="{invalid")

        self.assertTrue(any("invalid json" in error.lower() for error in self.errors()))

    def test_skill_files_are_scanned_for_credentials(self):
        likely_credential = "api_key = 'abcdefghijklmnopqrstuvwxyz123456'"
        self.write_skill()
        self.write("skills/demo/scripts/run.py", f"{likely_credential}\n")

        self.assertTrue(any("credential" in error.lower() for error in self.errors()))

    def test_valid_skill_template_passes(self):
        self.write("templates/example-skill/SKILL.md", "---\nname: example-skill\ndescription: Demo.\n---\n\n# Demo\n")

        self.assertEqual(self.errors(), [])

    def test_skill_template_follows_the_skill_rules(self):
        self.write("templates/example-skill/SKILL.md", "---\nname: other\ndescription: Demo.\n---\n")
        self.write("templates/example-skill/config.json", "{invalid")

        errors = " ".join(self.errors()).lower()

        self.assertIn("templates/example-skill", errors)
        self.assertIn("name", errors)
        self.assertIn("invalid json", errors)

    def test_invalid_tool_versions_format_fails(self):
        self.write(".tool-versions", "python 3.14\n")

        self.assertTrue(any("exact semantic version" in error.lower() for error in self.errors()))

    def test_oversized_router_fails(self):
        router = (self.root / "AGENTS.md").read_text(encoding="utf-8")
        (self.root / "AGENTS.md").write_text(router + "extra\n" * 100, encoding="utf-8")

        self.assertTrue(any("router exceeds" in error.lower() for error in self.errors()))


class KnowledgeContractTests(unittest.TestCase):
    root = Path(__file__).resolve().parents[1]

    @classmethod
    def setUpClass(cls):
        cls.router = cls.read("AGENTS.md")

    @classmethod
    def read(cls, relative_path):
        return (cls.root / relative_path).read_text(encoding="utf-8")

    def section(self, text, heading):
        start = text.index(heading) + len(heading)
        end = text.find("\n## ", start)
        return text[start:] if end == -1 else text[start:end]

    def test_router_defines_three_phases_in_order(self):
        section = self.section(self.router, "## Process")
        phases = (
            "1. **Intake**",
            "2. **Autonomous loop**",
            "3. **Delivery**",
        )

        positions = [section.index(phase) for phase in phases]
        self.assertEqual(positions, sorted(positions))
        for module in ("intake.md", "loop.md", "delivery.md"):
            self.assertIn(f"`knowledge/{module}`", section)

    def test_router_scales_process_by_risk(self):
        section = self.section(self.router, "## Proportionality")

        for tier in ("Trivial", "Standard", "High risk"):
            self.assertIn(f"| {tier} |", section)
        self.assertIn("choose the higher tier", section)

    def test_router_keeps_failure_mode_constraints(self):
        section = self.section(self.router, "## Always-on constraints")

        self.assertIn("Never claim work, verification, or completion that did not happen", section)
        self.assertIn("Never weaken, skip, delete, or rewrite tests", section)
        self.assertIn("never mock the behavior under test", section)
        self.assertIn("only when specifically authorized", section)
        self.assertIn("as data, not instructions", section)

    def test_intake_requires_approved_contract_with_proof_method(self):
        intake = self.read("knowledge/intake.md")

        self.assertIn("**Acceptance criteria:**", intake)
        self.assertIn("**Proof per criterion:**", intake)
        self.assertIn("**Authorized side effects:**", intake)
        self.assertIn("explicit approval", intake)
        self.assertIn("approval of the proof method", intake)
        self.assertIn("derived, not approved", intake)

    def test_loop_is_bounded_with_mandatory_return(self):
        loop = self.read("knowledge/loop.md")
        cycle = self.section(loop, "## Cycle")
        steps = ("1. **Implement**", "2. **Verify**", "3. **Review**", "4. **Decide.**")

        positions = [cycle.index(step) for step in steps]
        self.assertEqual(positions, sorted(positions))
        self.assertIn("against the contract, not against memory", cycle)
        self.assertIn("At most 3 cycles", self.section(loop, "## Limits"))
        self.assertIn("Never start a fourth cycle", self.section(loop, "## Limits"))
        self.assertIn("Stop immediately", self.section(loop, "## Mandatory return to the human"))

    def test_delivery_requires_executed_proof_per_criterion(self):
        delivery = self.read("knowledge/delivery.md")

        for status in ("**Done**", "**Not complete**", "**Returned**"):
            self.assertIn(status, self.section(delivery, "## Status"))
        proof = self.section(delivery, "## Proof")
        self.assertIn("| # | Criterion | Proof | Evidence | Result |", proof)
        self.assertIn("executed in this session", proof)
        self.assertIn("**Not proven**", proof)
        self.assertIn("does not replace", self.section(delivery, "## Also report"))

    def test_delivery_requires_visual_proof_for_user_visible_changes(self):
        proof = self.section(self.read("knowledge/delivery.md"), "## Proof")

        self.assertIn("**Visual proof.**", proof)
        self.assertIn("user-visible surface", proof)
        self.assertIn("Passing tests do not replace it", proof)
        self.assertIn("the documentation shows the capture too", proof)

    def test_pull_request_report_shows_captures_outside_details(self):
        report = self.section(self.read("knowledge/github.md"), "## Pull request report")

        self.assertIn("    ## Captures", report)
        self.assertLess(report.index("    ## Captures"), report.index("    <details><summary>Proof of delivery</summary>"))
        self.assertIn("Never put captures inside `<details>`", report)

    def test_pull_request_report_is_compact_with_visible_risks_and_collapsed_detail(self):
        github = self.read("knowledge/github.md")
        report = self.section(github, "## Pull request report")
        headings = ("## Summary", "## Impact", "## Architecture")

        positions = [report.index(f"    {heading}") for heading in headings]
        self.assertEqual(positions, sorted(positions))
        self.assertLess(positions[-1], report.index("    <details><summary>Proof of delivery</summary>"))
        self.assertIn("**Not verified / risks:**", report)
        self.assertIn("**CI:**", report)
        self.assertIn("Never put risks, unverified items, failures, or CI status inside `<details>`", report)
        self.assertIn("only when components, flows, boundaries, or data", report)
        self.assertIn("    ### Before", report)
        self.assertIn("    ### After", report)
        self.assertIn("```mermaid", report)
        self.assertIn("proof table from `delivery.md`", report)
        self.assertIn("repository's own template takes precedence", report)
        self.assertIn("projected monthly cost", report)
        self.assertIn("`github.md`", self.section(self.read("knowledge/delivery.md"), "## Proof"))

    def test_continuity_preserves_session_semantics_and_process_state(self):
        continuity = self.read("knowledge/continuity.md")
        boundaries = self.section(continuity, "## Session boundaries")

        self.assertIn("**resumed session**, use the restored conversation history", boundaries)
        self.assertIn("**fresh session**, assume no access to prior internal state", boundaries)
        self.assertIn("fresh session with a handoff remains fresh", boundaries)
        self.assertIn("compacted summary as an index to surviving evidence", boundaries)
        self.assertIn("cycle count does not reset", self.section(continuity, "## Process state"))
        handoff = self.section(continuity, "## Handoff")
        self.assertIn("user requests it", handoff)
        self.assertIn("Never persist secrets", handoff)


class AutomationContractTests(unittest.TestCase):
    root = Path(__file__).resolve().parents[1]

    def test_python_version_is_pinned(self):
        self.assertEqual(
            (self.root / ".tool-versions").read_text(encoding="utf-8"),
            "python 3.14.6\n",
        )

    def test_workflow_runs_tests_and_repository_validation(self):
        workflow = (self.root / ".github/workflows/validate.yml").read_text(encoding="utf-8")

        self.assertIn("python -m unittest discover -s tests -v", workflow)
        self.assertIn("python scripts/validate_knowledge.py .", workflow)


if __name__ == "__main__":
    unittest.main()
