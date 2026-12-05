# AI Quality Knowledge

A vendor-neutral quality contract for AI coding agents. One generic installation works for any agent that reads an instruction file; thin adapters point Codex, Claude Code, Devin CLI, and pi at it.

## Intent

Capable AI agents no longer need to be taught engineering practice. What they still need is a process that pins down **what** to build before they start and **proves** that it works when they finish, plus a few constraints against their known failure modes. This repository provides that contract:

1. **Intake** — the agent investigates, then drafts a short contract (intent, scope, verifiable acceptance criteria, how each criterion will be proven, authorized side effects) and gets the human's approval. This is the only point where a human is required during the work.
2. **Autonomous loop** — implement, verify, and review without human intervention, for at most 3 cycles. The agent must stop and return to the human if the contract proves wrong, needs more scope, or needs an unauthorized side effect.
3. **Delivery** — every acceptance criterion is mapped to executed evidence. Anything that could not be executed is reported as not proven. High-risk work also hands back the diff for human review.

Rigor is proportional to risk: trivial changes skip the contract and loop but still show evidence; high-risk changes add human review of the diff.

It intentionally contains no company, repository, or domain-specific guidance. Repository-local rules remain authoritative for project-specific behavior.

## How context stays small

[`AGENTS.md`](AGENTS.md) is the always-on router. It contains only the three phases, the proportionality tiers, the always-on constraints, precedence rules, and routes.

The agent loads only the relevant files from [`knowledge/`](knowledge/):

| Module | Loaded for |
|---|---|
| [`intake.md`](knowledge/intake.md) | Building and approving the contract |
| [`loop.md`](knowledge/loop.md) | The bounded implement → verify → review cycle |
| [`delivery.md`](knowledge/delivery.md) | Status and proof per acceptance criterion |
| [`continuity.md`](knowledge/continuity.md) | Session boundaries, process state, handoffs, and context budgeting |
| [`github.md`](knowledge/github.md) | Git, commits, branches, CI, and the compact pull request report (visible summary, impact, risks, and CI; before/after Mermaid when architecture changes; detail in `<details>`) |
| [`grill-me.md`](knowledge/grill-me.md) | Explicit one-question-at-a-time design interrogation |

A natively resumed session may restore its conversation history. A fresh session cannot recover a previous internal state: it rebuilds context from persistent rules, current project evidence, and any explicit handoff. The contract, cycle count, and proof results are the process state to carry across boundaries; the cycle count does not reset with a new session.

## Skills

