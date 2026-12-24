---
name: setup-vexelion-workspace
description: Publish the workspace, configure Matt's skills and seed project guidance.
disable-model-invocation: true
---

Finish Initiation from the project root. A **Living document** is project guidance maintained as work progresses. A **Coding Standard** records how to write code. A **Lesson** records a repeatable environment mistake and its fix.

Resume from the files, Git and GitHub. Fill gaps only. Preserve existing text, edits and symlinks. Resolve the instruction file symlink and edit its target once.

## 1. Check initialization

When a precondition fails, stop before changing anything and print two lines: `<what is wrong>` / `Fix: <the command or action that fixes it>`.

Require a Git workspace and a root `skills-lock.json` with entries for `setup-matt-pocock-skills` and `setup-vexelion-workspace`. If missing, report that initialization is incomplete. Use this exact Fix line and end there.

`Fix: curl -fsSL https://raw.githubusercontent.com/Emerah/Vexelion-Skills/main/initialize-workspace.sh | bash`

Identify user content per file. On interrupted runs, compare existing sections with this skill's templates. A file containing only generated sections (even a partial seed) or Matt's generated block is still setup output. Distinguish project code from scaffold files and installed skills.

If both instruction files are regular files, show the combined text and offer to merge them into `AGENTS.md` with `CLAUDE.md` linked to it. On approval verify the merged file before replacing the other with a relative symlink. If declined, keep both and apply steps 3 and 4 to each.

## 2. Publish

If `git remote` lists `origin`, skip publication. Otherwise call the Skill tool with "to-github" to publish the initialized workspace. Where the tool is unavailable, follow `.agents/skills/to-github/SKILL.md` directly. On either call to to-github, relay a stop immediately and resume setup only on success.

Verify `gh repo view` reaches the origin repository before configuring it.

## 3. Configure Matt's skills

Read `.agents/skills/setup-matt-pocock-skills/SKILL.md` and follow it in place, resolving its templates beside that file. Never try the Skill tool for this user-only skill.

Treat GitHub Issues, default triage labels and single-context domain docs as answered. Check the Agent skills block, its three linked docs and the actual repository labels independently. Skip completed work.

For missing configuration, include the exact draft in the same final reply as the approval question. Show the `## Agent skills` block, each new document by path with its contents or a link to the exact draft, and missing labels. Ask for this configuration as one change.

Wait for approval before writing or creating labels. If declined, leave the draft unapplied and stop. Verify each label and each pointer to a populated document.

## 4. Seed the Living documents

Read these templates relative to this skill. Copy their Markdown verbatim. Fill missing sections directly in missing, empty or generated-only files without another approval. For files containing user content before Initiation, show each proposed addition and apply only approved changes.

- [AGENTS.md](templates/AGENTS.md) — insert only sections whose level-two headings are absent, in template order after the complete `## Agent skills` block. Leave existing sections intact.
- [ARCHITECTURE.md](templates/ARCHITECTURE.md), [CODING_STANDARDS.md](templates/CODING_STANDARDS.md) and [SELF_LEARNING.md](templates/SELF_LEARNING.md) — keep existing headers, including edited ones. For a populated file lacking its seed header, offer to prepend it.

Verify every accepted section appears once and the seed files match the templates wherever written.

## 5. Sync and report

Review the diff. Keep unrelated edits out of the setup commit. Call "to-github" as in step 2, explicitly requesting a commit of outstanding setup output and a sync, including any unpushed setup commit. Skip if clean and the remote branch already matches HEAD. Verify the pushed tip matches HEAD.

End with these lines, leaving out any that are empty: **Done**: <what changed, with links> / **Skipped**: <what was left out, and why> / **Next**: `/<skill>`: <one-line reason>.

Link the published branch. For **Next** suggest `/to-architecture` once a spec is accepted for a new project, or now to map existing code. Never run it here.

## Approval

Show the exact change first: the diff, the issue text, or the release notes. Then ask one question, in a paragraph of its own: "<Action> <target>? (yes/no)". Go ahead only on a clear "yes". On any other reply, change nothing and say so. For several items, number them and ask: "Which should I apply? Reply with numbers, `all`, or `none`."
