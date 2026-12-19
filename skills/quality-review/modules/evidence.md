# Evidence

## Rule

Every finding at or above the profile's `required_from` level (default `high`: BLOCKER and HIGH) carries a reproduction that ran in this session and shows the failure happening. Intent findings from the intent stage need a reproduction only when the expected outcome is not delivered. A reader should be able to see how the finding was reached, rerun it, and judge whether it is a common path or a corner case, without trusting the reviewer.

## Build the reproduction

- Make the smallest thing that shows the failure: a test in the project's own language and test framework, a short script, or a REPL session (`iex -S mix`, `python3 -c`, `node -e`). Match the project's style so people and their agents can paste it.
- Run it against the change and, when it helps, against the base, so the broken behavior is observed, not described.
- Write it in a scratch location outside the project, and never edit the project to make it run.
- Leave the project as you found it: avoid writing caches into it (for example `PYTHONDONTWRITEBYTECODE=1`), and check its working tree afterwards (`git status`); remove anything the review created.
- Use fakes for anything external: no real services, production data, credentials, or network unless the requester allows it.

## Record

For each finding, in this order:

- **How it was found:** one line on what you read or ran that led to it.
- **Reproduce:** the runnable block and the command that runs it.
- **Observed:** the relevant output, trimmed: before and after (base and change), or expected against actual.
- **Reach:** common path, edge case, or extreme edge, and the input that triggers it.

When you suggest a fix and can try it, add the same reproduction passing with the fix.

## When it does not reproduce

- If the reproduction runs and the failure does not happen, drop the finding.
- If you could not build one (missing toolchain, setup too large), keep the finding at MEDIUM at most and say what you tried.
- If running it would be unsafe (real data, credentials, or irreversible effects), do not run it: give the traced path instead, mark it **Not executed**, and keep the level only when every step of the trace is in the code you read.
- When the profile disables this stage, say in the report's **Not checked** line that findings were not reproduced.
