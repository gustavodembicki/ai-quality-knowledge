#!/usr/bin/env python3

import json
import re
import sys
from pathlib import Path


REQUIRED_MODULES = (
    "intake.md",
    "loop.md",
    "delivery.md",
    "continuity.md",
    "github.md",
    "grill-me.md",
)
EXCLUSIVE_AGENT_ENTRIES = (
    ".agents",
    ".claude",
    ".cursor",
    ".devin",
    ".windsurf",
    "CLAUDE.md",
)
MAX_ROUTER_LINES = 100
SKILL_NAME_PATTERN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
MAX_SKILL_NAME_LENGTH = 64
MAX_SKILL_DESCRIPTION_LENGTH = 1024
SKILL_TEXT_SUFFIXES = {".md", ".json", ".py", ".sh", ".txt", ".yaml", ".yml"}
JSON_TYPES = {
    "object": lambda value: isinstance(value, dict),
    "array": lambda value: isinstance(value, list),
    "string": lambda value: isinstance(value, str),
    "boolean": lambda value: isinstance(value, bool),
    "null": lambda value: value is None,
    "integer": lambda value: isinstance(value, int) and not isinstance(value, bool),
    "number": lambda value: isinstance(value, (int, float)) and not isinstance(value, bool),
}
ROUTE_PATTERN = re.compile(r"knowledge/[a-z0-9][a-z0-9-]*(?:/[a-z0-9][a-z0-9-]*)*\.md")
PLACEHOLDER_USER_NAMES = r"(?:example|user|username|yourname)"
ABSOLUTE_USER_PATH_PATTERN = re.compile(
    rf"""
    (?:^|[\s`('\"])
    (?:
        /Users/(?!{PLACEHOLDER_USER_NAMES}(?:/|[\s`'\"]|$))[^/\s`'\"]+
        |/home/(?!{PLACEHOLDER_USER_NAMES}(?:/|[\s`'\"]|$))[^/\s`'\"]+
        |[A-Za-z]:\\Users\\(?!{PLACEHOLDER_USER_NAMES}(?:\\|[\s`'\"]|$))[^\\\s`'\"]+
    )
    """,
    re.MULTILINE | re.VERBOSE,
)
CREDENTIAL_PATTERNS = (
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|AKIA[0-9A-Z]{16})\b"),
    re.compile(
        r"\b(?:api[_-]?key|access[_-]?key|token|password|secret)\s*[:=]\s*[\"']?[A-Za-z0-9/+_.=-]{16,}",
        re.IGNORECASE,
    ),
)


def read_text(path, errors):
    if not path.is_file():
        errors.append(f"Missing required file: {path.name}")
        return None
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        errors.append(f"File is not valid UTF-8: {path.relative_to(path.parent.parent)}")
        return None


def validate_heading(path, text, errors, root):
    first_line = next((line for line in text.splitlines() if line.strip()), "")
    if not first_line.startswith("# "):
        errors.append(f"Markdown file lacks a top-level heading: {path.relative_to(root)}")


def parse_frontmatter(text):
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None
    fields = {}
    for line in lines[1:]:
        if line.strip() == "---":
            return fields
        if not line or line[0].isspace() or ":" not in line:
            continue
        key, value = line.split(":", 1)
        fields[key.strip()] = value.strip().strip("\"'")
    return None


def schema_errors(value, schema, location):
    """Validate the JSON Schema subset used by skill configs."""
    errors = []
    expected = schema.get("type")
    if expected is not None:
        types = expected if isinstance(expected, list) else [expected]
        if not any(JSON_TYPES[name](value) for name in types):
            return [f"{location} must be of type {' or '.join(types)}"]
    if "enum" in schema and value not in schema["enum"]:
        errors.append(f"{location} must be one of {schema['enum']}")
    if JSON_TYPES["number"](value):
        if "minimum" in schema and value < schema["minimum"]:
            errors.append(f"{location} must be >= {schema['minimum']}")
        if "maximum" in schema and value > schema["maximum"]:
            errors.append(f"{location} must be <= {schema['maximum']}")
    if isinstance(value, str) and "pattern" in schema and not re.search(schema["pattern"], value):
        errors.append(f"{location} must match {schema['pattern']}")
    if isinstance(value, dict):
        properties = schema.get("properties", {})
        for key in schema.get("required", []):
            if key not in value:
                errors.append(f"{location}.{key} is required")
        additional = schema.get("additionalProperties", True)
        for key, item in value.items():
            if key in properties:
                errors.extend(schema_errors(item, properties[key], f"{location}.{key}"))
            elif additional is False:
                errors.append(f"{location}.{key} is not allowed")
            elif isinstance(additional, dict):
                errors.extend(schema_errors(item, additional, f"{location}.{key}"))
    if isinstance(value, list) and isinstance(schema.get("items"), dict):
        for index, item in enumerate(value):
            errors.extend(schema_errors(item, schema["items"], f"{location}[{index}]"))
    return errors


def load_json(path, errors, root):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        errors.append(f"Invalid JSON in {path.relative_to(root)}: {error}")
        return None


SKILL_DIRECTORIES = ("skills", "templates")


