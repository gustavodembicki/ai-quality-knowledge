#!/usr/bin/env python3
"""Claude Code PreToolUse hook for Bash: deny `bq query` that bypasses the cost guard.

Opt-in enforcement of the bigquery skill's rule: every query goes through
scripts/bq_guard.py, which dry-runs it and caps the bytes billed. Other bq commands
(show, ls, head) and the guard itself are allowed.
"""

import json
import re
import sys

DIRECT_QUERY = re.compile(r"(?:^|[;&|(]\s*|\bxargs\s+)bq\s+(?:--?\S+\s+)*query\b")
REASON = (
    "Direct `bq query` is blocked: run every BigQuery query through the bigquery skill's "
    "cost guard, `python3 scripts/bq_guard.py` (relative to the skill directory), which "
    "dry-runs it and caps the bytes billed."
)


def main():
    try:
        payload = json.load(sys.stdin)
    except json.JSONDecodeError:
        return 0
    command = (payload.get("tool_input") or {}).get("command", "")
    if payload.get("tool_name") == "Bash" and isinstance(command, str) and DIRECT_QUERY.search(command):
        print(
            json.dumps(
                {
                    "hookSpecificOutput": {
                        "hookEventName": "PreToolUse",
                        "permissionDecision": "deny",
                        "permissionDecisionReason": REASON,
                    }
                }
            )
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
