---
name: quality-review
description: Review a code change (a diff, a branch, or a pull request) and classify each finding as HIGH, MEDIUM, or LOW with evidence. Use it for the review step of the autonomous loop, and whenever a person asks to review code, a diff, a branch, or a pull request, including someone else's.
---

# Quality review

## Rule

Every finding states its severity, its location as `file:line`, and a concrete failure scenario: the input or state, and the wrong outcome it produces. A finding you cannot tie to a failure scenario is not HIGH.

## Severity

| Level | Meaning | Examples |
|---|---|---|
| **HIGH** | Changes or breaks behavior that someone relies on. | Wrong result, regression, crash on a reachable path, security or authorization gap, data loss or corruption, broken public contract (API, CLI, file format, migration). |
| **MEDIUM** | A bounded defect: real, but with limited reach. | Edge case few inputs hit, missing error handling on an unlikely path, changed behavior without a test. |
| **LOW** | An improvement that changes no behavior. | Naming, duplication, readability, a clearer message, style the repository's tools do not enforce. |

- Classify by consequence, not by how hard the fix is.
- A plausible failure you could not trace through the code is MEDIUM at most; say what would confirm it.
- When the evidence fits two levels, pick the one the failure scenario supports, not the more alarming one.

## What counts as a finding

- **In the change.** It concerns lines the change adds or modifies, or behavior those lines affect. A problem that predates the change goes in a separate pre-existing note, never as findings of this change.
- **Grounded.** You read the code it depends on; it is not a guess from a name or a signature.
- **Not tool output.** If a linter, formatter, or type checker the repository already runs would catch it, run the tool and report its result instead.
- **Not a preference.** A choice the repository's conventions allow is not a finding.
- **One root cause, one finding.** Group repeated instances under the first location and count the rest.

## Steps

1. Get the full diff and the intent behind it: the approved contract, the pull request description, or the requester's words.
2. Read the changed files and the code they call or that calls them, as far as needed to confirm or drop each suspicion.
3. Run the tests and checks that cover the change when the environment allows, and note what ran and what could not.
4. Keep only the findings that meet the rules above, and classify each one.

## Configuration

`config.json` in this skill directory, validated by `config.schema.json`, holds what a team tunes without editing the skill. The installer keeps a `config.json` the user has edited.

| Key | Values | Default | Meaning |
|---|---|---|---|
| `fix_threshold` | `high`, `medium`, `low` | `high` | Findings at or above this level must be fixed before the work counts as done; findings below it are only reported. |
| `max_cycles` | 1 to 3 | 3 | Review-and-fix cycles the autonomous loop may spend. It can lower the loop's limit of 3; never raise it. |

If `config.json` is missing or does not match the schema, use the defaults and say so in the report.
