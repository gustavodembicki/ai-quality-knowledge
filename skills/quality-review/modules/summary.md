# Summary

## Rule

State what the change does and why before looking for defects, so the review judges the code against its intent rather than against the code alone.

## Gather

- **Intent:** the approved contract, the pull request description, the linked issue, or the requester's words.
- **Diff:** base and head, the files changed, lines added and removed.
- **Checks:** the tests and checks that cover the changed code.

## Write

A short note, at most five lines, that opens the review and feeds the report:

- **Intent:** one line. If nothing states it, infer it from the commits and the diff and mark it (inferred).
- **Change:** what behavior changes, in one or two lines; not a list of files.
- **Size:** files changed, lines added and removed, excluding generated files and lockfiles.
- **Risk areas:** where a defect would cost most, such as authorization, data writes, public interfaces, migrations, or concurrency; or "none found".
- **Not covered:** what this review leaves out, such as generated or vendored code; or "nothing".

## Stop and say so

- When the diff is too large to read in full, or mixes unrelated changes, name the parts this review covers, risk areas first, and suggest splitting the rest.
- When the diff does something the intent does not mention, or misses something it promises, note it as a candidate finding for the severity stage.

When the profile disables this stage, write no note; the severity stage still takes the intent from the sources above.
