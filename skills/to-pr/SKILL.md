---
name: to-pr
description: Push the current branch and open a pull request or link the existing one. Use only when the user explicitly asks to create or open a PR.
---

Publish only committed work. Never stage or commit changes. Stop on command failure and report the failed command.

## Preconditions

Run `git branch --show-current` and `git status --porcelain --untracked-files=all --ignore-submodules=none`. Require a nonempty branch name other than `main` and empty status output. For a detached HEAD or `main`, suggest `git switch -c <feature-branch>`. For a dirty tree, summarize the changes on the first line and suggest committing or stashing them on the second.

When a precondition fails, stop before changing anything and print two lines: `<what is wrong>` / `Fix: <the command or action that fixes it>`.

## Publish

1. Save the branch name as `branch`. Run `git push --set-upstream origin HEAD`. Continue only after the push succeeds.
2. Run `gh pr list --state open --head "$branch" --json url,isCrossRepository --jq '.[] | select(.isCrossRepository == false) | .url'` against the repository on `origin`. If a URL comes back, go straight to the closing report. Leave the PR body and draft status unchanged.
3. **New PR only.** Call the Skill tool with "pr". In Codex, follow `.agents/skills/pr/SKILL.md` directly. Use the full branch diff to write the title (`title`) and body. If the originating issue is known, include `Closes #<n>` once in the body with its issue number.
4. Run `gh pr create --head "$branch" --title "$title" --body-file -` against the same repository, passing the body on stdin. Add `--draft` only on explicit request. Capture the returned URL.

## Closing report

Include the PR URL in **Done**. Suggest `/merge-pr` in **Next** to address feedback after review. Finish immediately without running a code review, waiting, polling or invoking `/merge-pr`.

End with these lines, leaving out any that are empty: **Done**: <what changed, with links> / **Skipped**: <what was left out, and why> / **Next**: `/<skill>`: <one-line reason>.

## Only if the environment requires approval

Show the exact change first: the diff, the issue text, or the release notes. Then ask one question, in a paragraph of its own: "<Action> <target>? (yes/no)". Go ahead only on a clear "yes". On any other reply, change nothing and say so. For several items, number them and ask: "Which should I apply? Reply with numbers, `all`, or `none`."
