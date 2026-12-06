import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from scripts.knowledge_adapters import (
    BEGIN_MARKER,
    END_MARKER,
    MigrationError,
    TOOLS,
    apply_knowledge,
    check_knowledge,
    resolve_targets,
)


MODULES = (
    "intake.md",
    "loop.md",
    "delivery.md",
    "continuity.md",
    "github.md",
    "grill-me.md",
)


class KnowledgeAdapterTests(unittest.TestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary_directory.name)
        self.source = self.root / "source"
        self.home = self.root / "home"
        self.project = self.root / "project"
        self.home.mkdir()
        self.project.mkdir()
        routes = "\n".join(f"- `knowledge/{module}`" for module in MODULES)
        self.write(self.source / "AGENTS.md", f"# Router\n\n{routes}\n")
        for module in MODULES:
            self.write(
                self.source / "knowledge" / module,
                f"# {module.removesuffix('.md').title()}\n\nOriginal guidance.\n",
            )

    def tearDown(self):
        self.temporary_directory.cleanup()

    def write(self, path, content):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")

    def apply(self, tools=("codex",), scope="user", **options):
        return apply_knowledge(
            self.source,
            tools,
            scope,
            home=self.home,
            project=self.project,
            environment={},
            **options,
        )

    def check(self, tools=("codex",), scope="user", **options):
        return check_knowledge(
            self.source,
            tools,
            scope,
            home=self.home,
            project=self.project,
            environment={},
            **options,
        )

    @property
    def shared(self):
        return self.home / ".ai-quality-knowledge"

    def test_user_targets_use_native_instruction_files(self):
        targets = resolve_targets(
            ("codex", "claude", "devin", "pi"),
            "user",
            home=self.home,
            project=self.project,
            environment={},
        )
        by_tool = {target.tools[0]: target for target in targets}

        self.assertEqual(by_tool["codex"].instruction_file, self.home / ".codex/AGENTS.md")
        self.assertEqual(by_tool["claude"].instruction_file, self.home / ".claude/CLAUDE.md")
        self.assertEqual(
            by_tool["devin"].instruction_file,
            self.home / ".config/devin/AGENTS.md",
        )
        self.assertEqual(by_tool["pi"].instruction_file, self.home / ".pi/agent/AGENTS.md")
        for target in targets:
            self.assertEqual(target.payload_directory, self.shared)

    def test_gemini_and_opencode_user_targets(self):
        targets = resolve_targets(("gemini", "opencode"), "user", home=self.home, project=self.project, environment={})
        by_tool = {target.tools[0]: target for target in targets}

        self.assertEqual(by_tool["gemini"].instruction_file, self.home / ".gemini/GEMINI.md")
        self.assertEqual(by_tool["opencode"].instruction_file, self.home / ".config/opencode/AGENTS.md")
        for target in targets:
            self.assertIsNone(target.import_reference)
            self.assertEqual(target.payload_directory, self.shared)

    def test_gemini_and_opencode_install_and_check_cleanly(self):
        self.apply(tools=("gemini", "opencode"))

        for instruction in (self.home / ".gemini/GEMINI.md", self.home / ".config/opencode/AGENTS.md"):
            content = instruction.read_text(encoding="utf-8")
            self.assertIn(BEGIN_MARKER, content)
            self.assertIn(f"{self.shared.as_posix()}/knowledge/intake.md", content)
        self.assertEqual(self.check(tools=("gemini", "opencode")), [])

    def test_gemini_project_target_uses_gemini_md_and_opencode_shares_agents_md(self):
        targets = resolve_targets(("gemini", "opencode"), "project", home=self.home, project=self.project, environment={})
        by_file = {target.instruction_file.name: target for target in targets}

        self.assertEqual(by_file["AGENTS.md"].tools, ("generic", "opencode"))
        self.assertEqual(by_file["GEMINI.md"].tools, ("gemini",))
        self.assertEqual(by_file["GEMINI.md"].module_reference_root, ".ai-quality-knowledge/knowledge")

        self.apply(tools=("gemini", "opencode"), scope="project")
        self.assertIn(".ai-quality-knowledge/knowledge/loop.md", (self.project / "GEMINI.md").read_text(encoding="utf-8"))
        self.assertEqual(self.check(tools=("gemini", "opencode"), scope="project"), [])

    def test_user_targets_honor_codex_xdg_and_pi_homes(self):
        environment = {
            "CODEX_HOME": str(self.root / "codex-home"),
            "XDG_CONFIG_HOME": str(self.root / "xdg"),
            "PI_CODING_AGENT_DIR": str(self.root / "pi-home"),
        }
        targets = resolve_targets(
            ("codex", "devin", "pi"),
            "user",
            home=self.home,
            project=self.project,
            environment=environment,
        )
        by_tool = {target.tools[0]: target for target in targets}

        self.assertEqual(
            by_tool["codex"].instruction_file,
            self.root / "codex-home/AGENTS.md",
        )
        self.assertEqual(
            by_tool["devin"].instruction_file,
            self.root / "xdg/devin/AGENTS.md",
        )
        self.assertEqual(
            by_tool["pi"].instruction_file,
            self.root / "pi-home/AGENTS.md",
        )

    def test_user_target_honors_windows_appdata(self):
        targets = resolve_targets(
            ("devin",),
            "user",
            home=self.home,
            project=self.project,
            environment={"APPDATA": str(self.root / "appdata")},
        )

        self.assertEqual(
            targets[0].instruction_file,
            self.root / "appdata/devin/AGENTS.md",
        )

    def test_project_targets_share_codex_devin_and_pi_installation(self):
        targets = resolve_targets(
            ("codex", "claude", "devin", "pi"),
            "project",
            home=self.home,
            project=self.project,
            environment={},
        )

        self.assertEqual(len(targets), 2)
        shared = next(target for target in targets if target.instruction_file.name == "AGENTS.md")
        claude = next(target for target in targets if target.instruction_file.name == "CLAUDE.md")
        self.assertEqual(shared.tools, ("generic", "codex", "devin", "pi"))
        self.assertEqual(claude.tools, ("claude",))
        self.assertEqual(claude.import_reference, "AGENTS.md")
        self.assertEqual(shared.payload_directory, self.project / ".ai-quality-knowledge")
        self.assertEqual(claude.payload_directory, shared.payload_directory)

    def test_project_install_preserves_both_instruction_files_and_checks_cleanly(self):
        self.write(self.project / "AGENTS.md", "# Existing agents\n")
        self.write(self.project / "CLAUDE.md", "# Existing Claude\n")
        tools = TOOLS

        self.apply(tools=tools, scope="project")

        self.assertEqual(self.check(tools=tools, scope="project"), [])
        self.assertIn(
            "# Existing agents",
            (self.project / "AGENTS.md").read_text(encoding="utf-8"),
        )
        self.assertIn(
            "# Existing Claude",
            (self.project / "CLAUDE.md").read_text(encoding="utf-8"),
        )
        self.assertTrue((self.project / ".ai-quality-knowledge/manifest.json").is_file())

    def test_apply_preserves_existing_instructions_and_creates_backup(self):
        instruction_file = self.home / ".codex/AGENTS.md"
        self.write(instruction_file, "# Existing instructions\n")

        self.apply()

        content = instruction_file.read_text(encoding="utf-8")
        self.assertIn("# Existing instructions", content)
        self.assertIn(BEGIN_MARKER, content)
        self.assertIn(END_MARKER, content)
        self.assertEqual(content.count(BEGIN_MARKER), 1)
        self.assertEqual(
            instruction_file.with_name("AGENTS.md.ai-quality-knowledge.bak").read_text(
                encoding="utf-8"
            ),
            "# Existing instructions\n",
        )
        self.assertEqual(self.check(), [])

    def test_pi_apply_preserves_existing_instructions_and_checks_cleanly(self):
        instruction_file = self.home / ".pi/agent/AGENTS.md"
        self.write(instruction_file, "# Existing pi instructions\n")

        self.apply(tools=("pi",))

        content = instruction_file.read_text(encoding="utf-8")
        self.assertIn("# Existing pi instructions", content)
        self.assertEqual(content.count(BEGIN_MARKER), 1)
        self.assertEqual(self.check(tools=("pi",)), [])

    def test_pi_override_shadowing_is_rejected_without_modifying_override(self):
        override_file = self.home / ".pi/agent/AGENTS.override.md"
        self.write(override_file, "# User-owned pi override\n")

        with self.assertRaisesRegex(MigrationError, "shadow"):
            self.apply(tools=("pi",))

        self.assertEqual(
            override_file.read_text(encoding="utf-8"),
            "# User-owned pi override\n",
        )
        self.assertFalse((self.home / ".pi/agent/AGENTS.md").exists())
        self.assertTrue(
            any("shadow" in error.lower() for error in self.check(tools=("pi",)))
        )

    def test_all_tool_apply_preflights_pi_shadowing_before_writing(self):
        self.write(self.home / ".pi/agent/AGENTS.override.md", "# Override\n")

        with self.assertRaisesRegex(MigrationError, "shadow"):
            self.apply(tools=TOOLS)

        self.assertFalse((self.home / ".codex/AGENTS.md").exists())
        self.assertFalse((self.home / ".claude/CLAUDE.md").exists())
        self.assertFalse((self.home / ".config/devin/AGENTS.md").exists())

    def test_project_pi_override_shadowing_is_rejected(self):
        self.write(self.project / "AGENTS.override.md", "# Project override\n")

        with self.assertRaisesRegex(MigrationError, "shadow"):
            self.apply(tools=("pi",), scope="project")

        self.assertFalse((self.project / "AGENTS.md").exists())

    def test_apply_installs_and_manifests_continuity_module(self):
        self.apply()

        installed = self.shared / "knowledge/continuity.md"
        manifest = json.loads(
            (self.shared / "manifest.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertEqual(
            installed.read_text(encoding="utf-8"),
            (self.source / "knowledge/continuity.md").read_text(encoding="utf-8"),
        )
        self.assertIn("knowledge/continuity.md", manifest["files"])
        self.assertEqual(self.check(), [])

    def test_apply_ships_license_with_the_payload(self):
        self.write(self.source / "LICENSE", "MIT License\n\nCopyright notice.\n")
        self.apply(tools=("codex",))
        self.apply(tools=("generic",), scope="project")

        for payload in (self.shared, self.project / ".ai-quality-knowledge"):
            self.assertEqual((payload / "LICENSE").read_text(encoding="utf-8"), "MIT License\n\nCopyright notice.\n")
            manifest = json.loads((payload / "manifest.json").read_text(encoding="utf-8"))
            self.assertIn("LICENSE", manifest["files"])
        self.assertEqual(self.check(), [])
        self.assertEqual(self.check(tools=("generic",), scope="project"), [])

    def test_check_detects_license_drift(self):
        self.write(self.source / "LICENSE", "MIT License\n")
        self.apply()
        (self.shared / "LICENSE").write_text("Edited\n", encoding="utf-8")

        self.assertTrue(any("license drift" in error.lower() for error in self.check()))

    def test_source_without_license_installs_no_license(self):
        self.apply()

        self.assertFalse((self.shared / "LICENSE").exists())
        self.assertEqual(self.check(), [])

    def test_apply_removes_unmodified_module_dropped_from_source(self):
        self.write(self.source / "knowledge/retired.md", "# Retired\n")
        self.write(
            self.source / "AGENTS.md",
            (self.source / "AGENTS.md").read_text(encoding="utf-8") + "- `knowledge/retired.md`\n",
        )
        self.apply()
        installed = self.shared / "knowledge/retired.md"
        self.assertTrue(installed.is_file())
        (self.source / "knowledge/retired.md").unlink()
        self.write(
            self.source / "AGENTS.md",
            (self.source / "AGENTS.md").read_text(encoding="utf-8").replace(
                "- `knowledge/retired.md`\n", ""
            ),
        )

        changes = self.apply()

        self.assertFalse(installed.exists())
        self.assertIn(("remove", installed), [(c.action, c.path) for c in changes])
        self.assertEqual(self.check(), [])

    def test_apply_keeps_modified_module_dropped_from_source(self):
        self.write(self.source / "knowledge/retired.md", "# Retired\n")
        self.write(
            self.source / "AGENTS.md",
            (self.source / "AGENTS.md").read_text(encoding="utf-8") + "- `knowledge/retired.md`\n",
        )
        self.apply()
        installed = self.shared / "knowledge/retired.md"
        self.write(installed, "# Locally edited\n")
        (self.source / "knowledge/retired.md").unlink()
        self.write(
            self.source / "AGENTS.md",
            (self.source / "AGENTS.md").read_text(encoding="utf-8").replace(
                "- `knowledge/retired.md`\n", ""
            ),
        )

        self.apply()

        self.assertEqual(installed.read_text(encoding="utf-8"), "# Locally edited\n")

    def test_dry_run_does_not_remove_dropped_module(self):
        self.write(self.source / "knowledge/retired.md", "# Retired\n")
        self.write(
            self.source / "AGENTS.md",
            (self.source / "AGENTS.md").read_text(encoding="utf-8") + "- `knowledge/retired.md`\n",
        )
        self.apply()
        installed = self.shared / "knowledge/retired.md"
        (self.source / "knowledge/retired.md").unlink()
        self.write(
            self.source / "AGENTS.md",
            (self.source / "AGENTS.md").read_text(encoding="utf-8").replace(
                "- `knowledge/retired.md`\n", ""
            ),
        )

        changes = self.apply(dry_run=True)

        self.assertTrue(installed.is_file())
        self.assertIn(("remove", installed), [(c.action, c.path) for c in changes])

    def test_apply_ignores_manifest_entries_outside_payload(self):
        self.apply()
        outside = self.home / "outside.md"
        self.write(outside, "# Outside\n")
        manifest_path = self.shared / "manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["files"]["knowledge/../../../outside.md"] = (
            __import__("hashlib").sha256(b"# Outside\n").hexdigest()
        )
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

        self.apply()

        self.assertTrue(outside.is_file())

    def test_apply_is_idempotent(self):
        self.apply()
        instruction_file = self.home / ".codex/AGENTS.md"
        original = instruction_file.read_text(encoding="utf-8")

        changes = self.apply()

        self.assertEqual(changes, [])
        self.assertEqual(instruction_file.read_text(encoding="utf-8"), original)
        self.assertEqual(original.count(BEGIN_MARKER), 1)

    def test_original_backup_is_preserved_after_managed_updates(self):
        instruction_file = self.home / ".codex/AGENTS.md"
        backup_file = self.home / ".codex/AGENTS.md.ai-quality-knowledge.bak"
        self.write(instruction_file, "# Original user instructions\n")
        self.apply()
        self.write(
            self.source / "knowledge/intake.md",
            "# Context\n\nUpdated guidance.\n",
        )

        self.apply()

        self.assertEqual(
            backup_file.read_text(encoding="utf-8"),
            "# Original user instructions\n",
        )

    def test_dry_run_does_not_write(self):
        changes = self.apply(dry_run=True)

        self.assertTrue(changes)
        self.assertFalse((self.home / ".codex/AGENTS.md").exists())
        self.assertFalse(self.shared.exists())

    def test_apply_updates_managed_content_without_changing_user_content(self):
        instruction_file = self.home / ".codex/AGENTS.md"
        self.write(instruction_file, "# User content\n")
        self.apply()
        self.write(
            self.source / "knowledge/intake.md",
            "# Context\n\nUpdated guidance.\n",
        )

        self.apply()

        self.assertIn("# User content", instruction_file.read_text(encoding="utf-8"))
        self.assertEqual(
            (self.shared / "knowledge/intake.md").read_text(
                encoding="utf-8"
            ),
            "# Context\n\nUpdated guidance.\n",
        )
        self.assertEqual(self.check(), [])

    def test_check_detects_payload_drift(self):
        self.apply()
        self.write(
            self.shared / "knowledge/intake.md",
            "# Drifted\n",
        )

        errors = self.check()

        self.assertTrue(any("payload drift" in error.lower() for error in errors))

    def test_check_detects_managed_router_drift(self):
        instruction_file = self.home / ".codex/AGENTS.md"
        self.apply()
        content = instruction_file.read_text(encoding="utf-8")
        instruction_file.write_text(
            content.replace("Resolve bare module references", "Changed managed router"),
            encoding="utf-8",
        )

        self.assertTrue(
            any("managed router drift" in error.lower() for error in self.check())
        )

    def test_check_detects_manifest_drift(self):
        manifest_file = self.shared / "manifest.json"
        self.apply()
        manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
        manifest["schema_version"] = 999
        manifest_file.write_text(json.dumps(manifest), encoding="utf-8")

        self.assertTrue(any("manifest drift" in error.lower() for error in self.check()))

    def test_check_detects_invalid_manifest(self):
        manifest_file = self.shared / "manifest.json"
        self.apply()
        manifest_file.write_text("{invalid", encoding="utf-8")

        self.assertTrue(any("invalid manifest" in error.lower() for error in self.check()))

    def test_check_detects_missing_instruction_file(self):
        instruction_file = self.home / ".codex/AGENTS.md"
        self.apply()
        instruction_file.unlink()

        self.assertTrue(
            any("missing instruction file" in error.lower() for error in self.check())
        )

    def test_malformed_managed_block_is_rejected(self):
        self.write(self.home / ".codex/AGENTS.md", f"# Existing\n\n{BEGIN_MARKER}\n")

        with self.assertRaises(MigrationError):
            self.apply()

    def test_unmanaged_payload_requires_force(self):
        self.write(self.shared / "unknown.txt", "user data\n")

        with self.assertRaises(MigrationError):
            self.apply()

        self.apply(force=True)
        self.assertEqual(
            (self.shared / "unknown.txt").read_text(
                encoding="utf-8"
            ),
            "user data\n",
        )
        self.assertEqual(self.check(), [])

    def test_all_user_installations_are_independently_valid(self):
        self.apply(tools=TOOLS)

        self.assertEqual(self.check(tools=TOOLS), [])
        self.assertTrue((self.home / ".codex/AGENTS.md").is_file())
        self.assertTrue((self.home / ".claude/CLAUDE.md").is_file())
        self.assertTrue((self.home / ".config/devin/AGENTS.md").is_file())
        self.assertTrue((self.home / ".pi/agent/AGENTS.md").is_file())

    def managed_block(self, path):
        content = path.read_text(encoding="utf-8")
        return content[content.index(BEGIN_MARKER) : content.index(END_MARKER) + len(END_MARKER)]

    def test_user_install_shares_one_payload_with_generic_entry_point(self):
        self.apply(tools=TOOLS)

        entry_point = (self.shared / "AGENTS.md").read_text(encoding="utf-8")
        self.assertIn(f"{self.shared.as_posix()}/knowledge/intake.md", entry_point)
        self.assertNotIn(BEGIN_MARKER, entry_point)
        for instruction_file in (
            self.home / ".codex/AGENTS.md",
            self.home / ".config/devin/AGENTS.md",
            self.home / ".pi/agent/AGENTS.md",
        ):
            self.assertIn(
                f"{self.shared.as_posix()}/knowledge/intake.md",
                instruction_file.read_text(encoding="utf-8"),
            )
            self.assertFalse((instruction_file.parent / "ai-quality-knowledge").exists())
        self.assertEqual(
            self.managed_block(self.home / ".claude/CLAUDE.md"),
            f"{BEGIN_MARKER}\n@{self.shared.as_posix()}/AGENTS.md\n{END_MARKER}",
        )
        self.assertEqual(self.check(tools=TOOLS), [])

    def test_shared_payload_honors_environment_override(self):
        targets = resolve_targets(
            ("codex",),
            "user",
            home=self.home,
            project=self.project,
            environment={"AI_QUALITY_KNOWLEDGE_HOME": str(self.root / "pack")},
        )

        self.assertEqual(targets[0].payload_directory, self.root / "pack")

    def test_project_claude_receives_import_shim_and_shared_router(self):
        self.apply(tools=("claude",), scope="project")

        self.assertEqual(
            self.managed_block(self.project / "CLAUDE.md"),
            f"{BEGIN_MARKER}\n@AGENTS.md\n{END_MARKER}",
        )
        self.assertIn(
            ".ai-quality-knowledge/knowledge/intake.md",
            (self.project / "AGENTS.md").read_text(encoding="utf-8"),
        )
        self.assertFalse((self.project / ".ai-quality-knowledge/AGENTS.md").exists())
        self.assertEqual(self.check(tools=("claude",), scope="project"), [])

    def test_check_detects_import_shim_drift(self):
        self.apply(tools=("claude",), scope="project")
        shim = self.project / "CLAUDE.md"
        shim.write_text(
            shim.read_text(encoding="utf-8").replace("@AGENTS.md", "@OTHER.md"),
            encoding="utf-8",
        )

        errors = self.check(tools=("claude",), scope="project")

        self.assertTrue(any("managed router drift" in error.lower() for error in errors))

    def test_generic_user_install_writes_only_shared_payload(self):
        self.apply(tools=("generic",))

        self.assertTrue((self.shared / "AGENTS.md").is_file())
        self.assertTrue((self.shared / "knowledge/intake.md").is_file())
        self.assertFalse((self.home / ".codex").exists())
        self.assertFalse((self.home / ".claude").exists())
        self.assertEqual(self.check(tools=("generic",)), [])

    def test_target_installs_router_into_any_instruction_file(self):
        target = self.root / "other-tool/RULES.md"
        self.write(target, "# Other tool rules\n")

        self.apply(tools=(), targets=(target,))

        content = target.read_text(encoding="utf-8")
        self.assertIn("# Other tool rules", content)
        self.assertIn(f"{self.shared.as_posix()}/knowledge/intake.md", content)
        self.assertEqual(self.check(tools=(), targets=(target,)), [])

    def test_project_target_uses_absolute_module_paths(self):
        target = self.root / "other-tool/RULES.md"

        self.apply(tools=(), scope="project", targets=(target,))

        payload = (self.project / ".ai-quality-knowledge").as_posix()
        self.assertIn(f"{payload}/knowledge/intake.md", target.read_text(encoding="utf-8"))

    def test_apply_requires_a_tool_or_target(self):
        with self.assertRaisesRegex(MigrationError, "tool or target"):
            self.apply(tools=())

    def write_legacy_payload(self, config_directory, edited=False):
        legacy = config_directory / "ai-quality-knowledge"
        files = {}
        for module in ("intake.md", "retired.md"):
            content = f"# {module}\n"
            self.write(legacy / "knowledge" / module, content)
            files[f"knowledge/{module}"] = __import__("hashlib").sha256(
                content.encode("utf-8")
            ).hexdigest()
        if edited:
            self.write(legacy / "knowledge/retired.md", "# Locally edited\n")
        self.write(
            legacy / "manifest.json",
            json.dumps({"schema_version": 1, "router_sha256": "old", "files": files}),
        )
        return legacy

    def test_apply_migrates_unmodified_legacy_per_tool_payload(self):
        legacy = self.write_legacy_payload(self.home / ".codex")

        changes = self.apply()

        self.assertFalse(legacy.exists())
        self.assertIn(
            ("remove", legacy / "knowledge/intake.md"),
            [(change.action, change.path) for change in changes],
        )
        self.assertEqual(self.check(), [])

    def test_apply_keeps_edited_legacy_files(self):
        legacy = self.write_legacy_payload(self.home / ".codex", edited=True)

        self.apply()

        self.assertFalse((legacy / "knowledge/intake.md").exists())
        self.assertEqual(
            (legacy / "knowledge/retired.md").read_text(encoding="utf-8"),
            "# Locally edited\n",
        )
        self.assertTrue((legacy / "manifest.json").is_file())

    def test_dry_run_does_not_migrate_legacy_payload(self):
        legacy = self.write_legacy_payload(self.home / ".codex")

        self.apply(dry_run=True)

        self.assertTrue((legacy / "knowledge/intake.md").is_file())

    def test_apply_cli_supports_generic_tool_and_targets(self):
        repository = Path(__file__).resolve().parents[1]
        environment = {
            key: value
            for key, value in os.environ.items()
            if key not in {"CODEX_HOME", "XDG_CONFIG_HOME", "APPDATA", "PI_CODING_AGENT_DIR", "AI_QUALITY_KNOWLEDGE_HOME"}
        }
        target = self.root / "any/RULES.md"
        arguments = [
            "--tool", "generic",
            "--target", str(target),
            "--source", str(self.source),
            "--home", str(self.home),
        ]

        results = [
            subprocess.run(
                [sys.executable, str(repository / f"scripts/{script}"), *arguments],
                capture_output=True,
                text=True,
                env=environment,
                check=False,
            )
            for script in ("apply_knowledge.py", "check_knowledge.py")
        ]

        for result in results:
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue((self.shared / "AGENTS.md").is_file())
        self.assertIn(BEGIN_MARKER, target.read_text(encoding="utf-8"))

    def write_source_skill(self, name="demo", config='{"limit": 1}\n'):
        skill = self.source / "skills" / name
        self.write(skill / "SKILL.md", f"---\nname: {name}\ndescription: Demo.\n---\n\n# Demo\n")
        self.write(skill / "config.json", config)
        self.write(skill / "scripts/run.py", "print('run')\n")
        return skill

    def test_user_install_places_skills_in_shared_and_claude_directories(self):
        self.write_source_skill()

        self.apply(tools=TOOLS)

        for root in (self.home / ".agents/skills", self.home / ".claude/skills"):
            self.assertTrue((root / "demo/SKILL.md").is_file())
            self.assertTrue((root / "demo/scripts/run.py").is_file())
            self.assertTrue((root / "demo/config.json").is_file())
        self.assertEqual(self.check(tools=TOOLS), [])

    def test_project_install_adds_claude_skills_only_when_selected(self):
        self.write_source_skill()

        self.apply(tools=("codex",), scope="project")

        self.assertTrue((self.project / ".agents/skills/demo/SKILL.md").is_file())
        self.assertFalse((self.project / ".claude").exists())
        self.apply(tools=("claude",), scope="project")
        self.assertTrue((self.project / ".claude/skills/demo/SKILL.md").is_file())

    def test_reapply_keeps_user_edited_skill_config(self):
        self.write_source_skill()
        self.apply()
        config = self.home / ".agents/skills/demo/config.json"
        config.write_text('{"limit": 99}\n', encoding="utf-8")
        self.write_source_skill(config='{"limit": 2}\n')

        changes = self.apply()

        self.assertEqual(config.read_text(encoding="utf-8"), '{"limit": 99}\n')
        self.assertIn(("keep", config), [(change.action, change.path) for change in changes])
        self.assertEqual(self.check(), [])

    def test_reapply_updates_unedited_skill_config(self):
        self.write_source_skill()
        self.apply()
        self.write_source_skill(config='{"limit": 2}\n')

        self.apply()
        self.write_source_skill(config='{"limit": 3}\n')
        self.apply()

        self.assertEqual(
            (self.home / ".agents/skills/demo/config.json").read_text(encoding="utf-8"),
            '{"limit": 3}\n',
        )

    def test_check_detects_skill_drift(self):
        self.write_source_skill()
        self.apply()
        self.write(self.home / ".agents/skills/demo/scripts/run.py", "print('changed')\n")

        self.assertTrue(any("skill drift" in error.lower() for error in self.check()))

    def test_dropped_skill_is_removed_when_unmodified(self):
        skill = self.write_source_skill()
        self.apply()
        for path in sorted(skill.rglob("*"), reverse=True):
            path.unlink() if path.is_file() else path.rmdir()
        skill.rmdir()

        self.apply()

        self.assertFalse((self.home / ".agents/skills/demo").exists())
        self.assertEqual(self.check(), [])

    def test_unmanaged_skill_directory_requires_force(self):
        self.write_source_skill()
        self.write(self.home / ".agents/skills/demo/notes.md", "user notes\n")

        with self.assertRaisesRegex(MigrationError, "skill"):
            self.apply()

        self.apply(force=True)
        self.assertEqual(
            (self.home / ".agents/skills/demo/notes.md").read_text(encoding="utf-8"),
            "user notes\n",
        )
        self.assertTrue((self.home / ".agents/skills/demo/SKILL.md").is_file())

    def test_other_users_skills_are_untouched(self):
        self.write_source_skill()
        self.write(self.home / ".agents/skills/mine/SKILL.md", "---\nname: mine\n---\n")

        self.apply()

        self.assertTrue((self.home / ".agents/skills/mine/SKILL.md").is_file())
        self.assertEqual(self.check(), [])

    def test_dry_run_writes_no_skills(self):
        self.write_source_skill()

        changes = self.apply(dry_run=True)

        self.assertIn(
            ("create", self.home / ".agents/skills/demo/SKILL.md"),
            [(change.action, change.path) for change in changes],
        )
        self.assertFalse((self.home / ".agents").exists())

    def test_apply_and_check_clis_work_with_isolated_home(self):
        repository = Path(__file__).resolve().parents[1]
        environment = os.environ.copy()
        for variable in (
            "CODEX_HOME",
            "XDG_CONFIG_HOME",
            "APPDATA",
            "PI_CODING_AGENT_DIR",
            "AI_QUALITY_KNOWLEDGE_HOME",
        ):
            environment.pop(variable, None)
        common_arguments = [
            "--tool",
            "all",
            "--scope",
            "user",
            "--source",
            str(self.source),
            "--home",
            str(self.home),
            "--project",
            str(self.project),
        ]

        apply_result = subprocess.run(
            [sys.executable, str(repository / "scripts/apply_knowledge.py"), *common_arguments],
            capture_output=True,
            text=True,
            env=environment,
            check=False,
        )
        check_result = subprocess.run(
            [sys.executable, str(repository / "scripts/check_knowledge.py"), *common_arguments],
            capture_output=True,
            text=True,
            env=environment,
            check=False,
        )

        self.assertEqual(apply_result.returncode, 0, apply_result.stderr)
        self.assertEqual(check_result.returncode, 0, check_result.stdout + check_result.stderr)


if __name__ == "__main__":
    unittest.main()
