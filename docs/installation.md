# Installation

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

## Installer

Each release publishes `install.py`, the pack as a zip, and `SHA256SUMS`. The installer is stamped with its release version and the zip's SHA-256: it downloads that zip over HTTPS, refuses it if the checksum differs or any entry would land outside its folder, and only then runs the pack's own apply and check code from a temporary directory that it always removes.

```bash
# Latest release (macOS and Linux)
curl -fsSL https://github.com/gustavodembicki/ai-quality-knowledge/releases/latest/download/install.py | python3 -

# A specific release
curl -fsSL https://github.com/gustavodembicki/ai-quality-knowledge/releases/download/v1.0.0/install.py | python3 -

# Without questions, for scripts and CI
curl -fsSL https://github.com/gustavodembicki/ai-quality-knowledge/releases/latest/download/install.py | python3 - --tool claude --yes
```

On Windows, download and run it: `irm <url> -OutFile install.py; py install.py` (use `python` if the `py` launcher is not installed). To read before running, download the file, inspect it, and run `python3 install.py`; compare it with the release's `SHA256SUMS` if you like.

| Flag | Effect |
|---|---|
| `--tool TOOL` | `all`, `generic`, `codex`, `claude`, `devin`, or `pi`; repeat or comma-separate. Default: the previous choices, otherwise ask. |
| `--scope user\|project` | User-global (default) or project-local. |
| `--project DIR` | Project for project scope (default: current directory). |
| `--yes` | Apply without asking. |
| `--dry-run` | Show the preview and write nothing. |
| `--force` | Adopt an existing unmanaged payload or skill directory; never offered by the wizard. |

How it behaves:

- **Wizard.** Lists every supported tool and preselects those detected on the computer: a tool counts as detected when its configuration directory exists or its command is on `PATH`. A tool installed but never run may not be detected; type it in.
- **Confirmation.** Nothing is written before the preview is shown and confirmed. Without a terminal and without `--yes`, it shows the preview and exits with an error.
- **Update.** After a successful check it records the version, tools, and scope in `install.json` inside the shared payload. Running it again reuses those choices and updates to the release it belongs to.
- **Network.** It honors `HTTPS_PROXY`. On macOS with Python from python.org, a certificate error is fixed by running `Install Certificates.command`; behind a corporate proxy, set `SSL_CERT_FILE`. It never disables certificate verification.
- **Failure.** A checksum, archive, or preflight error writes nothing. An error while applying may leave part of the preview written; fix the cause and rerun, which replaces only managed content.

Uninstall is not provided yet.

## Install from a clone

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

`--tool` accepts `all`, `generic`, `codex`, `claude`, `devin`, or `pi`. `--target` may be repeated and combined with `--tool`; when only `--target` is given, no CLI adapter is installed.

### Skills

Skills are installed as plain files, never with credentials, in the shared `.agents/skills/` directory (under the home directory for user scope, under the project for project scope). Claude Code also gets `.claude/skills/`. Each skills directory tracks the skills it manages in `.ai-quality-knowledge.json` and leaves other skills alone.

A skill's `config.json` belongs to the user: reapply updates it only while it still matches the last installed default, otherwise keeps it and reports `keep`, and check ignores it.

### Choosing a scope

Prefer the narrowest installation scope that meets the need. If the same pack is installed at both user and project scope, a CLI that loads both rule files may inject the router twice and pay duplicate always-on context. Pi concatenates its global context file with context files found from the project directory through its ancestors, so this duplication applies directly to pi. Use project scope when repository-local pinning or sharing is required; otherwise use user scope alone.

### pi caveats

Pi loads `AGENTS.override.md` before `AGENTS.md` in the same directory. Apply refuses a pi target when that override would shadow the managed router, and check reports the target as non-loadable; it never changes the user-owned override. After applying while pi is running, use `/reload` or restart pi. Pi cannot load this pack when started with `--no-context-files` (`-nc`).

## Check an installation

Pass the same `--tool` and `--target` values used to apply.

```bash
# User-global adapters
python3 scripts/check_knowledge.py --tool all --scope user

# A project installation
python3 scripts/check_knowledge.py --tool all --scope project --project /path/to/project
```

The check fails when a managed router, manifest, module, or the payload's `LICENSE` is missing, corrupted, or different from this repository.

## Update installed knowledge

With the installer, run the same command again. From a clone, update it, then preview and reapply:

```bash
git pull
python3 scripts/apply_knowledge.py --tool all --scope user --dry-run
python3 scripts/apply_knowledge.py --tool all --scope user
python3 scripts/check_knowledge.py --tool all --scope user
```

Apply and check project scope separately when project-local adapters are used.

## Migration safety

[`apply_knowledge.py`](../scripts/apply_knowledge.py) and [`knowledge_adapters.py`](../scripts/knowledge_adapters.py) are designed to be repeatable and conservative:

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

## Limits

The pack cannot guarantee that a CLI obeys an instruction it cannot access: disabled context loading, shadowing rules, and model compliance remain harness concerns. Run the check after installation and verify behavior in the target CLI when upgrading it.
