---
name: quality-review
description: Review a code change (a diff, a branch, or a pull request) in modular stages and classify each finding as BLOCKER, HIGH, MEDIUM, or LOW with evidence. Use it for the review step of the autonomous loop, and whenever a person asks to review code, a diff, a branch, or a pull request, including someone else's.
---

# Quality review

## Rule

Run the stages below in order, each through its module, relative to this skill directory. Read a module only when you reach its stage.

## Stages

| # | Stage | Module | Purpose |
|---|---|---|---|
| 1 | **severity** | [`modules/severity.md`](modules/severity.md) | Find what is wrong with the change and classify each finding. |

## Adding a stage

A stage is one file under `modules/`, named after the stage and listed in the table above. Keep each module about one concern, so a team can replace or tune it without touching the others.

## Profile

`config.json` in this skill directory is the default profile, validated by `config.schema.json`; the installer keeps a copy the user has edited. It holds one entry per stage under `modules`:

| Key | Values | Default | Meaning |
|---|---|---|---|
| `modules.<stage>.enabled` | `true`, `false` | `true` | Run the stage or skip it. `severity` always runs, so it has no `enabled`. |
| `modules.<stage>.model` | A model name, or `""` | `""` | The model to run the stage with, through a subagent or a model switch. `""` keeps the current model. If your agent cannot switch models, run the stage with the current one and say so in the report. |

A new stage adds its entry here and in the schema. If the profile is missing or does not match the schema, use the defaults and say so in the report.
