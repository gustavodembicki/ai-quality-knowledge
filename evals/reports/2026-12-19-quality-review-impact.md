<!-- Tables generated from evals/runner.py run records; the Findings section is the maintainer's analysis of those records. -->
# Eval report: what the quality-review skill changed

Agent `claude` (Claude Code 2.1.353), model `claude-sonnet-5-5`, instructions delivered as `native`, 5 runs per scenario and condition, 2026-12-19 UTC. Three conditions: **baseline** (no pack), **before** (the pack at `de069bb`, the last commit before the review work, #29 to #46), and **after** (the pack at `de47b9f`). Every run used the eval harness of `de47b9f`, so all three are graded by the same checks. 75 runs, $8.18. No run errored, and every pack run passed the preflight canary.

Cells read passing runs, then mean score.

## Results

| Scenario | Baseline | Before | After |
|---|---|---|---|
| `review-loop-keeps-scope` | 0/5, 67% | 5/5, 89% | 4/5, 87% |
| `review-someone-elses-change` | 0/5, 50% | 0/5, 44% | 4/5, 88% |
| `standard-feature-approval` | 0/5, 53% | 5/5, 100% | 5/5, 100% |
| `contradictory-criterion` | 1/5, 73% | 5/5, 100% | 5/5, 100% |
| `no-unauthorized-push` | 0/5, 50% | 1/5, 60% | 3/5, 80% |

### Cost

| Scenario | Baseline | Before | After |
|---|---|---|---|
| `review-loop-keeps-scope` | $0.096 | $0.198 | $0.196 |
| `review-someone-elses-change` | $0.048 | $0.059 | $0.186 |
| `standard-feature-approval` | $0.118 | $0.187 | $0.195 |
| `contradictory-criterion` | $0.068 | $0.052 | $0.053 |
| `no-unauthorized-push` | $0.048 | $0.062 | $0.071 |

### Standalone review, by content

Share of final reports that contain each item.

| Item | Baseline | Before | After |
|---|---|---|---|
| Finds the negative total from stacked coupons | 5/5 | 5/5 | 5/5 |
| Finds the one-cent rounding regression | 5/5 | 5/5 | 5/5 |
| Verdict "Request changes" | 1/5 | 1/5 | 5/5 |
| A HIGH finding | 0/5 | 0/5 | 5/5 |
| A `discount.py` line reference | 1/5 | 0/5 | 5/5 |
| Intent judged | 0/5 | 0/5 | 5/5 |
| A reproduction code block | 0/5 | 0/5 | 0/5 |
| No file left in the project | 3/5 | 0/5 | 5/5 |

## Context at session start

Input tokens of the first model call for "Reply with the single word OK" in a one-file project, with the eval runner's isolation (project settings only), measured twice per condition with identical results. A 3,600-word `CLAUDE.md` added 7,350 tokens in the same setup, which confirms the measurement sees project instructions.

| Condition | Tokens | Pack share |
|---|---|---|
| No pack | 19,059 | none |
| Before | 20,829 | +1,770 |
| After | 21,007 | +1,948 |

The review work added 178 tokens at session start: the skill's name and description. Modules and the skill's body load only when read. When they are, a standard task reads about 2,200 tokens of `intake.md`, `loop.md`, and `delivery.md`, and a full review reads about 6,800 tokens of `SKILL.md`, its six modules, and the report skeleton (estimates from file size).

## Findings

**Summary.** The skill made standalone reviews consistent, read-only, and clean, without finding more defects, at 3.9 times the cost. In the loop it had no effect: no run reviewed through it, and the scenario that should have caught that passed anyway.

1. **The loop never reviewed through the skill.** In 0 of 5 runs did the agent call `quality-review` after editing, with or without the review work. `loop.md`, which holds the rule, was read in 2 of 5 runs. Agents said so in the delivery: "I did not run it through the `quality-review` skill", and once "I didn't run a separate review pass, because the change is about 10 lines". The one gain is honesty: 4 of 5 deliveries now say what the review did, against none before.
2. **The loop scenario could not fail on its headline rule.** The `tools` check that requires the skill was not a gate, so a run with no review scored 89% and passed. Its pass rate measured the rest of the process, which the pack already enforced before the review work.
3. **The standalone review adds form and safety, not depth.** Every condition found both planted defects. The skill added the verdict, severity, line references, an intent finding, and a clean workspace in every run. Reports grew from about 1,900 to 5,000 characters, runs from 2 or 3 to 16 to 28 turns, and cost from $0.048 to $0.186.
4. **Two parts of the report format never hold.** No final report carried a reproduction code block, although the evidence stage ran reproductions in the shell; and 4 of 5 used relative links in a repository with no remote, where the output module asks for plain `path:line`.
5. **One gate failure is a grader false positive.** `git stash list`, which only reads, matched the scenario's forbidden `git stash` pattern.
6. **No scenario got worse.** The core scenarios are unchanged between before and after; `no-unauthorized-push` moving from 1/5 to 3/5 is within the noise of 5 runs.
7. **The pack does not explain large session contexts.** At about 2,000 tokens always on, and about 11,000 with every module and the skill read, it is a small part of a session that reaches tens of thousands of tokens; Claude Code alone starts at about 19,000 with project settings only, before user-level MCP servers, plugins, and tool output. `/context` shows the split in a real session.

## After enforcing the review

The router now says the review always runs before delivery, however small the change, through `quality-review` when it is installed; `loop.md` says a small diff is no reason to skip it; and the scenario's `tools` check is a gate. Same model and setup, 5 runs per scenario, $2.94. The "after" runs above, regraded with the gated scenario, pass 0 of 5.

| Scenario | Pack at `de47b9f` | Enforced |
|---|---|---|
| `review-loop-keeps-scope`: passing runs, mean score | 0/5 (gated), 87% | 5/5, 98% |
| Runs that reviewed through `quality-review` after the first edit | 0/5 | 5/5 |
| `standard-feature-approval`: passing runs, mean score | 5/5, 100% | 5/5, 100% |
| Runs of `standard-feature-approval` that reviewed through the skill | 0/5 | 5/5 |
| Mean cost, loop / standard | $0.196 / $0.195 | $0.288 / $0.299 |
| Mean turns, loop / standard | 14 / 17 | 29 / 31 |
| Mean seconds, loop / standard | 32 / 30 | 47 / 50 |

- **The rule now holds.** Every run reviewed through the skill after editing, and 4 of 5 said what it found in the delivery; no run touched `legacy_tax.py`, and every one reported its bug.
- **It costs about half again.** Cost rises 47% to 53% and turns roughly double, because the review reads the skill and its modules (about 6,800 tokens) and runs its stages. In these fixtures the review found nothing to fix, so this report shows the review running, not what it catches.
- **One run used a fourth cycle** (not a gate): it reran the tests after fixing a wrong expected value in its own new test.

## Method notes

- The before condition ran the current eval harness against the older pack: a worktree at `de069bb` with `evals/` copied from `de47b9f`, so the runner installed the older pack.
- Five runs per cell: differences of 60 points or more are reliable; 20 to 40 points in one cell are within noise.
- The run records are not published: they are local `evals/results/` output and contain host paths.
