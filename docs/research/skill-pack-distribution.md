# How skill packs are distributed and declare dependencies

Research for issue #2 (map: #1). Researched 2026-12-18 against primary sources. Pinned refs: `vercel-labs/skills` at `97dc068`, `mattpocock/skills` at `61703f8` (the same commit our `skills-lock.json` records).

## TL;DR

- **Three distribution channels exist.** (1) The `skills` CLI (`npx skills add`, skills.sh) copies or links editable files into the project and records them in `skills-lock.json`. (2) Claude Code plugins (`.claude-plugin/plugin.json` + `marketplace.json`) are read-only and auto-updating. (3) Codex plugins read a root `plugin.json`, `.codex-plugin/plugin.json`, or fall back to `.claude-plugin/`. Matt Pocock ships through all three.
- **`npx skills add` has no dependency mechanism.** A pack can declare another pack in two ways: a `package.json` `skills` array consumed by `npx skills sync` (the skills-npm spec), or a Claude Code plugin `dependencies` array. The Agent Skills spec (`SKILL.md`) has no dependency field.
- **Install paths.** Codex reads `.agents/skills/` (cwd up to the repo root, plus `~/.agents/skills`). Claude Code reads only `.claude/skills/` (project, `~/.claude/skills`, plugins) and does not list `.agents/skills`. The `skills` CLI keeps one canonical copy in `.agents/skills/` and symlinks it into `.claude/skills/`. That is exactly this repo's layout, and both agents follow symlinks.

## 1. The `skills` CLI (vercel-labs/skills, skills.sh)

