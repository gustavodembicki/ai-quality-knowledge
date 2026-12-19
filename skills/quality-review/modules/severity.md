# Severity

## Rule

Every finding states its severity, its location as `file:line` (intent findings point where the intent stage says), and a concrete failure scenario: the input or state, and the wrong outcome it produces. A finding you cannot tie to a failure scenario is neither BLOCKER nor HIGH.

## Levels

| Level | Meaning | Examples |
|---|---|---|
| **BLOCKER** | Likely security breach, data loss, or unsafe release. | Injection or authorization bypass, deleting or corrupting stored data, leaking a secret, a migration that cannot be rolled back. |
| **HIGH** | Changes or breaks behavior that someone relies on. | Wrong result, regression, crash on a reachable path, broken public contract (API, CLI, file format). |
| **MEDIUM** | A bounded defect: real, but with limited reach. | Edge case few inputs hit, missing error handling on an unlikely path, changed behavior without a test. |
| **LOW** | An improvement that changes no behavior. | Naming, duplication, readability, a clearer message, style the repository's tools do not enforce. |

- Intent findings come from the intent stage, with the levels it sets: an intent that cannot be understood is BLOCKER.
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

1. Start from the summary stage's note. When that stage is disabled, get the full diff and the intent behind it: the approved contract, the pull request description, or the requester's words.
2. Read the changed files and the code they call or that calls them, as far as needed to confirm or drop each suspicion.
3. Run the tests and checks that cover the change when the environment allows, and note what ran and what could not.
4. Keep only the findings that meet the rules above, and classify each one.
