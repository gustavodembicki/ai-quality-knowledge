#!/usr/bin/env python3
"""Install or update AI Quality Knowledge from a release, without git.

macOS and Linux:
    curl -fsSL https://github.com/gustavodembicki/ai-quality-knowledge/releases/latest/download/install.py | python3 -

Windows (PowerShell):
    irm https://github.com/gustavodembicki/ai-quality-knowledge/releases/latest/download/install.py -OutFile install.py; py install.py

The release build stamps VERSION and ARCHIVE_SHA256 below. The installer downloads that
release's archive, verifies its SHA-256, shows a preview, asks for confirmation, applies
it with the pack's own scripts, checks the result, and records the choices so that running
it again updates with the same choices.
"""

import argparse
import hashlib
import http.client
import importlib.util
import io
import ipaddress
import json
import os
import shutil
import ssl
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from collections import Counter
from pathlib import Path, PurePosixPath

MINIMUM_PYTHON = (3, 10)
REPOSITORY = "gustavodembicki/ai-quality-knowledge"
PACKAGE_NAME = "ai-quality-knowledge"
VERSION = None  # Stamped by scripts/release.py.
ARCHIVE_SHA256 = None  # Stamped by scripts/release.py.
RECORD_NAME = "install.json"
RECORD_SCHEMA = 1
MAX_ARCHIVE_BYTES = 50 * 1024 * 1024
TOOL_EXECUTABLES = {
    "codex": "codex",
    "claude": "claude",
    "devin": "devin",
    "pi": "pi",
    "gemini": "gemini",
    "opencode": "opencode",
}
LOOPBACK_HOSTS = {"localhost"}
STEPS = ("Download", "Tools", "Preview", "Apply and check")
UNINSTALL_STEPS = ("Download", "Tools", "Preview", "Remove and check")
ACTION_ORDER = ("create", "update", "remove", "backup", "keep")
LABEL_WIDTH = 10


class InstallError(RuntimeError):
    pass


class Style:
    """Plain text by default; color and Unicode symbols only where the output can show them."""

    CODES = {"bold": "1", "dim": "2", "red": "31", "green": "32", "yellow": "33"}

    def __init__(self, color=False, unicode=True):
        self.color = color
        self.unicode = unicode
        self.check = "\u2713" if unicode else "OK"
        self.cross = "\u2717" if unicode else "X"
        self.rule_char = "\u2500" if unicode else "-"

    def paint(self, name, text):
        return f"\033[{self.CODES[name]}m{text}\033[0m" if self.color else text

    def __getattr__(self, name):
        if name in Style.CODES:
            return lambda text: self.paint(name, text)
        raise AttributeError(name)


def enable_windows_ansi():
    """Turn on ANSI escape handling in the Windows console; False when it cannot."""
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32
        handle = kernel32.GetStdHandle(-11)
        mode = ctypes.c_uint32()
        if not kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            return False
        return bool(kernel32.SetConsoleMode(handle, mode.value | 0x0004))
    except (AttributeError, OSError, ImportError):
        return False


def detect_style(stream, environment, platform=None):
    platform = sys.platform if platform is None else platform
    encoding = getattr(stream, "encoding", None) or "ascii"
    try:
        "\u2713\u2717\u2500".encode(encoding)
        unicode = True
    except (UnicodeEncodeError, LookupError):
        unicode = False
    isatty = getattr(stream, "isatty", None)
    color = (
        bool(isatty and isatty())
        and "NO_COLOR" not in environment
        and environment.get("TERM") != "dumb"
    )
    if color and platform == "win32":
        color = enable_windows_ansi()
    return Style(color=color, unicode=unicode)


