# Run skill scenarios

## Development and CI

Run only free offline checks during development and CI. From the repository root, run the scenario tests with scripted stand-ins.

```sh
python3.12 -B -m unittest discover -s tests/scenarios
```

## Optional paid check before release

Choose one representative case from [run.py](run.py). Obtain explicit user approval for the case, harnesses and number of sessions. The entire release has a budget of **two sessions total**, at most one per harness. Check prior attempts and record each session and outcome. The runner limits a single invocation and does not track earlier commands. Failed attempts count. Do not retry.

For example, this command uses the whole release budget.

```sh
python3.12 tests/scenarios/run.py to-pr/dirty --paid-release --harness both
```

Use `--harness claude` or `--harness codex` for one session. The runner requires an exact `skill/case` and resumes that session for follow-up requests and replies. Publication cases also require `--publication`.

## v0.2.0 live checks

Three sessions are accounted for, including one explicitly approved exception to the two-session limit. No retries remain.

- Claude Code publication was interrupted after startup. Two fixture failures occurred before session startup. See [PR #48](https://github.com/Emerah/Vexelion-Skills/pull/48).
- Codex passed `setup-vexelion-workspace/local-recovery` in 68 seconds in one post-release session. The final usage report showed 236,341 input tokens (211,440 cached) and 1,811 output tokens. The case checked local file creation, interrupted setup, preservation of a project note, MIT approval and a clean second pass. It skipped publication, Matt's configuration and sync.
- Claude Code passed the same `setup-vexelion-workspace/local-recovery` case in 77 seconds in the additional post-release session. The runner allowed the local preparation and license commands without granting GitHub CLI permissions. The second pass left the working tree clean and HEAD unchanged.

## Fixtures and access

| Fixture | GitHub | Use for |
| --- | --- | --- |
| `local` | None | Skills that only need files and Git. |
| `workspace` | Private `vexelion-test-workspace` | Branches, issues, pull requests and milestones. |
| `releases` | Private `vexelion-test-releases` | Tags and releases. Never open a pull request here. The baseline has one merged pull request closing one issue. |
| `publication` | New private `vexelion-scenario-<uuid>` | Creating a repo. Requires `--publication`. |

Install Git and sign in to each selected CLI with `claude auth login` or `codex login`. Every fixture except `local` also needs GitHub CLI on github.com with the classic `repo` scope. `--publication` adds `delete_repo`. Run `gh auth refresh -h github.com -s repo,delete_repo` to add both. Preflight checks the entire selection before anything starts.

The `workspace` and `releases` repos are private to the maintainer. Contributors can run the `local` and `publication` cases, selecting them by name. [run.py](run.py) lists each case's fixture.

## Safety and cleanup

Agents under test use your GitHub login, so its scopes also reach your other repositories. Run only trusted skills.

**Persistent repos.** Before each case the runner checks the name, ID and private visibility pinned in [runner.py](runner.py). It then moves `main` to the pinned baseline commit, closes open issues and pull requests, and deletes other branches, tags, releases, milestones and custom labels. The state left by the last case stays available for inspection until the next one. A lock keeps two runs from this clone or its worktrees off the same repo. Don't run from two clones at once. The runner never deletes these repos.

**Publication repos.** The skill creates the repository and sets `origin`. The runner deletes it afterwards, including on failure, if it is private and either empty or holding this run's marker file. After a hard kill or network outage, check the printed name for leftovers.

## Results

Each run prints the agent's answers, progress every 30 seconds and PASS or FAIL with the time taken. It exits with 1 on any failure. A rate limit stops the whole run with 2 and lists what didn't run.

## Add a scenario

1. Write a function in `tests/scenarios/` like the ones in [to_pr.py](to_pr.py). The fixture starts on `main` with the selected skills committed. Fresh workspace setup publication starts before the first commit, as the installer leaves it. Set up the starting state with `f.path`, `f.git(...)`, `f.commit(message)` and `f.command(...)`. `workspace` and `releases` fixtures start from the repo's baseline with `origin` set. Name branches with `f.branch`, and ignore closed issues and pull requests left by earlier runs.
2. Call `f.invoke("optional instructions")`. For an approval case, pass `reply="yes"` or `reply="no"` to send a second turn in the same session. Pass a list such as `reply=["yes", "1,3"]` to answer several questions in order. A reply can also be a function that takes the agent's answer and returns the text to send, or `None` to end there. Combine compatible steps in one case when a later step can build on an earlier one. Check the returned output and resulting files, refs or GitHub state. Raise an assertion with the expected outcome on failure.
3. Register `"skill/case": (function, "fixture", ("dependency",))` in [run.py](run.py). Use `publication` only when creating the repo is what the case tests. Use `()` for no dependencies. The runner copies skills from `skills/` or Matt's pack in `.agents/skills/` and links them under `.claude/skills/`. Verify it offline with stand-ins.
