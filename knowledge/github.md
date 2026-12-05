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
- In a pull request description, follow the repository template and include why, what changed, the proof from delivery, risks, and rollout or rollback when relevant.
- After publishing, report CI exactly — passing, failing, pending, or skipped. Work is not ready until required checks pass.
- Do not merge, close, release, or resolve another person's conversation unless requested.