class Report:
    """Formats the installer's output as numbered steps with aligned fields."""

    def __init__(self, out, style, steps=STEPS):
        self.out = out
        self.style = style
        self.steps = steps

    def header(self, title):
        self.out(self.style.bold(title))
        self.out(self.style.dim(self.style.rule_char * 42))

    def step(self, name):
        self.out("")
        self.out(self.style.bold(f"[{self.steps.index(name) + 1}/{len(self.steps)}] {name}"))

    def field(self, label, value):
        self.out(f"  {self.style.dim(label.ljust(LABEL_WIDTH))} {value}")

    def line(self, text):
        self.out(f"  {text}")

    def ok(self, text):
        self.out(f"  {self.style.green(self.style.check)} {text}")

    def fail(self, text):
        self.out(f"  {self.style.red(self.style.cross)} {self.style.red(text)}")

    def prompt(self, text):
        return f"  {text}"


def display_path(path, home, directory=False):
    path = Path(path)
    try:
        relative = path.relative_to(home)
    except ValueError:
        text = str(path)
    else:
        text = str(Path("~", relative)) if relative.parts else "~"
    return text + os.sep if directory else text


def count_actions(actions):
    counts = Counter(actions)
    order = [action for action in ACTION_ORDER if counts[action]]
    order += sorted(action for action in counts if action not in ACTION_ORDER)
    return ", ".join(f"{counts[action]} {action}" for action in order)


def preview_rows(changes, groups, home):
    """Return (action, path, detail) rows: changes under a group root collapse into one row.

    Files outside every group come first, then one row per group, each in the order applied.

    groups maps a directory to True when its first-level subdirectories should be named
    (skill roots), otherwise False.
    """
    order = []
    collected = {}
    for change in changes:
        path = Path(change.path)
        root = next((group for group in groups if group in path.parents), None)
        key = (root, None) if root is not None else (None, len(order))
        if key not in collected:
            collected[key] = []
            order.append(key)
        collected[key].append(change)

    rows = []
    for key in sorted(order, key=lambda key: key[0] is not None):
        items = collected[key]
        root = key[0]
        if root is None:
            rows.extend((change.action, display_path(change.path, home), "") for change in items)
            continue
        actions = [change.action for change in items]
        files = len(items)
        details = [f"{files} file" + ("" if files == 1 else "s")]
        if groups[root]:
            names = sorted(
                {Path(change.path).relative_to(root).parts[0] for change in items
                 if len(Path(change.path).relative_to(root).parts) > 1}
            )
            if names:
                details[0] += ": " + ", ".join(names)
        if len(set(actions)) == 1:
            action = actions[0]
        else:
            action = "change"
            details.append(count_actions(actions))
        rows.append((action, display_path(root, home, directory=True), "(" + "; ".join(details) + ")"))
    return rows


def show_preview(report, changes, groups, home, verbose):
    rows = (
        [(change.action, display_path(change.path, home), "") for change in changes]
        if verbose
        else preview_rows(changes, groups, home)
    )
    action_width = max(len(row[0]) for row in rows)
    path_width = max((len(row[1]) for row in rows if row[2]), default=0)
    paint = {"create": report.style.green, "update": report.style.yellow, "remove": report.style.red}
    for action, path, detail in rows:
        colored = paint.get(action, report.style.dim)(action.ljust(action_width))
        text = f"{colored}  {path.ljust(path_width)}  {report.style.dim(detail)}" if detail else f"{colored}  {path}"
        report.line(text.rstrip())
    total = len(changes)
    report.line(f"{total} change{'' if total == 1 else 's'}: {count_actions(c.action for c in changes)}")


def archive_url(version):
    return (
        f"https://github.com/{REPOSITORY}/releases/download/v{version}/"
        f"{PACKAGE_NAME}-{version}.zip"
    )


def is_loopback(host):
    if host in LOOPBACK_HOSTS:
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def require_secure_url(url):
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme == "https" or (parsed.scheme == "http" and is_loopback(parsed.hostname or "")):
        return
    raise InstallError(f"Refusing to download over an insecure URL: {url}")


class SecureRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, new_url):
        require_secure_url(new_url)
        return super().redirect_request(request, fp, code, message, headers, new_url)


