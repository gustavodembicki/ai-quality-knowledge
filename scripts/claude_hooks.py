"""Opt-in Claude Code hooks: copy the hook scripts into the payload and register them.

Hooks are never installed by default. ``enable=True`` writes ``hooks/*.py`` into the
payload and adds one managed entry per hook to Claude Code's ``settings.json`` (user or
project scope), keeping every other setting and hook. ``enable=False`` removes the
managed entries and scripts. Managed entries are recognized by the payload path in
their command, so reapplying replaces them instead of duplicating them.
"""

import json
import os
import shutil
from dataclasses import dataclass
from pathlib import Path

HOOKS_DIRECTORY = "hooks"
MANAGED_MARKER = "ai-quality-knowledge/hooks/"
BACKUP_SUFFIX = ".ai-quality-knowledge.bak"


class HookError(RuntimeError):
    pass


@dataclass(frozen=True)
class Hook:
    script: str
    event: str
    matcher: str | None = None


HOOKS = (
    Hook("delivery_gate.py", "Stop"),
    Hook("bigquery_guard.py", "PreToolUse", "Bash"),
)


def read_hook_scripts(source_root):
    directory = Path(source_root) / HOOKS_DIRECTORY
    scripts = {}
    for hook in HOOKS:
        path = directory / hook.script
        if not path.is_file():
            raise HookError(f"Missing hook script: {path}")
        scripts[hook.script] = path.read_text(encoding="utf-8")
    return scripts


def settings_path(scope, home, project):
    base = Path(home) if scope == "user" else Path(project)
    return base / ".claude" / "settings.json"


def interpreter():
    return "py -3" if os.name == "nt" else "python3"


def hook_command(hook, scope, payload_directory):
    if scope == "project":
        location = f'"$CLAUDE_PROJECT_DIR/.ai-quality-knowledge/{HOOKS_DIRECTORY}/{hook.script}"'
    else:
        location = f'"{(Path(payload_directory) / HOOKS_DIRECTORY / hook.script).as_posix()}"'
    return f"{interpreter()} {location}"


def is_managed(group):
    return any(MANAGED_MARKER in str(entry.get("command", "")) for entry in group.get("hooks", []))


def read_settings(path):
    if not path.is_file():
        return {}
    try:
        settings = json.loads(path.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise HookError(f"Cannot read {path}: {error}. Fix it, then rerun.") from error
    if not isinstance(settings, dict) or not isinstance(settings.get("hooks", {}), dict):
        raise HookError(f"Unexpected structure in {path}: expected an object with a 'hooks' object")
    return settings


def merged_settings(settings, scope, payload_directory, enable):
    merged = json.loads(json.dumps(settings))
    hooks = merged.setdefault("hooks", {})
    for event in {hook.event for hook in HOOKS}:
        groups = [group for group in hooks.get(event, []) if not is_managed(group)]
        if enable:
            for hook in HOOKS:
                if hook.event != event:
                    continue
                group = {"hooks": [{"type": "command", "command": hook_command(hook, scope, payload_directory)}]}
                if hook.matcher:
                    group = {"matcher": hook.matcher, **group}
                groups.append(group)
        if groups:
            hooks[event] = groups
        else:
            hooks.pop(event, None)
    if not hooks:
        merged.pop("hooks")
    return merged


def write_json(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.write_text(json.dumps(content, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def apply_hooks(source_root, scope, *, home, project, payload_directory, enable, dry_run, change):
    """Install (enable=True) or remove (enable=False) the hooks. ``change(action, path)`` records changes."""
    path = settings_path(scope, home, project)
    settings = read_settings(path)
    merged = merged_settings(settings, scope, payload_directory, enable)
    directory = Path(payload_directory) / HOOKS_DIRECTORY
    if enable:
        for name, content in read_hook_scripts(source_root).items():
            target = directory / name
            if not target.is_file() or target.read_text(encoding="utf-8") != content:
                change("create" if not target.exists() else "update", target)
                if not dry_run:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_text(content, encoding="utf-8")
    else:
        for hook in HOOKS:
            target = directory / hook.script
            if target.is_file():
                change("remove", target)
                if not dry_run:
                    target.unlink()
        if directory.is_dir() and not dry_run and not any(directory.iterdir()):
            directory.rmdir()
    if merged != settings and not (not path.exists() and not enable):
        backup = path.with_name(path.name + BACKUP_SUFFIX)
        if path.is_file() and not backup.exists():
            change("backup", backup)
            if not dry_run:
                shutil.copy2(path, backup)
        change("create" if not path.exists() else "update", path)
        if not dry_run:
            write_json(path, merged)


def remove_hooks(scope, *, home, project, payload_directory, dry_run, change):
    """Uninstall: remove the managed entries and scripts, and a settings file the hooks created.

    A settings file left empty is removed only when no backup exists, which means the
    install created it; otherwise the emptied file is kept.
    """
    path = settings_path(scope, home, project)
    directory = Path(payload_directory) / HOOKS_DIRECTORY
    managed_text = path.is_file() and MANAGED_MARKER in path.read_text(encoding="utf-8", errors="replace")
    if not managed_text and not directory.is_dir():
        return
    settings = read_settings(path)
    merged = merged_settings(settings, scope, payload_directory, False)
    for hook in HOOKS:
        target = directory / hook.script
        if target.is_file():
            change("remove", target)
            if not dry_run:
                target.unlink()
    if directory.is_dir() and not dry_run and not any(directory.iterdir()):
        directory.rmdir()
    if merged == settings:
        return
    backup = path.with_name(path.name + BACKUP_SUFFIX)
    if not merged and not backup.exists():
        change("remove", path)
        if not dry_run:
            path.unlink()
        return
    change("update", path)
    if not dry_run:
        write_json(path, merged)


def check_hooks(source_root, scope, *, home, project, payload_directory):
    errors = []
    path = settings_path(scope, home, project)
    try:
        settings = read_settings(path)
    except HookError as error:
        return [str(error)]
    if merged_settings(settings, scope, payload_directory, True) != settings:
        errors.append(f"Hooks not registered or drifted: {path}")
    for name, content in read_hook_scripts(source_root).items():
        target = Path(payload_directory) / HOOKS_DIRECTORY / name
        if not target.is_file():
            errors.append(f"Missing hook script: {target}")
        elif target.read_text(encoding="utf-8") != content:
            errors.append(f"Hook script drift: {target}")
    return errors
