# Your skills

This pack ships one skill, [`quality-review`](quality-review/SKILL.md): a modular code review for a diff, a branch, or a pull request, with findings classified as BLOCKER, HIGH, MEDIUM, or LOW. A project tunes it with an optional `.ai-quality/review-profile.json`; see its [`SKILL.md`](quality-review/SKILL.md#project-profile). Put your own skills here too, in the open [Agent Skills](https://agentskills.io/specification) format, and the installer delivers them to your agents with the rest of the pack.

## Create a skill

1. Copy [`templates/example-skill/`](../templates/example-skill/) to `skills/<your-skill-name>/`.
2. In `SKILL.md`, set `name` to the directory name (lowercase letters, digits, and hyphens, at most 64 characters) and rewrite `description` (1 to 1024 characters): what the skill does and when to use it.
3. Replace the instructions. Only `SKILL.md` is required; delete `scripts/`, `config.json`, and `config.schema.json` if the skill does not need them.
4. Validate, then install from your clone:

```bash
python3 scripts/validate_knowledge.py
python3 scripts/apply_knowledge.py --tool all --scope user --dry-run
python3 scripts/apply_knowledge.py --tool all --scope user
```

Skills go to `.agents/skills/` (and `.claude/skills/` for Claude Code); see [docs/installation.md](../docs/installation.md#skills).

## Layout

| Path | Required | Purpose |
|---|---|---|
| `SKILL.md` | Yes | YAML frontmatter with `name` and `description`, then the instructions. Agents load only the frontmatter until a task needs the skill. |
| `scripts/` | No | Code the agent runs, relative to the skill directory. |
| `config.json` | No | Values the user tunes without editing the skill. The installer keeps a copy the user has edited. |
| `config.schema.json` | No | Validates `config.json`; the validator rejects a config that does not match. |

## What makes a skill worth keeping

- **It guards against a costly or unsafe mistake**, such as an unbounded cloud bill or an unauthorized mutation, not convenience alone.
- **It is enforced by code, not prose**: a script the agent must go through, with tests.
- **It is configurable without editing it**: thresholds and prices in `config.json`, validated by `config.schema.json`.
- **It has an eval scenario** under `evals/scenarios/` that shows the agent following it ([docs/evals.md](../docs/evals.md)).
- **It never holds credentials**: authentication comes from the environment.
