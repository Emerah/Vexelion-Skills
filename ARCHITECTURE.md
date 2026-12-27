# Architecture

## Bird's-eye view

Vexelion prepares a Git workspace and installs two skill packs.
Claude Code and Codex run the same project workflows.
The [README](README.md) covers requirements, installation and the skills in the Vexelion pack.

Four skills delegate repeatable operations and verification
to bundled scripts
([#51](https://github.com/Emerah/Vexelion-Skills/issues/51)):

1. `/to-github`
2. `/merge-pr`
3. `/to-github-release`
4. `/setup-vexelion-workspace`

The agent interprets intent, makes judgments, obtains approvals
and reports results. The remaining six skills are unchanged.
See [ADR 0003](docs/adr/0003-script-repeatable-skill-operations.md).

## Codemap

- **Initiation.** [The installer](initialize-workspace.sh)
  checks prerequisites, initializes Git if needed and installs and pins both packs.
  [Workspace setup](skills/setup-vexelion-workspace/SKILL.md)
  inventories existing files and links, prepares the README, Git ignore rules
  and agent instructions, and offers an optional `LICENSE`.
  It coordinates publication, configuration, [document seeds](skills/setup-vexelion-workspace/templates/)
  and final sync. Reruns use project files, Git and GitHub to resume incomplete work.
  Its [workspace script](skills/setup-vexelion-workspace/scripts/workspace.py)
  checks files, edits and GitHub state, compares templates, applies
  approved changes, resumes interrupted setup and verifies the result.
  It calls the [preparation script](skills/setup-vexelion-workspace/scripts/prepare-workspace.sh)
  for initial files, instruction links and license operations.

- **Living documents.**
  [Architecture mapping](skills/to-architecture/SKILL.md)
  turns a spec or code into this map.
  [Correction capture](skills/record-corrections/SKILL.md)
  records approved feedback.
  [Pruning](skills/prune-docs/SKILL.md) removes what the
  guidance no longer needs.

- **Milestones.** [Grouping](skills/to-milestones/SKILL.md)
  places a spec's tickets in ordered GitHub milestones.
  [Milestone review](skills/milestone-review/SKILL.md)
  compares delivered work with the spec, standards and
  architecture, then offers follow-up issues.

- **GitHub operations.**
  [Publication and sync](skills/to-github/SKILL.md)
  transfer commits. Its [transfer script](skills/to-github/scripts/transfer.py)
  checks, scans, commits, transfers and verifies.
  [Pull requests](skills/to-pr/SKILL.md) publish a branch
  for review. [Merging](skills/merge-pr/SKILL.md) settles
  every Claim, then merges and syncs `main`. Its
  [merge script](skills/merge-pr/scripts/merge.py) gathers Claims,
  posts prepared outcomes, merges and cleans up.
  [Releases](skills/to-github-release/SKILL.md) publish a
  tag and notes from a passing `main`. Its
  [release script](skills/to-github-release/scripts/release.py) gathers
  the changes, calculates the version, waits for CI, publishes the
  approved proposal and verifies the tag.

## Invariants

- Only `/to-github`, `/to-pr` and `/record-corrections`
  allow implicit invocation.
  `enforced by tests/test_pack.py`
- Each skill ships the same description for both harnesses.
  `enforced by tests/test_pack.py`
- Reinstallation preserves edited skills.
  `enforced by tests/test_initialize_workspace.py`
- **Planned:** scripting preserves existing approval boundaries.
  Scripts recheck relevant state before applying approved changes.
  `not yet enforced`
- **Planned:** missing helpers and unexpected script failures
  stop the workflow. The agent reports recovery steps without
  manually reproducing the failed procedure.
  `not yet enforced`
- **Planned:** reruns inspect current state before repeating
  writes, preserving completed work.
  `not yet enforced`

## Boundaries

- **Planned:** skill instructions → bundled scripts →
  filesystem, Git and GitHub CLI.
  `not yet enforced`
- **Planned:** each scripted skill ships its own required helpers.
  Scripts cannot depend on another skill's installed scripts.
  Shared source may be bundled during development.
  `not yet enforced`
- **Planned:** scripts return control to the agent whenever
  judgment or user approval is required.
  `not yet enforced`
- Workspace setup → `/to-github` for publication and sync,
  and Matt's `/setup-matt-pocock-skills` for configuration.
  `not yet enforced`
- `/to-pr` → Matt's `/pr` for new PR bodies.
  `not yet enforced`
- `/merge-pr` → Matt's `/diagnosing-bugs` to verify Claims.
  `not yet enforced`
- `/record-corrections` → Matt's `/domain-modeling` for the
  format of a new glossary. `not yet enforced`
- `/milestone-review` → Matt's `/code-review` and
  `/improve-codebase-architecture` for analysis.
  Architecture edits stay with `/to-architecture`.
  `not yet enforced`

## Cross-cutting concerns

- **Planned:** each scripted skill exposes its script entry points
  through its own instructions. Bash handles straightforward
  command sequences and Python handles complex processing.
  `not yet enforced`
- Scripts keep intermediate output local and print one JSON
  object. `/to-github` sets the format for the planned scripts.
  `status` is `ok` or `decision` (exit 0), `stop` for a failed
  check (exit 3) or `error` for an unexpected failure (exit 1).
  Bad usage exits 2. `stop` and `error` carry `problem` and `fix`,
  plus `done` and `remaining` after partial progress.
  A `decision` returns a `state` fingerprint of what was reviewed.
  The script applies the choice only while that state still matches.
  Prerequisites are checked first and also reported as `stop`.
  `not yet enforced`
- **Planned:** offline tests exercise installed script commands
  against temporary workspaces and simulated external services,
  following the existing [workspace preparation tests](tests/test_prepare_workspace.py).
  `not yet enforced`
- Each skill carries the approval, stop and reporting text
  from [the pack spec](https://github.com/Emerah/Vexelion-Skills/issues/17).
  `enforced by tests/test_pack.py`
- Scenario cases use the [runner](tests/scenarios/runner.py)
  for fixture isolation and harness invocation.
  `not yet enforced`
