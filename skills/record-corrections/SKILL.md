---
name: record-corrections
description: Propose updates to project guidance when the user corrects an agent mistake, states a reusable project rule, or asks to review a session for corrections.
---

Turn corrections into entries in the **Living documents**, the project references `AGENTS.md`, `ARCHITECTURE.md`, `CODING_STANDARDS.md` and `SELF_LEARNING.md`. Propose every entry in chat and write only what the user picks.

## Preconditions

Require `ARCHITECTURE.md`, plus `CODING_STANDARDS.md` and `SELF_LEARNING.md` with an entry format in their headers. If any is missing, the fix is `/setup-vexelion-workspace`.

When a precondition fails, stop before changing anything and print two lines: `<what is wrong>` / `Fix: <the command or action that fixes it>`.

## Collect

- **The user corrected a mistake or stated a rule**. Consider only the corrections and rules in that message. Sweep the session too only if asked.
- **Otherwise, sweep a session**: the current one, or the one the user names. Read a named session, or turns lost to compaction, from the harness's logs (Claude Code: `~/.claude/projects/`, Codex: `~/.codex/sessions/`). If a named session can't be found, ask for its ID or path.

Go through every user turn for corrections, and every failed approach of your own to the environment. The sweep is done when each one is a candidate, including those acknowledged or fixed at the time.

## Sort

Give each candidate one destination by its subject:

| Subject | Destination |
| --- | --- |
| How code is written | A **Coding Standard**, a rule about this project's code, in `CODING_STANDARDS.md` |
| Use of the environment (tooling, configuration, process, sandboxing), if a fresh agent would repeat the mistake | A **Lesson**, a correction awaiting the user's review, in `SELF_LEARNING.md` |
| Layering or dependency direction | A rule in `ARCHITECTURE.md`, tagged `not yet enforced` |
| A rename with a general rule behind it | A Coding Standard stating the general rule |
| A rename that settles a domain word | A term in `GLOSSARY.md` |
| Any other rename | Skip as a one-off name |

Then skip each candidate whose meaning is already covered by one of the documents above, a standards file they point to, `AGENTS.md`, or a configured check (linter, type checker, test, CI). Search all of them for every candidate, and note what covers each one you skip.

## Draft

Write each remaining candidate as the exact text to insert, dated today where the format has a date:

- **Coding Standards and Lessons** follow the format and placement in the header of the project's own file. If a language section is only a pointer, the entry goes in the file it points to, in the same format.
- **Architecture rules** are one line under `## Boundaries`, created if missing, or beside related rules if the map already has a place for them. Leave the rest of the map, including any "Not mapped yet" line, to `/to-architecture`.
- **Glossary terms** match the existing entries. If there is no `GLOSSARY.md`, follow `.agents/skills/domain-modeling/GLOSSARY-FORMAT.md`.

**Long language sections.** On every run, count the lines of each `## <Language>` section in `CODING_STANDARDS.md`, including its drafted entries. For one past about 150 lines, add a separate item: move the section's entries unchanged to `docs/standards/<language>.md`, under a `# <Language>` title, and leave the heading in the root with a link to that file. `## General` stays in the root. Show the new root section and name the entries that move instead of repeating them.

## Approval

If there are no items, go to the closing report. Otherwise list the skipped candidates with reasons, then the items, each with its target file and full text. With several items, number them in one sequence across all files. A stated rule needs approval too.

Show the exact change first: the diff, the issue text, or the release notes. Then ask one question, in a paragraph of its own: "<Action> <target>? (yes/no)". Go ahead only on a clear "yes". On any other reply, change nothing and say so. For several items, number them and ask: "Which should I apply? Reply with numbers, `all`, or `none`."

Write the picked items exactly as shown. When a move and a new entry for the same section are both picked, put the entry in the new file. Check that the diff holds the picked items and nothing else, and leave it uncommitted.

## Closing report

List unpicked items under **Skipped**. If anything was written, suggest `/prune-docs` to clean up the documents. Otherwise omit **Next**.

End with these lines, leaving out any that are empty: **Done**: <what changed, with links> / **Skipped**: <what was left out, and why> / **Next**: `/<skill>`: <one-line reason>.
