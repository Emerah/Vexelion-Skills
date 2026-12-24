# Vexelion Skills

The **Vexelion pack** prepares a workspace for Claude Code or Codex, keeps project guidance current, and takes work from an accepted spec to a GitHub release.

[Matt's skill pack](https://github.com/mattpocock/skills) is a required dependency. The Vexelion pack is distributed only through `npx skills`. Initiation installs both packs for the project.

## Initiation

**1. In your terminal**, run this from an empty directory or an existing project root.

```sh
curl -fsSL https://raw.githubusercontent.com/Emerah/Vexelion-Skills/main/initialize-workspace.sh | bash
```

The script checks Git, Node.js, `npx`, and GitHub CLI access. It initializes Git if needed, creates missing files, and pins the installed skills in `skills-lock.json`. It makes no commit.

**2. In Claude Code or Codex**, open the same directory and run this command.

```text
/setup-vexelion-workspace
```

This publishes a private GitHub repository if there's no `origin`, configures Matt's skills, then seeds the four **Living documents** (`AGENTS.md`, `ARCHITECTURE.md`, `CODING_STANDARDS.md`, and `SELF_LEARNING.md`). It commits and pushes the result.

## Workflow

Read down the tables for the usual order. Choose the skills that fit your work. **Next** is the suggestion each Vexelion skill ends with. It never runs automatically.

### Start the workspace

The first skill handles the other two during Initiation. For existing code, map the architecture immediately. For a new project, agree on a spec first.

| Skill | Pack | Purpose | Next |
| --- | --- | --- | --- |
| `/setup-vexelion-workspace` | Vexelion | Finish Initiation after the script runs. | `/to-architecture` once you have code or an accepted spec |
| `/to-github` | Vexelion | Publish the repository or pull and push the current branch. | `/setup-matt-pocock-skills` after first publication |
| `/setup-matt-pocock-skills` | Matt | Configure the issue tracker, triage labels, and domain documentation. | |

### Define the work

| Skill | Pack | Purpose | Next |
| --- | --- | --- | --- |
| `/triage` | Matt | Verify incoming issues and prepare briefs for the right assignee. | |
| `/wayfinder` | Matt | Break a large planning effort into decisions you can resolve across sessions. | |
| `/research` | Matt | Investigate a question using primary sources and save the findings. | |
| `/prototype` | Matt | Test a design idea with a throwaway implementation. | |
| `/grilling` | Matt | Challenge assumptions by asking one question at a time. | |
| `/grill-me` | Matt | Interview you to sharpen a plan or design. | |
| `/grill-with-docs` | Matt | Interview you and capture domain terms and decisions as you go. | |
| `/domain-modeling` | Matt | Refine the domain model, glossary, and architecture decision records. | |
| `/codebase-design` | Matt | Design module interfaces and decide where to separate responsibilities. | |
| `/to-spec` | Matt | Turn the conversation into a spec on the issue tracker. | |
| `/to-architecture` | Vexelion | Map domains, layers, and dependencies in `ARCHITECTURE.md` from an accepted spec or existing code. | `/to-tickets` |
| `/to-tickets` | Matt | Split the spec into independently testable tickets and mark dependencies. | |
| `/to-milestones` | Vexelion | Group one spec's tickets into ordered Milestones, each with an outcome you can verify. | `/implement` |

### Implement and merge

Repeat for each ticket. Once all tickets in a Milestone are closed, review the whole Milestone on `main`.

| Skill | Pack | Purpose | Next |
| --- | --- | --- | --- |
| `/implement` | Matt | Build a piece of work from a spec or selected tickets. | |
| `/implement-spec` | Matt | Implement a spec from its published tickets. | |
| `/tdd` | Matt | Build behaviour one failing test at a time. | |
| `/diagnosing-bugs` | Matt | Reproduce a bug or slowdown and isolate its cause. | |
| `/code-review` | Matt | Check changes against the spec and the project's Coding Standards. | |
| `/pr` | Matt | Write the pull request description. | |
| `/to-pr` | Vexelion | Push the branch and open a pull request or link the existing one. | `/merge-pr` after review |
| `/merge-pr` | Vexelion | Verify and settle every Claim (unresolved review comment or failing check), then merge and sync `main`. | `/implement` for the next ticket or `/milestone-review` after the last |

### Review and release

| Skill | Pack | Purpose | Next |
| --- | --- | --- | --- |
| `/improve-codebase-architecture` | Matt | Generate an HTML report showing which module interfaces could be simpler. | |
| `/milestone-review` | Vexelion | Check the finished Milestone against the spec, standards, and architecture, then turn selected findings into tickets. | `/implement` for fixes or `/to-github-release` when ready to ship |
| `/to-github-release` | Vexelion | Propose a version and release notes, then publish the tag and GitHub release on approval. | `/triage` for the next round |

### Keep guidance current

Use these whenever a session reveals a correction or the documents need attention.

| Skill | Pack | Purpose | Next |
| --- | --- | --- | --- |
| `/retro` | Matt | Review a session and suggest improvements to the working environment. | |
| `/record-corrections` | Vexelion | Save approved corrections or stated rules as Coding Standards, Lessons about the environment, or architecture rules. | `/prune-docs` |
| `/prune-docs` | Vexelion | Apply approved cleanup to agent instructions, architecture, and standards while leaving `SELF_LEARNING.md` alone. | `/to-pr` after committing the edits |

### Get help during any step

| Skill | Pack | Purpose |
| --- | --- | --- |
| `/teach` | Matt | Learn a concept using examples from your workspace. |
| `/wait-what` | Matt | Ask the agent to explain its last message another way. |
| `/wizard` | Matt | Generate an interactive Bash guide for steps that need human input. |
| `/writing-for-agents` | Matt | Write or revise skills and instructions for agents. |
| `/handoff` | Matt | Capture the context another agent needs to continue the work. |

## Run skill scenarios

Run these on demand from the repo root. Each selected case starts a new project and a paid Claude Code or Codex session. CI skips the scenarios.

```sh
python3.12 tests/scenarios/run.py                             # all cases in both harnesses
python3.12 tests/scenarios/run.py to-pr --harness claude      # one skill
python3.12 tests/scenarios/run.py to-pr/fresh --harness codex # one case
python3.12 tests/scenarios/run.py to-pr/dirty                # local Git only
```

Install Git and sign in to each selected CLI with `claude auth login` or `codex login`. Only `to-pr/dirty` uses a local bare remote. All other cases also require GitHub CLI on github.com with classic `repo` and `delete_repo` scopes. Run `gh auth login -h github.com -s repo,delete_repo` or refresh an existing login with `gh auth refresh -h github.com -s repo,delete_repo`. Preflight checks the entire selection before creating any fixtures.

Use a dedicated test account and trusted skills. These scopes can modify and delete other repositories accessible to the account. Each GitHub case targets a new private `vexelion-scenario-<uuid>` repository under the signed-in account. For `to-github/publish`, the skill creates the repository and sets `origin`. Cleanup requires a matching marker file and private visibility. If publication stops before the push, inspect the printed repository name for an empty repo. The runner checks the repository ID before deletion, including on failure. After a hard kill or network outage, check the printed name and ID for leftovers.

Each run prints the agent's answer and PASS or FAIL for each case. Any failure returns a nonzero exit status. To check the runner offline with stand-ins, run `python3.12 -B -m unittest discover -s tests/scenarios`.

### Add a scenario

1. Write a function in `tests/scenarios/` like the ones in [to_pr.py](tests/scenarios/to_pr.py). The fixture starts on `main` with the selected skills committed. Set up the starting state with `f.path`, `f.git(...)`, `f.commit(message)` and `f.command(...)`. GitHub fixtures start with an origin unless the fixture mode is `"publish"`.
2. Call `f.invoke("optional instructions")`. For an approval case, pass `reply="yes"` or `reply="no"` to send a second turn in the same session. Pass a list such as `reply=["yes", "1,3"]` to answer several questions in order. Register separate cases for each answer. Check the returned output and resulting files, refs or GitHub state. Raise an assertion with the expected outcome on failure.
3. Register `"skill/case": (function, needs_github, ("dependency",))` in [run.py](tests/scenarios/run.py). Use `"publish"` in place of `True` to test repo creation. Use `()` for no dependencies. The runner copies skills from `skills/` or Matt's pack in `.agents/skills/` and links them under `.claude/skills/`. Run the new case in both harnesses.
