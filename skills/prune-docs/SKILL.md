---
name: prune-docs
description: Propose cleanup of your agent instructions, architecture and standards, and apply what you approve.
disable-model-invocation: true
---

Prune the **Living documents**, the project references that grow and shrink as the project evolves. Work from the documents and the workspace alone, and change only what the user approves.

## Scope

| Access | Documents |
| --- | --- |
| Edit | `AGENTS.md`, `ARCHITECTURE.md`, `CODING_STANDARDS.md` and the standards files it points to (usually `docs/standards/`) |
| Read as evidence | `GLOSSARY.md`, `docs/adr/`, `docs/agents/`, code and configuration |
| Leave unread | `SELF_LEARNING.md` |

`CLAUDE.md` is normally a symlink to `AGENTS.md`, or the reverse. Edit the real file and keep the link. If both are real files, leave `CLAUDE.md` alone and report it under **Skipped**.

## Preconditions

Require `AGENTS.md`, `ARCHITECTURE.md` and `CODING_STANDARDS.md`. If any is missing, the fix is `/setup-vexelion-workspace`.

When a precondition fails, stop before changing anything and print two lines: `<what is wrong>` / `Fix: <the command or action that fixes it>`.

## Inspect

Read the editable documents, `GLOSSARY.md`, `docs/adr/` and `docs/agents/` in full, and consult code and configuration as evidence. Test each line, link and entry of the editable documents against this table, and each link in the others. The inspection is done when every one has passed, become part of an item, or been noted to report.

| Problem | Test | Proposal |
| --- | --- | --- |
| **Duplicate** | Another document, or a file the agent can cheaply look up, already states the same meaning | Keep the copy in the document that owns the subject and delete the other, or reduce it to a pointer |
| **Sediment** | It describes something finished, replaced or gone, confirmed by looking in the workspace | Delete it, or correct the part that is stale |
| **No-op** | An agent would do the same without the instruction | Delete the whole sentence |
| **Broken link** | The relative target or anchor doesn't exist | Point it at the target's new location. If there is none, remove the link and keep any text that still stands |
| **Misplaced layering rule** | A layering or dependency rule sits outside `ARCHITECTURE.md` | Move it to `ARCHITECTURE.md` |
| **Over the cap** | `AGENTS.md` is longer than about 100 lines | Reduce its longest reference passages to pointers until it fits |

**Owners.** Terms belong to `GLOSSARY.md`, decision history to `docs/adr/`, tracker and triage details to `docs/agents/`, layering to `ARCHITECTURE.md`, and code rules to `CODING_STANDARDS.md`. `AGENTS.md` holds pointers and the few instructions that must fire every session.

**What passes.** These earn their place:

- Document headers, including entry formats and the "Not mapped yet" line.
- Pointers with a short summary of their target, including the `## Agent skills` block.
- The `AGENTS.md` sections on architecture, confirming seams and recording corrections.
- A **Coding Standard**, a rule about how this project's code is written, that asks for something specific. It records a choice the user made, so age or agreement with common practice is no reason to remove it.

**Report only.** List these under **Skipped** with their location:

- Drift between the map and the code, for `/to-architecture` to settle. Planned components are not drift.
- Code rules in `AGENTS.md` that no standard covers, for `/record-corrections` to record, since this skill adds no Coding Standards.
- Broken links in read-only documents.

## Draft

Turn each problem into one item that can be applied or refused on its own. Give a passage with several problems a single item, and keep both halves of a move together.

- **Moved layering rules** become one line under `## Boundaries`, created if missing, or beside related rules. Tag the line `enforced by <check>` naming a check you verified, otherwise `not yet enforced`. If the map already has the rule, only delete the misplaced copy.
- **Deletions** take a heading with them when nothing is left under it, and update links to it.
- **The cap** is measured with every item applied. If `AGENTS.md` still doesn't fit, say what remains and which passages need a home the user must choose.
- **Structure** stays as it is: section order, headings and file splits change only when the user asks for a restructure, which is then an item too.

## Approval

If there are no items, say the documents are already lean and go to the closing report. Otherwise number the items in one sequence across all files. Give each its problem, its file and line, the evidence, and its diff. Shorten a long deletion to its first and last lines and the line count. State the length of `AGENTS.md` now and with every item applied.

Show the exact change first: the diff, the issue text, or the release notes. Then ask one question, in a paragraph of its own: "<Action> <target>? (yes/no)". Go ahead only on a clear "yes". On any other reply, change nothing and say so. For several items, number them and ask: "Which should I apply? Reply with numbers, `all`, or `none`."

Apply the picked items exactly as shown. Check that the resulting changes hold the picked items and nothing else and that their links resolve, then leave them uncommitted.

## Closing report

Name each refused item under **Skipped** by its subject and file, so the report makes sense without the list, and say so if `AGENTS.md` is still over the cap. If anything was applied, suggest `/to-pr` once the edits are committed on a branch. Otherwise omit both **Done** and **Next**.

End with these lines, leaving out any that are empty: **Done**: <what changed, with links> / **Skipped**: <what was left out, and why> / **Next**: `/<skill>`: <one-line reason>.
