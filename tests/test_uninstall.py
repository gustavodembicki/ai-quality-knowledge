import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from scripts.knowledge_adapters import (
    BEGIN_MARKER,
    END_MARKER,
    SELECTABLE_TOOLS,
    MigrationError,
    apply_knowledge,
    check_knowledge,
    remove_knowledge,
    uninstall_leftovers,
)


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
BACKUP_SUFFIX = ".ai-quality-knowledge.bak"
SOURCE_ENTRIES = ("AGENTS.md", "LICENSE", "hooks", "knowledge", "skills")


def add_template_skills(source):
    """Install the skill template into a source copy twice, as the skills a user would create."""
    template = REPOSITORY_ROOT / "templates" / "example-skill"
    for name in ("example-skill", "second-skill"):
        target = Path(source) / "skills" / name
        shutil.copytree(template, target, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        skill_file = target / "SKILL.md"
        text = skill_file.read_text(encoding="utf-8").replace("name: example-skill", f"name: {name}", 1)
        skill_file.write_text(text, encoding="utf-8")


def tree(path):
    path = Path(path)
    return {
        item.relative_to(path).as_posix(): item.read_bytes() if item.is_file() else None
        for item in sorted(path.rglob("*"))
    }


class UninstallTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source_directory = tempfile.TemporaryDirectory()
        cls.source = Path(cls.source_directory.name)
        for name in SOURCE_ENTRIES:
            origin = REPOSITORY_ROOT / name
            if origin.is_dir():
                shutil.copytree(origin, cls.source / name, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
            else:
                shutil.copy2(origin, cls.source / name)
        add_template_skills(cls.source)

    @classmethod
    def tearDownClass(cls):
        cls.source_directory.cleanup()

    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary_directory.name)
        self.home = self.root / "home"
        self.project = self.root / "project"
        self.home.mkdir()
        self.project.mkdir()

    def tearDown(self):
        self.temporary_directory.cleanup()

    def write(self, path, content):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")

    def apply(self, tools=SELECTABLE_TOOLS, scope="user", **options):
        return apply_knowledge(
            self.source, tools, scope, home=self.home, project=self.project, environment={}, **options
        )

    def remove(self, tools=SELECTABLE_TOOLS, scope="user", **options):
        return remove_knowledge(tools, scope, home=self.home, project=self.project, environment={}, **options)

    def leftovers(self, tools=SELECTABLE_TOOLS, scope="user"):
        return uninstall_leftovers(tools, scope, home=self.home, project=self.project, environment={})

    def seed_user_content(self):
        self.write(self.home / ".codex" / "AGENTS.md", "# My Codex rules\n\nKeep answers short.\n")
        settings = {"model": "opus", "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "my-hook"}]}]}}
        self.write(self.home / ".claude" / "settings.json", json.dumps(settings, indent=2) + "\n")
        self.write(self.home / ".claude" / "skills" / "mine" / "SKILL.md", "my skill\n")
        self.write(self.home / ".agents" / "skills" / "other" / "SKILL.md", "other skill\n")
        return settings

    def test_round_trip_restores_user_files_and_keeps_backups(self):
        settings = self.seed_user_content()
        before = tree(self.home)
        self.apply(hooks=True)
        self.assertEqual(self.check(SELECTABLE_TOOLS, hooks=True), [])

        changes = self.remove()

        after = tree(self.home)
        backups = {path for path in after if path.endswith(BACKUP_SUFFIX)}
        self.assertEqual(backups, {".codex/AGENTS.md" + BACKUP_SUFFIX, ".claude/settings.json" + BACKUP_SUFFIX})
        settings_path = ".claude/settings.json"
        self.assertEqual(json.loads(after.pop(settings_path)), settings)
        expected = dict(before)
        expected.pop(settings_path)
        self.assertEqual({path: content for path, content in after.items() if path not in backups}, expected)
        self.assertEqual(self.leftovers(), [])
        self.assertNotIn("keep", {change.action for change in changes})

    def check(self, tools, **options):
        return check_knowledge(
            self.source, tools, "user", home=self.home, project=self.project, environment={}, **options
        )

    def test_dry_run_writes_nothing_and_matches_the_real_run(self):
        self.seed_user_content()
        self.apply(hooks=True)
        before = tree(self.home)
        planned = self.remove(dry_run=True)
        self.assertEqual(tree(self.home), before)
        self.assertTrue(planned)
        self.assertEqual(self.remove(), planned)

    def test_nothing_installed_is_a_no_op(self):
        self.seed_user_content()
        before = tree(self.home)
        self.assertEqual(self.remove(), [])
        self.assertEqual(tree(self.home), before)

    def test_files_you_changed_are_kept_and_reinstall_still_works(self):
        self.apply(("codex",))
        module = self.home / ".ai-quality-knowledge" / "knowledge" / "loop.md"
        config = self.home / ".agents" / "skills" / "example-skill" / "config.json"
        self.write(module, "my edited loop\n")
        self.write(config, '{"project": "mine"}\n')

        changes = self.remove()

        kept = sorted(change.path for change in changes if change.action == "keep")
        self.assertEqual(kept, sorted([module, config]))
        self.assertEqual(module.read_text(encoding="utf-8"), "my edited loop\n")
        self.assertEqual(config.read_text(encoding="utf-8"), '{"project": "mine"}\n')
        self.assertFalse((self.home / ".codex" / "AGENTS.md").exists())
        self.assertFalse((self.home / ".agents" / "skills" / "second-skill").exists())
        self.assertEqual(self.leftovers(), [])

        self.apply(("codex",))
        self.assertEqual(config.read_text(encoding="utf-8"), '{"project": "mine"}\n')

    def test_project_scope_keeps_user_text_and_contracts(self):
        self.write(self.project / "AGENTS.md", "# Project rules\n")
        self.write(self.project / ".ai-quality" / "contracts" / "feature.md", "approved contract\n")
        before = tree(self.project)
        self.apply(("codex", "claude"), scope="project", hooks=True)

        self.remove(scope="project")

        after = tree(self.project)
        backups = {path for path in after if path.endswith(BACKUP_SUFFIX)}
        self.assertEqual(backups, {"AGENTS.md" + BACKUP_SUFFIX})
        self.assertEqual({path: content for path, content in after.items() if path not in backups}, before)
        self.assertEqual(self.leftovers(scope="project"), [])

    def test_malformed_markers_stop_before_writing(self):
        self.apply(("codex", "claude"))
        claude = self.home / ".claude" / "CLAUDE.md"
        self.write(claude, claude.read_text(encoding="utf-8") + f"\n{END_MARKER}\n")
        before = tree(self.home)
        with self.assertRaises(MigrationError):
            self.remove()
        self.assertEqual(tree(self.home), before)

    def test_unmanaged_payload_is_left_alone(self):
        payload = self.home / ".ai-quality-knowledge"
        self.write(payload / "knowledge" / "loop.md", "someone else's file\n")
        self.write(self.home / ".codex" / "AGENTS.md", f"mine\n\n{BEGIN_MARKER}\nold\n{END_MARKER}\n")
        changes = self.remove()
        self.assertEqual([(change.action, change.path) for change in changes],
                         [("update", self.home / ".codex" / "AGENTS.md")])
        self.assertEqual((self.home / ".codex" / "AGENTS.md").read_text(encoding="utf-8"), "mine\n")
        self.assertTrue((payload / "knowledge" / "loop.md").is_file())

    def test_payload_outside_home_is_removed(self):
        shared = self.root / "elsewhere" / "aqk"
        environment = {"AI_QUALITY_KNOWLEDGE_HOME": str(shared)}
        apply_knowledge(REPOSITORY_ROOT, ("codex",), "user", home=self.home, project=self.project,
                        environment=environment)
        self.assertTrue((shared / "manifest.json").is_file())
        remove_knowledge(SELECTABLE_TOOLS, "user", home=self.home, project=self.project, environment=environment)
        self.assertFalse(shared.exists())
        self.assertTrue((self.root / "elsewhere").is_dir())

    def test_command_line_refuses_a_partial_uninstall(self):
        script = REPOSITORY_ROOT / "scripts" / "apply_knowledge.py"
        result = subprocess.run([sys.executable, str(script), "--uninstall", "--tool", "codex", "--home",
                                 str(self.home)], capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertIn("covers every tool", result.stderr)

    def test_user_scope_cleanup_stays_inside_home(self):
        outside = self.root / "codex-home"
        environment = {"CODEX_HOME": str(outside)}
        apply_knowledge(REPOSITORY_ROOT, ("codex",), "user", home=self.home, project=self.root,
                        environment=environment)
        remove_knowledge(SELECTABLE_TOOLS, "user", home=self.home, project=self.root, environment=environment)
        self.assertFalse((outside / "AGENTS.md").exists())
        self.assertTrue(outside.is_dir())

    def test_leftovers_report_anything_still_removable(self):
        self.apply(("codex",))
        self.assertTrue(self.leftovers())

    def test_command_line_uninstall(self):
        self.apply(("codex",))
        script = REPOSITORY_ROOT / "scripts" / "apply_knowledge.py"
        arguments = [sys.executable, str(script), "--uninstall", "--tool", "all", "--home", str(self.home),
                     "--project", str(self.project)]
        dry = subprocess.run([*arguments, "--dry-run"], capture_output=True, text=True, check=True)
        self.assertIn("Would remove:", dry.stdout)
        self.assertTrue((self.home / ".codex" / "AGENTS.md").exists())
        real = subprocess.run(arguments, capture_output=True, text=True, check=True)
        self.assertIn("Did remove:", real.stdout)
        self.assertEqual(tree(self.home), {})


if __name__ == "__main__":
    unittest.main()