def download(url):
    require_secure_url(url)
    opener = urllib.request.build_opener(SecureRedirectHandler())
    request = urllib.request.Request(url, headers={"User-Agent": f"{PACKAGE_NAME}-installer"})
    try:
        with opener.open(request, timeout=60) as response:
            data = response.read(MAX_ARCHIVE_BYTES + 1)
    except urllib.error.URLError as error:
        reason = getattr(error, "reason", error)
        if isinstance(reason, ssl.SSLCertVerificationError):
            raise InstallError(
                f"TLS certificate verification failed for {url}. On macOS with Python from "
                "python.org, run 'Install Certificates.command' from the Python folder in "
                "Applications. Behind a corporate proxy, set SSL_CERT_FILE to your CA bundle."
            ) from error
        raise InstallError(f"Download failed for {url}: {reason}") from error
    except (http.client.HTTPException, OSError) as error:
        raise InstallError(f"Download failed for {url}: {error}") from error
    if len(data) > MAX_ARCHIVE_BYTES:
        raise InstallError(f"Download exceeds {MAX_ARCHIVE_BYTES} bytes: {url}")
    return data


def verify_archive(data, expected_sha256):
    actual = hashlib.sha256(data).hexdigest()
    if actual != expected_sha256:
        raise InstallError(
            f"Archive checksum mismatch: expected {expected_sha256}, got {actual}. Nothing was installed."
        )


def extract_archive(data, destination, version):
    """Extract into destination, refusing any entry outside the expected top-level folder."""
    destination = Path(destination).resolve()
    prefix = f"{PACKAGE_NAME}-{version}"
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as error:
        raise InstallError(f"Archive is not a valid zip file: {error}") from error
    with archive:
        members = archive.infolist()
        for member in members:
            name = PurePosixPath(member.filename)
            if (
                name.is_absolute()
                or ".." in name.parts
                or "\\" in member.filename
                or ":" in member.filename
                or not name.parts
                or name.parts[0] != prefix
            ):
                raise InstallError(f"Unsafe path in archive: {member.filename}")
            mode = member.external_attr >> 16
            if mode & 0o170000 == 0o120000:
                raise InstallError(f"Symbolic link in archive: {member.filename}")
            target = (destination / Path(*name.parts)).resolve()
            if destination not in target.parents:
                raise InstallError(f"Unsafe path in archive: {member.filename}")
        try:
            for member in members:
                target = destination / Path(*PurePosixPath(member.filename).parts)
                if member.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(archive.read(member))
        except (zipfile.BadZipFile, zipfile.LargeZipFile, EOFError) as error:
            raise InstallError(f"Archive is corrupted: {error}") from error
    source_root = destination / prefix
    if not (source_root / "scripts" / "knowledge_adapters.py").is_file():
        raise InstallError("Archive does not contain the knowledge pack scripts")
    return source_root


