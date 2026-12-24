## Conventions

- when a ticket has a parent issue, read it before executing the ticket.
- when writing PR body, use skill `pr`
- call python3 with `python3.12` instead
- check off the acceptance criteria boxes when closing an issue.


## Scenario runs

Each scenario in `tests/scenarios/` starts a paid agent session. Keep runs to the minimum:

- One full pass per ticket: each of its scenarios once per harness. Tell the user the number of runs before starting.
- Read all the results and batch every fix before rerunning anything.
- After a failure, rerun only the failed case in the harness where it failed, once.
- After a skill edit, rerun only the cases it could affect, once. For wording polish, run only the free offline checks.
- For anything beyond this, including a second failure of the same case, stop and ask the user, giving the cause and the number of runs.

## Agent skills

### Issue tracker

Issues live in GitHub Issues for `Emerah/Vexelion-Skills`, managed with the `gh` CLI. See `docs/agents/issue-tracker.md`.

### Triage labels

Default vocabulary: `needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: one `GLOSSARY.md` and `docs/adr/` at the repo root. See `docs/agents/domain.md`.

## Architecture

Read `ARCHITECTURE.md` before adding a module or a dependency between modules: it maps the domains, layers and permitted dependencies.
