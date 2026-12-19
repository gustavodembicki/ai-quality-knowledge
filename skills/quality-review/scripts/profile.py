#!/usr/bin/env python3
"""Print the effective review profile: the skill's config.json, overridden by the project's profile.

The project profile is optional, at <project>/.ai-quality/review-profile.json; it sets only the keys it
changes. Standard library only, and no imports from outside this skill, so it runs from any install.
Exit codes: 0 profile resolved; 2 project profile ignored (invalid), defaults printed;
3 the skill's own config.json is invalid, nothing to fall back on.
"""

import argparse
import json
import sys
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
PROJECT_PROFILE = ".ai-quality/review-profile.json"
TYPES = {"object": dict, "string": str, "boolean": bool, "integer": int}


def schema_errors(value, schema, location):
    """Check the JSON Schema subset config.schema.json uses."""
    expected = schema.get("type")
    if expected and (not isinstance(value, TYPES[expected]) or (expected == "integer" and isinstance(value, bool))):
        return [f"{location} must be of type {expected}"]
    errors = []
    if "enum" in schema and value not in schema["enum"]:
        errors.append(f"{location} must be one of {schema['enum']}")
    if isinstance(value, int) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            errors.append(f"{location} must be >= {schema['minimum']}")
        if "maximum" in schema and value > schema["maximum"]:
            errors.append(f"{location} must be <= {schema['maximum']}")
    if isinstance(value, dict):
        properties = schema.get("properties", {})
        for key in schema.get("required", []):
            if key not in value:
                errors.append(f"{location}.{key} is required")
        for key, item in value.items():
            if key in properties:
                errors.extend(schema_errors(item, properties[key], f"{location}.{key}"))
            elif schema.get("additionalProperties", True) is False:
                errors.append(f"{location}.{key} is not allowed")
    return errors


def merge(base, override):
    merged = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def load(path, label):
    try:
        return json.loads(path.read_text(encoding="utf-8")), []
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        return None, [f"{label}: invalid JSON or unreadable file: {error}"]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--project", type=Path, default=Path.cwd(), help="Project root (default: current directory).")
    arguments = parser.parse_args(argv)

    schema, _ = load(SKILL / "config.schema.json", "config.schema.json")
    defaults, errors = load(SKILL / "config.json", "config.json")
    if defaults is not None and schema is not None:
        errors = [f"config.json: {error}" for error in schema_errors(defaults, schema, "profile")]
    if schema is None or defaults is None or errors:
        print(json.dumps({"profile": None, "sources": []}))
        print("\n".join(errors or ["config.schema.json: unreadable"]), file=sys.stderr)
        return 3

    profile, sources = defaults, ["skill defaults"]
    path = arguments.project / PROJECT_PROFILE
    if path.is_file():
        override, errors = load(path, PROJECT_PROFILE)
        if override is not None and not isinstance(override, dict):
            errors = [f"{PROJECT_PROFILE}: must be a JSON object"]
        if not errors:
            candidate = merge(defaults, override)
            errors = [f"{PROJECT_PROFILE}: {error}" for error in schema_errors(candidate, schema, "profile")]
        if errors:
            print(json.dumps({"profile": defaults, "sources": sources}, indent=2))
            print("Project profile ignored; using the skill defaults.\n" + "\n".join(errors), file=sys.stderr)
            return 2
        profile, sources = candidate, sources + [PROJECT_PROFILE]

    print(json.dumps({"profile": profile, "sources": sources}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