def validate_skills(root, errors, directory="skills"):
    """Validate <directory>/<name>/ against the Agent Skills format and return their text files."""
    skills_directory = root / directory
    documents = []
    if not skills_directory.is_dir():
        return documents
    for skill in sorted(path for path in skills_directory.iterdir() if path.is_dir()):
        relative = skill.relative_to(root).as_posix()
        skill_file = skill / "SKILL.md"
        if not skill_file.is_file():
            errors.append(f"Missing SKILL.md in skill directory: {relative}")
        else:
            text = read_text(skill_file, errors)
            fields = parse_frontmatter(text) if text is not None else None
            if text is not None and fields is None:
                errors.append(f"Skill lacks YAML frontmatter: {relative}/SKILL.md")
            elif fields is not None:
                name = fields.get("name", "")
                if name != skill.name:
                    errors.append(f"Skill name must match its directory: {relative} has name '{name}'")
                if not SKILL_NAME_PATTERN.fullmatch(skill.name) or len(skill.name) > MAX_SKILL_NAME_LENGTH:
                    errors.append(f"Invalid skill name (lowercase letters, digits, hyphens): {relative}")
                description = fields.get("description", "")
                if not description or len(description) > MAX_SKILL_DESCRIPTION_LENGTH:
                    errors.append(
                        f"Skill description must be 1-{MAX_SKILL_DESCRIPTION_LENGTH} characters: {relative}"
                    )
        config_path = skill / "config.json"
        schema_path = skill / "config.schema.json"
        config = load_json(config_path, errors, root) if config_path.is_file() else None
        schema = load_json(schema_path, errors, root) if schema_path.is_file() else None
        if config is not None and schema is not None:
            for error in schema_errors(config, schema, "config"):
                errors.append(f"{relative}/config.json: {error}")
        for path in sorted(skill.rglob("*")):
            if path.is_file() and path.suffix in SKILL_TEXT_SUFFIXES and "__pycache__" not in path.parts:
                text = read_text(path, errors)
                if text is not None:
                    documents.append((path, text))
    return documents


def validate_repository(root):
    root = Path(root).resolve()
    errors = []

    for entry in EXCLUSIVE_AGENT_ENTRIES:
        if (root / entry).exists():
            errors.append(f"Exclusive agent configuration is not allowed: {entry}")
    for skill_file in root.rglob("SKILL.md"):
        relative_parts = skill_file.relative_to(root).parts
        if ".git" in relative_parts or (len(relative_parts) == 3 and relative_parts[0] in SKILL_DIRECTORIES):
            continue
        errors.append(
            "Exclusive agent skill is not allowed outside skills/<name>/ or templates/<name>/: "
            f"{skill_file.relative_to(root)}"
        )

    tool_versions = read_text(root / ".tool-versions", errors)
    if tool_versions is not None and not re.search(
        r"^python\s+\d+\.\d+\.\d+\s*$", tool_versions, re.MULTILINE
    ):
        errors.append(".tool-versions must pin Python to an exact semantic version")

    router_path = root / "AGENTS.md"
    router = read_text(router_path, errors)
    knowledge_directory = root / "knowledge"
    if not knowledge_directory.is_dir():
        errors.append("Missing required directory: knowledge")
        module_paths = []
    else:
        module_paths = sorted(knowledge_directory.rglob("*.md"))

    documents = []
    routes = set()
    for module in REQUIRED_MODULES:
        relative_path = f"knowledge/{module}"
        if not (root / relative_path).is_file():
            errors.append(f"Missing required module: {relative_path}")

    if router is not None:
        documents.append((router_path, router))
        validate_heading(router_path, router, errors, root)
        if len(router.splitlines()) > MAX_ROUTER_LINES:
            errors.append(
                f"Router exceeds {MAX_ROUTER_LINES} lines; move detail into a lazily loaded module"
            )

        routes = set(ROUTE_PATTERN.findall(router))
        for module in REQUIRED_MODULES:
            relative_path = f"knowledge/{module}"
            if relative_path not in routes:
                errors.append(f"Required module is not routed by AGENTS.md: {relative_path}")
        for route in routes:
            if not (root / route).is_file():
                errors.append(f"Broken module route in AGENTS.md: {route}")

    for path in module_paths:
        relative_path = path.relative_to(root).as_posix()
        if relative_path not in routes:
            errors.append(f"Orphan module is not routed by AGENTS.md: {relative_path}")

    for path in module_paths:
        text = read_text(path, errors)
        if text is not None:
            documents.append((path, text))
            validate_heading(path, text, errors, root)

    for directory in SKILL_DIRECTORIES:
        documents.extend(validate_skills(root, errors, directory))

    for path, text in documents:
        relative_path = path.relative_to(root)
        if ABSOLUTE_USER_PATH_PATTERN.search(text):
            errors.append(f"Absolute user path found in portable knowledge: {relative_path}")
        if any(pattern.search(text) for pattern in CREDENTIAL_PATTERNS):
            errors.append(f"Likely credential found in portable knowledge: {relative_path}")

    return errors


def main(argv=None):
    arguments = sys.argv[1:] if argv is None else argv
    root = Path(arguments[0] if arguments else ".")
    errors = validate_repository(root)
    if errors:
        print("Knowledge validation failed:")
        for error in errors:
            print(f"- {error}")
        return 1
    print("Knowledge validation passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
