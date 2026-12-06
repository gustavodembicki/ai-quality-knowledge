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


class InstallError(RuntimeError):
    pass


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


def choose_with_wizard(core, terminal, detected, record, out):
    if record is not None:
        previous = ", ".join(record["tools"])
        if terminal.confirm(f"Use the previous choices ({previous}; {record['scope']} scope)?", default=True):
            return tuple(record["tools"])
    out(f"Supported tools: {', '.join(core.SELECTABLE_TOOLS)}")
    out(f"Detected on this computer: {', '.join(detected) if detected else 'none'}")
    default = detected or ("generic",)
    while True:
        answer = terminal.ask(
            f"Tools to configure, comma-separated, or 'all' [{','.join(default)}]: "
        )
        try:
            return expand_tools(core, [answer]) if answer else tuple(default)
        except core.MigrationError as error:
            out(str(error))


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
    parser.add_argument("--archive-url", default=None, help=argparse.SUPPRESS)
    parser.add_argument("--home", type=Path, default=None, help=argparse.SUPPRESS)
    return parser.parse_args(argv)


def run(arguments, *, environment, terminal, out, fetch=download):
    if VERSION is None or ARCHIVE_SHA256 is None:
        raise InstallError(
            "This installer is not a release build. Use "
            f"https://github.com/{REPOSITORY}/releases/latest/download/install.py"
        )
    home = (arguments.home or Path.home()).expanduser().absolute()
    project = (arguments.project or Path.cwd()).expanduser().absolute()
    url = arguments.archive_url or archive_url(VERSION)

    out(f"AI Quality Knowledge {VERSION}")
    out(f"Source: {url}")
    data = fetch(url)
    verify_archive(data, ARCHIVE_SHA256)

    with tempfile.TemporaryDirectory(prefix=f"{PACKAGE_NAME}-") as temporary:
        source_root = extract_archive(data, temporary, VERSION)
        core = load_core(source_root)
        payload = payload_directory(core, arguments.scope, home, project, environment)
        record_path = payload / RECORD_NAME
        record = read_record(record_path)
        if record is not None and record.get("scope") != arguments.scope:
            record = None

        if arguments.tool:
            tools = expand_tools(core, arguments.tool)
        elif terminal is not None and not arguments.yes:
            detected = detect_tools(core, home, environment)
            tools = choose_with_wizard(core, terminal, detected, record, out)
        elif record is not None:
            tools = expand_tools(core, record["tools"])
        else:
            raise InstallError("No terminal to ask in: pass --tool (for example --tool claude) and --yes")

        hooks = arguments.hooks
        if hooks is None and record is not None and isinstance(record.get("hooks"), bool):
            hooks = record["hooks"]

        if record is not None:
            out(f"Installed version: {record.get('version', 'unknown')}")
        out(f"Tools: {', '.join(tools)}; scope: {arguments.scope}")
        if hooks is not None:
            out(f"Hooks: {'on' if hooks else 'off'}")
        if arguments.scope == "project":
            out(f"Project: {project}")

        options = dict(home=home, project=project, environment=environment)
        hook_options = {} if hooks is None else {"hooks": hooks}
        changes = core.apply_knowledge(
            source_root, tools, arguments.scope, dry_run=True, force=arguments.force, **options, **hook_options
        )
        if changes:
            out("Preview:")
            for change in changes:
                out(f"  {change.action}: {change.path}")
        else:
            out("Installed files are already current.")

        if arguments.dry_run:
            out("Dry run: nothing was written.")
            return 0
        if changes:
            if not arguments.yes:
                if terminal is None:
                    out("Nothing was written: no terminal to confirm in. Rerun with --yes to apply.")
                    return 1
                if not terminal.confirm("Apply these changes?"):
                    out("Cancelled: nothing was written.")
                    return 1
            applied = core.apply_knowledge(
                source_root, tools, arguments.scope, dry_run=False, force=arguments.force, **options, **hook_options
            )
            out(f"Applied {len(applied)} changes.")

        errors = core.check_knowledge(
            source_root, tools, arguments.scope, **options, **({"hooks": True} if hooks else {})
        )
        if errors:
            out("Check failed:")
            for error in errors:
                out(f"  - {error}")
            return 1
        core.atomic_write(record_path, record_content(VERSION, tools, arguments.scope, hooks))
        out(f"Check passed. AI Quality Knowledge {VERSION} is installed.")
        out("Restart your agent CLI (or reload its context) to load it.")
        return 0


def main(argv=None, *, environment=None, terminal=None, fetch=download):
    if sys.version_info < MINIMUM_PYTHON:
        print(f"Python {'.'.join(map(str, MINIMUM_PYTHON))} or newer is required.", file=sys.stderr)
        return 1
    arguments = parse_arguments(argv)
    environment = os.environ if environment is None else environment
    if terminal is None and not arguments.yes:
        terminal = open_terminal()

    def out(message):
        print(message, flush=True)

    try:
        return run(arguments, environment=environment, terminal=terminal, out=out, fetch=fetch)
    except InstallError as error:
        print(f"Installation failed: {error}", file=sys.stderr)
        return 1
    except Exception as error:
        name = type(error).__name__
        if name == "MigrationError" or isinstance(error, (OSError, UnicodeError)):
            print(f"Installation failed: {error}", file=sys.stderr)
            print(
                "Some files from the preview may already be written. Fix the cause and rerun: "
                "reapplying replaces only managed content.",
                file=sys.stderr,
            )
            return 1
        raise


if __name__ == "__main__":
    raise SystemExit(main())
