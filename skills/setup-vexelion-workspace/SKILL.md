---
name: setup-vexelion-workspace
description: Publish the workspace, configure Matt's skills and seed project guidance.
disable-model-invocation: true
---

Finish Initiation from the project root. A **Living document** is project guidance maintained as work progresses. A **Coding Standard** records how to write code. A **Lesson** records a repeatable environment mistake and its fix.

Resume from the files, Git and GitHub. Fill gaps only. Preserve existing text, edits and symlinks. Resolve instruction links and edit each distinct target once. Stop before writing if an instruction path is broken, points outside the workspace or resolves to a non-file.

## 1. Check initialization

When a precondition fails, stop before changing anything and print two lines: `<what is wrong>` / `Fix: <the command or action that fixes it>`.

Require a Git workspace and a root `skills-lock.json` with entries for `setup-matt-pocock-skills` and `setup-vexelion-workspace`. If missing, report that initialization is incomplete. Use this exact Fix line and end there.

`Fix: curl -fsSL https://raw.githubusercontent.com/Emerah/Vexelion-Skills/main/initialize-workspace.sh | bash`

Before writing, inventory existing project files and symlinks, including their targets. Record which files contain user content. Keep that distinction through Matt's setup and seeding. On interrupted runs, compare existing sections with this skill's templates. A file containing only generated sections (even a partial seed) or Matt's generated block is still setup output. Distinguish project code from scaffold files and installed skills.

Check staged, unstaged and untracked paths before preparing files. An initial publication includes the project contents and installed packs. For an existing origin, stop before writing if unrelated edits would prevent a clean sync. Name the paths and give a Fix line suggesting the user commit or stash those edits first. Leave the index and working tree intact.

If `AGENTS.md` and `CLAUDE.md` are independent regular files, show the full merged text preserving both originals and ask separately whether to merge into `AGENTS.md` and link `CLAUDE.md` to it. Wait for the answer before publication or configuration.

- On yes, write and verify both originals in `AGENTS.md` before running `ln -sf AGENTS.md CLAUDE.md`. Treat the result as user content if either file had any.
- On refusal, keep both real files. Use **both** as independent targets in steps 3 and 4, overriding Matt's preference for `CLAUDE.md`. Keep each file's own text in place.
- Merge approval covers only the merge. If resuming a partially applied merge, preserve each original once.

Keep existing links intact. If they lead to separate targets, follow the refusal path for those targets.

## 2. Prepare files and publish

From the project root run `bash .agents/skills/setup-vexelion-workspace/scripts/prepare-workspace.sh` even if `origin` exists. It creates a missing `README.md` with the directory name as its heading and a missing `.gitignore` with `.DS_Store`. Preserve existing files and links, including dangling links. Stop on failure. Include new files in publication or the final sync.

The helper also links the missing instruction name to the existing file. When both are absent it copies [AGENTS.md](templates/AGENTS.md) and links `CLAUDE.md` to it. It fills zero-byte Living documents, including each empty instruction target, with their templates. Before first publication verify that every existing Living document and instruction target is populated. Stop if any remain empty. Never create empty placeholders.

### Optional license

Before publication or configuration, stop if a leftover `.vexelion-license.tmp` needs review. Check the project root and metadata for governing terms, including LICENSE variants and COPYING. Ignore bundled dependencies' own licenses.

- Populated regular `LICENSE` beside a zero-byte regular `LICENSE.md` can indicate an interrupted move. Show that only the empty file would be removed and ask “Remove empty LICENSE.md? (yes/no)”. Only on yes run `bash .agents/skills/setup-vexelion-workspace/scripts/prepare-workspace.sh cleanup-license` and verify unchanged terms. On refusal keep both. Continue to publication without requesting another license.
- Other existing terms or license links: preserve them in place and proceed to publication without adding another license.
- No license or only a zero-byte regular `LICENSE.md` or `LICENSE`: ask which license and version to use or whether to **skip**. Wait for the reply. On skip leave all license paths untouched and continue to publication.

Collect every missing detail, including copyright year and holder when required. Never infer terms or ownership. For MIT fill [the MIT template](templates/MIT.txt) verbatim. For other choices use the complete official text for the selected version. If unavailable, ask for the text or offer to skip. Show the complete filled terms and ask approval to create `LICENSE`. For a placeholder, name it and explicitly request its removal or replacement in that same question.

