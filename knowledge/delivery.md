# Delivery

## Goal

Hand back a result the human can accept on evidence rather than on trust.

## Status

Start with exactly one:

- **Done** — every acceptance criterion is proven.
- **Not complete** — the cycle limit was reached or some criterion is unproven.
- **Returned** — work stopped for a contract decision only the human can make.

## Proof

Map every acceptance criterion to its evidence:

| # | Criterion | Proof | Evidence | Result |
|---|---|---|---|---|

Evidence is executed in this session: the command and the relevant observed output, the test name and its result, a screenshot, or a before/after comparison. Include the failing-then-passing state for behavior changes and the regression checks that ran.

- **Visual proof.** When the change has a user-visible surface (a screen, a wizard or CLI interaction, script output, a report), capture it executed in this session (screenshot or terminal capture) and attach it to the delivery. Passing tests do not replace it. If the feature is documented for users, the documentation shows the capture too. If it cannot be captured, mark it **Not proven** and say why.
- A description of what should happen is not evidence. If a proof could not be executed, mark it **Not proven** and say why.
- Report failures, flaky results, and pre-existing failures plainly.
- If the contract was derived rather than approved, say so.
- When delivering through a pull request, use the report in `github.md`; its collapsed Proof of delivery block is this table.

## Also report

After the table, at most three short lines:

- **Changes:** what changed and where, in one line.
- **Not verified:** anything outside the proofs and the residual risk.
- **Cycles and side effects:** cycles used (n of the limit, unresolved MEDIUM or LOW findings) and side effects performed (commits, pushes, pull requests, or none).

For the high-risk tier, also give the diff or its location and the specific risks to review. Functional proof does not replace that human review.

Keep it compact. The table is the proof: do not retell in prose what it already shows, such as the tests that ran, the failing-then-passing state, or the files changed. A trivial change needs no table, only one line of evidence.
