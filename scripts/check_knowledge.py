#!/usr/bin/env python3

import argparse
import os
import sys

from knowledge_adapters import (
    MigrationError,
    add_selection_arguments,
    check_knowledge,
    selected_tools,
)


def parse_arguments(argv=None):
    parser = argparse.ArgumentParser(
        description="Check installed AI quality knowledge adapters for missing or drifted content."
    )
    add_selection_arguments(parser, "Check")
    return parser.parse_args(argv)


def main(argv=None):
    arguments = parse_arguments(argv)
    tools = selected_tools(arguments)
    try:
        errors = check_knowledge(
            arguments.source,
            tools,
            arguments.scope,
            home=arguments.home,
            project=arguments.project,
            environment=os.environ,
            targets=arguments.target,
            hooks=arguments.hooks,
        )
    except (MigrationError, OSError, UnicodeError) as error:
        print(f"Adapter check failed: {error}", file=sys.stderr)
        return 1

    if errors:
        print("Knowledge adapter check failed:")
        for error in errors:
            print(f"- {error}")
        return 1
    print("Knowledge adapters are current")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