def load_core(source_root):
    path = Path(source_root) / "scripts" / "knowledge_adapters.py"
    spec = importlib.util.spec_from_file_location(f"{PACKAGE_NAME.replace('-', '_')}_core", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def detect_tools(core, home, environment):
    """A tool counts as present when its config directory exists or its command is on PATH."""
    search_path = environment.get("PATH")

    def on_path(tool):
        return bool(search_path) and shutil.which(TOOL_EXECUTABLES[tool], path=search_path) is not None

    return tuple(
        tool
        for tool in core.TOOLS
        if core.user_config_directory(tool, home, environment).exists() or on_path(tool)
    )


def payload_directory(core, scope, home, project, environment):
    return core.resolve_targets(
        ("generic",), scope, home=home, project=project, environment=environment
    )[0].payload_directory


def read_record(path):
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise InstallError(f"Unreadable installation record {path}: {error}") from error
    if not isinstance(record, dict) or not isinstance(record.get("tools"), list) or not record["tools"]:
        raise InstallError(f"Invalid installation record: {path}")
    return record


def record_content(version, tools, scope, hooks=None):
    record = {"schema": RECORD_SCHEMA, "version": version, "tools": list(tools), "scope": scope}
    if hooks is not None:
        record["hooks"] = hooks
    return json.dumps(record, indent=2, sort_keys=True) + "\n"


def expand_tools(core, values):
    tools = []
    for value in values:
        for item in value.split(","):
            item = item.strip().lower()
            if not item:
                continue
            tools.extend(core.TOOLS if item == "all" else (item,))
    return core.normalize_tools(tools)


class Terminal:
    """Questions go to the controlling terminal, because under 'curl | python3 -' stdin is the script."""

    def __init__(self, reader, writer):
        self.reader = reader
        self.writer = writer

    def ask(self, question):
        self.writer.write(question)
        self.writer.flush()
        answer = self.reader.readline()
        if not answer:
            raise InstallError("No answer from the terminal")
        return answer.strip()

    def confirm(self, question, default=False):
        suffix = " [Y/n] " if default else " [y/N] "
        answer = self.ask(question + suffix).lower()
        if not answer:
            return default
        return answer in {"y", "yes", "s", "sim"}


def open_terminal():
    if sys.stdin is not None and sys.stdin.isatty():
        return Terminal(sys.stdin, sys.stdout)
    try:
        reader = open("/dev/tty", encoding="utf-8")
    except OSError:
        return None
    try:
        writer = open("/dev/tty", "w", encoding="utf-8")
    except OSError:
        reader.close()
        return None
    return Terminal(reader, writer)


def choose_with_wizard(core, terminal, detected, record, report):
    if record is not None:
        previous = ", ".join(record["tools"])
        question = report.prompt(f"Use the previous choices ({previous}; {record['scope']} scope)?")
        if terminal.confirm(question, default=True):
            return tuple(record["tools"])
    report.field("Supported", ", ".join(core.SELECTABLE_TOOLS))
    report.field("Detected", ", ".join(detected) if detected else "none")
    default = detected or ("generic",)
    while True:
        answer = terminal.ask(
            report.prompt(f"Tools to configure, comma-separated, or 'all' [{','.join(default)}]: ")
        )
        try:
            return expand_tools(core, [answer]) if answer else tuple(default)
        except core.MigrationError as error:
            report.fail(str(error))


def parse_arguments(argv=None):
    parser = argparse.ArgumentParser(
        description="Install or update AI Quality Knowledge from a release, without git."
    )
    parser.add_argument(
        "--tool",
        action="append",
        default=[],
        metavar="TOOL",
        help="all, generic, codex, claude, devin, pi, gemini or opencode; may be repeated or comma-separated "
        "(default: the previous choices, otherwise ask).",
    )
    parser.add_argument("--scope", choices=("user", "project"), default="user")
    parser.add_argument("--project", type=Path, default=None, help="Project directory (default: current).")
    parser.add_argument("--yes", action="store_true", help="Apply without asking for confirmation.")
    parser.add_argument("--dry-run", action="store_true", help="Show the preview and write nothing.")
    parser.add_argument(
        "--verbose", action="store_true", help="List every file in the preview instead of grouping by directory."
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Adopt an existing unmanaged payload or skill directory without deleting its files.",
    )
    hooks = parser.add_mutually_exclusive_group()
    hooks.add_argument(
        "--hooks",
        dest="hooks",
        action="store_const",
        const=True,
        default=None,
        help="Claude Code only, opt-in: also install the delivery-evidence and BigQuery-guard hooks "
        "(default: the previous choice, otherwise off).",
    )
    hooks.add_argument("--no-hooks", dest="hooks", action="store_const", const=False, help="Remove the opt-in hooks.")
    parser.add_argument(
        "--uninstall",
        action="store_true",
        help="Remove what was installed for every tool: managed blocks, unchanged files, and the opt-in hooks. "
        "Files you changed and backups are kept.",
    )
    parser.add_argument("--archive-url", default=None, help=argparse.SUPPRESS)
    parser.add_argument("--home", type=Path, default=None, help=argparse.SUPPRESS)
    arguments = parser.parse_args(argv)
    if arguments.uninstall and (arguments.hooks is not None or arguments.force or arguments.tool):
        parser.error(
            "--uninstall removes every tool's installation (the payload is shared) and cannot be combined "
            "with --tool, --hooks, --no-hooks, or --force"
        )
    return arguments


def run(arguments, *, environment, terminal, out, fetch=download, style=None):
    if VERSION is None or ARCHIVE_SHA256 is None:
        raise InstallError(
            "This installer is not a release build. Use "
            f"https://github.com/{REPOSITORY}/releases/latest/download/install.py"
        )
    report = Report(out, style or Style(), UNINSTALL_STEPS if arguments.uninstall else STEPS)
    home = (arguments.home or Path.home()).expanduser().absolute()
    project = (arguments.project or Path.cwd()).expanduser().absolute()
    url = arguments.archive_url or archive_url(VERSION)

    report.header(f"AI Quality Knowledge {VERSION}")
    report.step("Download")
    report.field("Source", url)
    data = fetch(url)
    verify_archive(data, ARCHIVE_SHA256)
    report.ok("Checksum verified")

    with tempfile.TemporaryDirectory(prefix=f"{PACKAGE_NAME}-") as temporary:
        source_root = extract_archive(data, temporary, VERSION)
        core = load_core(source_root)
        if arguments.uninstall:
            return run_uninstall(core, arguments, report, terminal, home, project, environment)
        payload = payload_directory(core, arguments.scope, home, project, environment)
        record_path = payload / RECORD_NAME
        record = read_record(record_path)
        if record is not None and record.get("scope") != arguments.scope:
            record = None

        report.step("Tools")
        if record is not None:
            report.field("Installed", record.get("version", "unknown"))
        if arguments.tool:
            tools = expand_tools(core, arguments.tool)
        elif terminal is not None and not arguments.yes:
            detected = detect_tools(core, home, environment)
            tools = choose_with_wizard(core, terminal, detected, record, report)
        elif record is not None:
            tools = expand_tools(core, record["tools"])
        else:
            raise InstallError("No terminal to ask in: pass --tool (for example --tool claude) and --yes")

        hooks = arguments.hooks
        if hooks is None and record is not None and isinstance(record.get("hooks"), bool):
            hooks = record["hooks"]

        report.field("Tools", ", ".join(tools))
        report.field("Scope", arguments.scope)
        if hooks is not None:
            report.field("Hooks", "on" if hooks else "off")
        if arguments.scope == "project":
            report.field("Project", str(project))

        options = dict(home=home, project=project, environment=environment)
        hook_options = {} if hooks is None else {"hooks": hooks}
        changes = core.apply_knowledge(
            source_root, tools, arguments.scope, dry_run=True, force=arguments.force, **options, **hook_options
        )
        report.step("Preview")
        if changes:
            groups = {payload: False}
            for root in core.resolve_skill_roots(tools, arguments.scope, home=home, project=project):
                groups[root] = True
            show_preview(report, changes, groups, home, arguments.verbose)
        else:
            report.ok("Installed files are already current.")

        if arguments.dry_run:
            report.line(report.style.yellow("Dry run: nothing was written."))
            return 0
        if changes and not arguments.yes:
            if terminal is None:
                report.fail("Nothing was written: no terminal to confirm in. Rerun with --yes to apply.")
                return 1
            if not terminal.confirm(report.prompt("Apply these changes?")):
                report.line(report.style.yellow("Cancelled: nothing was written."))
                return 1

        report.step("Apply and check")
        if changes:
            applied = core.apply_knowledge(
                source_root, tools, arguments.scope, dry_run=False, force=arguments.force, **options, **hook_options
            )
            report.ok(f"Applied {len(applied)} change{'' if len(applied) == 1 else 's'}")

        errors = core.check_knowledge(
            source_root, tools, arguments.scope, **options, **({"hooks": True} if hooks else {})
        )
        if errors:
            report.fail("Check failed")
            for error in errors:
                report.line(f"  - {error}")
            return 1
        core.atomic_write(record_path, record_content(VERSION, tools, arguments.scope, hooks))
        report.ok("Check passed")
        out("")
        out(report.style.bold(f"Done. AI Quality Knowledge {VERSION} is installed."))
        out("Next: restart your agent CLI (or reload its context) to load it.")
        return 0


def run_uninstall(core, arguments, report, terminal, home, project, environment):
    report.step("Tools")
    tools = core.SELECTABLE_TOOLS
    report.field("Tools", "all")
    report.field("Scope", arguments.scope)
    if arguments.scope == "project":
        report.field("Project", str(project))
    options = dict(home=home, project=project, environment=environment)

    changes = core.remove_knowledge(tools, arguments.scope, dry_run=True, **options)
    report.step("Preview")
    if not changes:
        report.ok("Nothing to uninstall.")
        return 0
    groups = {payload_directory(core, arguments.scope, home, project, environment): False}
    for root in core.resolve_skill_roots(tools, arguments.scope, home=home, project=project):
        groups[root] = True
    show_preview(report, changes, groups, home, arguments.verbose)
    if arguments.dry_run:
        report.line(report.style.yellow("Dry run: nothing was removed."))
        return 0
    if any(change.action != "keep" for change in changes) and not arguments.yes:
        if terminal is None:
            report.fail("Nothing was removed: no terminal to confirm in. Rerun with --yes to remove.")
            return 1
        if not terminal.confirm(report.prompt("Remove these files?")):
            report.line(report.style.yellow("Cancelled: nothing was removed."))
            return 1

    report.step("Remove and check")
    applied = [
        change for change in core.remove_knowledge(tools, arguments.scope, **options) if change.action != "keep"
    ]
    report.ok(f"Applied {len(applied)} change{'' if len(applied) == 1 else 's'}")
    leftovers = core.uninstall_leftovers(tools, arguments.scope, **options)
    if leftovers:
        report.fail("Check failed")
        for leftover in leftovers:
            report.line(f"  - {leftover}")
        return 1
    report.ok("Nothing left to remove")
    for change in changes:
        if change.action == "keep":
            report.field("Kept", f"{display_path(change.path, home)} (you changed it)")
    for backup in core.installation_backups(tools, arguments.scope, **options):
        report.field("Backup", display_path(backup, home))
    report.out("")
    report.out(report.style.bold("Done. AI Quality Knowledge was removed."))
    report.out("Next: restart your agent CLI (or reload its context) to unload it.")
    return 0


def main(argv=None, *, environment=None, terminal=None, fetch=download):
    if sys.version_info < MINIMUM_PYTHON:
        print(f"Python {'.'.join(map(str, MINIMUM_PYTHON))} or newer is required.", file=sys.stderr)
        return 1
    arguments = parse_arguments(argv)
    environment = os.environ if environment is None else environment
    if terminal is None and not arguments.yes:
        terminal = open_terminal()
    style = detect_style(sys.stdout, environment)
    error_style = detect_style(sys.stderr, environment)

    def out(message):
        print(message, flush=True)

    def failed(error):
        print(error_style.red(f"Installation failed: {error}"), file=sys.stderr)

    try:
        return run(arguments, environment=environment, terminal=terminal, out=out, fetch=fetch, style=style)
    except InstallError as error:
        failed(error)
        return 1
    except Exception as error:
        name = type(error).__name__
        if name == "MigrationError" or isinstance(error, (OSError, UnicodeError)):
            failed(error)
            print(
                "Some files from the preview may already be written. Fix the cause and rerun: "
                "reapplying replaces only managed content.",
                file=sys.stderr,
            )
            return 1
        raise


if __name__ == "__main__":
    raise SystemExit(main())
