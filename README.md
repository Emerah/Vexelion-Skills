# Vexelion Skills

The Vexelion pack is a set of agent skills that prepare a workspace, keep project guidance current, and handle milestones, pull requests and GitHub releases.

The pack also supports agent-driven self-learning and helps you develop coding standards. After you give feedback, run `/record-corrections`. The agent proposes lessons about tools and workflows for `SELF_LEARNING.md` and coding rules for `CODING_STANDARDS.md`. It saves only the entries you approve.

See the [releases](https://github.com/Emerah/Vexelion-Skills/releases) for what changed in each version.

## Requirements

- Git (2.38 or later for `/merge-pr`)
- Python 3.9 or later as `python3`, for `/setup-vexelion-workspace`, `/to-github`, `/merge-pr` and `/to-github-release`
- Node.js 22.20.0 or later with `npx`
- [GitHub CLI](https://cli.github.com/) signed in with the `repo` scope. Run `gh auth login --hostname github.com --scopes repo`.
- Matt's skill pack, which the install script installs for you.
- A compatible agent. Tested in Claude Code and Codex sessions. Other agents that read skills from `.agents/skills/` should work too, but are untested.

## Install

**1. In your terminal**, run this from an empty directory or an existing project root.

```sh
curl -fsSL https://raw.githubusercontent.com/Emerah/Vexelion-Skills/main/initialize-workspace.sh | bash
```

The script checks Git, Node.js, `npx`, and GitHub CLI access. It initializes Git if needed, installs both packs, and pins the installed skills in `skills-lock.json`. You can stop here and use the skills. Installation leaves project documents and links untouched and makes no commit.

**2. In Claude Code or Codex**, open the same directory and run this command.

```text
/setup-vexelion-workspace
```

Setup creates a missing `README.md` with the project directory name and a missing `.gitignore` with `.DS_Store`. It preserves existing files and links at both paths. It publishes a private GitHub repository if there's no `origin`, configures Matt's skills, then seeds four project documents (`AGENTS.md`, `ARCHITECTURE.md`, `CODING_STANDARDS.md`, and `SELF_LEARNING.md`). It commits and pushes the result.

Setup links `CLAUDE.md` to `AGENTS.md` by default. If only one exists, setup links the missing name to it. With two independent files, you can review a merge or keep both. Setup asks before adding to your guidance.

If your project has no license, choose one during setup or skip licensing. Setup asks for the required details and your approval before writing the full terms to `LICENSE`. It preserves existing licenses and asks before replacing an empty placeholder left by an older installer.

To resume interrupted setup, run `/setup-vexelion-workspace` again. It fills gaps in generated guidance and checks GitHub for completed work. Commit or stash unrelated changes before syncing. If an earlier installation left empty documents, setup can fill them too. Follow the update instructions below if you still have an older setup skill.

## Update

The install script installs the latest `main`, which can be newer than the last release. Running the script again adds missing skills but leaves installed ones as they are. To update those, run these commands from the project root.

**Commit your changes first.** Updating either pack replaces any edits you made to the skills being updated.

```sh
npx skills check             # list updates and local changes
npx skills update --project  # install the updates
```

## Skills

Use these skills in any order that fits your work.

| Skill | Purpose |
| --- | --- |
| `/setup-vexelion-workspace` | Prepare project files, offer a license choice, publish, configure Matt's skills and sync project guidance. |
| `/to-github` | Publish a repository to GitHub or pull and push the current branch. |
| `/to-architecture` | Map domains, layers and dependencies from an accepted spec or existing code. |
| `/to-milestones` | Group a spec's tickets into ordered milestones with verifiable outcomes. |
| `/to-pr` | Push the current branch and open a pull request or link to the existing one. |
| `/merge-pr` | Resolve review comments and failing checks, merge the pull request and sync `main`. |
| `/milestone-review` | Review a completed milestone against the spec, standards and architecture, then turn selected findings into tickets. |
| `/to-github-release` | Propose a version and release notes, then publish a tag and GitHub release on approval. |
| `/record-corrections` | Save approved corrections and rules in the appropriate project documents. |
| `/prune-docs` | Clean up agent instructions, architecture and coding standards with your approval. |

[Matt's skill pack](https://github.com/mattpocock/skills) is required. With it installed, you can follow his main workflow of `/grill-with-docs` → `/to-spec` → `/to-tickets` → `/implement`, which ends with `/code-review`. See his repository for details.

## License

[MIT](LICENSE.md). Matt's skills in `.agents/skills/` keep [their own MIT notice](THIRD_PARTY_NOTICES.md).
