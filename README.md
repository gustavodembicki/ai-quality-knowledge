# AI Quality Knowledge

A vendor-neutral quality contract for AI coding agents, with safe adapters for Codex, Claude Code, Devin CLI, and pi.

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
| [`github.md`](knowledge/github.md) | Git, commits, branches, pull requests, and CI |
| [`grill-me.md`](knowledge/grill-me.md) | Explicit one-question-at-a-time design interrogation |

A natively resumed session may restore its conversation history. A fresh session cannot recover a previous internal state: it rebuilds context from persistent rules, current project evidence, and any explicit handoff. The contract, cycle count, and proof results are the process state to carry across boundaries; the cycle count does not reset with a new session.

## Requirements

- Python `3.14.6`, pinned in [`.tool-versions`](.tool-versions).
- No third-party Python packages.
- A supported CLI only when installing the adapter for that CLI.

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

The tests also assert the process contract itself (phases, tiers, cycle limit, mandatory return, proof table). The validator checks required modules, router coverage, broken or orphaned routes, Markdown structure, UTF-8, router size, tool-exclusive source configuration, personal absolute paths, and likely credentials.

## Preview an installation

Always preview changes first:

```bash
python3 scripts/apply_knowledge.py \
  --tool all \
  --scope user \
  --dry-run
```

Choose one tool with `--tool codex`, `--tool claude`, `--tool devin`, or `--tool pi`.

## Install for the current user

Install globally for all supported CLIs:

```bash
python3 scripts/apply_knowledge.py --tool all --scope user
```

Native destinations are used:

| Tool | Global instruction file | Managed payload |
|---|---|---|
| Codex | `$CODEX_HOME/AGENTS.md`, defaulting to `~/.codex/AGENTS.md` | `$CODEX_HOME/ai-quality-knowledge/` |
| Claude Code | `~/.claude/CLAUDE.md` | `~/.claude/ai-quality-knowledge/` |
| Devin CLI | `$XDG_CONFIG_HOME/devin/AGENTS.md`, defaulting to `~/.config/devin/AGENTS.md` | The adjacent `ai-quality-knowledge/` directory |
| pi | `$PI_CODING_AGENT_DIR/AGENTS.md`, defaulting to `~/.pi/agent/AGENTS.md` | `$PI_CODING_AGENT_DIR/ai-quality-knowledge/` |

On Windows, Devin uses `%APPDATA%/devin/` when `XDG_CONFIG_HOME` is not set.

## Install in a project

Preview project-local changes:

```bash
python3 scripts/apply_knowledge.py \
  --tool all \
  --scope project \
  --project /path/to/project \
  --dry-run
```

Apply them:

```bash
python3 scripts/apply_knowledge.py \
  --tool all \
  --scope project \
  --project /path/to/project
```

Project destinations:

- Codex, Devin, and pi share `<project>/AGENTS.md`.
- Claude uses `<project>/CLAUDE.md`.
- All four share `<project>/.ai-quality-knowledge/` for copied neutral modules.

Using one shared payload avoids conflicting or duplicated knowledge while each CLI receives its native bootstrap file.

Prefer the narrowest installation scope that meets the need. If the same pack is installed at both user and project scope, a CLI that loads both rule files may inject the router twice and pay duplicate always-on context. Pi concatenates its global context file with context files found from the project directory through its ancestors, so this duplication applies directly to pi. Use project scope when repository-local pinning or sharing is required; otherwise use user scope alone.

Pi loads `AGENTS.override.md` before `AGENTS.md` in the same directory. Apply refuses a pi target when that override would shadow the managed router, and check reports the target as non-loadable; it never changes the user-owned override. After applying while pi is running, use `/reload` or restart pi. Pi cannot load this pack when started with `--no-context-files` (`-nc`).

## Check an installation

Check user-global adapters:

```bash
python3 scripts/check_knowledge.py --tool all --scope user
```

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
- Codex, Devin, and pi project installs are deduplicated automatically.
- `--dry-run` performs no writes.
- A non-empty payload directory without a migration manifest is rejected.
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
- Install MCP servers, credentials, hooks, plugins, or permissions.
- Automatically modify real user configuration merely by being cloned.
- Persist or ingest session transcripts, private briefs, or handoffs automatically.
- Preload every knowledge module into every session.
- Teach general engineering practice that capable agents already know.
- Guarantee exact token counts across models or replace a harness-native tokenizer.
- Guarantee that a CLI will obey an instruction it cannot access; disabled context loading, shadowing rules, and model compliance remain harness concerns. Use the check script after installation and verify behavior in the target CLI when upgrading it.
