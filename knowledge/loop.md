# Autonomous Loop

## Goal

Turn the approved contract into a working, verified change without human intervention, within a bounded number of cycles.

## Cycle

1. **Implement** the smallest complete change toward the contract. For a behavior change, write the proving test first and observe it fail for the expected reason; a setup error or an immediate pass is not a valid failing state.
2. **Verify** by running every proof in the contract plus the regression checks that cover the affected code (existing tests, lint, type checks, build, as the project requires). Record the commands and the observed results.
3. **Review** the full diff against the contract, not against memory of what was intended. This step always runs, even when every proof passes and however small the diff: passing tests do not show the change is right, and a small change is no reason to skip it. Use a fresh context or a separate reviewer when the harness allows; otherwise reread the contract and the diff from scratch. When the `quality-review` skill is installed, review through it: its profile's `fix_threshold` replaces BLOCKER and HIGH below, and each finding it must fix carries a reproduction. Otherwise classify findings:
   - **BLOCKER:** likely security breach, data loss, or unsafe release.
   - **HIGH:** likely correctness failure or significant regression.
   - **MEDIUM / LOW:** bounded defect or worthwhile improvement.
4. **Decide.** Exit to delivery when every criterion is proven and no BLOCKER or HIGH finding remains. Otherwise start the next cycle, addressing root causes rather than symptoms.

Mechanical fixes inside a cycle (formatting, a typo, a missing import) do not consume a cycle.

## Limits

- At most 3 cycles, or fewer when the review profile's `max_cycles` says so. If the exit condition is not met after the third, stop and deliver with status **Not complete**: what passed, what failed, the suspected cause, and a suggested next step. Never start a fourth cycle on your own.
- MEDIUM and LOW findings (findings below `fix_threshold`) do not block exit: never change code for them; report them as unfixed.

## Mandatory return to the human

Stop immediately, in any cycle, and return to the human when:

- a criterion proves wrong, contradictory, or infeasible;
- finishing requires scope beyond the contract or an unauthorized side effect;
- evidence reveals a risk that changes the tier;
- an ambiguity would otherwise force a silent guess.

Return with the evidence and a proposed contract amendment. Resolving these silently is a contract violation, not autonomy.

## Constraints

- When a check fails, determine whether the change caused it, exposed it, or it was pre-existing. Fix the cause; never weaken the check.
- Never mark a proof as passed without executing it in this session.
- Keep the diff focused on the contract; no opportunistic refactors or new dependencies without need.
- Perform only the side effects the contract authorizes.
- Say in the delivery, in one line, what the review found, or that it found nothing, and whether it ran through `quality-review`. A delivery that does not mention the review has skipped it.
