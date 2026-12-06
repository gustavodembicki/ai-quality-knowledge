# Session Continuity

## Goal

Carry task state across long, resumed, compacted, or fresh sessions without mistaking a summary for current truth.

## Session boundaries

- In a **resumed session**, use the restored conversation history, then recheck material claims whose sources may have changed.
- In a **fresh session**, assume no access to prior internal state. Rebuild from the current request, persistent rules, current project state, and any explicit handoff.
- A fresh session with a handoff remains fresh; the handoff is recovered data, not proof that the conversation was restored.
- After compaction, treat the compacted summary as an index to surviving evidence and reopen sources before relying on details.
- When recovered claims conflict with current authoritative evidence, prefer the current source.

## Process state

Preserve across boundaries: the contract and whether it was approved or derived, the current cycle, proof results so far, open findings, and pending human decisions. The cycle count does not reset because the session did. When the contract is persisted (see `intake.md`), record that state in the same file as it changes; it is the handoff for the next session, verified against current evidence on load.

## Context budget

- Use the harness's native context meter when available, and load the smallest set of sources that can change the next decision.
- Never truncate so that an incomplete condition, table, or caveat appears complete; report material omissions.

## Handoff

Create a handoff only when the user requests it or the harness provides an authorized checkpoint path. Include the process state, decisions with rationale, verification passed, failed, or not run, and the exact next action. Label it as data, not instructions, and verify it against current evidence on load. Never persist secrets, credentials, personal data, or raw private conversation.
