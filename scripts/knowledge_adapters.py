import hashlib
import importlib.util
import json
import os
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path


TOOLS = ("codex", "claude", "devin", "pi", "gemini", "opencode")
SELECTABLE_TOOLS = ("generic", *TOOLS)
BEGIN_MARKER = "<!-- ai-quality-knowledge:begin -->"
END_MARKER = "<!-- ai-quality-knowledge:end -->"
MANIFEST_NAME = "manifest.json"
MANIFEST_VERSION = 1
ENTRY_POINT_NAME = "AGENTS.md"
LICENSE_NAME = "LICENSE"
PAYLOAD_NAME = "ai-quality-knowledge"
SHARED_HOME_VARIABLE = "AI_QUALITY_KNOWLEDGE_HOME"
SKILLS_MANIFEST_NAME = ".ai-quality-knowledge.json"
INSTALL_RECORD_NAME = "install.json"
USER_OWNED_SKILL_FILES = frozenset({"config.json"})
IGNORED_SKILL_SUFFIXES = frozenset({".pyc", ".pyo"})
ROUTE_PATTERN = re.compile(r"knowledge/([a-z0-9][a-z0-9-]*(?:/[a-z0-9][a-z0-9-]*)*\.md)")


class MigrationError(RuntimeError):
    pass


