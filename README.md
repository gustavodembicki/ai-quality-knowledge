# AI Quality Knowledge

A vendor-neutral quality contract for AI coding agents: it pins down **what** to build before work starts and **proves** it works at the end.

Works with Codex, Claude Code, Devin CLI, pi, Gemini CLI, OpenCode, and any agent that reads an instruction file such as `AGENTS.md` (Cursor, GitHub Copilot coding agent, and Windsurf read it at the project root).

## Intent

1. **Intake**: the agent investigates and drafts a contract (scope, acceptance criteria, how each is proven) for the human to approve.
2. **Autonomous loop**: the agent implements, verifies, and reviews for at most 3 cycles, and stops to ask if the contract proves wrong.
3. **Delivery**: every acceptance criterion is mapped to executed proof; anything unproven is reported as such.

## Non-goals

- Teaching general engineering practice that capable agents already know.
- Replacing repository-local rules; those stay authoritative, and the pack holds no company, repository, or domain-specific guidance.
- Installing MCP servers, credentials, hooks, plugins, or permissions, or changing real configuration just by being cloned.
- Persisting or ingesting session transcripts, private briefs, or handoffs automatically (a contract is saved only where the repository opts in with `.ai-quality/contracts/`), or guaranteeing exact token counts across models.

## Why it works

- **Humans act at the two boundaries** that matter most: approving intent at the start and checking proof at the end.
- **Rigor scales with risk**: trivial changes skip the contract but still show evidence; high-risk changes add human review of the diff.
- **Constraints target known agent failure modes**: no unproven claims, no weakened tests, no unauthorized side effects.
- **Context stays small**: the [`AGENTS.md`](AGENTS.md) router is always on; modules in [`knowledge/`](knowledge/) load only when needed, never all at once ([module list](docs/development.md#knowledge-modules)).

## Skills

The pack ships one skill, [`quality-review`](skills/quality-review/SKILL.md): it reviews a diff, a branch, or a pull request in modular stages and classifies each finding as BLOCKER, HIGH, MEDIUM, or LOW with a concrete failure scenario.

It also gives you a template to write your own in the open [Agent Skills](https://agentskills.io/specification) format. Copy [`templates/example-skill/`](templates/example-skill/) to `skills/<name>/`, follow [`skills/README.md`](skills/README.md), and install from your clone: the installer delivers your skills to every selected agent and keeps your edited `config.json` on update.

## Requirements

Python 3.10 or newer, no third-party packages, no specific CLI. No Python yet? Install it from [python.org](https://www.python.org/downloads/) (Windows and macOS) or your package manager (Linux).

## Install

macOS and Linux:

```bash
curl -fsSL https://github.com/gustavodembicki/ai-quality-knowledge/releases/latest/download/install.py | python3 -
```

Windows (PowerShell):

```powershell
irm https://github.com/gustavodembicki/ai-quality-knowledge/releases/latest/download/install.py -OutFile install.py; py install.py
```

The installer works in four numbered steps: it downloads and verifies the release, detects your agent CLIs, shows a preview grouped by directory (`--verbose` lists every file), and only after you confirm applies and checks the result:

![First install: download and checksum, detected CLIs, grouped preview, confirmation, and a passing check](docs/images/wizard-install.png)

To update, run the same command again: it reuses your previous choices.

![Running it again: previous choices reused, already current](docs/images/wizard-update.png)

To uninstall, add `--uninstall` (`py install.py --uninstall` on Windows). It shows the same preview, asks first, removes only what it installed, and keeps your own text, files you changed, and backups:

```bash
curl -fsSL https://github.com/gustavodembicki/ai-quality-knowledge/releases/latest/download/install.py | python3 - --uninstall
```

Flags, project scope, uninstall details, and installing from a clone: [docs/installation.md](docs/installation.md).

## Check

The installer checks every installation before it finishes. Rerunning it with `--dry-run` previews what would change. From a clone:

```bash
python3 scripts/check_knowledge.py --tool all --scope user
```

## Migration safety

- Your existing instruction files are preserved outside a managed marker block and backed up before the first change.
- Reapplying is safe: it replaces only managed content and keeps files you edited.
- `--dry-run` writes nothing; review it before using `--force`.

Full list: [docs/installation.md#migration-safety](docs/installation.md#migration-safety).

## Development

```bash
python3 -m unittest discover -s tests -v
```

Validator, CI, and contribution notes: [docs/development.md](docs/development.md).

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md), the [Code of Conduct](CODE_OF_CONDUCT.md), and the [security policy](SECURITY.md). Ideas adopted from other projects are credited in [ACKNOWLEDGEMENTS.md](ACKNOWLEDGEMENTS.md).

## License

[MIT](LICENSE)
