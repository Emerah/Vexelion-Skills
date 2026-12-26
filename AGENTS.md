## Conventions

- when a ticket has a parent issue, read it before executing the ticket.
- when writing PR body, use skill `pr`
- call python3 with `python3.12` instead
- check off the acceptance criteria boxes when closing an issue.


## Scenario runs

- During development and CI, run **zero paid sessions**. Use the [offline checks](tests/scenarios/README.md).
- Before release, choose one representative scenario. Tell the user the case, harnesses and session count and obtain explicit approval before starting.
- Across the entire release, use at most two paid sessions, one each for Claude Code and Codex. Record each attempt and result. Failures count. Never retry.

## Agent skills

### Issue tracker

Issues live in GitHub Issues for `Emerah/Vexelion-Skills`, managed with the `gh` CLI. See `docs/agents/issue-tracker.md`.

### Triage labels

Default vocabulary: `needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: one `GLOSSARY.md` and `docs/adr/` at the repo root. See `docs/agents/domain.md`.

## Architecture

Read `ARCHITECTURE.md` before adding a module or a dependency between modules: it maps the domains, layers and permitted dependencies.
