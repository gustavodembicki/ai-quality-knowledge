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

    def check(self, tools=("codex",), scope="user"):
        return check_knowledge(
            self.source,
            tools,
            scope,
            home=self.home,
            project=self.project,
            environment={},
        )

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
        self.assertEqual(
            by_tool["pi"].payload_directory,
            self.home / ".pi/agent/ai-quality-knowledge",
        )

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
        self.assertEqual(shared.tools, ("codex", "devin", "pi"))
        self.assertEqual(claude.tools, ("claude",))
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

        installed = self.home / ".codex/ai-quality-knowledge/knowledge/continuity.md"
        manifest = json.loads(
            (self.home / ".codex/ai-quality-knowledge/manifest.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertEqual(
            installed.read_text(encoding="utf-8"),
            (self.source / "knowledge/continuity.md").read_text(encoding="utf-8"),
        )
        self.assertIn("knowledge/continuity.md", manifest["files"])
        self.assertEqual(self.check(), [])

    def test_apply_removes_unmodified_module_dropped_from_source(self):
        self.write(self.source / "knowledge/retired.md", "# Retired\n")
        self.write(
            self.source / "AGENTS.md",
            (self.source / "AGENTS.md").read_text(encoding="utf-8") + "- `knowledge/retired.md`\n",
        )
        self.apply()
        installed = self.home / ".codex/ai-quality-knowledge/knowledge/retired.md"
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
        installed = self.home / ".codex/ai-quality-knowledge/knowledge/retired.md"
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
        installed = self.home / ".codex/ai-quality-knowledge/knowledge/retired.md"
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
        manifest_path = self.home / ".codex/ai-quality-knowledge/manifest.json"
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
        self.assertFalse((self.home / ".codex/ai-quality-knowledge").exists())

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
            (self.home / ".codex/ai-quality-knowledge/knowledge/intake.md").read_text(
                encoding="utf-8"
            ),
            "# Context\n\nUpdated guidance.\n",
        )
        self.assertEqual(self.check(), [])

    def test_check_detects_payload_drift(self):
        self.apply()
        self.write(
            self.home / ".codex/ai-quality-knowledge/knowledge/intake.md",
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
        manifest_file = self.home / ".codex/ai-quality-knowledge/manifest.json"
        self.apply()
        manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
        manifest["schema_version"] = 999
        manifest_file.write_text(json.dumps(manifest), encoding="utf-8")

        self.assertTrue(any("manifest drift" in error.lower() for error in self.check()))

    def test_check_detects_invalid_manifest(self):
        manifest_file = self.home / ".codex/ai-quality-knowledge/manifest.json"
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
        self.write(self.home / ".codex/ai-quality-knowledge/unknown.txt", "user data\n")

        with self.assertRaises(MigrationError):
            self.apply()

        self.apply(force=True)
        self.assertEqual(
            (self.home / ".codex/ai-quality-knowledge/unknown.txt").read_text(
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

    def test_apply_and_check_clis_work_with_isolated_home(self):
        repository = Path(__file__).resolve().parents[1]
        environment = os.environ.copy()
        for variable in (
            "CODEX_HOME",
            "XDG_CONFIG_HOME",
            "APPDATA",
            "PI_CODING_AGENT_DIR",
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