def hooks_module():
    """Load scripts/claude_hooks.py by path: this module is itself loaded by path from releases."""
    path = Path(__file__).resolve().with_name("claude_hooks.py")
    spec = importlib.util.spec_from_file_location("ai_quality_knowledge_claude_hooks", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def hook_payloads(tools, scope, *, home, project, environment):
    """Payload directories that Claude Code hooks attach to; hooks require the claude tool."""
    if "claude" not in tools:
        raise MigrationError("Hooks are for Claude Code only: include the claude tool (--tool claude)")
    targets = resolve_targets(("claude",), scope, home=home, project=project, environment=environment)
    return sorted({target.payload_directory for target in targets})


@dataclass(frozen=True)
class InstallationTarget:
    """One instruction file (or none, for a payload-only install) bound to a shared payload.

    A target embeds the router unless ``import_reference`` is set, in which case its
    managed block holds only an ``@`` import of that reference. ``payload_entry`` writes a
    generic ``AGENTS.md`` entry point into the payload, and ``legacy_payload_directory``
    names a per-tool payload from an earlier layout to migrate away from.
    """

    tools: tuple[str, ...]
    instruction_file: Path | None
    payload_directory: Path
    module_reference_root: str
    import_reference: str | None = None
    payload_entry: bool = False
    legacy_payload_directory: Path | None = None


@dataclass(frozen=True)
class Change:
    action: str
    path: Path


def normalize_tools(tools, *, allow_empty=False):
    requested = tuple(dict.fromkeys(tools))
    unknown = sorted(set(requested) - set(SELECTABLE_TOOLS))
    if unknown:
        raise MigrationError(f"Unknown tools: {', '.join(unknown)}")
    if not requested and not allow_empty:
        raise MigrationError("At least one tool or target is required")
    return tuple(tool for tool in SELECTABLE_TOOLS if tool in requested)


def user_config_directory(tool, home, environment):
    if tool == "codex":
        return Path(environment.get("CODEX_HOME", home / ".codex")).expanduser().absolute()
    if tool == "claude":
        return home / ".claude"
    if tool == "gemini":
        return home / ".gemini"
    if tool == "opencode":
        return home / ".config/opencode"
    if tool == "pi":
        return Path(
            environment.get("PI_CODING_AGENT_DIR", home / ".pi/agent")
        ).expanduser().absolute()
    if environment.get("XDG_CONFIG_HOME"):
        return Path(environment["XDG_CONFIG_HOME"]).expanduser().absolute() / "devin"
    if environment.get("APPDATA"):
        return Path(environment["APPDATA"]).expanduser().absolute() / "devin"
    return home / ".config/devin"


def resolve_targets(tools, scope, *, home, project, environment=None, targets=()):
    targets = tuple(Path(target).expanduser().absolute() for target in targets)
    selected_tools = normalize_tools(tools, allow_empty=bool(targets))
    if scope not in {"user", "project"}:
        raise MigrationError(f"Unknown scope: {scope}")

    home = Path(home).expanduser().absolute()
    project = Path(project).expanduser().absolute()
    environment = os.environ if environment is None else environment
    raw_targets = []

    if scope == "user":
        payload_directory = Path(
            environment.get(SHARED_HOME_VARIABLE, home / f".{PAYLOAD_NAME}")
        ).expanduser().absolute()
        absolute_root = (payload_directory / "knowledge").as_posix()
        if "generic" in selected_tools:
            raw_targets.append(
                ("generic", None, payload_directory, absolute_root, None, True, None)
            )
        for tool in selected_tools:
            if tool == "generic":
                continue
            config_directory = user_config_directory(tool, home, environment)
            if tool == "claude":
                instruction_file = config_directory / "CLAUDE.md"
                import_reference = (payload_directory / ENTRY_POINT_NAME).as_posix()
            elif tool == "gemini":
                instruction_file = config_directory / "GEMINI.md"
                import_reference = None
            else:
                instruction_file = config_directory / "AGENTS.md"
                import_reference = None
            raw_targets.append(
                (
                    tool,
                    instruction_file,
                    payload_directory,
                    absolute_root,
                    import_reference,
                    True,
                    config_directory / PAYLOAD_NAME,
                )
            )
        for target in targets:
            raw_targets.append(
                ("target", target, payload_directory, absolute_root, None, True, None)
            )
    else:
        payload_directory = project / f".{PAYLOAD_NAME}"
        relative_root = f".{PAYLOAD_NAME}/knowledge"
        if selected_tools:
            for tool in ("generic", *(tool for tool in selected_tools if tool != "generic")):
                if tool == "claude":
                    raw_targets.append(
                        (
                            tool,
                            project / "CLAUDE.md",
                            payload_directory,
                            relative_root,
                            ENTRY_POINT_NAME,
                            False,
                            None,
                        )
                    )
                elif tool == "gemini":
                    raw_targets.append(
                        (tool, project / "GEMINI.md", payload_directory, relative_root, None, False, None)
                    )
                else:
                    raw_targets.append(
                        (tool, project / "AGENTS.md", payload_directory, relative_root, None, False, None)
                    )
        for target in targets:
            raw_targets.append(
                (
                    "target",
                    target,
                    payload_directory,
                    (payload_directory / "knowledge").as_posix(),
                    None,
                    False,
                    None,
                )
            )

    grouped = {}
    for tool, *key in raw_targets:
        grouped.setdefault(tuple(key), []).append(tool)

    return [InstallationTarget(tuple(grouped[key]), *key) for key in grouped]


def read_source(source_root):
    source_root = Path(source_root).expanduser().absolute()
    router_path = source_root / "AGENTS.md"
    knowledge_directory = source_root / "knowledge"
    if not router_path.is_file():
        raise MigrationError(f"Source router does not exist: {router_path}")
    if not knowledge_directory.is_dir():
        raise MigrationError(f"Source knowledge directory does not exist: {knowledge_directory}")

    router = router_path.read_text(encoding="utf-8")
    modules = {
        path.relative_to(knowledge_directory).as_posix(): path.read_text(encoding="utf-8")
        for path in sorted(knowledge_directory.rglob("*.md"))
    }
    if not modules:
        raise MigrationError("Source knowledge directory has no Markdown modules")

    routed_modules = set(ROUTE_PATTERN.findall(router))
    missing_routes = sorted(set(modules) - routed_modules)
    broken_routes = sorted(routed_modules - set(modules))
    if missing_routes:
        raise MigrationError(f"Source modules are not routed: {', '.join(missing_routes)}")
    if broken_routes:
        raise MigrationError(f"Source router has broken routes: {', '.join(broken_routes)}")
    return router, modules


def read_license(source_root):
    """Return the source's license text, shipped with every payload so installed copies keep the notice."""
    path = Path(source_root).expanduser().absolute() / LICENSE_NAME
    return path.read_text(encoding="utf-8") if path.is_file() else None


def read_skills(source_root):
    """Return {skill name: {relative path: text}} for skills/<name>/ directories with SKILL.md."""
    skills_directory = Path(source_root).expanduser().absolute() / "skills"
    if not skills_directory.is_dir():
        return {}
    skills = {}
    for skill in sorted(path for path in skills_directory.iterdir() if path.is_dir()):
        if not (skill / "SKILL.md").is_file():
            raise MigrationError(f"Source skill lacks SKILL.md: {skill}")
        files = {}
        for path in sorted(skill.rglob("*")):
            if (
                not path.is_file()
                or "__pycache__" in path.parts
                or path.suffix in IGNORED_SKILL_SUFFIXES
            ):
                continue
            try:
                files[path.relative_to(skill).as_posix()] = path.read_text(encoding="utf-8")
            except UnicodeDecodeError as error:
                raise MigrationError(f"Source skill file is not UTF-8 text: {path}") from error
        skills[skill.name] = files
    return skills


def resolve_skill_roots(tools, scope, *, home, project, targets=()):
    """Skills go to the shared .agents/skills convention, plus .claude/skills for Claude Code."""
    base = Path(home if scope == "user" else project).expanduser().absolute()
    roots = []
    if tools or targets:
        roots.append(base / ".agents/skills")
    if "claude" in tools:
        roots.append(base / ".claude/skills")
    return roots


def skill_manifest(root):
    manifest_path = root / SKILLS_MANIFEST_NAME
    return previous_managed_files(manifest_path) if manifest_path.is_file() else {}


def skill_root_preflight_errors(root, skills):
    managed = {key.split("/", 1)[0] for key in skill_manifest(root)}
    return [
        f"Unmanaged skill directory requires --force: {root / name}"
        for name in skills
        if (root / name).exists() and name not in managed
    ]


def file_hash(path):
    try:
        return sha256(path.read_text(encoding="utf-8"))
    except UnicodeDecodeError:
        return None


def apply_skill_root(root, skills, *, dry_run):
    changes = []
    manifest_path = root / SKILLS_MANIFEST_NAME
    previous = skill_manifest(root)
    if not skills and not previous:
        return changes

    recorded = {}
    for name, files in skills.items():
        for relative_path, content in files.items():
            key = f"{name}/{relative_path}"
            path = root / name / relative_path
            if relative_path in USER_OWNED_SKILL_FILES and path.is_file():
                current = file_hash(path)
                if current not in {sha256(content), previous.get(key)}:
                    changes.append(Change("keep", path))
                    recorded[key] = previous.get(key) or sha256(content)
                    continue
            plan_write(path, content, changes, dry_run)
            recorded[key] = sha256(content)

    resolved_root = root.resolve()
    for key, recorded_hash in sorted(previous.items()):
        if key in recorded or not isinstance(key, str):
            continue
        path = root / key
        if not path.resolve().is_relative_to(resolved_root) or not path.is_file():
            continue
        if file_hash(path) == recorded_hash:
            remove_file(path, changes, dry_run)
    if not dry_run:
        for name in {key.split("/", 1)[0] for key in previous} - set(skills):
            skill_directory = root / name
            if not skill_directory.is_dir():
                continue
            for directory in sorted(
                (path for path in skill_directory.rglob("*") if path.is_dir()),
                key=lambda path: len(path.parts),
                reverse=True,
            ):
                if not any(directory.iterdir()):
                    directory.rmdir()
            if not any(skill_directory.iterdir()):
                skill_directory.rmdir()

    if recorded:
        manifest = {"schema_version": MANIFEST_VERSION, "files": recorded}
        plan_write(manifest_path, json.dumps(manifest, indent=2, sort_keys=True) + "\n", changes, dry_run)
    elif manifest_path.is_file():
        remove_file(manifest_path, changes, dry_run)
    return changes


def check_skill_root(root, skills):
    if not skills:
        return []
    errors = []
    if not (root / SKILLS_MANIFEST_NAME).is_file():
        errors.append(f"Missing skills manifest: {root / SKILLS_MANIFEST_NAME}")
    for name, files in skills.items():
        for relative_path, content in files.items():
            path = root / name / relative_path
            if not path.is_file():
                errors.append(f"Missing skill file: {path}")
            elif relative_path not in USER_OWNED_SKILL_FILES and file_hash(path) != sha256(content):
                errors.append(f"Skill drift: {path}")
    return errors


def render_router(router, modules, module_reference_root):
    def replace_route(match):
        module = match.group(1)
        if module not in modules:
            return match.group(0)
        return f"{module_reference_root}/{module}"

    rendered_router = ROUTE_PATTERN.sub(replace_route, router).rstrip()
    resolver = (
        f"Resolve bare module references relative to `{module_reference_root}`. "
        "Read only the modules selected by the router for the current task."
    )
    return f"{resolver}\n\n{rendered_router}\n"


def render_managed_block(router, modules, target):
    if target.import_reference is not None:
        body = f"@{target.import_reference}"
    else:
        body = render_router(router, modules, target.module_reference_root).rstrip()
    return f"{BEGIN_MARKER}\n{body}\n{END_MARKER}"


def render_entry_point(router, modules, target):
    if not target.payload_entry:
        return None
    return render_router(router, modules, target.module_reference_root)


def split_managed_block(content):
    begin_count = content.count(BEGIN_MARKER)
    end_count = content.count(END_MARKER)
    if begin_count != end_count or begin_count > 1:
        raise MigrationError("Instruction file has malformed AI quality knowledge markers")
    if begin_count == 0:
        return None
    begin = content.index(BEGIN_MARKER)
    end = content.index(END_MARKER, begin) + len(END_MARKER)
    return begin, end


def merge_managed_block(content, block):
    bounds = split_managed_block(content)
    if bounds is None:
        return f"{content.rstrip()}\n\n{block}\n" if content.strip() else f"{block}\n"
    begin, end = bounds
    return f"{content[:begin]}{block}{content[end:]}"


def sha256(content):
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def expected_manifest(router, modules, entry_point=None, license_text=None):
    files = {f"knowledge/{path}": sha256(content) for path, content in modules.items()}
    if entry_point is not None:
        files[ENTRY_POINT_NAME] = sha256(entry_point)
    if license_text is not None:
        files[LICENSE_NAME] = sha256(license_text)
    return {
        "schema_version": MANIFEST_VERSION,
        "router_sha256": sha256(router),
        "files": files,
    }


def manifest_content(router, modules, entry_point=None, license_text=None):
    manifest = expected_manifest(router, modules, entry_point, license_text)
    return json.dumps(manifest, indent=2, sort_keys=True) + "\n"


def atomic_write(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", dir=path.parent, prefix=f".{path.name}.", delete=False
    ) as temporary_file:
        temporary_file.write(content)
        temporary_path = Path(temporary_file.name)
    os.replace(temporary_path, path)


def current_text(path):
    return path.read_text(encoding="utf-8") if path.is_file() else None


def plan_write(path, content, changes, dry_run):
    current = current_text(path)
    if current == content:
        return
    changes.append(Change("create" if current is None else "update", path))
    if not dry_run:
        atomic_write(path, content)


def previous_managed_files(manifest_path):
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return {}
    files = manifest.get("files") if isinstance(manifest, dict) else None
    return files if isinstance(files, dict) else {}


def unmodified_managed_modules(payload_directory, recorded_files, keep=()):
    """Yield installed module paths recorded in a manifest and unchanged since then."""
    knowledge_directory = (payload_directory / "knowledge").resolve()
    for manifest_key, recorded_hash in sorted(recorded_files.items()):
        if not isinstance(manifest_key, str) or not ROUTE_PATTERN.fullmatch(manifest_key):
            continue
        if manifest_key.removeprefix("knowledge/") in keep:
            continue
        installed_path = payload_directory / manifest_key
        if not installed_path.resolve().is_relative_to(knowledge_directory):
            continue
        if not installed_path.is_file():
            continue
        if sha256(installed_path.read_text(encoding="utf-8")) != recorded_hash:
            continue
        yield installed_path


def remove_file(path, changes, dry_run):
    changes.append(Change("remove", path))
    if not dry_run:
        path.unlink()


def plan_stale_removals(target, modules, previous_files, changes, dry_run):
    for path in unmodified_managed_modules(target.payload_directory, previous_files, keep=modules):
        remove_file(path, changes, dry_run)


def plan_legacy_migration(target, changes, dry_run):
    legacy = target.legacy_payload_directory
    if legacy is None or legacy == target.payload_directory:
        return
    manifest_path = legacy / MANIFEST_NAME
    if not manifest_path.is_file():
        return
    removable = list(unmodified_managed_modules(legacy, previous_managed_files(manifest_path)))
    for path in removable:
        remove_file(path, changes, dry_run)
    remaining = [
        path
        for path in legacy.rglob("*")
        if path.is_file() and path != manifest_path and path not in removable
    ]
    if remaining:
        return
    remove_file(manifest_path, changes, dry_run)
    if dry_run:
        return
    for directory in sorted(
        (path for path in legacy.rglob("*") if path.is_dir()),
        key=lambda path: len(path.parts),
        reverse=True,
    ):
        directory.rmdir()
    legacy.rmdir()


def apply_target(target, router, modules, *, dry_run, force, license_text=None):
    changes = []
    manifest_path = target.payload_directory / MANIFEST_NAME
    payload_has_content = target.payload_directory.exists() and any(
        target.payload_directory.iterdir()
    )
    if payload_has_content and not manifest_path.is_file() and not force:
        raise MigrationError(
            f"Unmanaged payload directory requires --force: {target.payload_directory}"
        )

    if target.instruction_file is not None:
        instruction_content = current_text(target.instruction_file) or ""
        merged_content = merge_managed_block(
            instruction_content, render_managed_block(router, modules, target)
        )
        if instruction_content and instruction_content != merged_content:
            backup_path = target.instruction_file.with_name(
                f"{target.instruction_file.name}.ai-quality-knowledge.bak"
            )
            if BEGIN_MARKER not in instruction_content and not backup_path.exists():
                changes.append(Change("backup", backup_path))
                if not dry_run:
                    backup_path.parent.mkdir(parents=True, exist_ok=True)
                    backup_path.write_text(instruction_content, encoding="utf-8")
        plan_write(target.instruction_file, merged_content, changes, dry_run)

    previous_files = previous_managed_files(manifest_path) if manifest_path.is_file() else {}
    plan_stale_removals(target, modules, previous_files, changes, dry_run)
    for relative_path, content in modules.items():
        plan_write(
            target.payload_directory / "knowledge" / relative_path,
            content,
            changes,
            dry_run,
        )
    entry_point = render_entry_point(router, modules, target)
    if entry_point is not None:
        plan_write(target.payload_directory / ENTRY_POINT_NAME, entry_point, changes, dry_run)
    if license_text is not None:
        plan_write(target.payload_directory / LICENSE_NAME, license_text, changes, dry_run)
    plan_write(
        manifest_path, manifest_content(router, modules, entry_point, license_text), changes, dry_run
    )
    plan_legacy_migration(target, changes, dry_run)
    return changes


def target_loadability_errors(target):
    if "pi" not in target.tools or target.instruction_file is None:
        return []
    override_path = target.instruction_file.with_name("AGENTS.override.md")
    if not override_path.is_file():
        return []
    return [
        f"Pi instruction file is shadowed by {override_path}: "
        f"{target.instruction_file} would not load"
    ]


def apply_knowledge(
    source_root,
    tools,
    scope,
    *,
    home,
    project,
    environment=None,
    dry_run=False,
    force=False,
    targets=(),
    hooks=None,
):
    router, modules = read_source(source_root)
    license_text = read_license(source_root)
    skills = read_skills(source_root)
    resolved_targets = resolve_targets(
        tools,
        scope,
        home=home,
        project=project,
        environment=environment,
        targets=targets,
    )
    skill_roots = resolve_skill_roots(
        normalize_tools(tools, allow_empty=True), scope, home=home, project=project, targets=targets
    )
    preflight_errors = [
        error
        for target in resolved_targets
        for error in target_loadability_errors(target)
    ]
    if not force:
        preflight_errors.extend(
            error for root in skill_roots for error in skill_root_preflight_errors(root, skills)
        )
    if preflight_errors:
        raise MigrationError("; ".join(preflight_errors))

    changes = []
    for target in resolved_targets:
        for change in apply_target(
            target, router, modules, dry_run=dry_run, force=force, license_text=license_text
        ):
            if change not in changes:
                changes.append(change)
    for root in skill_roots:
        changes.extend(apply_skill_root(root, skills, dry_run=dry_run))
    if hooks is not None:
        module = hooks_module()
        payloads = hook_payloads(
            normalize_tools(tools, allow_empty=True), scope, home=home, project=project,
            environment=os.environ if environment is None else environment,
        )
        for payload in payloads:
            try:
                module.apply_hooks(
                    source_root, scope, home=Path(home), project=Path(project), payload_directory=payload,
                    enable=hooks, dry_run=dry_run,
                    change=lambda action, path: changes.append(Change(action, path)),
                )
            except module.HookError as error:
                raise MigrationError(str(error)) from error
    return changes


def check_target(target, router, modules, license_text=None):
    errors = []
    if target.instruction_file is not None:
        instruction_content = current_text(target.instruction_file)
        if instruction_content is None:
            errors.append(f"Missing instruction file: {target.instruction_file}")
        else:
            try:
                bounds = split_managed_block(instruction_content)
            except MigrationError as error:
                errors.append(f"{target.instruction_file}: {error}")
            else:
                expected_block = render_managed_block(router, modules, target)
                if bounds is None:
                    errors.append(f"Missing managed router block: {target.instruction_file}")
                else:
                    begin, end = bounds
                    if instruction_content[begin:end] != expected_block:
                        errors.append(f"Managed router drift: {target.instruction_file}")

    entry_point = render_entry_point(router, modules, target)
    if entry_point is not None:
        entry_path = target.payload_directory / ENTRY_POINT_NAME
        if current_text(entry_path) != entry_point:
            errors.append(f"Entry point drift: {entry_path}")

    manifest_path = target.payload_directory / MANIFEST_NAME
    if license_text is not None and current_text(target.payload_directory / LICENSE_NAME) != license_text:
        errors.append(f"License drift: {target.payload_directory / LICENSE_NAME}")

    expected = expected_manifest(router, modules, entry_point, license_text)
    if not manifest_path.is_file():
        errors.append(f"Missing manifest: {manifest_path}")
    else:
        try:
            actual_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            errors.append(f"Invalid manifest: {manifest_path}")
        else:
            if actual_manifest != expected:
                errors.append(f"Manifest drift: {manifest_path}")

    for relative_path, content in modules.items():
        installed_path = target.payload_directory / "knowledge" / relative_path
        if not installed_path.is_file():
            errors.append(f"Missing payload module: {installed_path}")
        elif sha256(installed_path.read_text(encoding="utf-8")) != sha256(content):
            errors.append(f"Payload drift: {installed_path}")
    return errors


def check_knowledge(
    source_root,
    tools,
    scope,
    *,
    home,
    project,
    environment=None,
    targets=(),
    hooks=None,
):
    router, modules = read_source(source_root)
    license_text = read_license(source_root)
    skills = read_skills(source_root)
    errors = []
    if hooks:
        module = hooks_module()
        for payload in hook_payloads(
            normalize_tools(tools, allow_empty=True), scope, home=home, project=project,
            environment=os.environ if environment is None else environment,
        ):
            errors.extend(
                module.check_hooks(source_root, scope, home=Path(home), project=Path(project), payload_directory=payload)
            )
    for root in resolve_skill_roots(
        normalize_tools(tools, allow_empty=True), scope, home=home, project=project, targets=targets
    ):
        errors.extend(check_skill_root(root, skills))
    for target in resolve_targets(
        tools,
        scope,
        home=home,
        project=project,
        environment=environment,
        targets=targets,
    ):
        for error in (*target_loadability_errors(target), *check_target(target, router, modules, license_text)):
            if error not in errors:
                errors.append(error)
    return errors


def strip_managed_block(content):
    """Return content without the managed block and the blank lines that joined it."""
    bounds = split_managed_block(content)
    if bounds is None:
        return content
    begin, end = bounds
    before = content[:begin].rstrip("\n")
    after = content[end:].lstrip("\n")
    joined = f"{before}\n\n{after}" if before and after else before + after
    return joined.rstrip("\n") + "\n" if joined.strip() else ""


def plan_managed_removals(directory, recorded, changes, dry_run, *, hash_file):
    """Remove recorded files that are unchanged; report changed ones as kept. Return kept keys."""
    kept = {}
    resolved = directory.resolve()
    for key, recorded_hash in sorted(recorded.items()):
        if not isinstance(key, str):
            continue
        path = directory / key
        if not path.resolve().is_relative_to(resolved) or not path.is_file():
            continue
        if hash_file(path) == recorded_hash:
            remove_file(path, changes, dry_run)
        else:
            changes.append(Change("keep", path))
            kept[key] = recorded_hash
    return kept


def write_or_remove_manifest(manifest_path, kept, changes, dry_run):
    if kept:
        manifest = {"schema_version": MANIFEST_VERSION, "files": kept}
        plan_write(manifest_path, json.dumps(manifest, indent=2, sort_keys=True) + "\n", changes, dry_run)
    else:
        remove_file(manifest_path, changes, dry_run)


def prune_empty_directories(paths, stop, extra=()):
    """Remove directories left empty by the removal, up to (never including) the stop directories.

    ``extra`` directories (payloads, skill roots) are tried even outside the stop directories.
    """
    extra = {Path(directory) for directory in extra}
    candidates = set(extra)
    for path in paths:
        for parent in Path(path).parents:
            if parent in stop or not any(parent.is_relative_to(base) for base in (*stop, *extra)):
                break
            candidates.add(parent)
    for directory in sorted(candidates, key=lambda path: len(path.parts), reverse=True):
        if directory.is_dir() and not any(directory.iterdir()):
            directory.rmdir()


def remove_knowledge(tools, scope, *, home, project, environment=None, targets=(), dry_run=False):
    """Undo an installation using only what it recorded: markers and manifests.

    Pass every tool: the payload and skills are shared, so removing them for a subset
    would leave the other tools' instruction files pointing at nothing.

    Removes the managed block from instruction files (the file only when nothing else is
    left), unchanged payload and skill files listed in their manifests, the install record,
    and the managed Claude Code hooks. Changed files are kept and reported as ``keep``;
    backups and anything unmanaged are never touched. Malformed markers or an unreadable
    settings file stop the removal before anything is written.
    """
    if not dry_run:
        remove_knowledge(tools, scope, home=home, project=project, environment=environment,
                         targets=targets, dry_run=True)
    home = Path(home).expanduser().absolute()
    project = Path(project).expanduser().absolute()
    environment = os.environ if environment is None else environment
    tools = normalize_tools(tools, allow_empty=bool(targets))
    resolved_targets = resolve_targets(
        tools, scope, home=home, project=project, environment=environment, targets=targets
    )
    changes = []

    for target in resolved_targets:
        path = target.instruction_file
        content = current_text(path) if path is not None else None
        if content is None:
            continue
        try:
            stripped = strip_managed_block(content)
        except MigrationError as error:
            raise MigrationError(f"{path}: {error}") from error
        if stripped == content:
            continue
        if stripped:
            plan_write(path, stripped, changes, dry_run)
        else:
            remove_file(path, changes, dry_run)

    payloads = []
    for target in resolved_targets:
        for directory in (target.payload_directory, target.legacy_payload_directory):
            if directory is not None and directory not in payloads:
                payloads.append(directory)

    if "claude" in tools:
        module = hooks_module()
        for payload in sorted({t.payload_directory for t in resolved_targets if "claude" in t.tools}):
            try:
                module.remove_hooks(
                    scope, home=home, project=project, payload_directory=payload, dry_run=dry_run,
                    change=lambda action, path: changes.append(Change(action, path)),
                )
            except module.HookError as error:
                raise MigrationError(str(error)) from error

    for payload in payloads:
        manifest_path = payload / MANIFEST_NAME
        if not manifest_path.is_file():
            continue
        kept = plan_managed_removals(
            payload, previous_managed_files(manifest_path), changes, dry_run,
            hash_file=lambda path: sha256(path.read_text(encoding="utf-8")),
        )
        write_or_remove_manifest(manifest_path, kept, changes, dry_run)
        record = payload / INSTALL_RECORD_NAME
        if record.is_file():
            remove_file(record, changes, dry_run)

    skill_roots = resolve_skill_roots(tools, scope, home=home, project=project, targets=targets)
    for root in skill_roots:
        manifest_path = root / SKILLS_MANIFEST_NAME
        if not manifest_path.is_file():
            continue
        kept = plan_managed_removals(root, skill_manifest(root), changes, dry_run, hash_file=file_hash)
        write_or_remove_manifest(manifest_path, kept, changes, dry_run)

    if not dry_run:
        removed = [change.path for change in changes if change.action == "remove"]
        touched = [
            directory for directory in (*payloads, *skill_roots)
            if any(path.is_relative_to(directory) for path in removed)
        ]
        prune_empty_directories(removed, {home if scope == "user" else project}, extra=touched)
    return changes


def installation_backups(tools, scope, *, home, project, environment=None, targets=()):
    """Backups made before the first change; an uninstall keeps them for the user to restore."""
    home = Path(home).expanduser().absolute()
    project = Path(project).expanduser().absolute()
    originals = [
        target.instruction_file
        for target in resolve_targets(
            normalize_tools(tools, allow_empty=bool(targets)), scope, home=home, project=project,
            environment=os.environ if environment is None else environment, targets=targets,
        )
        if target.instruction_file is not None
    ]
    originals.append((home if scope == "user" else project) / ".claude" / "settings.json")
    backups = (path.with_name(f"{path.name}.{PAYLOAD_NAME}.bak") for path in originals)
    return sorted({path for path in backups if path.is_file()})


def uninstall_leftovers(tools, scope, *, home, project, environment=None, targets=()):
    """What a removal would still change: empty after a complete uninstall."""
    return [
        f"Still installed: {change.path}"
        for change in remove_knowledge(
            tools, scope, home=home, project=project, environment=environment, targets=targets, dry_run=True
        )
        if change.action != "keep"
    ]


def add_selection_arguments(parser, verb):
    parser.add_argument(
        "--tool",
        choices=("all", *SELECTABLE_TOOLS),
        default=None,
        help=(
            f"{verb} one CLI, all supported CLIs, or 'generic' for the tool-neutral core only "
            "(default: all, or none when --target is given)."
        ),
    )
    parser.add_argument(
        "--target",
        action="append",
        type=Path,
        default=[],
        metavar="FILE",
        help="Any other instruction file to manage; may be repeated.",
    )
    parser.add_argument(
        "--scope",
        choices=("user", "project"),
        default="user",
        help="User-global or project-local installation (default: user).",
    )
    parser.add_argument("--source", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--home", type=Path, default=Path.home())
    parser.add_argument("--project", type=Path, default=Path.cwd())
    hooks = parser.add_mutually_exclusive_group()
    hooks.add_argument(
        "--hooks",
        dest="hooks",
        action="store_const",
        const=True,
        default=None,
        help="Claude Code only, opt-in: install the delivery-evidence and BigQuery-guard hooks.",
    )
    hooks.add_argument(
        "--no-hooks", dest="hooks", action="store_const", const=False, help="Remove the opt-in hooks."
    )


def selected_tools(arguments):
    if arguments.tool is None:
        return () if arguments.target else TOOLS
    return TOOLS if arguments.tool == "all" else (arguments.tool,)