Only on approval, write the verified text to a previously absent `.vexelion-license.tmp` in the project root, then run `bash .agents/skills/setup-vexelion-workspace/scripts/prepare-workspace.sh license`. For an approved placeholder replacement append its exact name (`LICENSE.md` or `LICENSE`) to the command. Stop on error or an unexpected temporary file. Verify one populated extensionless `LICENSE` matches the preview, with no temporary file left. Include the approved changes in publication or sync. On refusal leave all license paths untouched and continue to publication.

### Publish

If `git remote` lists `origin`, skip publication. Otherwise call the Skill tool with "to-github" to publish the initialized workspace. Where the tool is unavailable, follow `.agents/skills/to-github/SKILL.md` directly. On either call to to-github, relay a stop immediately and resume setup only on success.

Verify `gh repo view` reaches the origin repository before configuring it.

## 3. Configure Matt's skills

Read `.agents/skills/setup-matt-pocock-skills/SKILL.md` and follow it in place, resolving its templates beside that file. Never try the Skill tool for this user-only skill.

Treat GitHub Issues, default triage labels and single-context domain docs as answered. Use the resolved instruction targets from step 2. Insert a new block before the first generated section so the seed follows the complete block. Check the Agent skills block, its three linked docs and the actual repository labels independently. Skip completed work.

For missing configuration, include the exact draft in the same final reply as the approval question. Name every target file and show the exact `## Agent skills` additions for each (show identical additions once), each new document by path with its contents or a link to the exact draft, and missing labels. Ask for this configuration as one change.

Wait for approval before writing or creating labels. If declined, leave the draft unapplied and stop. Verify each label and each pointer to a populated document.

## 4. Seed the Living documents

Read these templates relative to this skill. Copy their Markdown verbatim. Create missing documents with their full template content. Fill missing sections directly in missing, empty or generated-only files without another approval. For files with user content, collect the remaining additions below into one approval request after Matt's setup. Show the exact Markdown by path in the reply with the question, one numbered item per file. Wait before writing any of these additions. Apply only the user's selections and report declined items under **Skipped**. Continue to sync approved work even if all seeds are declined.

- [AGENTS.md](templates/AGENTS.md) — first check whether the file ends in an exact truncated template prefix, including a partial heading or body. Complete that prefix by appending only its missing suffix. For other sections match by level-two heading alone and preserve edited bodies verbatim. Insert absent sections in template order after the complete `## Agent skills` block.
- [ARCHITECTURE.md](templates/ARCHITECTURE.md), [CODING_STANDARDS.md](templates/CODING_STANDARDS.md) and [SELF_LEARNING.md](templates/SELF_LEARNING.md) — keep existing headers, including edited ones. Complete an exact truncated template prefix by appending only its missing suffix. A title alone in a document with user content does not establish the entry format. Where the header is absent, offer to prepend the template and a blank line, preserving the original bytes underneath.

Verify every accepted section appears once and the seed files match the templates wherever written.

## 5. Sync and report

Check the diff against the approved drafts and automatic seeds. Resolve any discrepancy before pushing. Keep unrelated edits out of both transfers. If they prevent a clean transfer under `/to-github`, stop and identify them. Call "to-github" as in step 2, explicitly requesting a commit of outstanding setup output and a sync, including any unpushed setup commit. Skip if clean and the remote branch already matches HEAD. Verify the pushed tip matches HEAD.

End with these lines, leaving out any that are empty: **Done**: <what changed, with links> / **Skipped**: <what was left out, and why> / **Next**: `/<skill>`: <one-line reason>.

Link the published branch. For **Next** suggest `/to-architecture` once a spec is accepted for a new project, or now to map existing code. Never run it here.

## Approval

Show the exact change first: the diff, the issue text, or the release notes. Then ask one question, in a paragraph of its own: "<Action> <target>? (yes/no)". Go ahead only on a clear "yes". On any other reply, change nothing and say so. For several items, number them and ask: "Which should I apply? Reply with numbers, `all`, or `none`."
