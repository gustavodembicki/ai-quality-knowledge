# Intent

## Rule

Judge the intent before the code. Writing code is what agents and authors already do well; what a review adds is checking that the change is for something clear, says what it should produce, and produces it.

## Sources

The approved contract in the loop. Otherwise the pull request description, the linked issue, and the commit messages, in that order. The code itself is never a source of intent: it is what the intent is checked against.

## Checks

1. **Understood.** A person reading the sources can say what the change is for and why it is needed now. If you can only guess from the code, the intent is not understood.
2. **Expected outcome stated.** The sources say what should be observably true once the change is in: a behavior, an output, a number, a screen. "Refactor", "improve", or "fix" alone does not state one.
3. **Expected outcome delivered.** The change produces that outcome, and nothing the sources did not ask for. Check it by running the code when you can; the evidence stage proves it when it does not hold.

Stop at the first check that fails: there is nothing to verify against an intent you could not understand.

## Findings

| Failure | Level | Why |
|---|---|---|
| Intent cannot be understood | **BLOCKER** | Nobody can judge whether the change is right. |
| Expected outcome not stated | **HIGH** | The change cannot be verified against anything. |
| Expected outcome not delivered | **HIGH** | The change does not do what it says. |

An intent finding points at where the intent should be (the pull request description, the issue, or the commit message), not at `file:line`, unless the outcome fails at a specific line. Its failure scenario is the decision a reviewer cannot make, for example "cannot tell whether coupons should add up or compound". Say in one line what the author should write or change to resolve it.

In the report, the intent stage's result opens the findings: what the intent is, what outcome was expected, and whether it was delivered.
