---
name: example-skill
description: Replace with what the skill does and when to use it, in one or two sentences the agent can match against a task. Name the commands, tools, or files that should trigger it, for example "Use for any deploy command or before editing infrastructure files." Agents read only this line until a task needs the skill, so make it specific.
---

# Example skill

<!--
Template: copy this directory to skills/<your-skill-name>/, set `name` above to that
directory name (lowercase letters, digits, and hyphens, at most 64 characters), and
rewrite `description` (1 to 1024 characters). Replace every section below; delete the
ones you do not need, and delete this comment. Only SKILL.md is required.
-->

## Rule

State the one thing the agent must always or never do, in a single sentence. Example: never run `tool apply` directly; run it through `scripts/guard.py`, relative to this skill directory:

```bash
python3 scripts/guard.py --estimate 120
```

## Before running

Steps the agent takes first: what to read, what to measure, what to ask the human when the evidence cannot answer.

## Reading the result

| Exit | Meaning | Action |
|---|---|---|
| 0 | Within the configured limit | Continue |
| 3 | Over `max_units` | Narrow the operation, or return to the human to approve a higher limit |
| 2 | Configuration error | Fix the configuration; never bypass the guard |

## Proof for delivery

What the agent puts in the delivery proof table, for example the guard's report line and any warnings.

## Configuration

`config.json`, validated by `config.schema.json`, holds the values a user tunes without editing the skill. The installer keeps a `config.json` the user has edited. Credentials come from the environment's own authentication; never put secrets in the config.
