# Acknowledgements

This project stands on ideas from others. Each entry names the source, its author, its license, and exactly what was adopted. Ideas are reimplemented in this project's own words; no third-party text or code is copied unless an entry says so. The policy for adding entries is in [CONTRIBUTING.md](CONTRIBUTING.md#credit-for-borrowed-ideas).

| Source | Author | License | Adopted here |
|---|---|---|---|
| [AGENTS.md](https://agents.md/) | The AGENTS.md open format contributors | See upstream | `AGENTS.md` as the always-on, vendor-neutral entry point read by many agents. |
| [Agent Skills specification](https://agentskills.io/specification) | Agent Skills contributors (originated at Anthropic) | See upstream | The `SKILL.md` format with `name` and `description` frontmatter, loaded on demand, used by everything under `skills/`. |
| [`grill-me` skill](https://github.com/mattpocock/skills) | Matt Pocock (credits the idea to Thariq Shihipar) | MIT | The practice behind [`knowledge/grill-me.md`](knowledge/grill-me.md): interview the user one question at a time, walking the decision tree until the design is settled. |
| [Contributor Covenant 2.1](https://www.contributor-covenant.org/) | Coraline Ada Ehmke and contributors | CC BY 4.0 | Adopted by reference as the [Code of Conduct](CODE_OF_CONDUCT.md). |
| [Superpowers](https://github.com/obra/superpowers) | Jesse Vincent | MIT | Testing guidance like code: watch an agent fail without it before claiming it helps, and test under pressure. Basis of the baseline-versus-pack design in [docs/evals.md](docs/evals.md). |
| [SkillsBench](https://arxiv.org/abs/2602.12670) | The SkillsBench authors | See upstream | Deterministic verifiers over full trajectories, and comparing runs with and without the guidance. |
| [skill-creator](https://github.com/anthropics/skills) | Anthropic | See upstream | Eval cases as prompts with assertions, run several times to measure variance. |
| [Spec Kit](https://github.com/github/spec-kit) | GitHub | MIT | Persisting the approved specification as a file in the repository, adopted as the opt-in persisted contract in [`knowledge/intake.md`](knowledge/intake.md). |
