import hashlib
import http.server
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import types
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from scripts.release import build_release


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
SOURCE_ENTRIES = ("ACKNOWLEDGEMENTS.md", "AGENTS.md", "LICENSE", "README.md", "install.py", "docs", "hooks", "knowledge", "scripts", "skills")
TOOL_VARIABLES = ("CODEX_HOME", "PI_CODING_AGENT_DIR", "XDG_CONFIG_HOME", "APPDATA", "AI_QUALITY_KNOWLEDGE_HOME")
NO_PROXY = {"NO_PROXY": "127.0.0.1,localhost", "no_proxy": "127.0.0.1,localhost"}
_module_counter = 0


def add_template_skills(source):
    """Install the skill template into a source copy twice, as the skills a user would create."""
    template = REPOSITORY_ROOT / "templates" / "example-skill"
    for name in ("example-skill", "second-skill"):
        target = Path(source) / "skills" / name
        shutil.copytree(template, target, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        skill_file = target / "SKILL.md"
        text = skill_file.read_text(encoding="utf-8").replace("name: example-skill", f"name: {name}", 1)
        skill_file.write_text(text, encoding="utf-8")


def load_installer(path):
    global _module_counter
    _module_counter += 1
    spec = importlib.util.spec_from_file_location(f"installer_under_test_{_module_counter}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def tree(path):
    path = Path(path)
    if not path.exists():
        return {}
    return {
        item.relative_to(path).as_posix(): item.read_bytes() if item.is_file() else None
        for item in sorted(path.rglob("*"))
    }


class FakeTerminal:
    def __init__(self, *answers):
        self.answers = list(answers)
        self.questions = []

    def ask(self, question):
        self.questions.append(question)
        if not self.answers:
            raise AssertionError(f"Unexpected question: {question}")
        return self.answers.pop(0)

    def confirm(self, question, default=False):
        answer = self.ask(question).lower()
        return default if not answer else answer in {"y", "yes"}


class RedirectingHandler(http.server.SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/insecure-redirect":
            self.send_response(302)
            self.send_header("Location", "http://example.invalid/archive.zip")
            self.end_headers()
            return
        super().do_GET()

    def log_message(self, *arguments):
        pass


class InstallerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.class_directory = tempfile.TemporaryDirectory()
        root = Path(cls.class_directory.name)
        source = root / "source"
        source.mkdir()
        for name in SOURCE_ENTRIES:
            origin = REPOSITORY_ROOT / name
            if origin.is_dir():
                shutil.copytree(origin, source / name, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
            else:
                shutil.copy2(origin, source / name)
        add_template_skills(source)
        cls.served = root / "served"
        build_release(source, "1.0.0", cls.served / "v1")
        loop = source / "knowledge" / "loop.md"
        loop.write_text(loop.read_text(encoding="utf-8") + "\nRelease 1.0.1 marker.\n", encoding="utf-8")
        build_release(source, "1.0.1", cls.served / "v2")

        handler = lambda *arguments, **options: RedirectingHandler(
            *arguments, directory=str(cls.served), **options
        )
        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base_url = f"http://127.0.0.1:{cls.server.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.class_directory.cleanup()

    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary_directory.name)
        self.home = self.root / "home"
        self.project = self.root / "project"
        self.scratch = self.root / "scratch"
        for directory in (self.home, self.project, self.scratch):
            directory.mkdir()
        self.environment = {}
        self.output = []
        proxy_patch = mock.patch.dict(os.environ, NO_PROXY)
        proxy_patch.start()
        self.addCleanup(proxy_patch.stop)
        tempdir_patch = mock.patch.object(tempfile, "tempdir", str(self.scratch))
        tempdir_patch.start()
        self.addCleanup(tempdir_patch.stop)

    def tearDown(self):
        self.temporary_directory.cleanup()

    def installer(self, release="v1"):
        return load_installer(self.served / release / "install.py")

    def archive_url(self, release="v1"):
        version = "1.0.0" if release == "v1" else "1.0.1"
        return f"{self.base_url}/{release}/ai-quality-knowledge-{version}.zip"

    def run_installer(self, *argv, release="v1", terminal=None, installer=None, url=None):
        installer = installer or self.installer(release)
        arguments = installer.parse_arguments(
            [*argv, "--home", str(self.home), "--project", str(self.project), "--archive-url", url or self.archive_url(release)]
        )
        return installer.run(arguments, environment=self.environment, terminal=terminal, out=self.output.append)

    def check_passes(self, tools, scope="user", release="v1"):
        source = self.root / f"check-{release}"
        if not source.exists():
            installer = self.installer(release)
            data = (self.served / release / f"ai-quality-knowledge-{installer.VERSION}.zip").read_bytes()
            source = installer.extract_archive(data, source, installer.VERSION)
        else:
            source = next(source.iterdir())
        core = load_installer(source / "scripts" / "knowledge_adapters.py")
        return core.check_knowledge(
            source, tools, scope, home=self.home, project=self.project, environment=self.environment
        )

    def record(self, scope="user"):
        base = self.home if scope == "user" else self.project
        return json.loads((base / ".ai-quality-knowledge" / "install.json").read_text(encoding="utf-8"))

    def test_non_interactive_install_passes_check_and_records_choices(self):
        self.assertEqual(self.run_installer("--tool", "codex,claude", "--yes"), 0)
        self.assertEqual(self.check_passes(("codex", "claude")), [])
        self.assertEqual(
            self.record(), {"schema": 1, "scope": "user", "tools": ["codex", "claude"], "version": "1.0.0"}
        )
        self.assertTrue((self.home / ".claude" / "CLAUDE.md").is_file())
        self.assertIn("  ✓ Check passed", self.output)
        self.assertIn("Done. AI Quality Knowledge 1.0.0 is installed.", self.output)

    def test_output_is_grouped_into_numbered_steps(self):
        self.assertEqual(self.run_installer("--tool", "codex,claude", "--yes"), 0)
        steps = [line for line in self.output if line.startswith("[")]
        self.assertEqual(steps, ["[1/4] Download", "[2/4] Tools", "[3/4] Preview", "[4/4] Apply and check"])
        self.assertIn("  ✓ Checksum verified", self.output)
        self.assertIn("  Tools      codex, claude", self.output)
        sep = os.sep
        payload = next(line for line in self.output if f"~{sep}.ai-quality-knowledge{sep}" in line)
        self.assertRegex(payload, r"^  create  ~.\.ai-quality-knowledge.\s+\(\d+ files\)$")
        skills = [line for line in self.output if f"skills{sep} " in line]
        self.assertEqual(len(skills), 2)
        for line in skills:
            self.assertIn("files: example-skill, quality-review, second-skill)", line)
        self.assertIn(f"  create  ~{sep}.codex{sep}AGENTS.md", self.output)
        self.assertFalse(any(str(self.home) in line for line in self.output))
        total = next(line for line in self.output if line.endswith(" create") and "changes:" in line)
        count = int(total.split()[0])
        self.assertEqual(total, f"  {count} changes: {count} create")
        self.assertIn(f"  ✓ Applied {count} changes", self.output)
        self.assertIn("  ✓ Check passed", self.output)

    def test_update_preview_groups_changed_files(self):
        self.assertEqual(self.run_installer("--tool", "codex", "--yes"), 0)
        self.output.clear()
        self.assertEqual(self.run_installer("--tool", "codex", "--yes", release="v2"), 0)
        sep = os.sep
        payload = next(line for line in self.output if f"~{sep}.ai-quality-knowledge{sep}" in line)
        self.assertRegex(payload, r"^  update  ~.\.ai-quality-knowledge.\s+\(\d+ files?\)$")

    def test_mixed_actions_in_a_group_are_counted(self):
        installer = self.installer()
        Change = lambda action, path: types.SimpleNamespace(action=action, path=path)
        payload = self.home / ".ai-quality-knowledge"
        skills = self.home / ".agents" / "skills"
        changes = [
            Change("update", payload / "AGENTS.md"),
            Change("create", payload / "knowledge" / "loop.md"),
            Change("remove", payload / "knowledge" / "old.md"),
            Change("keep", skills / "example-skill" / "config.json"),
            Change("backup", self.home / ".claude" / "CLAUDE.md.bak"),
        ]
        rows = installer.preview_rows(changes, {payload: False, skills: True}, self.home)
        sep = os.sep
        self.assertEqual(rows, [
            ("backup", f"~{sep}.claude{sep}CLAUDE.md.bak", ""),
            ("change", f"~{sep}.ai-quality-knowledge{sep}", "(3 files; 1 create, 1 update, 1 remove)"),
            ("keep", f"~{sep}.agents{sep}skills{sep}", "(1 file: example-skill)"),
        ])

    def test_verbose_preview_lists_every_file(self):
        self.assertEqual(self.run_installer("--tool", "codex", "--dry-run", "--verbose"), 0)
        sep = os.sep
        loop = f"  create  ~{sep}.ai-quality-knowledge{sep}knowledge{sep}loop.md"
        self.assertIn(loop, self.output)
        self.assertFalse(any(line.endswith("files)") for line in self.output))

    def test_style_detection(self):
        installer = self.installer()

        class Stream:
            def __init__(self, tty, encoding="utf-8"):
                self.tty, self.encoding = tty, encoding

            def isatty(self):
                return self.tty

        style = installer.detect_style(Stream(True), {"TERM": "xterm"}, platform="linux")
        self.assertTrue(style.color)
        self.assertTrue(style.unicode)
        self.assertEqual(style.green("ok"), "\033[32mok\033[0m")
        self.assertFalse(installer.detect_style(Stream(True), {"NO_COLOR": ""}, platform="linux").color)
        self.assertFalse(installer.detect_style(Stream(True), {"TERM": "dumb"}, platform="linux").color)
        self.assertFalse(installer.detect_style(Stream(False), {}, platform="linux").color)
        plain = installer.detect_style(Stream(False, "cp1252"), {}, platform="linux")
        self.assertFalse(plain.unicode)
        self.assertEqual((plain.check, plain.rule_char), ("OK", "-"))
        self.assertEqual(plain.green("ok"), "ok")

    def test_ascii_style_output(self):
        installer = self.installer()
        arguments = installer.parse_arguments(
            ["--tool", "codex", "--yes", "--home", str(self.home), "--project", str(self.project),
             "--archive-url", self.archive_url()]
        )
        style = installer.Style(color=False, unicode=False)
        self.assertEqual(
            installer.run(arguments, environment={}, terminal=None, out=self.output.append, style=style), 0
        )
        self.assertIn("  OK Check passed", self.output)
        self.assertTrue(all(line.isascii() for line in self.output))

    def test_errors_go_to_stderr(self):
        installer = self.installer()

        def failing_fetch(url):
            raise installer.InstallError("boom")

        stdout, stderr = io.StringIO(), io.StringIO()
        with mock.patch.object(sys, "stdout", stdout), mock.patch.object(sys, "stderr", stderr):
            code = installer.main(
                ["--tool", "codex", "--yes", "--home", str(self.home)], environment={}, fetch=failing_fetch
            )
        self.assertEqual(code, 1)
        self.assertIn("Installation failed: boom", stderr.getvalue())
        self.assertNotIn("boom", stdout.getvalue())

    def test_uninstall_removes_everything_it_installed(self):
        self.assertEqual(self.run_installer("--tool", "codex,claude", "--hooks", "--yes"), 0)
        self.output.clear()
        self.assertEqual(self.run_installer("--uninstall", "--yes"), 0)
        steps = [line for line in self.output if line.startswith("[")]
        self.assertEqual(steps, ["[1/4] Download", "[2/4] Tools", "[3/4] Preview", "[4/4] Remove and check"])
        self.assertIn("  Tools      all", self.output)
        self.assertIn("  ✓ Nothing left to remove", self.output)
        self.assertIn("Done. AI Quality Knowledge was removed.", self.output)
        self.assertEqual({path for path, content in tree(self.home).items() if content is not None}, set())

    def test_uninstall_keeps_changed_files_and_names_backups(self):
        (self.home / ".codex").mkdir()
        (self.home / ".codex" / "AGENTS.md").write_text("my rules\n", encoding="utf-8")
        self.assertEqual(self.run_installer("--tool", "codex", "--yes"), 0)
        loop = self.home / ".ai-quality-knowledge" / "knowledge" / "loop.md"
        loop.write_text("edited\n", encoding="utf-8")
        self.output.clear()
        self.assertEqual(self.run_installer("--uninstall", "--yes"), 0)
        sep = os.sep
        self.assertIn(f"  Kept       ~{sep}.ai-quality-knowledge{sep}knowledge{sep}loop.md (you changed it)", self.output)
        self.assertIn(f"  Backup     ~{sep}.codex{sep}AGENTS.md.ai-quality-knowledge.bak", self.output)
        self.assertEqual((self.home / ".codex" / "AGENTS.md").read_text(encoding="utf-8"), "my rules\n")
        self.assertEqual(loop.read_text(encoding="utf-8"), "edited\n")

    def test_uninstall_dry_run_and_decline_write_nothing(self):
        self.assertEqual(self.run_installer("--tool", "codex", "--yes"), 0)
        before = tree(self.home)
        self.assertEqual(self.run_installer("--uninstall", "--dry-run"), 0)
        self.assertIn("  Dry run: nothing was removed.", self.output)
        self.assertEqual(self.run_installer("--uninstall", terminal=FakeTerminal("n")), 1)
        self.assertIn("  Cancelled: nothing was removed.", self.output)
        self.assertEqual(tree(self.home), before)

    def test_uninstall_with_nothing_installed(self):
        self.assertEqual(self.run_installer("--uninstall", "--yes"), 0)
        self.assertIn("  ✓ Nothing to uninstall.", self.output)
        self.assertEqual(tree(self.home), {})

    def test_uninstall_refuses_install_only_flags(self):
        installer = self.installer()
        for flag in ("--hooks", "--no-hooks", "--force", "--tool=codex"):
            with self.assertRaises(SystemExit), mock.patch("sys.stderr", io.StringIO()):
                installer.parse_arguments(["--uninstall", flag])

    def test_opt_in_hooks_are_installed_recorded_kept_and_removed(self):
        settings_file = self.home / ".claude" / "settings.json"

        self.assertEqual(self.run_installer("--tool", "claude", "--hooks", "--yes"), 0)
        self.assertEqual(self.record()["hooks"], True)
        self.assertIn("delivery_gate.py", settings_file.read_text(encoding="utf-8"))
        self.assertIn("  Hooks      on", self.output)

        self.assertEqual(self.run_installer("--yes", release="v2"), 0)
        self.assertEqual(self.record()["hooks"], True)
        self.assertIn("delivery_gate.py", settings_file.read_text(encoding="utf-8"))

        self.assertEqual(self.run_installer("--no-hooks", "--yes", release="v2"), 0)
        self.assertEqual(self.record()["hooks"], False)
        self.assertNotIn("delivery_gate.py", settings_file.read_text(encoding="utf-8"))
        self.assertFalse((self.home / ".ai-quality-knowledge" / "hooks").exists())

    def test_project_scope_install(self):
        self.assertEqual(self.run_installer("--scope", "project", "--tool", "claude", "--yes"), 0)
        self.assertEqual((self.project / "CLAUDE.md").read_text(encoding="utf-8").count("@AGENTS.md"), 1)
        self.assertEqual(self.record("project")["tools"], ["claude"])
        self.assertEqual(self.check_passes(("claude",), scope="project"), [])

    def test_dry_run_writes_nothing(self):
        self.assertEqual(self.run_installer("--tool", "codex", "--dry-run"), 0)
        self.assertEqual(tree(self.home), {})
        self.assertIn("  Dry run: nothing was written.", self.output)

    def test_without_terminal_or_yes_nothing_is_written(self):
        self.assertEqual(self.run_installer("--tool", "codex"), 1)
        self.assertEqual(tree(self.home), {})

    def test_without_terminal_tools_or_record_it_refuses(self):
        installer = self.installer()
        with self.assertRaises(installer.InstallError):
            self.run_installer("--yes", installer=installer)
        self.assertEqual(tree(self.home), {})

    def test_wizard_preselects_detected_tools(self):
        self.environment["CODEX_HOME"] = str(self.root / "codex")
        (self.root / "codex").mkdir()
        terminal = FakeTerminal("", "y")
        self.assertEqual(self.run_installer(terminal=terminal), 0)
        self.assertIn("[codex]", terminal.questions[0])
        self.assertEqual(self.record()["tools"], ["codex"])
        self.assertEqual(self.check_passes(("codex",)), [])

    def test_wizard_decline_writes_nothing(self):
        before = tree(self.home)
        self.assertEqual(self.run_installer(terminal=FakeTerminal("generic", "n")), 1)
        self.assertEqual(tree(self.home), before)
        self.assertIn("  Cancelled: nothing was written.", self.output)

    def test_wizard_asks_again_after_unknown_tool(self):
        terminal = FakeTerminal("cursor", "generic", "y")
        self.assertEqual(self.run_installer(terminal=terminal), 0)
        self.assertEqual(len(terminal.questions), 3)
        self.assertEqual(self.record()["tools"], ["generic"])

    def test_rerun_without_flags_updates_with_recorded_choices(self):
        self.assertEqual(self.run_installer("--tool", "pi", "--yes"), 0)
        self.assertEqual(self.run_installer("--yes", release="v2"), 0)
        self.assertEqual(self.record()["version"], "1.0.1")
        self.assertEqual(self.record()["tools"], ["pi"])
        self.assertIn("  Installed  1.0.0", self.output)
        installed_loop = self.home / ".ai-quality-knowledge" / "knowledge" / "loop.md"
        self.assertIn("Release 1.0.1 marker.", installed_loop.read_text(encoding="utf-8"))
        self.assertEqual(self.check_passes(("pi",), release="v2"), [])

    def test_wizard_offers_recorded_choices(self):
        self.assertEqual(self.run_installer("--tool", "devin", "--yes"), 0)
        terminal = FakeTerminal("", "y")
        self.assertEqual(self.run_installer(release="v2", terminal=terminal), 0)
        self.assertIn("devin", terminal.questions[0])
        self.assertEqual(self.record()["version"], "1.0.1")

    def test_rerun_of_same_version_is_current(self):
        self.assertEqual(self.run_installer("--tool", "codex", "--yes"), 0)
        before = tree(self.home)
        self.assertEqual(self.run_installer("--yes"), 0)
        self.assertIn("  ✓ Installed files are already current.", self.output)
        self.assertEqual(tree(self.home), before)

    def test_checksum_mismatch_writes_nothing(self):
        installer = self.installer()
        installer.ARCHIVE_SHA256 = "0" * 64
        with self.assertRaisesRegex(installer.InstallError, "checksum mismatch"):
            self.run_installer("--tool", "codex", "--yes", installer=installer)
        self.assertEqual(tree(self.home), {})

    def serve_archive(self, name, data):
        (self.served / name).write_bytes(data)
        self.addCleanup((self.served / name).unlink)
        return f"{self.base_url}/{name}"

    def test_path_traversal_archive_writes_nothing(self):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr("ai-quality-knowledge-1.0.0/AGENTS.md", "router")
            archive.writestr("ai-quality-knowledge-1.0.0/../../escaped.txt", "escaped")
        data = buffer.getvalue()
        installer = self.installer()
        installer.ARCHIVE_SHA256 = hashlib.sha256(data).hexdigest()
        url = self.serve_archive("traversal.zip", data)
        with self.assertRaisesRegex(installer.InstallError, "Unsafe path"):
            self.run_installer("--tool", "codex", "--yes", installer=installer, url=url)
        self.assertEqual(tree(self.home), {})
        self.assertEqual(tree(self.scratch), {})
        self.assertFalse((self.root / "escaped.txt").exists())

    def test_truncated_archive_writes_nothing(self):
        data = (self.served / "v1" / "ai-quality-knowledge-1.0.0.zip").read_bytes()
        data = data[: len(data) // 2]
        installer = self.installer()
        installer.ARCHIVE_SHA256 = hashlib.sha256(data).hexdigest()
        url = self.serve_archive("truncated.zip", data)
        with self.assertRaisesRegex(installer.InstallError, "not a valid zip"):
            self.run_installer("--tool", "codex", "--yes", installer=installer, url=url)
        self.assertEqual(tree(self.home), {})

    def test_temporary_directory_is_removed_on_success_failure_and_exception(self):
        self.assertEqual(self.run_installer("--tool", "codex", "--yes"), 0)
        self.assertEqual(tree(self.scratch), {})

        self.assertEqual(self.run_installer("--tool", "claude"), 1)
        self.assertEqual(tree(self.scratch), {})

        installer = self.installer()
        original_load_core = installer.load_core

        def broken_core(source_root):
            core = original_load_core(source_root)

            def explode(*arguments, **options):
                raise RuntimeError("simulated failure")

            core.apply_knowledge = explode
            return core

        installer.load_core = broken_core
        with self.assertRaisesRegex(RuntimeError, "simulated failure"):
            self.run_installer("--tool", "claude", "--yes", installer=installer)
        self.assertEqual(tree(self.scratch), {})

    def test_insecure_urls_and_redirects_are_refused(self):
        installer = self.installer()
        with self.assertRaises(installer.InstallError):
            installer.require_secure_url("http://example.com/archive.zip")
        installer.require_secure_url("https://example.com/archive.zip")
        installer.require_secure_url("http://127.0.0.1:8000/archive.zip")
        with self.assertRaisesRegex(installer.InstallError, "insecure URL"):
            installer.download(f"{self.base_url}/insecure-redirect")

    def test_unstamped_installer_refuses_to_run(self):
        installer = load_installer(REPOSITORY_ROOT / "install.py")
        with self.assertRaisesRegex(installer.InstallError, "not a release build"):
            self.run_installer("--tool", "codex", "--yes", installer=installer)

    def test_detects_tools_by_config_directory_or_command(self):
        installer = self.installer()
        data = (self.served / "v1" / "ai-quality-knowledge-1.0.0.zip").read_bytes()
        source = installer.extract_archive(data, self.root / "extracted", "1.0.0")
        core = installer.load_core(source)

        self.assertEqual(installer.detect_tools(core, self.home, {}), ())

        bin_directory = self.root / "bin"
        bin_directory.mkdir()
        for name in ("claude", "claude.bat"):
            command = bin_directory / name
            command.write_text("@echo off\n", encoding="utf-8")
            command.chmod(0o755)
        (self.home / ".pi" / "agent").mkdir(parents=True)
        environment = {"PATH": str(bin_directory)}
        self.assertEqual(installer.detect_tools(core, self.home, environment), ("claude", "pi"))


class InstallerProcessTests(unittest.TestCase):
    """Runs the stamped installer as a real process, as a user would."""

    @classmethod
    def setUpClass(cls):
        InstallerTests.setUpClass.__func__(cls)

    @classmethod
    def tearDownClass(cls):
        InstallerTests.tearDownClass.__func__(cls)

    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.home = Path(self.temporary_directory.name) / "home"
        self.home.mkdir()
        self.environment = {
            key: value for key, value in os.environ.items() if key not in TOOL_VARIABLES
        }
        self.environment.update(NO_PROXY, HOME=str(self.home), USERPROFILE=str(self.home), PATH="")
        if os.name == "nt":
            self.environment["PATH"] = os.environ.get("SYSTEMROOT", "") + "\\System32"

    def tearDown(self):
        self.temporary_directory.cleanup()

    def arguments(self):
        url = f"{self.base_url}/v1/ai-quality-knowledge-1.0.0.zip"
        return ["--tool", "all", "--yes", "--home", str(self.home), "--archive-url", url]

    def test_downloaded_file_run(self):
        result = subprocess.run(
            [sys.executable, str(self.served / "v1" / "install.py"), *self.arguments()],
            env=self.environment,
            capture_output=True,
            text=True,
            timeout=120,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("Check passed", result.stdout)
        for path in (".codex/AGENTS.md", ".claude/CLAUDE.md", ".pi/agent/AGENTS.md", ".ai-quality-knowledge/install.json"):
            self.assertTrue((self.home / path).is_file(), path)

    def test_piped_run(self):
        result = subprocess.run(
            [sys.executable, "-", *self.arguments()],
            input=(self.served / "v1" / "install.py").read_text(encoding="utf-8"),
            env=self.environment,
            capture_output=True,
            text=True,
            timeout=120,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("Check passed", result.stdout)


if __name__ == "__main__":
    unittest.main()
