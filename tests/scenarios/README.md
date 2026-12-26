# Run skill scenarios

Run all commands from the repository root. Each case starts a new project and a **paid session per selected harness**. CI skips these runs.

For a free offline check of the runner with stand-ins, run `python3.12 -B -m unittest discover -s tests/scenarios`.

## Run paid cases

```sh
python3.12 tests/scenarios/run.py                             # all ordinary cases in both harnesses
python3.12 tests/scenarios/run.py to-pr --harness claude      # one skill
python3.12 tests/scenarios/run.py to-pr/fresh --harness codex # one case
python3.12 tests/scenarios/run.py to-pr/dirty                 # local Git only
python3.12 tests/scenarios/run.py to-github/publish --publication # creates a GitHub repo
```

## Fixtures and access

| Fixture | GitHub | Use for |
| --- | --- | --- |
| `local` | None | Skills that only need files and Git. |
| `workspace` | Private `vexelion-test-workspace` | Branches, issues, pull requests and milestones. |
| `releases` | Private `vexelion-test-releases` | Tags and releases. Never open a pull request here. The baseline has one merged pull request closing one issue. |
| `publication` | New private `vexelion-scenario-<uuid>` | Creating a repo. Skipped without `--publication`. |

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
3. Register `"skill/case": (function, "fixture", ("dependency",))` in [run.py](run.py). Use `publication` only when creating the repo is what the case tests. Use `()` for no dependencies. The runner copies skills from `skills/` or Matt's pack in `.agents/skills/` and links them under `.claude/skills/`. Run the new case in both harnesses.
