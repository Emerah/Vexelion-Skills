# Depend on Matt's skill pack, distributed only through `npx skills`

The Vexelion pack calls skills from **Matt's skill pack** by their plain names (`/pr`, `/retro`, `/code-review`) instead of re-implementing them. Initiation installs 25 named skills from Matt's skill pack with `npx skills add`, and each project's `skills-lock.json` pins the commit it got. Both packs are distributed only through `npx skills`, not as Claude Code or Codex plugins. Plugin installs prefix skill names (`/mattpocock-skills:grilling`), which would break calls by plain name. Plugin dependencies also exist only in Claude Code, and Matt's release tags don't use the form Claude Code needs for version ranges.

## Considered Options

- **Self-contained pack**: rejected; it would duplicate Matt's skills, and the project rule is to reuse them, never fork them.
- **`package.json` `skills` list + `npx skills sync`**: gives a real transitive dependency, but adds a `package.json` to projects that don't use Node, and `sync` is a newer command.
- **Claude Code plugin with `dependencies`**: rejected for the reasons above.
