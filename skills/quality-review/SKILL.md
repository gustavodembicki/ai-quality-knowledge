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
