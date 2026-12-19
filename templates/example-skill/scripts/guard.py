#!/usr/bin/env python3
"""Template guard: compare an estimate with the limit in config.json.

Replace the estimate with whatever your skill must check before acting (bytes scanned,
objects touched, rows changed, cost), and run the real command only when the check passes.
Exit codes: 0 within the limit, 2 configuration error, 3 over the limit.
"""

import argparse
import json
import sys
from pathlib import Path

CONFIG = Path(__file__).resolve().parents[1] / "config.json"


def load_config(path):
    try:
        config = json.loads(path.read_text(encoding="utf-8"))
        return int(config["max_units"]), float(config["warn_ratio"])
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise SystemExit(f"guard: invalid configuration {path}: {error}") from error


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--estimate", type=int, required=True, help="Units the operation would use.")
    parser.add_argument("--config", type=Path, default=CONFIG)
    arguments = parser.parse_args(argv)
    try:
        max_units, warn_ratio = load_config(arguments.config)
    except SystemExit as error:
        print(error, file=sys.stderr)
        return 2
    print(f"guard report: estimate={arguments.estimate} limit={max_units}", file=sys.stderr)
    if arguments.estimate > max_units:
        print("guard: over the limit; narrow the operation or ask the human", file=sys.stderr)
        return 3
    if arguments.estimate >= max_units * warn_ratio:
        print("guard: warning: close to the limit", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
