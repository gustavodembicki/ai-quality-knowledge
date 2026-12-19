# Process

## Rule

Findings at or above `fix_threshold` (default `high`: BLOCKER and HIGH) must be fixed before the work counts as done; for findings below it, never change code, only report them. The threshold cannot be set above HIGH, so a finding that changes behavior is never let through.

## In the autonomous loop

This stage decides what the loop's next cycle does.

- **Fix at or above the threshold.** Fix the root cause, not the symptom. For a behavior bug, the evidence stage's reproduction becomes the failing test the loop writes first.
- **A finding is resolved only when its reproduction now passes** and the regression checks still pass. A fix that brings the finding back, or creates another at or above the threshold, is handled in the next cycle.
- **Report below the threshold.** List those findings in the delivery as unresolved; do not spend a cycle on them.
- **Stay in scope.** A pre-existing problem, or one outside the contract, is reported, never fixed. If fixing a finding needs scope beyond the contract, or the finding shows the contract is wrong, stop: that is a mandatory return to the human, not a fix.
- **Cycles.** The loop runs at most `max_cycles` cycles (default 3, never more than 3). When findings at or above the threshold remain after the last one, deliver **Not complete** with those findings and their evidence.

## Reviewing someone else's code

With no contract and no loop, nothing is fixed: the threshold only decides which findings the report lists under **Must fix**.
