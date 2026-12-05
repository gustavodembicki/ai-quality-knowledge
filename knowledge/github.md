# Git and GitHub Workflow

## Authorization

- Branches, commits, pushes, pull requests, comments, reviews, tags, and releases are side effects. Perform only those authorized by the request or the approved contract.
- Never rewrite published history, force-push, delete branches or tags, bypass hooks, or discard changes without explicit authorization for that action. If a force push is authorized, use lease protection.
- Never change Git configuration, or weaken CI, branch protection, or required checks, to work around a problem.

## Before acting

- Follow repository rules for branches, commits, pull requests, and CI.
- Inspect status, the current branch, and the full diff. Preserve unrelated and user-authored changes, and stage exact intended paths.
- Remove secrets, debug output, and accidental artifacts.

## Commits and pull requests

- Keep each commit focused; explain why in the message when it is not obvious. Never claim tests that did not run.
- Write the pull request description with the report below.
- After publishing, report CI exactly — passing, failing, pending, or skipped. Work is not ready until required checks pass.
- Do not merge, close, release, or resolve another person's conversation unless requested.

## Pull request report

Use this structure for every pull request description. When the repository's own template takes precedence, place the same content under its headings rather than dropping any of it.

    ## Problem
    What is wrong or missing, who is affected, and why it matters. Link the issue or contract intent.

    ## Solution
    What changed and why this approach, including alternatives rejected when material.

    ## Production Impact
    Behavior, compatibility, data, performance, and security effects; rollout, rollback, and migration steps. Include the projected monthly cost and its assumptions when the change adds recurring cloud usage. Write "None" with the reason when there is no impact.

    ## Proof of Delivery
    The proof table from `delivery.md`: each acceptance criterion with its executed evidence and result, plus regression checks and CI status.

    ## Not Verified / Risks
    What was not proven and why, residual risks, and for high-risk changes the parts of the diff that need human review.

Keep each section short. Never claim a result in the report that did not happen.