[`skills/`](skills/) holds skills in the open [Agent Skills](https://agentskills.io/specification) format: one directory per skill with a `SKILL.md` (YAML frontmatter with `name` and `description`, then instructions), optional `scripts/`, and an optional `config.json` validated by `config.schema.json`. Agents load only a skill's name and description until a task needs it.

Skills here direct the agent to use an application through a specific procedure, and they never hold credentials.

| Skill | Purpose |
|---|---|
| [`bigquery`](skills/bigquery/SKILL.md) | Every query goes through `scripts/bq_guard.py`. It dry-runs the query, blocks it above `max_bytes_per_query`, always executes with `--maximum_bytes_billed`, warns about full scans of partitioned or clustered tables, refuses DML, DDL, or scripting without `--allow-mutation`, and labels jobs. It projects monthly cost with `--monthly-runs`. |
| [`gcs`](skills/gcs/SKILL.md) | Cloud Storage has no dry run, so `scripts/gcs_estimate.py` computes the cost of an operation, a listing, or a 12-month feature projection from the configured price table (storage class, Class A/B operations, retrieval, early deletion, egress, soft delete). |

The shipped prices are reference values marked `"prices_verified": false`. Both scripts warn until you replace them with your region's prices and set `prices_verified` to `true`, and they warn again once `prices_as_of` is older than `max_price_age_days`. The guard is only one layer: keep server-side quotas, budgets, alerts, and IAM in place.

## Requirements

- Python `3.14.6`, pinned in [`.tool-versions`](.tool-versions).
- No third-party Python packages.
- No specific CLI: the generic core works with any agent that reads an instruction file.

With asdf installed:

```bash
asdf install
```

## Validate the repository

Run the complete test suite and knowledge validator:

```bash
python3 -m unittest discover -s tests -v
python3 scripts/validate_knowledge.py .
```

The tests also assert the process contract itself (phases, tiers, cycle limit, mandatory return, proof table). The validator checks required modules, router coverage, broken or orphaned routes, Markdown structure, UTF-8, router size, tool-exclusive source configuration, personal absolute paths, and likely credentials. For skills, it checks `SKILL.md` frontmatter (name matching the directory, lowercase and hyphens, description of at most 1024 characters), validates each `config.json` against its `config.schema.json`, and scans skill files for credentials. `SKILL.md` is allowed only in `skills/<name>/`.

## Installation model

There is one core and one shared payload per scope. Tool adapters only make the file each CLI already reads point at that core.

| Scope | Shared payload | Generic entry point |
|---|---|---|
| User | `~/.ai-quality-knowledge/`, or `$AI_QUALITY_KNOWLEDGE_HOME` | `~/.ai-quality-knowledge/AGENTS.md` |
| Project | `<project>/.ai-quality-knowledge/` | `<project>/AGENTS.md` |

Each CLI still loads only the file it looks for, and no single global path is read by every tool. That is why thin adapters remain:

| Tool | User scope | Project scope |
|---|---|---|
| `generic` | Shared payload and entry point only | `<project>/AGENTS.md` |
| Codex | Router in `$CODEX_HOME/AGENTS.md` (default `~/.codex/AGENTS.md`) | `<project>/AGENTS.md` |
| Claude Code | `~/.claude/CLAUDE.md` imports the entry point (`@~/.ai-quality-knowledge/AGENTS.md`, written as an absolute path) | `<project>/CLAUDE.md` holds only `@AGENTS.md` |
| Devin CLI | Router in `$XDG_CONFIG_HOME/devin/AGENTS.md` (default `~/.config/devin/AGENTS.md`; `%APPDATA%/devin/` on Windows) | `<project>/AGENTS.md` |
| pi | Router in `$PI_CODING_AGENT_DIR/AGENTS.md` (default `~/.pi/agent/AGENTS.md`) | `<project>/AGENTS.md` |
| Any other agent | `--target FILE` embeds the router, pointing at the shared payload | `--target FILE`, with absolute module paths |

## Install

Always preview first with `--dry-run`, then apply without it:

```bash
# Every known CLI, user scope
python3 scripts/apply_knowledge.py --tool all --scope user --dry-run

# Only the tool-neutral core
python3 scripts/apply_knowledge.py --tool generic --scope user

# A project, for any agent that reads AGENTS.md (Claude gets an import shim)
python3 scripts/apply_knowledge.py --tool all --scope project --project /path/to/project

# An agent without a built-in adapter
python3 scripts/apply_knowledge.py --target /path/to/agent/RULES.md
```

Skills are installed in the shared `.agents/skills/` directory (under the home directory for user scope, under the project for project scope). Claude Code also gets `.claude/skills/`. Each skills directory tracks the skills it manages in `.ai-quality-knowledge.json` and leaves other skills alone. A skill's `config.json` belongs to the user: reapply updates it only while it still matches the last installed default, otherwise keeps it and reports `keep`, and check ignores it.

`--tool` accepts `all`, `generic`, `codex`, `claude`, `devin`, or `pi`. `--target` may be repeated and combined with `--tool`; when only `--target` is given, no CLI adapter is installed.

Prefer the narrowest installation scope that meets the need. If the same pack is installed at both user and project scope, a CLI that loads both rule files may inject the router twice and pay duplicate always-on context. Pi concatenates its global context file with context files found from the project directory through its ancestors, so this duplication applies directly to pi. Use project scope when repository-local pinning or sharing is required; otherwise use user scope alone.

Pi loads `AGENTS.override.md` before `AGENTS.md` in the same directory. Apply refuses a pi target when that override would shadow the managed router, and check reports the target as non-loadable; it never changes the user-owned override. After applying while pi is running, use `/reload` or restart pi. Pi cannot load this pack when started with `--no-context-files` (`-nc`).

## Check an installation

Check user-global adapters:

```bash
python3 scripts/check_knowledge.py --tool all --scope user
```

Pass the same `--tool` and `--target` values used to apply.

Check a project installation:

```bash
python3 scripts/check_knowledge.py \
  --tool all \
  --scope project \
  --project /path/to/project
```

The check fails when a managed router, manifest, or module is missing, corrupted, or different from this repository.

## Update installed knowledge

After updating this repository, preview and reapply:

```bash
git pull
python3 scripts/apply_knowledge.py --tool all --scope user --dry-run
python3 scripts/apply_knowledge.py --tool all --scope user
python3 scripts/check_knowledge.py --tool all --scope user
```

Apply and check project scope separately when project-local adapters are used.

## Migration safety

[`apply_knowledge.py`](scripts/apply_knowledge.py) and [`knowledge_adapters.py`](scripts/knowledge_adapters.py) are designed to be repeatable and conservative:

- Existing instruction files are preserved outside a managed marker block.
- The original instruction file is backed up before the first managed modification.
- Reapplying replaces only managed content and does not overwrite the original backup.
- Modules dropped from this repository are removed from an installation only when they are unmodified since the last apply; locally edited files are kept.
- Writes are atomic.
- SHA-256 manifests detect source or installed-content drift.
- Installs that share an instruction file or payload are deduplicated automatically.
- Per-tool user payloads from earlier versions (for example `~/.codex/ai-quality-knowledge/`) are migrated when that tool is reapplied: unmodified files are removed, and a directory with edited or unknown files is left in place.
- `--dry-run` performs no writes.
- A non-empty payload directory without a migration manifest is rejected, and so is an existing skill directory of the same name that this pack does not manage.
- `--force` adopts such a directory but does not delete its unknown files.
- Malformed or duplicate managed markers stop migration instead of guessing.

Review the dry-run output before using `--force`.

## Response style

Answers lead with the outcome and stay concise without hiding failures, risks, or uncertainty. Delivery always includes the proof table; extra prose is optional, and rationale or full evidence is available on request.

## Development and CI

Tests live under [`tests/`](tests/) and use only Python's standard library. GitHub Actions runs them on pushes, pull requests, and manual dispatch through [`.github/workflows/validate.yml`](.github/workflows/validate.yml).

The CI job:

1. Reads the exact Python version from `.tool-versions`.
2. Runs all unit and integration tests.
3. Validates the real knowledge repository.

## Non-goals

This repository does not:

- Replace repository-local architecture, style, security, or contribution rules.
- Install MCP servers, credentials, hooks, plugins, or permissions. Skills are installed as plain files and never carry credentials.
- Automatically modify real user configuration merely by being cloned.
- Persist or ingest session transcripts, private briefs, or handoffs automatically.
- Preload every knowledge module into every session.
- Teach general engineering practice that capable agents already know.
- Guarantee exact token counts across models or replace a harness-native tokenizer.
- Guarantee that a CLI will obey an instruction it cannot access; disabled context loading, shadowing rules, and model compliance remain harness concerns. Use the check script after installation and verify behavior in the target CLI when upgrading it.
