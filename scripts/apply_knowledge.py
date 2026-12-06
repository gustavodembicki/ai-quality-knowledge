#!/usr/bin/env python3

import argparse
import os
import sys

from knowledge_adapters import (
    MigrationError,
    add_selection_arguments,
    apply_knowledge,
    selected_tools,
)


def parse_arguments(argv=None):
    parser = argparse.ArgumentParser(
        description="Apply the neutral AI quality knowledge pack to any agent: a generic core plus thin adapters for known CLIs."
    )
    add_selection_arguments(parser, "Apply to")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument(
        "--force",
        action="store_true",
        help="Adopt an existing unmanaged payload directory without deleting its files.",
    )
    return parser.parse_args(argv)


def main(argv=None):
    arguments = parse_arguments(argv)
    tools = selected_tools(arguments)
    try:
        changes = apply_knowledge(
            arguments.source,
            tools,
            arguments.scope,
            home=arguments.home,
            project=arguments.project,
            environment=os.environ,
            targets=arguments.target,
            hooks=arguments.hooks,
            dry_run=arguments.dry_run,
            force=arguments.force,
        )
    except (MigrationError, OSError, UnicodeError) as error:
        print(f"Migration failed: {error}", file=sys.stderr)
        return 1

    if not changes:
        print("Knowledge installation is already current")
        return 0
    prefix = "Would" if arguments.dry_run else "Did"
    for change in changes:
        print(f"{prefix} {change.action}: {change.path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
