# Contributing

Thanks for helping. This project is a small, vendor-neutral quality contract for AI coding agents, so every change is judged by one question: does it make agents more reliably produce proven, in-scope work, without growing the always-on context?

## Before you open a pull request

- Open an issue first for anything beyond a fix, so scope can be agreed before work starts.
- Keep `AGENTS.md` small: it is always loaded. New guidance belongs in a module under `knowledge/`, routed from `AGENTS.md`, and only when agents do not already do it on their own.
- Do not add company, repository, or domain-specific guidance; see the non-goals in the [README](README.md).

## Checks

Python 3.10 or newer, no third-party packages:

```bash
python3 -m unittest discover -s tests -v
python3 scripts/validate_knowledge.py .
```

Both must pass, and CI must be green. A change to `AGENTS.md` or `knowledge/` labeled `release:minor` or `release:major` also attaches an eval report ([docs/evals.md](docs/evals.md#run-evals)) showing no scenario got worse; add a scenario when the change targets a behavior none covers. Never weaken, skip, or delete a test or check to get there. For a behavior change, add a test that fails before the change and passes after it. Details: [docs/development.md](docs/development.md).

## Pull requests

- Fill in the [pull request template](.github/pull_request_template.md); it follows the report in [`knowledge/github.md`](knowledge/github.md).
- Add a release label: `release:major`, `release:minor`, or `release:patch` (the default). See [Releases](docs/development.md#releases).
- Keep each pull request focused. Stacked pull requests are welcome for larger work: base each one on the previous branch and say so in the summary.

## Credit for borrowed ideas

Many good ideas here come from other projects. When a contribution adopts one:

1. Prefer reimplementing the idea in this project's own words over copying text.
2. If text or code is copied, keep its original license notice and make sure that license is compatible with MIT.
3. Add an entry to [ACKNOWLEDGEMENTS.md](ACKNOWLEDGEMENTS.md) in the same pull request: project, author, license, link, and what was adopted.

## License

By contributing, you agree that your contributions are licensed under the [MIT License](LICENSE).

## Conduct

This project follows the [Code of Conduct](CODE_OF_CONDUCT.md).
