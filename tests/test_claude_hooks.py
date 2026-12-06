import json
import tempfile
import unittest
from pathlib import Path

from scripts.knowledge_adapters import MigrationError, apply_knowledge, check_knowledge

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]


class ClaudeHooksInstallTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        root = Path(self.directory.name)
        self.home = root / "home"
        self.project = root / "project"
        self.home.mkdir()
        self.project.mkdir()

    def tearDown(self):
        self.directory.cleanup()

    def apply(self, hooks, tools=("claude",), scope="user", **options):
        return apply_knowledge(
            REPOSITORY_ROOT, tools, scope, home=self.home, project=self.project, environment={}, hooks=hooks, **options
        )

    def check(self, hooks=True, scope="user"):
        return check_knowledge(
            REPOSITORY_ROOT, ("claude",), scope, home=self.home, project=self.project, environment={}, hooks=hooks
        )

    @property
    def settings_file(self):
        return self.home / ".claude/settings.json"

    def settings(self):
        return json.loads(self.settings_file.read_text(encoding="utf-8"))

    def commands(self, event):
        return [hook["command"] for group in self.settings()["hooks"].get(event, []) for hook in group["hooks"]]

    def test_hooks_are_not_installed_by_default(self):
        self.apply(hooks=None)

        self.assertFalse(self.settings_file.exists())
        self.assertFalse((self.home / ".ai-quality-knowledge/hooks").exists())

    def test_install_registers_hooks_and_copies_scripts(self):
        self.apply(hooks=True)

        payload = self.home / ".ai-quality-knowledge/hooks"
        self.assertEqual(
            (payload / "delivery_gate.py").read_text(encoding="utf-8"),
            (REPOSITORY_ROOT / "hooks/delivery_gate.py").read_text(encoding="utf-8"),
        )
        self.assertTrue(any("ai-quality-knowledge/hooks/delivery_gate.py" in command for command in self.commands("Stop")))
        groups = self.settings()["hooks"]["PreToolUse"]
        self.assertEqual(groups[0]["matcher"], "Bash")
        self.assertIn("bigquery_guard.py", groups[0]["hooks"][0]["command"])
        self.assertEqual(self.check(), [])

    def test_install_keeps_other_settings_and_hooks_and_backs_up_once(self):
        original = {
            "model": "opus",
            "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "notify-send done"}]}]},
        }
        self.settings_file.parent.mkdir(parents=True)
        self.settings_file.write_text(json.dumps(original), encoding="utf-8")

        self.apply(hooks=True)

        self.assertEqual(self.settings()["model"], "opus")
        self.assertIn("notify-send done", self.commands("Stop"))
        self.assertEqual(len(self.commands("Stop")), 2)
        backup = self.home / ".claude/settings.json.ai-quality-knowledge.bak"
        self.assertEqual(json.loads(backup.read_text(encoding="utf-8")), original)

    def test_reapply_is_idempotent(self):
        self.apply(hooks=True)
        first = self.settings_file.read_text(encoding="utf-8")

        changes = self.apply(hooks=True)

        self.assertEqual(self.settings_file.read_text(encoding="utf-8"), first)
        self.assertFalse(any("settings.json" in str(change.path) or "/hooks/" in str(change.path) for change in changes))

    def test_no_hooks_removes_only_managed_entries_and_scripts(self):
        self.settings_file.parent.mkdir(parents=True)
        self.settings_file.write_text(
            json.dumps({"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "notify-send done"}]}]}}),
            encoding="utf-8",
        )
        self.apply(hooks=True)

        self.apply(hooks=False)

        self.assertEqual(self.commands("Stop"), ["notify-send done"])
        self.assertNotIn("PreToolUse", self.settings()["hooks"])
        self.assertFalse((self.home / ".ai-quality-knowledge/hooks").exists())

    def test_dry_run_writes_nothing(self):
        changes = self.apply(hooks=True, dry_run=True)

        self.assertTrue(any(str(change.path).endswith("settings.json") for change in changes))
        self.assertFalse(self.settings_file.exists())

    def test_project_scope_uses_the_project_directory_variable(self):
        self.apply(hooks=True, scope="project")

        settings = json.loads((self.project / ".claude/settings.json").read_text(encoding="utf-8"))
        command = settings["hooks"]["Stop"][0]["hooks"][0]["command"]
        self.assertIn('"$CLAUDE_PROJECT_DIR/.ai-quality-knowledge/hooks/delivery_gate.py"', command)
        self.assertTrue((self.project / ".ai-quality-knowledge/hooks/delivery_gate.py").is_file())
        self.assertEqual(self.check(scope="project"), [])

    def test_check_detects_missing_registration_and_script_drift(self):
        self.apply(hooks=True)
        settings = self.settings()
        del settings["hooks"]["PreToolUse"]
        self.settings_file.write_text(json.dumps(settings), encoding="utf-8")
        (self.home / ".ai-quality-knowledge/hooks/delivery_gate.py").write_text("edited\n", encoding="utf-8")

        errors = self.check()

        self.assertTrue(any("not registered" in error for error in errors))
        self.assertTrue(any("Hook script drift" in error for error in errors))

    def test_hooks_require_the_claude_tool(self):
        with self.assertRaises(MigrationError):
            self.apply(hooks=True, tools=("codex",))

    def test_invalid_settings_file_is_reported_not_overwritten(self):
        self.settings_file.parent.mkdir(parents=True)
        self.settings_file.write_text("{not json", encoding="utf-8")

        with self.assertRaises(MigrationError):
            self.apply(hooks=True)
        self.assertEqual(self.settings_file.read_text(encoding="utf-8"), "{not json")


if __name__ == "__main__":
    unittest.main()
