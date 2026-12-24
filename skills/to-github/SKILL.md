---
name: to-github
description: Publish to GitHub or sync the current branch. Use only when the user asks to publish or sync the repo, or another skill calls it.
---

Run from the Git root. Preserve local work and remote history. Never force-push, reset, stash or bypass protection. Stop on unexpected command failure and report any completed changes.

## Preconditions

When a precondition fails, stop before changing anything and print two lines: `<what is wrong>` / `Fix: <the command or action that fixes it>`.

Treat secret hits and divergence as precondition failures too. On every stop, start the second line with literal `Fix:` and end there. Reserve the closing report for successful transfers.

1. Require a named branch (`git branch --show-current`), no unfinished Git operation and a working GitHub login (`gh api user --jq .login`). Save the branch as `branch` and its full ref as `ref=refs/heads/$branch`. Inspect `git remote` and `git status --porcelain --untracked-files=all --ignore-submodules=none`.
2. **No origin — publish.** Default to the authenticated login, the root directory's basename and private visibility. Apply explicit owner, name or visibility overrides. Check `gh api "repos/$owner/$name"`. Continue only on a confirmed 404. If taken, suggest another name. Require content or an existing commit.
3. **Existing origin — sync.** If dirty, list every changed path and suggest committing or stashing. Stop unless the user or calling skill requested a commit. Require a single matching GitHub fetch and push destination on origin. Use that repository for all API checks. Require a local commit.
   - Check `git ls-remote --heads origin "$ref"`. Empty output on success means a new branch. Skip the tip comparison in that case. Otherwise fetch only that branch with `git fetch --no-tags origin "$ref"` and save the FETCH_HEAD SHA as the remote tip.
   - On existing `main`, read `gh api "repos/$owner/$name/branches/main" --jq .protected`. If true, stop and suggest moving the work to a feature branch and running `/to-pr`. Give the same fix for a protection rejection during push.
   - Compare the remote tip and HEAD with `git rev-list --left-right --count "$tip...HEAD"`. If both counts are positive, show the commits on each side separately (short IDs and safe subjects). Suggest merging the remote branch locally, resolving conflicts and retrying. Stop before committing or pulling.
   - If behind with requested changes, stop and suggest stashing, syncing, then reapplying the work. Committing now would diverge.

## Commit and transfer

1. **Secret check before staging or sending.** Inspect staged, unstaged and nonignored untracked content to be committed. Also scan every outgoing commit including deleted content and commit messages (remote tip to HEAD, or all reachable history for a new branch or repo). Use a redacting scanner if available, otherwise search locally for credentials, tokens, private keys and secret files such as populated `.env` files. Report only paths and kinds, keeping values out of tool output and replies. On a hit or incomplete scan, stop. Suggest removing secrets from the changes and outgoing history and rotating exposed credentials.
2. **Publish or requested commit only.** If dirty, stage the intended files, verify the staged snapshot matches the scanned content and commit with a descriptive message. Require a clean tree and a commit. Recheck any content changed by hooks before transfer.
3. **Publish.** Run `gh repo create "$owner/$name" --private` with the selected visibility flag. Proceed without asking. On a name collision stop and suggest another name. Check the created repository and visibility. Run `git remote add origin "https://github.com/$owner/$name.git"` and verify the destination before pushing.
4. **Sync an existing branch.** Run `git pull --ff-only --no-rebase --no-tags origin "$ref"`. On divergence repeat the comparison and stop. Skip the pull only when the remote branch is absent.
5. For either path, run `git -c push.followTags=false push -u origin "HEAD:$ref"`. Verify the exact remote ref matches HEAD with `git ls-remote --heads origin "$ref"`. On a non-fast-forward rejection fetch again, show both sides and suggest integrating the remote changes before retrying.

## Closing report

Link the GitHub branch. After first publication suggest `/setup-matt-pocock-skills` to configure the project. After syncing a feature branch suggest `/to-pr` for review. Return control to a calling skill. Never run the suggestion automatically.

End with these lines, leaving out any that are empty: **Done**: <what changed, with links> / **Skipped**: <what was left out, and why> / **Next**: `/<skill>`: <one-line reason>.

## Only if the environment requires approval

Show the exact change first: the diff, the issue text, or the release notes. Then ask one question, in a paragraph of its own: "<Action> <target>? (yes/no)". Go ahead only on a clear "yes". On any other reply, change nothing and say so. For several items, number them and ask: "Which should I apply? Reply with numbers, `all`, or `none`."
