# Intake

## Goal

Reach a contract the human has approved before autonomous work begins. The contract is the only definition of "done" that the loop and delivery use.

## Steps

1. **Investigate first.** Read applicable rules, the relevant code, tests, and history; reproduce a reported bug. Never ask what the evidence can answer.
2. **Draft the contract** using the template below.
3. **Ask only material questions** — those whose answers could change scope, behavior, safety, compatibility, or proof. Batch them, each with a recommended answer and its main trade-off.
4. **Obtain explicit approval** of the contract. Approval covers the criteria and is also approval of the proof method.

## Contract

- **Intent:** the outcome and why it matters.
- **Scope and non-goals:** what changes and what deliberately does not.
- **Acceptance criteria:** numbered, observable, and verifiable, including behavior that must remain unchanged.
- **Proof per criterion:** how each criterion will be demonstrated. Prefer real execution (running the system, before/after comparison, end-to-end checks) over isolated unit tests. For a behavior change, include a test that fails before the change and passes after it.
- **Risk tier:** standard or high, with the reason.
- **Authorized side effects:** for example commit, push, or open a pull request. Default: none.
- **Assumptions:** only those that could change the outcome.

## Rules

- Each criterion must be checkable by someone other than its author. Replace vague wording such as "faster" or "cleaner" with a measurable condition, or ask.
- If a criterion cannot be proven in the available environment, say so now and agree on an alternative proof or on accepting it as unproven.
- Keep the contract short: a few lines, not a specification document.
- If no human can respond (a non-interactive run), proceed only when the request itself contains verifiable acceptance criteria and authorizes autonomous execution. Record the contract as derived, not approved, and flag that at delivery. Otherwise return the draft contract and stop.
- If the user asked to be grilled, use `grill-me.md` first; its exit record seeds the contract.
- **Persisted contract (opt-in).** When the repository has a `.ai-quality/contracts/` directory, or the user asks for one, save the approved contract there as `<short-slug>.md`, marked approved or derived and dated, before implementing. Change it only through an approved amendment, never to match what was built.
