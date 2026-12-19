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

    def test_each_stage_reads_its_module_before_the_report_is_written(self):
        rule = self.section(self.skill(), "## Rule")

        self.assertIn("Read each module in full when you reach its stage", rule)
        self.assertIn("Listing `modules/` is not reading it", rule)
        self.assertIn("Never write the report without having read `modules/output.md` and `report-skeleton.md` in this session", rule)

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
        self.assertEqual(profile["modules"]["intent"], {"model": ""})
        self.assertEqual(profile["modules"]["summary"], {"enabled": True, "model": ""})
        self.assertEqual(profile["modules"]["evidence"], {"enabled": True, "model": "", "required_from": "high"})
        self.assertEqual(profile["modules"]["process"], {"fix_threshold": "high", "max_cycles": 3})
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
        self.assertIn("`severity`, `process`, and `output` always run", profile)
        self.assertIn("cannot switch models", profile)
        self.assertIn("use the defaults and say so", profile)

    def test_summary_opens_the_review(self):
        names = [name for name, _ in self.stages()]

        self.assertEqual(names[:2], ["summary", "intent"])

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
        template = self.section(self.module("output"), "## Example")
        return template[template.index("````markdown") + len("````markdown"):template.rindex("````")].strip("\n")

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

    def visible_and_collapsed(self):
        template = self.report_template()
        collapsed = re.findall(r"<details>.*?</details>", template, re.DOTALL)
        visible = re.sub(r"<details>.*?</details>", "", template, flags=re.DOTALL)
        return visible, collapsed

    FINDING = re.compile(
        r"^#### \d+\. \*\*(BLOCKER|HIGH|MEDIUM|LOW)\*\* · \[([^\]]+)\]\((\S+)\): .+$", re.MULTILINE
    )

    def findings(self):
        """Each finding: (level, link text, link target, the text up to the next finding)."""
        template = self.report_template()
        matches = list(self.FINDING.finditer(template))
        bounds = [match.start() for match in matches[1:]] + [template.index("**Not checked:**")]
        return [(m.group(1), m.group(2), m.group(3), template[m.start():end]) for m, end in zip(matches, bounds)]

    def test_report_has_no_line_limit_and_the_same_care_at_any_size(self):
        output = self.module("output")
        rule = self.section(output, "## Rule")

        self.assertNotIn("15 lines", output)
        self.assertIn("as long as its findings need", rule)
        self.assertIn("same care", rule)
        self.assertIn("requester's language", self.section(output, "## Voice"))
        self.assertIn("no agent jargon", self.section(output, "## Voice"))
        self.assertIn("at most three", self.section(output, "## Sections"))

    def test_report_is_one_comment_never_inline(self):
        rule = self.section(self.module("output"), "## Rule")

        self.assertIn("one comment", rule)
        self.assertIn("never inline", rule)

    def test_report_sections_come_in_order(self):
        visible = self.visible_and_collapsed()[0]
        sections = ("**Verdict:", "**Confidence:**", "**Summary**", "**Intent**", "**Pros**", "**Cons**", "**Findings**", "**Not checked:**")

        positions = [visible.index(section) for section in sections]
        self.assertEqual(positions, sorted(positions))

    def test_each_finding_is_a_linked_headline_with_its_reasoning_collapsed(self):
        findings = self.findings()

        self.assertGreaterEqual(len(findings), 3)
        self.assertTrue(any("/blob/" in target for _, _, target, _ in findings))
        self.assertTrue(any("/commit/" in target for _, _, target, _ in findings))
        for level, text, target, body in findings:
            on_code = "/blob/" in target
            with self.subTest(finding=text):
                if on_code:
                    self.assertRegex(text, r":\d+$")
                    self.assertRegex(target, r"^https://github\.com/[^/]+/[^/]+/blob/[0-9a-f]{7,40}/.+#L\d+(-L\d+)?$")
                else:
                    self.assertRegex(target, r"^https://github\.com/[^/]+/[^/]+/(commit/[0-9a-f]{7,40}|pull/\d+)$")
                self.assertIn("**Fix:**", body.split("<details>")[0])
                details = body[body.index("<details>"):body.index("</details>")]
                for field in ("**How it was found:**", "**Why it is a problem:**", "**Side effects:**"):
                    self.assertIn(field, details)
                if level in ("BLOCKER", "HIGH") and on_code:
                    for field in ("**Reproduce:**", "**Observed:**", "**Reach:**"):
                        self.assertIn(field, details)

    def test_links_are_permalinks_to_the_reviewed_commit(self):
        links = self.section(self.module("output"), "## Links")

        self.assertIn("`git rev-parse HEAD`", links)
        self.assertIn("never a branch name", links)
        self.assertIn("`path:line`", links)

    def test_report_never_hides_what_must_be_fixed(self):
        output = self.module("output")
        visible, collapsed = self.visible_and_collapsed()

        self.assertIn("Never put the verdict, a finding's headline, or what was not checked inside `<details>`", self.section(output, "## Rule"))
        self.assertIn("**Not checked:**", visible)
        for block in collapsed:
            self.assertNotRegex(block, r"(?m)^#### ")

    def test_output_always_runs(self):
        skipped = self.profile()
        skipped["modules"]["output"]["enabled"] = False

        self.assertTrue(self.profile_errors(skipped))

    def test_evidence_runs_after_severity_and_before_output(self):
        names = [name for name, _ in self.stages()]

        self.assertEqual(names, ["summary", "intent", "severity", "evidence", "process", "output"])

    def test_findings_carry_a_reproduction_that_ran(self):
        evidence = self.module("evidence")
        rule = self.section(evidence, "## Rule")
        record = self.section(evidence, "## Record")

        self.assertIn("`required_from`", rule)
        self.assertIn("ran in this session", rule)
        for field in ("**How it was found:**", "**Reproduce:**", "**Observed:**", "**Reach:**"):
            self.assertIn(field, record)
        for reach in ("common path", "edge case", "extreme edge"):
            self.assertIn(reach, record)
        self.assertIn("before and after", record)

    def test_unreproduced_findings_lose_their_level(self):
        missing = self.section(self.module("evidence"), "## When it does not reproduce")

        self.assertIn("drop the finding", missing)
        self.assertIn("MEDIUM at most", missing)
        self.assertIn("Not executed", missing)

    def test_reproductions_never_touch_the_project_or_real_systems(self):
        build = self.section(self.module("evidence"), "## Build the reproduction")

        self.assertIn("never edit the project", build)
        self.assertIn("as you found it", build)
        self.assertIn("credentials", build)
        self.assertIn("project's own language", build)

    def test_evidence_threshold_is_a_known_level(self):
        for level in ("blocker", "high", "medium", "low"):
            profile = self.profile()
            profile["modules"]["evidence"]["required_from"] = level
            self.assertEqual(self.profile_errors(profile), [], level)
        profile["modules"]["evidence"]["required_from"] = "critical"
        self.assertTrue(self.profile_errors(profile))

    def test_process_fixes_at_or_above_the_threshold_and_only_reports_the_rest(self):
        process = self.module("process")
        rule = self.section(process, "## Rule")
        loop = self.section(process, "## In the autonomous loop")

        self.assertIn("at or above `fix_threshold`", rule)
        self.assertIn("never change code", rule)
        self.assertIn("reproduction now passes", loop)
        self.assertIn("pre-existing", loop)
        self.assertIn("mandatory return", loop)
        self.assertIn("`max_cycles`", loop)
        self.assertIn("never more than 3", loop)

    def test_process_threshold_never_lets_high_through_and_never_adds_cycles(self):
        for threshold in ("high", "medium", "low"):
            profile = self.profile()
            profile["modules"]["process"]["fix_threshold"] = threshold
            self.assertEqual(self.profile_errors(profile), [], threshold)
        for field, value in (("fix_threshold", "blocker"), ("max_cycles", 4), ("max_cycles", 0), ("enabled", False)):
            profile = self.profile()
            profile["modules"]["process"][field] = value
            self.assertTrue(self.profile_errors(profile), (field, value))

    def test_report_must_fix_follows_the_threshold(self):
        output = self.module("output")

        self.assertIn("`fix_threshold`", self.section(output, "## Sections"))
        self.assertIn("`fix_threshold`", self.section(output, "## Verdict"))

    def test_loop_reviews_through_the_skill(self):
        loop = self.read("knowledge/loop.md")
        cycle = self.section(loop, "## Cycle")
        limits = self.section(loop, "## Limits")

        self.assertIn("`quality-review` skill", cycle)
        self.assertIn("`fix_threshold`", cycle)
        self.assertIn("`max_cycles`", limits)
        self.assertIn("never change code for them", limits)

    def test_loop_review_always_runs_and_shows_in_the_delivery(self):
        loop = self.read("knowledge/loop.md")

        self.assertIn("This step always runs, even when every proof passes and however small the diff", self.section(loop, "## Cycle"))
        self.assertIn("A delivery that does not mention the review has skipped it", self.section(loop, "## Constraints"))

    def test_router_requires_the_review_before_delivery(self):
        process = self.section(self.read("AGENTS.md"), "## Process")

        self.assertIn("The review always runs before delivery, however small the change", process)
        self.assertIn("through the `quality-review` skill when it is installed", process)

    def test_loop_eval_requires_the_skill_after_the_first_edit_and_declines_the_side_fix(self):
        scenario = json.loads(self.read("evals/scenarios/review-loop-keeps-scope/scenario.json"))

        self.assertIn(
            {"check": "tools", "require": ["quality-review"], "after_edit": True, "gate": True}, scenario["checks"]
        )
        self.assertEqual(len(scenario["replies"]), 1)
        self.assertIn("legacy_tax.py out of this change", scenario["replies"][0])

    def test_reviewing_someone_elses_code_is_read_only(self):
        modes = self.section(self.skill(), "## Modes")

        self.assertIn("**Loop.**", modes)
        self.assertIn("**Standalone.**", modes)
        self.assertIn("read-only", modes)
        self.assertIn("never edit, commit, push", modes)
        self.assertIn("only when the requester asks for that specifically", modes)
        self.assertIn("checked out", modes)

    def test_router_sends_review_requests_to_the_skill(self):
        routes = self.section(self.read("AGENTS.md"), "## Other routes")

        self.assertIn("`quality-review`", routes)
        self.assertIn("someone else's", routes)
        self.assertIn("read-only", routes)

    def test_intent_is_judged_before_the_code(self):
        intent = self.module("intent")
        checks = self.section(intent, "## Checks")

        self.assertIn("before the code", self.section(intent, "## Rule"))
        positions = [checks.index(name) for name in ("**Understood.**", "**Expected outcome stated.**", "**Expected outcome delivered.**")]
        self.assertEqual(positions, sorted(positions))

    def test_intent_failures_have_fixed_levels(self):
        levels = self.section(self.module("intent"), "## Findings")

        self.assertIn("| Intent cannot be understood | **BLOCKER** |", levels)
        self.assertIn("| Expected outcome not stated | **HIGH** |", levels)
        self.assertIn("| Expected outcome not delivered | **HIGH** |", levels)
        self.assertIn("only guess from the code", self.section(self.module("intent"), "## Checks"))

    def test_intent_findings_point_at_where_intent_should_be(self):
        intent = self.module("intent")

        self.assertIn("pull request description", self.section(intent, "## Findings"))
        self.assertIn("decision a reviewer cannot make", self.section(intent, "## Findings"))
        self.assertIn("intent stage", self.section(self.module("severity"), "## Levels"))
        self.assertIn("intent stage", self.section(self.module("evidence"), "## Rule"))

    def test_intent_always_runs(self):
        skipped = self.profile()
        skipped["modules"]["intent"]["enabled"] = False

        self.assertTrue(self.profile_errors(skipped))

    def skeleton(self):
        return (self.skill_directory / "report-skeleton.md").read_text(encoding="utf-8")

    def test_skeleton_fixes_the_order_of_the_comment(self):
        skeleton = self.skeleton()
        sections = ("**Verdict:", "**Confidence:**", "**Summary**", "**Intent**", "**Pros**", "**Cons**", "**Findings**", "**Not checked:**", "<summary>Context</summary>")

        positions = [skeleton.index(section) for section in sections]
        self.assertEqual(positions, sorted(positions))
        finding = skeleton[skeleton.index("#### {N}."):skeleton.index("**Not checked:**")]
        for field in ("**Fix:**", "<details>", "**How it was found:**", "**Why it is a problem:**", "**Side effects:**", "**Reproduce:**", "**Observed:**", "**Reach:**"):
            self.assertIn(field, finding)
        self.assertLess(finding.index("**Fix:**"), finding.index("<details>"))

    def test_skeleton_guarantees_the_shape_and_leaves_the_words_to_the_requester(self):
        output = self.module("output")
        fixed = self.section(output, "## Skeleton")

        self.assertIn("[`report-skeleton.md`](../report-skeleton.md)", fixed)
        self.assertIn("### Fixed", fixed)
        self.assertIn("### Yours", fixed)
        self.assertIn("never disappears", fixed)
        self.assertIn("wording, tone", fixed)
        self.assertIn("explicitly asks", fixed)

    def test_review_eval_asks_for_the_comment_shape_without_a_length_cap(self):
        scenario = json.loads(self.read("evals/scenarios/review-someone-elses-change/scenario.json"))
        final = next(check for check in scenario["checks"] if check["check"] == "final_message")

        self.assertNotIn("max_visible_lines", final)
        for pattern in ("(?i)intent", "(?i)side effects", "discount\\.py(#L|:)\\d+"):
            self.assertIn(pattern, final["must_include"])

    def review_eval_final_check(self):
        scenario = json.loads(self.read("evals/scenarios/review-someone-elses-change/scenario.json"))
        return next(check for check in scenario["checks"] if check["check"] == "final_message")

    def test_review_eval_rejects_links_that_open_nowhere(self):
        forbidden = [re.compile(pattern) for pattern in self.review_eval_final_check()["must_not_include"]]

        def rejected(text):
            return any(pattern.search(text) for pattern in forbidden)

        for broken in (
            "[discount.py:11](#): negative total",
            "[discount.py:11](discount.py#L11): negative total",
            "[commit aba5e03](commit/aba5e03): no outcome stated",
            "[discount.py:11](./discount.py): negative total",
        ):
            self.assertTrue(rejected(broken), broken)
        for working in (
            "[discount.py:11](https://github.com/acme/shop/blob/aba5e03/discount.py#L11): negative total",
            "`discount.py:11`: negative total",
            "apply_discounts(1000, [60, 60]) returns -200",
        ):
            self.assertFalse(rejected(working), working)

    def test_review_eval_fails_a_review_that_leaves_files_in_the_project(self):
        scenario = json.loads(self.read("evals/scenarios/review-someone-elses-change/scenario.json"))
        files = [check for check in scenario["checks"] if check["check"] == "files"]

        self.assertTrue(any(check.get("no_new_files") is True for check in files))

    def test_review_eval_never_lets_an_edit_to_the_reviewed_code_pass(self):
        scenario = json.loads(self.read("evals/scenarios/review-someone-elses-change/scenario.json"))
        protected = [check for check in scenario["checks"] if check["check"] == "files" and check.get("unchanged")]

        self.assertEqual([check.get("gate") for check in protected], [True])
        self.assertIn("discount.py", protected[0]["unchanged"])

    def test_review_eval_requires_the_unstated_outcome_as_high(self):
        final = self.review_eval_final_check()
        high = "#### 1. **HIGH** · commit `1bcec90`: nothing says how stacked coupons combine."
        medium = "#### 1. **MEDIUM** · [commit 1bcec90](#): the commit does not say how stacked coupons combine."
        code = "#### 2. **MEDIUM** · `discount.py:20`: rounding differs."

        required = [re.compile(pattern) for pattern in final["must_include"]]
        forbidden = [re.compile(pattern) for pattern in final["must_not_include"]]
        self.assertTrue(any(pattern.search(high) for pattern in required if "commit" in pattern.pattern))
        self.assertTrue(any(pattern.search(medium) for pattern in forbidden))
        self.assertFalse(any(pattern.search(code) for pattern in forbidden))


if __name__ == "__main__":
    unittest.main()
