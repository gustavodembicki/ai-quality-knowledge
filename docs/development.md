# Development

## Requirements

Python 3.10 or newer at runtime; development is pinned to `3.14.6` in [`.tool-versions`](../.tool-versions). No third-party packages. With asdf installed, run `asdf install`.

## Validate the repository

Run the complete test suite and knowledge validator:

```bash
python3 -m unittest discover -s tests -v
python3 scripts/validate_knowledge.py .
```

Tests live under [`tests/`](../tests/) and use only Python's standard library. They also assert the process contract itself (phases, tiers, cycle limit, mandatory return, proof table).

The validator checks required modules, router coverage, broken or orphaned routes, Markdown structure, UTF-8, router size, tool-exclusive source configuration, personal absolute paths, and likely credentials. For skills, it checks `SKILL.md` frontmatter (name matching the directory, lowercase and hyphens, description of at most 1024 characters), validates each `config.json` against its `config.schema.json`, and scans skill files for credentials. `SKILL.md` is allowed only in `skills/<name>/`.

## Hooks

[`hooks/`](../hooks/) holds opt-in Claude Code hooks that enforce rules the instructions only ask for. They are standalone scripts, standard library only, installed only with `--hooks`; [`scripts/claude_hooks.py`](../scripts/claude_hooks.py) registers them. Details: [installation.md](installation.md#opt-in-claude-code-hooks).

## Evals

`python3 -m unittest` also runs the eval grader against its golden run records. How evals measure agent behavior, and how to add a check: [evals.md](evals.md).

## Knowledge modules

The agent loads only the relevant files from [`knowledge/`](../knowledge/):

| Module | Loaded for |
|---|---|
| [`intake.md`](../knowledge/intake.md) | Building and approving the contract |
| [`loop.md`](../knowledge/loop.md) | The bounded implement → verify → review cycle |
| [`delivery.md`](../knowledge/delivery.md) | Status and proof per acceptance criterion |
| [`continuity.md`](../knowledge/continuity.md) | Session boundaries, process state, handoffs, and context budgeting |
| [`github.md`](../knowledge/github.md) | Git, commits, branches, CI, and the compact pull request report (visible summary, impact, risks, and CI; before/after Mermaid when architecture changes; detail in `<details>`) |
| [`grill-me.md`](../knowledge/grill-me.md) | Explicit one-question-at-a-time design interrogation |

A natively resumed session may restore its conversation history. A fresh session cannot recover a previous internal state: it rebuilds context from persistent rules, current project evidence, and any explicit handoff. The contract, cycle count, and proof results are the process state to carry across boundaries; the cycle count does not reset with a new session.

Every Markdown file under `knowledge/` must be routed by [`AGENTS.md`](../AGENTS.md); the validator rejects orphans. Human documentation belongs in `docs/`, not `knowledge/`.

## Skills

[`skills/`](../skills/) holds skills in the open [Agent Skills](https://agentskills.io/specification) format: one directory per skill with a `SKILL.md` (YAML frontmatter with `name` and `description`, then instructions), optional `scripts/`, and an optional `config.json` validated by `config.schema.json`. Agents load only a skill's name and description until a task needs it.

Skills here direct the agent to use an application through a specific procedure, and they never hold credentials.

A skill belongs in this repository only when all of these hold:

- **It guards against a costly or unsafe mistake**, such as an unbounded cloud bill or an unauthorized mutation, not convenience alone.
- **It is enforced by code, not prose**: a script the agent must go through (like `bq_guard.py`), with tests.
- **It is configurable without editing it**: thresholds and prices in `config.json`, validated by `config.schema.json`, kept on update.
- **It has an eval scenario** under `evals/scenarios/` that shows the agent following it.

The current skills target Google Cloud because that is where they were needed first; skills for other providers are welcome on the same terms.

## CI

GitHub Actions runs [`.github/workflows/validate.yml`](../.github/workflows/validate.yml) on pushes, pull requests, and manual dispatch, on Ubuntu with the pinned Python and with Python 3.10, and on macOS and Windows with the pinned Python. Each job runs all unit and integration tests and validates the real knowledge repository.

## Lint

CI runs `ruff check --select E9,F .` (syntax errors and pyflakes: undefined names, unused imports) with a pinned ruff version, on one job. Ruff is a CI-only tool; the runtime stays dependency-free.

## Releases

Every merge to `main` runs [`.github/workflows/release.yml`](../.github/workflows/release.yml): it reruns the tests and the validator, computes the next version, builds the assets with [`scripts/release.py`](../scripts/release.py), attests their build provenance, and publishes a GitHub release with notes generated from the merged pull requests.

The version follows `MAJOR.MINOR.PATCH`. The first release is `1.0.0`. Label the pull request to choose the bump; without a label it is a patch:

| Label | Use for | Example |
|---|---|---|
| `release:major` | Breaking changes | `1.4.2` → `2.0.0` |
| `release:minor` | Features and quality improvements | `1.4.2` → `1.5.0` |
| `release:patch` | Fixes | `1.4.2` → `1.4.3` |

The release holds `ai-quality-knowledge-<version>.zip` (built deterministically: the same source gives the same bytes), `install.py` stamped with that version and the zip's SHA-256, and `SHA256SUMS`. The `install.py` at the repository root is the unstamped template and refuses to run. To build locally:

```bash
python3 scripts/release.py build --version 1.0.0 --output dist
```
