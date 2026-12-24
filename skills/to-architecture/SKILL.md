---
name: to-architecture
description: Map an accepted spec or existing code in ARCHITECTURE.md.
disable-model-invocation: true
---

Maintain the root `ARCHITECTURE.md` as a **Living document**, a project reference updated as the design evolves. Propose the entire edit in chat before writing anything.

## Choose the source

- **Accepted spec** (before `/to-tickets`). Read the full spec the user identifies or supplies. For an issue, follow the project's issue tracker instructions to fetch it and its amendments. If the reference is unclear or inaccessible, ask for the issue link or text. Keep planned components distinct from implemented ones.
- **No spec**. Trace the project's entry points, imports, interfaces and configuration. Use the code as the source of truth, including when refreshing a stale map. Exclude installed dependencies from the project's domains.
- If neither source is available, request an accepted spec or a checkout with code.

When a precondition fails, stop before changing anything and print two lines: `<what is wrong>` / `Fix: <the command or action that fixes it>`.

## Prepare the edit

1. Read the current map and `AGENTS.md` if present. Inspect relevant checks and linked docs. For an empty or missing map start with `# Architecture`. Preserve the existing header and remove the entire “Not mapped yet” seed line.
2. Merge each new domain, layer and dependency into its section once. Preserve existing content and structure. Flag spec conflicts for the user instead of replacing an existing design. On a code refresh, correct stale descriptions and edges in place. Report violations of explicit constraints separately so drift does not silently become policy.
3. Check the map against the five sections below. Cross-link relevant docs and source paths. Verify every link target and anchor. Use plain text for planned paths that do not exist yet.
4. If `AGENTS.md` lacks an architecture pointer, include this addition under `## Architecture` (create the file or heading if missing):

   Read `ARCHITECTURE.md` before adding a module or a dependency between modules: it maps the domains, layers and permitted dependencies.

## Map structure

- **Bird's-eye view** — what the system does and how work flows through it.
- **Codemap** — each domain, its layers and their responsibilities, with paths to the main entry points.
- **Invariants** — properties that must hold across changes.
- **Boundaries** — permitted dependency directions within and between domains. Use `A → B` for “A depends on B”.
- **Cross-cutting concerns** — name the single entry point for each shared concern and how callers reach it. Flag gaps when no single entry point exists.

Tag every rule inline with `enforced by <check>` naming a verified check that catches violations, or `not yet enforced`. State uncertainties explicitly. Leave terms to the glossary, decision history to ADRs and code rules to the coding standards.

## Approval

Treat the map and its pointer as one change. If already current, report that and skip approval. Otherwise show the complete diff for both files in the reply and wait.

Show the exact change first: the diff, the issue text, or the release notes. Then ask one question, in a paragraph of its own: "<Action> <target>? (yes/no)". Go ahead only on a clear "yes". On any other reply, change nothing and say so. For several items, number them and ask: "Which should I apply? Reply with numbers, `all`, or `none`."

Apply only the approved diff. Verify the resulting files match the proposal and all links resolve.

## Closing report

Suggest `/to-tickets` to split an accepted spec after mapping it. Omit **Next** when there is no spec to ticket or the edit was declined.

End with these lines, leaving out any that are empty: **Done**: <what changed, with links> / **Skipped**: <what was left out, and why> / **Next**: `/<skill>`: <one-line reason>.
