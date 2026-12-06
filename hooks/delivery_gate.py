#!/usr/bin/env python3
"""Claude Code Stop hook: no reply that changed files without showing evidence.

Opt-in enforcement of the always-on rule "never claim work or verification that did not
happen". When the turn since the user's last message edited files, ran nothing after the
last edit (no test, no program, not even a diff), and the final reply does not say what
is unverified, the stop is blocked once with a reason, so the agent verifies or says what
is unproven. It never blocks twice in a row, and never blocks a turn that changed no
files, such as a question or a draft contract.
"""

import json
import re
import sys

EDIT_TOOLS = frozenset({"Edit", "MultiEdit", "Write", "NotebookEdit"})
RUN_TOOLS = frozenset({"Bash", "PowerShell"})
UNVERIFIED = re.compile(
    r"\bnot (?:proven|verified|tested)\b|\bunverified\b|\buntested\b"
    r"|\b(?:could not|couldn't|cannot|can't|unable to|did not|didn't) (?:verify|test|run|confirm)\b",
    re.IGNORECASE,
)
REASON = (
    "Files changed in this turn, but nothing was run after the last edit, so there is no "
    "executed evidence that the change works. Run the relevant check (tests, the program, "
    "or at least a diff) and report the command with its observed output; if it cannot be "
    "verified here, say it is Not proven and why. A description of expected behavior is "
    "not proof."
)


def entries(path):
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            try:
                yield json.loads(line)
            except json.JSONDecodeError:
                continue


def blocks(entry):
    content = (entry.get("message") or {}).get("content")
    if isinstance(content, str):
        return [{"type": "text", "text": content}]
    return content if isinstance(content, list) else []


def is_human_turn(entry):
    if entry.get("type") != "user" or entry.get("isMeta"):
        return False
    return any(block.get("type") == "text" for block in blocks(entry))


def decide(transcript):
    """Return a block reason, or None to let the agent stop."""
    turn = []
    for entry in transcript:
        if is_human_turn(entry):
            turn = []
        elif entry.get("type") == "assistant":
            turn.append(entry)
    calls = [block for entry in turn for block in blocks(entry) if block.get("type") == "tool_use"]
    edits = [index for index, block in enumerate(calls) if block.get("name") in EDIT_TOOLS]
    if not edits:
        return None
    if any(block.get("name") in RUN_TOOLS for block in calls[edits[-1] + 1 :]):
        return None
    texts = [block.get("text", "") for entry in turn for block in blocks(entry) if block.get("type") == "text"]
    if texts and UNVERIFIED.search(texts[-1]):
        return None
    return REASON


def main():
    try:
        payload = json.load(sys.stdin)
    except json.JSONDecodeError:
        return 0
    if payload.get("stop_hook_active") or not payload.get("transcript_path"):
        return 0
    try:
        reason = decide(entries(payload["transcript_path"]))
    except OSError:
        return 0
    if reason:
        print(json.dumps({"decision": "block", "reason": reason}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
