---
name: quality-review
description: Review a code change (a diff, a branch, or a pull request) in modular stages and classify each finding as BLOCKER, HIGH, MEDIUM, or LOW with evidence. Use it for the review step of the autonomous loop, and whenever a person asks to review code, a diff, a branch, or a pull request, including someone else's.
---

# Quality review

## Rule

First resolve the profile from the project root, relative to this skill directory:

```bash
python3 scripts/profile.py --project .
```

Then run the enabled stages below in order, each through its module, with the model the profile names. Read each module in full when you reach its stage, before doing its work: this file only names the stages, while the levels, the evidence, and the report's format live in the modules. Listing `modules/` is not reading it. Never write the report without having read `modules/output.md` and `report-skeleton.md` in this session.

## Modes

- **Loop.** Inside the autonomous loop, on your own change and against the approved contract. The process stage decides what the next cycle fixes.
- **Standalone.** Any other review, above all of someone else's code. It is read-only: never edit, commit, push, or comment on the pull request; the report you return is the only output. Post it, for example as a pull request comment, only when the requester asks for that specifically. Read the change with read-only commands (`git fetch`, `git diff base...head`, `git show`); never switch or reset what the person has checked out. Reproductions still run outside the project.

## Stages

| # | Stage | Module | Purpose |
|---|---|---|---|
| 1 | **summary** | [`modules/summary.md`](modules/summary.md) | State the intent, the change, its size, and its risk areas before judging it. |
| 2 | **intent** | [`modules/intent.md`](modules/intent.md) | Check that the intent is understood, states an expected outcome, and is delivered. |
| 3 | **severity** | [`modules/severity.md`](modules/severity.md) | Find what is wrong with the change and classify each finding. |
| 4 | **evidence** | [`modules/evidence.md`](modules/evidence.md) | Prove each finding with a reproduction that ran: how it was found, before and after, reach. |
| 5 | **process** | [`modules/process.md`](modules/process.md) | Decide what must be fixed and what is only reported, and how many loop cycles may be spent. |
| 6 | **output** | [`modules/output.md`](modules/output.md) | Write one comment a person reads: verdict, summary, intent, then each finding linked to the code with its reasoning collapsed. |

## Adding a stage

A stage is one file under `modules/`, named after the stage and listed in the table above. Keep each module about one concern, so a team can replace or tune it without touching the others.

## Profile

`config.json` in this skill directory is the default profile, validated by `config.schema.json`; the installer keeps a copy the user has edited. It holds one entry per stage under `modules`:

| Key | Values | Default | Meaning |
|---|---|---|---|
| `modules.<stage>.enabled` | `true`, `false` | `true` | Run the stage or skip it. `intent`, `severity`, `process`, and `output` always run, so they have no `enabled`; `process` sets policy, not work, so it has no `model` either. |
| `modules.evidence.required_from` | `blocker`, `high`, `medium`, `low` | `high` | The lowest level whose findings must carry a reproduction. |
| `modules.process.fix_threshold` | `high`, `medium`, `low` | `high` | Findings at or above it must be fixed; the rest are only reported. |
| `modules.process.max_cycles` | 1 to 3 | 3 | Loop cycles the fixes may take; it can lower the loop's limit of 3, never raise it. |
| `modules.<stage>.model` | A model name, or `""` | `""` | The model to run the stage with, through a subagent or a model switch. `""` keeps the current model. If your agent cannot switch models, run the stage with the current one and say so in the report. |

A new stage adds its entry here and in the schema. If the profile is missing or does not match the schema, use the defaults and say so in the report.

### Project profile

A project tunes the review for everyone who works on it with `.ai-quality/review-profile.json` at its root. It is optional and sets only the keys it changes; everything else keeps the skill's default. `{}` is a valid starting point:

```json
{
  "modules": {
    "summary": {"enabled": true, "model": ""},
    "intent": {"model": ""},
    "severity": {"model": ""},
    "evidence": {"enabled": true, "model": "", "required_from": "high"},
    "process": {"fix_threshold": "high", "max_cycles": 3},
    "output": {"model": ""}
  }
}
```

`python3 scripts/profile.py --project <root>` prints the effective profile and where it came from:

| Exit | Meaning | Action |
|---|---|---|
| 0 | Profile resolved | Use the printed `profile` |
| 2 | Project profile invalid; the printed profile is the skill defaults | Review with the defaults; tell the requester why the project profile was ignored |
| 3 | The skill's own `config.json` is invalid | Fix it, or reinstall the pack; never edit the schema to make it pass |
