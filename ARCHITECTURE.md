# Architecture

## Bird's-eye view

Vexelion prepares a Git workspace and installs two skill packs.
Claude Code and Codex run the same project workflows.
The [README](README.md) covers requirements, installation and the skills in the Vexelion pack.

## Codemap

- **Initiation.** [The installer](initialize-workspace.sh)
  checks prerequisites, initializes Git if needed and installs and pins both packs.
  [Workspace setup](skills/setup-vexelion-workspace/SKILL.md)
  inventories existing files and links, prepares the README, Git ignore rules
  and agent instructions, and offers an optional `LICENSE`.
  It coordinates publication, configuration, [document seeds](skills/setup-vexelion-workspace/templates/)
  and final sync. Reruns use project files, Git and GitHub to resume incomplete work.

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
  transfer commits.
  [Pull requests](skills/to-pr/SKILL.md) publish a branch
  for review. [Merging](skills/merge-pr/SKILL.md) settles
  every Claim, then merges and syncs `main`.
  [Releases](skills/to-github-release/SKILL.md) publish a
  tag and notes from a passing `main`.

## Invariants

- Only `/to-github` allows implicit invocation.
  `enforced by tests/test_pack.py`
- Each skill ships the same description for both harnesses.
  `enforced by tests/test_pack.py`
- Reinstallation preserves edited skills.
  `enforced by tests/test_initialize_workspace.py`

## Boundaries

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

- Each skill carries the approval, stop and reporting text
  from [the pack spec](https://github.com/Emerah/Vexelion-Skills/issues/17).
  `enforced by tests/test_pack.py`
- Scenario cases use the [runner](tests/scenarios/runner.py)
  for fixture isolation and harness invocation.
  `not yet enforced`
