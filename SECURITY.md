# Security Policy

## Supported versions

Only the latest release is supported. The installer always installs the latest release, so updating is running it again.

## Reporting a vulnerability

Report privately through [GitHub private vulnerability reporting](https://github.com/gustavodembicki/ai-quality-knowledge/security/advisories/new). Do not open a public issue for a vulnerability.

Include the affected file or release, the steps to reproduce, and the impact. You will get an acknowledgement as soon as the maintainer can review it, and credit in the advisory unless you prefer otherwise.

## In scope

- The installer (`install.py`): download, checksum verification, archive extraction, and file writes.
- The apply and check scripts under `scripts/`: managed blocks, backups, manifests, and removals.
- The opt-in hook under `hooks/`: anything that makes it block or allow work other than documented.
- Guidance under `knowledge/` that would lead an agent to perform an unauthorized side effect or leak a secret.

## Out of scope

Behavior of the agents themselves (Codex, Claude Code, Devin, pi, and others), and skills you write from the template.
