# Development

## Requirements

Python `3.14.6`, pinned in [`.tool-versions`](../.tool-versions), and no third-party packages. With asdf installed, run `asdf install`.

## Validate the repository

Run the complete test suite and knowledge validator:

```bash
python3 -m unittest discover -s tests -v
python3 scripts/validate_knowledge.py .
```

Tests live under [`tests/`](../tests/) and use only Python's standard library. They also assert the process contract itself (phases, tiers, cycle limit, mandatory return, proof table).

The validator checks required modules, router coverage, broken or orphaned routes, Markdown structure, UTF-8, router size, tool-exclusive source configuration, personal absolute paths, and likely credentials. For skills, it checks `SKILL.md` frontmatter (name matching the directory, lowercase and hyphens, description of at most 1024 characters), validates each `config.json` against its `config.schema.json`, and scans skill files for credentials. `SKILL.md` is allowed only in `skills/<name>/`.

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

## CI

GitHub Actions runs on pushes, pull requests, and manual dispatch through [`.github/workflows/validate.yml`](../.github/workflows/validate.yml). The job:

1. Reads the exact Python version from `.tool-versions`.
2. Runs all unit and integration tests.
3. Validates the real knowledge repository.
