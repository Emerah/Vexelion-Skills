---
name: to-github-release
description: Propose a version and release notes, then publish a tagged GitHub release.
disable-model-invocation: true
---

Release everything on `main` since the last tag. The result is a tag and a GitHub release. Building and publishing to package registries stay with the user.

The user may give a version, ask for a pre-release or name files to attach. Work in the GitHub repository on `origin`, and run commands one at a time with literal values. If a command fails, stop and report the command, what is already done and what remains.

## Preconditions

Check in this order, and stop at the first failure. Leave the repair to the user.

1. **On `main`**, from `git branch --show-current`.
2. **Clean**: `git status --porcelain --untracked-files=all` prints nothing. Otherwise list the paths.
3. **Matches GitHub**: after `git fetch --tags origin main`, `git rev-parse HEAD origin/main` prints one SHA twice. Otherwise say which side has commits the other lacks. The fix is `/to-github`.
4. **New commits**: `git log --oneline <last tag>..HEAD` prints something. The last tag is the highest version among `git tag --merged HEAD`. Without a version tag this is the first release, and it covers the whole history.
5. **Passing CI** on HEAD. Name each check that failed or is still running, and suggest fixing it or waiting for it. Read the checks with:

   ```sh
   gh api graphql -f query='query { repository(owner: "<owner>", name: "<name>") { object(oid: "<full SHA>") { ... on Commit { statusCheckRollup { state contexts(first: 100) { nodes { ... on CheckRun { name status conclusion detailsUrl } ... on StatusContext { context state description targetUrl } } } } } } } }'
   ```

   `SUCCESS` passes. A null `statusCheckRollup` means the commit has no CI, which also passes.

When a precondition fails, stop before changing anything and print two lines: `<what is wrong>` / `Fix: <the command or action that fixes it>`.

## Gather the changes

1. List the merged pull requests with `gh pr list --state merged --base main --limit 1000 --json number,title,body,url,labels,mergeCommit,closingIssuesReferences`. Keep those whose `mergeCommit` is in the range.
2. Read the issues they close with `gh issue view <n> --json number,title,url`.
3. List `git log --first-parent --format='%H %s' <last tag>..HEAD`, without the range on a first release. Commits that belong to none of those pull requests are **direct commits**. A rebased pull request accounts for several.

Read the diff wherever a title leaves the effect on users unclear. This step is done when every first-parent commit is accounted for by a pull request or as a direct commit.

## Choose the version

A version the user gives wins. Otherwise suggest the next SemVer number:

| Biggest change | From `1.0.0` | Before `1.0.0` |
| --- | --- | --- |
| Breaking | major | minor |
| Feature | minor | minor |
| Anything else | patch | patch |

- Write the tag in the style of the existing ones: `1.4.0` leads to `1.5.0`, and `v1.4.0` to `v1.5.0`. The first release is `v0.1.0`.
- `v1.0.0` and pre-releases such as `v1.1.0-rc.1` happen only when the user asks for them.

**Version file.** Look for a tracked file that holds the project's own version, such as `package.json`, `pyproject.toml` or `Cargo.toml`, along with its lockfile. If it already holds the new version, it needs no update. If it needs one, run `gh api "repos/<owner>/<repo>/branches/main" --jq .protected`. On `true`, stop as in Preconditions. The fix is to set the version on a branch, run `/to-pr`, and run `/to-github-release` again once it is merged.

## Write the notes

Group the changes under these headings, in this order, leaving out empty ones: `## Breaking`, `## Added`, `## Fixed`, `## Changed`. Give each change one line that says what is different for the user, under one heading, ending in its links:

- a pull request: `(#12, closes #9)`, with every issue it closes
- a direct commit: its short SHA, which GitHub links

Related direct commits can share a line that carries all their SHAs. Leave out commits that only set a release's version. For a breaking change, add what the user has to do. The notes live only on the GitHub release.

## Approval

Show the tag and why it is that number, the commit it will point to, the full notes, any version file change as old and new values, and any files to attach. Ask "Publish <tag>? (yes/no)", which covers the version file commit too.

Show the exact change first: the diff, the issue text, or the release notes. Then ask one question, in a paragraph of its own: "<Action> <target>? (yes/no)". Go ahead only on a clear "yes". On any other reply, change nothing and say so. For several items, number them and ask: "Which should I apply? Reply with numbers, `all`, or `none`."

When the reply asks for another version or wording, show the full revised proposal and ask again.

## Publish

1. **Version file only.** Set the version, commit just that change as `Release <tag>`, and run `git push origin HEAD:refs/heads/main`. If protection rejects the push, stop and suggest moving the commit to a branch and running `/to-pr`.
2. **Version file only.** Wait for CI on the new commit by repeating the check query about every 30 seconds until every check has finished. If the previous commit had checks, a null rollup means they haven't started yet, so keep waiting. If a check fails, none starts within 5 minutes, or 30 minutes pass, stop. Report that the version commit is on `main` untagged, and that `/to-github-release` picks up from there once CI passes.
3. Run `gh release create <tag> --target <full SHA> --title <tag> --notes-file -` with the approved notes on stdin. The SHA is the approved commit, or the version commit that just passed. Add `--prerelease` for a pre-release, and the paths of the files the user named.
4. Run `git fetch --tags origin`, and confirm that `git rev-parse "<tag>^{commit}"` prints that SHA.

## Closing report

Link the release in **Done**, along with any version commit. Suggest `/triage` in **Next** for the next round of work. After a refusal, omit **Done** and **Next**. Type each label exactly as `**Done**:`, `**Skipped**:` or `**Next**:`, with the colon after the closing asterisks.

End with these lines, leaving out any that are empty: **Done**: <what changed, with links> / **Skipped**: <what was left out, and why> / **Next**: `/<skill>`: <one-line reason>.