Source: [README](https://github.com/vercel-labs/skills), [docs/commands.md](https://github.com/vercel-labs/skills/blob/main/docs/commands.md), [docs/agents.md](https://github.com/vercel-labs/skills/blob/main/docs/agents.md), [docs/creating-skills.md](https://github.com/vercel-labs/skills/blob/main/docs/creating-skills.md).

- **Install.** `npx skills add <source>`. Sources can be `owner/repo`, `owner/repo@<tag|sha>`, a GitHub tree URL to one skill, a GitLab/Azure/any git URL, a local path, a well-known endpoint, or a direct `SKILL.md`/archive URL. Useful flags: `-a <agent>`, `-s <skill|glob>`, `-g` (global), `--copy`, `--rename`, `-y`, `--all`, `--exclude`, `--gitignore` ([commands.md › skills add](https://github.com/vercel-labs/skills/blob/main/docs/commands.md)).
- **Scope and method.** Project installs go to `./<agent>/skills/` by default and global installs go to `~/<agent>/skills/`. The default method is a symlink, which "Links each agent to one canonical copy". `--copy` gives an "Independent copy per agent (for environments without symlinks)" (commands.md › Scope and Methods).
- **Canonical dir.** "`.agents/skills/` holds the shared copy; targeting Claude Code ... adds links under `.claude/skills/`" (commands.md › skills sync). `skills install` "restores locked sources into `.agents/skills/` and links them into agent directories" (commands.md › skills install).
- **Per-agent paths** (docs/agents.md table):
  - Claude Code (`claude-code`): `.claude/skills/` and `~/.claude/skills/`.
  - Codex (`codex`) and about 45 others: `.agents/skills/` and `~/.agents/skills/`.
- **`skills-lock.json` (v2).** Each entry stores `source`, `sourceType`, `skillPath`, `commit` (for git), and `computedHash`, a SHA-256 over the installed folder. `install`/`sync` fetch the locked `commit`, `update` advances it, and `list`/`check` flag `modified`/`untracked`/`missing` ([README › lockfile](https://github.com/vercel-labs/skills); commands.md › skills list/check). In CI, `--frozen-lockfile` is the default and fails on any mismatch.
- **Team workflow (documented).** "add external skills with `skills add <owner/repo> --gitignore` so Git ignores only the installed copies. Commit your authored skills, `.gitignore`, and `skills-lock.json`, then run `skills install` after cloning" (commands.md › skills install). This is how authored and third-party skills can coexist in `.agents/skills/`.
- **Pack discovery (what makes a repo installable).** The CLI looks for a root `SKILL.md`, then `skills/`, `skills/.curated|.experimental|.system/`, `.agents/skills/`, `.claude/skills/`, and the other agent dirs. It walks up to 3 levels, so `skills/<category>/<name>/SKILL.md` works. It also reads skills listed in `.claude-plugin/marketplace.json` or `.claude-plugin/plugin.json`, and extra paths from `skills.sh.json` (creating-skills.md › Skill Discovery, Plugin Manifest Discovery, Custom Discovery Paths).
- **Collisions.** The CLI offers `--rename <name>` for one skill. Among discovery paths, "When two skills share a name, the first match wins" (creating-skills.md).

### Pack-on-pack dependencies via `package.json` (`skills sync`)

Source: commands.md › skills sync; [antfu/skills-npm SPEC.md](https://github.com/antfu/skills-npm/blob/main/SPEC.md); RFC [vercel-labs/skills#2323](https://github.com/vercel-labs/skills/issues/2323).

- A project or package can declare a top-level `"skills": [...]` array in `package.json`. Entries are `npm:<pkg>` (an installed npm package that ships `skills/<name>/SKILL.md`) or git sources such as `owner/repo@skill`. Object entries `{source, skills, ref}` are also allowed.
- "A package whose only content is a `skills` field is a **skills pack**." (SPEC.md). Installing that npm package and running `npx skills sync` installs the listed skills transitively, "as if the consumer had listed them directly".
- Entries "SHOULD pin a ref" (SPEC.md).
- Conflict precedence (commands.md):
  1. `skills add` installs are never shadowed.
  2. Direct dependencies beat transitive ones, and packaged skills beat git entries.
  3. Same-level collisions install neither.
- Sync records its entries in `skills-lock.json` and prunes removed ones. A `"prepare": "skills sync -y"` script automates it.
- **Implication for us.** A Vexelion `package.json` could carry `"skills": [{"source": "mattpocock/skills", "ref": "<sha>", "skills": [...]}]`. Consumers would then get Matt's skills alongside ours. The cost is an npm/Node toolchain (Node >= 22.20, per the README).

## 2. Claude Code

Sources: [Skills](https://code.claude.com/docs/en/skills), [Plugin manifest reference](https://code.claude.com/docs/en/plugins-reference), [Plugin dependencies](https://code.claude.com/docs/en/plugins/dependencies.md).

- **Skill locations.** Enterprise (managed dir), personal `~/.claude/skills/<name>/SKILL.md`, project `.claude/skills/<name>/SKILL.md`, nested `<subdir>/.claude/skills/`, `--add-dir` dirs, plugin `<plugin>/skills/<name>/SKILL.md`, and claude.ai synced skills. Project skills load from the start dir and every parent up to the repo root. `.agents/skills` is **not** listed.
- **Symlinks.** "A `<skill-name>` entry in the enterprise, personal, or project location can be a symlink to a directory elsewhere on disk. Claude Code reads `SKILL.md` from the target and loads the skill once even if several locations point at the same target." (Skills page).
- **Precedence.** "Enterprise over personal, and personal over project." Plugin skills are namespaced as `/plugin-name:skill-name`, so they never collide with standalone skills. They also don't share the bare name: Matt's plugin exposes `/mattpocock-skills:grilling`, not `/grilling`.
- **Plugins.** `.claude-plugin/plugin.json` sets `name` (required) and `skills` (a path or array of paths that adds to the default `skills/` scan). A repo becomes its own marketplace with `.claude-plugin/marketplace.json`. Plugins auto-update and are read-only for the user.
- **Plugin dependencies (first-class).** `"dependencies": ["name", "name@marketplace", {"name", "version": "^1.2", "marketplace"}]`. Missing dependencies auto-install on `claude plugin install`, `/reload-plugins`, marketplace auto-update, and similar operations. Version ranges resolve against git tags named `<plugin>--v<version>`. A plugin whose manifest holds only `name` + `dependencies` is a valid "bundle" (Plugin dependencies › Bundle plugins for a team).
- **Cross-marketplace caveat.** "By default, Claude Code doesn't install a dependency from a different marketplace than the declaring plugin's own." The root `marketplace.json` must list the other marketplace in `allowCrossMarketplaceDependenciesOn`. Otherwise a `plugin.json`-declared dependency is skipped "and `deploy-kit` then fails to load". Matt's plugin lives in `claude-plugins-official` (see section 4), so a Vexelion plugin depending on it needs `"allowCrossMarketplaceDependenciesOn": ["claude-plugins-official"]`, or `"mattpocock"` if it targets Matt's repo marketplace instead.

## 3. Codex (OpenAI)

Sources: [Build skills](https://learn.chatgpt.com/docs/build-skills) (redirected from developers.openai.com/codex/skills), [Build plugins](https://developers.openai.com/codex/plugins/build.md).

- **Skill locations.** `$CWD/.agents/skills`, then each parent up to `$REPO_ROOT/.agents/skills`, then `$HOME/.agents/skills`, admin `/etc/codex/skills`, and system (bundled `skill-creator`, `skill-installer`).
- **Symlinks.** "Codex supports symlinked skill folders and follows the symlink target when scanning these locations."
- **Duplicates.** "If two skills share the same `name`, Codex doesn't merge them; both can appear in skill selectors."
- **Per-skill dependencies.** `agents/openai.yaml` supports `dependencies.tools` (for example `type: "mcp"`), which covers tool/MCP dependencies only. It cannot declare dependencies on other skills.
- **Plugins.** The manifest is a root `plugin.json` with `extensions.com.openai`, or the legacy `.codex-plugin/plugin.json`. Codex "also accepts legacy and Claude-compatible manifests". Marketplaces live at `$REPO_ROOT/.agents/plugins/marketplace.json`, `~/.agents/plugins/marketplace.json`, or the legacy-compatible `$REPO_ROOT/.claude-plugin/marketplace.json`. Installs are cached at `~/.codex/plugins/cache/$MARKETPLACE/$PLUGIN/$VERSION/`. The Codex docs do not document plugin-to-plugin dependencies.

## 4. How Matt Pocock's pack is distributed (concrete precedent)

Sources: [mattpocock/skills README](https://github.com/mattpocock/skills), [.claude-plugin/plugin.json](https://github.com/mattpocock/skills/blob/main/.claude-plugin/plugin.json), [ADR 0002](https://github.com/mattpocock/skills/blob/main/.agents/adr/0002-ship-as-a-claude-code-plugin.md).

- **Install routes.**
  - Claude Code: `claude plugin install mattpocock-skills@claude-plugins-official`, through the official marketplace.
  - Codex: `codex plugin marketplace add mattpocock/skills` then `codex plugin add mattpocock-skills@mattpocock`.
  - Copilot and Gemini have their own routes.
  - Any agent: `npx skills@latest add mattpocock/skills -a <agent>`.
- The README warns: "Pick one per agent, because installing both gives you every skill twice."
- **Layout.** Skills live in buckets (`skills/engineering/`, `skills/productivity/`, plus `misc/`, `in-progress/`, and others that aren't shipped). `plugin.json` lists the 27 promoted skill dirs explicitly, and each skill also carries `agents/openai.yaml`. Plugin version 1.3.2.
- **Codex quirks (ADR 0002 updates).** Codex `main` now accepts a `skills` string array and "falls back to `.claude-plugin/` when there is no `.codex-plugin/`". Codex "copies the plugin tree into its cache and **drops symlinks**". Plugin packs must therefore contain real files, not symlinks.
- **Setup step.** The pack expects a one-time `/setup-matt-pocock-skills` per repo, which configures the issue tracker, labels, and docs location. This repo's `docs/agents/*.md` and `CLAUDE.md` "Agent skills" block are the output of that step.

## 5. This repo's current state, checked against the above

- `skills-lock.json` is `version: 2` with 25 entries. All are `sourceType: "github"`, `source: "mattpocock/skills"`, and pinned to `commit 61703f8`, which is the output of `npx skills add mattpocock/skills`.
- `.agents/skills/<name>/` holds the real files, the canonical copy that Codex reads directly.
- `.claude/skills/<name>` holds relative symlinks to `../../.agents/skills/<name>`, which is how the CLI targets `claude-code`. Claude Code follows them (Skills page).
- Teammates restore with `npx skills install`. CI should use `--frozen-lockfile` (the default when `CI` is set).

## 6. Options for "should Matt's skills be a dependency?" (input for grilling, not a decision)

| Option | Mechanism | Pros | Cons |
| --- | --- | --- | --- |
| A. Ask user to install separately | Our README says to run `npx skills add mattpocock/skills` or the plugin route | Zero coupling, no toolchain | Our skills break silently if theirs are missing or renamed |
| B. Vendor or pin via `skills-lock.json` in the consumer repo | Consumer runs `npx skills add` for both packs | Already how this repo works, and reproducible by commit | Each consumer wires it up, with no transitive declaration |
| C. `package.json` `skills` array + `skills sync` | skills-npm spec | Real transitive dependency, pinned ref, works for Claude and Codex | Requires Node/npm, and `sync` is newer (renamed from `experimental_sync` before 1.9) |
| D. Claude Code plugin with `dependencies` | `plugin.json` `dependencies` + `allowCrossMarketplaceDependenciesOn` | First-class, auto-installs, semver | Claude only (Codex has no documented plugin deps), names become `/plugin:skill`, and Matt's tags don't use the `<plugin>--v<ver>` form, so version ranges won't resolve against tags |
| E. Self-contained (no dependency) | Our skills don't call Matt's | Simplest distribution | Duplicates functionality |

Cross-cutting facts that affect the choice:

- Plugin skills are namespaced in Claude Code, so a skill that says "invoke `/grilling`" only resolves if the user installed Matt's pack the skills.sh way.
- Codex plugin installs drop symlinks.
- Installing a pack both ways duplicates every skill.

## Open questions not settled by the docs

- Whether `codex plugin marketplace add` resolves plugin-to-plugin dependencies. This is undocumented.
- Version-constrained dependency on Matt's plugin. As of 2026-12-18, `mattpocock/skills` tags are `v1.3.2`, `v1.3.1`, and so on, plus `mattpocock-skills@1.0.0`. None use the `mattpocock-skills--v<version>` form that Claude Code resolves ranges against (`gh api repos/mattpocock/skills/tags`). Option D would therefore need an unversioned dependency, or rely on load-time checks against the marketplace copy.
