#!/usr/bin/env python3

import argparse
import os
import sys

from knowledge_adapters import (
    SELECTABLE_TOOLS,
    MigrationError,
    add_selection_arguments,
    apply_knowledge,
    remove_knowledge,
    selected_tools,
    uninstall_leftovers,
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
    parser.add_argument(
        "--uninstall",
        action="store_true",
        help="Remove what was installed for every tool, using its markers and manifests; files you changed and "
        "backups are kept. --tool is not accepted: the payload is shared by all tools.",
    )
    arguments = parser.parse_args(argv)
    if arguments.uninstall and arguments.tool not in (None, "all"):
        parser.error("--uninstall covers every tool (the payload is shared); drop --tool")
    return arguments


def uninstall(arguments):
    tools = SELECTABLE_TOOLS
    options = dict(home=arguments.home, project=arguments.project, environment=os.environ, targets=arguments.target)
    try:
        changes = remove_knowledge(tools, arguments.scope, dry_run=arguments.dry_run, **options)
        leftovers = [] if arguments.dry_run else uninstall_leftovers(tools, arguments.scope, **options)
    except (MigrationError, OSError, UnicodeError) as error:
        print(f"Uninstall failed: {error}", file=sys.stderr)
        return 1
    if not changes:
        print("Nothing to uninstall")
    prefix = "Would" if arguments.dry_run else "Did"
    for change in changes:
        print(f"{prefix} {change.action}: {change.path}")
    for leftover in leftovers:
        print(leftover, file=sys.stderr)
    return 1 if leftovers else 0


def main(argv=None):
    arguments = parse_arguments(argv)
    if arguments.uninstall:
        return uninstall(arguments)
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
