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

The reviewer must grasp the change, its impact, and its proof status without expanding anything. Everything else goes inside `<details>` blocks, opened only on demand.

    ## Summary
    One to three lines: what was wrong or missing and what changed. Link the issue or contract intent.

    ## Impact
    One line per material effect on behavior, compatibility, data, performance, or security; or "None" with the reason. Include the projected monthly cost when the change adds recurring cloud usage.
    **Not verified / risks:** what was not proven, residual risks, and for high-risk changes where in the diff to look; or "None".
    **CI:** passing, failing, pending, or skipped.

    ## Captures
    Screenshots or terminal captures of every user-visible change, executed in this session, with one line each on what it shows. Omit when nothing is user-visible.

    ## Architecture
    ### Before
    ```mermaid
    flowchart LR
      ...
    ```
    ### After
    ```mermaid
    flowchart LR
      ...
    ```

    <details><summary>Proof of delivery</summary>

    The proof table from `delivery.md`: each acceptance criterion with its executed evidence and result, plus regression checks.

    </details>

    <details><summary>Rationale and alternatives</summary>

    Why this approach, and alternatives rejected when material.

    </details>

    <details><summary>Rollout, rollback, and cost assumptions</summary>

    Rollout, rollback, and migration steps, and the assumptions behind any projected cost. Omit when there is nothing to say.

    </details>

- Never put risks, unverified items, failures, or CI status inside `<details>`; concision must not hide them.
- Never put captures inside `<details>`: they are the reviewer's first proof that the change works.
- Include the Architecture section only when components, flows, boundaries, or data ownership change. Draw the same scope before and after so the two diagrams compare directly, and keep them small. Omit the section otherwise; never add a diagram for its own sake.
- Keep the visible part short; move detail into `<details>` rather than deleting it. Never claim a result in the report that did not happen.
