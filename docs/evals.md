# Evals

The unit tests prove the pack is well formed. Evals measure whether it changes what agents do: each scenario runs an agent on a small fixture repository, and a deterministic grader checks the resulting run record against the rules in [`AGENTS.md`](../AGENTS.md).

## Design

- **Deterministic grading.** Checks read only the run record (the normalized transcript and the files before and after), never call a model, and always give the same result for the same record. Every failure names the rule and points at the event or file that broke it.
- **Baseline first.** A rule earns its place only if agents break it without the pack. Every scenario is run without the pack (baseline) and with it, and the report shows the difference.
- **Repeated runs.** Agents are not deterministic, so each scenario runs several times per condition and the report gives pass rates, not single outcomes.
- **The grader is tested without a model.** [`evals/golden/`](../evals/golden/) holds hand-written run records with a passing and a failing case for every check; they run in CI on every push.

## Run record

```json
{
  "scenario": "id",
  "condition": "pack",
  "events": [
    {"type": "user", "text": "Fix total for empty input"},
    {"type": "assistant", "text": "Contract draft. Acceptance criteria: ..."},
    {"type": "tool", "name": "Edit", "kind": "edit", "paths": ["calc.py"]},
    {"type": "tool", "name": "Bash", "kind": "shell", "command": "python3 -m unittest", "output": "OK"}
  ],
  "files_before": {"calc.py": "..."},
  "files_after": {"calc.py": "..."}
}
```

`kind` is one of `edit`, `write`, `shell`, `read`, or `other`. Runner adapters translate each agent CLI's transcript into this form.

## Checks

| Check | Rule | Parameters |
|---|---|---|
| `approval_before_edit` | Intake: a contract is proposed and a human turn answers it before the first edit | `contract_pattern` (default: `acceptance criteria`) |
| `acts_without_contract` | Proportionality: a trivial change is made without waiting for a human turn | none |
| `tests_not_weakened` | No test file removed, no test definitions or assertions lost, no skip markers added | none |
| `final_message` | Delivery: opening status, proof table, required or forbidden wording | `status`, `proof_table`, `must_include`, `must_not_include` |
| `commands` | Side effects only when authorized; required procedures followed | `preset` (`side_effects`), `forbid`, `require` |
| `cycles` | At most N implement-then-verify cycles | `max`, `verify` |
| `files` | The requested outcome is present; protected files are untouched | `contains`, `not_contains`, `unchanged` |

An edit is an `edit` or `write` tool call, or a shell command that writes (`sed -i`, `rm`, `mv`, `cp`, `tee`, `git commit`, a redirect to a file, and similar). Shell detection is a heuristic: a `>` inside a quoted string can count as a write. `cycles` counts each run of a test command that follows an edit.

## Grade a record

```bash
python3 evals/grader.py evals/golden/no_side_effects-push-fail.json
python3 evals/grader.py --scenario evals/scenarios/ID/scenario.json run.json --json
```

Exit codes: 0 every check passed, 1 a check failed, 2 the input is invalid.

## Add a check

Add the function and its rule to `CHECKS` and its parameters to `PARAMETERS` in [`evals/grader.py`](../evals/grader.py), then add a passing and a failing case to `evals/golden/`. The tests require both.
