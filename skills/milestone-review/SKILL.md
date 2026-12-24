---
name: milestone-review
description: Review a finished Milestone and turn the findings you pick into tickets.
disable-model-invocation: true
---

Review everything a finished **Milestone** delivered, as one report with four separate sections. A Milestone is an ordered group of tickets from one spec, plus any fixes from its own review, that together deliver behaviour the user can verify. It is tracked as a GitHub milestone, and its spec is the parent issue of its tickets.

The review is read-only. Its only effects are the tickets the user picks and, on their yes, closing the Milestone. Code and documents stay as they are, and temporary files go in the OS temp directory.

The input is a Milestone, by title or number, and optionally a **fixed point**: the commit to review from. If the user names no Milestone, take the lowest-numbered open one whose tickets are all closed. If there is none, take the lowest-numbered open one.

## Gather

Work in the GitHub repository on `origin`. Run read commands one at a time with literal values.

1. Find the Milestone with `gh api "repos/<owner>/<repo>/milestones?state=all&per_page=100" --paginate`.
2. List its tickets with `gh issue list --milestone "<title>" --state all --limit 500 --json number,title,state`.
3. Run `git status --porcelain`, `git branch --show-current` and `git fetch origin main`, then compare `git rev-parse HEAD` with `git rev-parse origin/main`.

## Preconditions

- The Milestone is open. If it is closed, the fix is to reopen it.
- It has tickets. If it has none, the fix is `/to-milestones <spec>`.
- Every ticket is closed. Otherwise list each open one as `#<n> <title>` in the first line. The fix is `/implement #<n>` with the first of them.
- The current branch is `main`, the tree is clean, and `HEAD` equals `origin/main`. Name the check that failed. The fix is `git switch main`, committing or stashing the listed files, `git pull --ff-only` when behind, or `/to-github` when ahead.

When a precondition fails, stop before changing anything and print two lines: `<what is wrong>` / `Fix: <the command or action that fixes it>`.

## Fixed point

The fixed point is the commit on `main` just before the Milestone's first work. Work it out from the tickets:

1. Read each ticket with `gh issue view <n> --json number,title,body,stateReason,createdAt,parent,closedByPullRequestsReferences`. A ticket closed as not planned delivered nothing, so leave it out of the review and name it under **Skipped**.
2. Find the commits each ticket put on `main`. For a pull request, use `gh pr view <pr> --json mergeCommit,commits`. A rebased pull request leaves several commits on `main`, so include them all. Also search `git log --first-parent main --extended-regexp --grep="#<n>([^0-9]|$)" --format="%H %s"`, and keep only commits that did the ticket's work.
3. Take the earliest of these commits in `git log --first-parent main`. The fixed point is its first parent.

If no ticket leads to a commit, use the last commit on `main` before the earliest `createdAt`. If only some do, use those and name the tickets whose work you couldn't find.

A fixed point from the user replaces this one. Confirm it is an ancestor of `HEAD`. Commits still have to be matched to tickets as above.

Then sort every commit in `git log --first-parent <fixed point>..HEAD` into **Milestone work** or **unrelated work**. This step is done when each commit is on one of the two lists. The files the Milestone touched are those changed by Milestone work.

A rerun follows the same steps. Fixes from an earlier review are tickets of the Milestone like any other, and the whole range is reviewed again.

## Review

Run all four parts before reporting.

**Spec and Standards.** Read the spec with `gh issue view <spec> --json number,title,body,subIssues`. This is the spec's last Milestone when the spec has no open tickets and none of its tickets sit in a higher-numbered Milestone. Call the Skill tool with "code-review", passing:

- the fixed point
- as the spec, the text of the Milestone's tickets and the parts of the spec they cover, or on the last Milestone, the whole spec and those tickets. Tickets without a parent are their own spec.
- the unrelated commits, to be left out of the Spec findings. On an earlier Milestone, also say that the rest of the spec comes later and isn't missing.
- that `ARCHITECTURE.md` is checked separately and isn't a standards source

**Architecture drift.** Check the Milestone's changes against every layer, dependency rule, boundary and entry point in `ARCHITECTURE.md`, and look for new modules missing from its map. Cite the rule and the file for each departure. If the document is missing or maps nothing yet, say so in the section and suggest `/to-architecture` under **Skipped**.

**Improvement opportunities.** Read `.agents/skills/improve-codebase-architecture/SKILL.md` and follow its Explore and HTML report steps in place. Read the file directly, because the Skill tool refuses this skill. The direction to pass is the files the Milestone touched. Stop once the HTML report is written: the question below replaces its closing question and grilling loop. If the report can't be opened, its path is enough.

## Report

Start with the Milestone, the fixed point as `<short SHA> <subject>` and how it was found, whether the spec was judged by these tickets or as a whole, and the unrelated commits. When the user supplied the fixed point, add that a rerun needs it again.

Then give four sections in this order, each with its own findings and no ranking across or within them: `## Spec`, `## Standards`, `## Architecture drift`, `## Improvement opportunities`. Write "No findings." in an empty section. Link the HTML report in the last one by its absolute path.

Number the findings in one sequence across the sections. Put each finding in one section only, and write it as the ticket it would become:

`<number>. **<title>**`, followed by the body: what is wrong and where, the requirement or rule it breaks, and what done looks like. For an improvement, give the files, the problem and the proposed change.

Before numbering, look for findings that already have an open ticket with `gh issue list --state open --limit 500 --json number,title,body`. Show those with a link to the ticket instead of a number.

## Pick findings

With no numbered findings, go to Close the Milestone. Otherwise the text shown for each finding is the issue text, and the question is which to turn into tickets. Ask it even when there is a single finding.

Show the exact change first: the diff, the issue text, or the release notes. Then ask one question, in a paragraph of its own: "<Action> <target>? (yes/no)". Go ahead only on a clear "yes". On any other reply, change nothing and say so. For several items, number them and ask: "Which should I apply? Reply with numbers, `all`, or `none`."

Create a ticket for each pick, with the title and body as shown. Write the body to a file in the temp directory and pass it with `--body-file`, so that code in it survives the shell. The section decides the kind:

- **Fix**, from Spec, Standards or Architecture drift: `gh issue create --title "<title>" --body-file <file> --label ready-for-agent --milestone "<Milestone title>" --parent <spec>`. Leave out `--parent` when the tickets have no spec.
- **Improvement**: `gh issue create --title "<title>" --body-file <file> --label needs-triage`. It has no Milestone and no parent.

Use the project's own label names if `docs/agents/triage-labels.md` maps them, and create a missing label with `gh label create`. If a command fails, stop and report what was created and what remains.

## Close the Milestone

When this review added no fixes, offer to close the Milestone, even if the user turned findings down or picked only improvements. Ask in the approval form above: "Close <Milestone title>? (yes/no)". On yes, run `gh api --method PATCH "repos/<owner>/<repo>/milestones/<number>" -f state=closed`.

When it added fixes, leave the Milestone open and go straight to the closing report.

## Closing report

Give this once no question is pending. Link each new ticket and the Milestone if it was closed. Under **Skipped**, name the findings not picked and a refused closing. With fixes added, suggest `/implement` with the first fix, and mention that `/milestone-review` runs again once they are closed. Otherwise suggest `/to-github-release` for when the user is ready to ship.

End with these lines, leaving out any that are empty: **Done**: <what changed, with links> / **Skipped**: <what was left out, and why> / **Next**: `/<skill>`: <one-line reason>.
