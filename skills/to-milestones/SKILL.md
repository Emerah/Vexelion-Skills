---
name: to-milestones
description: Group a spec's tickets into ordered Milestones, each with an outcome you can verify.
disable-model-invocation: true
---

Group existing tickets into **Milestones**. A Milestone is an ordered group of tickets from one spec that together deliver behaviour the user can verify. It is tracked as a GitHub milestone, and its spec is the parent issue of its tickets.

The input is a spec issue, whose tickets are its sub-issues, or a list of tickets. If the user gave neither, use the spec this session just split into tickets, or ask which one.

## Gather

Work in the GitHub repository on `origin`. Run read commands one at a time with literal values.

1. Read the spec with `gh issue view <spec> --json number,title,body,state,subIssues`. For a list of tickets, find each spec through the `parent` field. Treat listed tickets with no parent as one spec of their own and say so in the proposal.
2. Read every ticket with `gh issue view <n> --json number,title,body,state,milestone,parent,blockedBy`. Where native links are missing, use the `Part of #<n>` and `Blocked by` lines in issue bodies.
3. Read all milestones, open and closed, with `gh api "repos/<owner>/<repo>/milestones?state=all&per_page=100" --paginate`.

Gathering is done when you know the state, Milestone and blockers of every ticket. The tickets **to place** are the open ones without a Milestone.

## Preconditions

- The spec has tickets. If it has none, the fix is `/to-tickets <spec>`.
- `gh` accepts the fields above. If it doesn't, the fix is to upgrade GitHub CLI.

When a precondition fails, stop before changing anything and print two lines: `<what is wrong>` / `Fix: <the command or action that fixes it>`.

If there are tickets but none to place, say so and go to the closing report.

## Group

Put each ticket to place in exactly one Milestone, following these rules:

- **Vertical.** Each Milestone ends in behaviour someone can try from the outside. Preparatory work belongs with the first behaviour that needs it.
- **One spec.** Tickets from different specs go in different Milestones.
- **Ordered.** Every open blocker of a ticket sits in the same Milestone or an earlier one. Follow the blocking links, since issue numbers often run in another order.
- **As few as the outcomes need.** Start a new Milestone where the user gains a separate outcome to verify. When all the work is one verifiable step, propose a single Milestone.

**Existing Milestones** keep their tickets, title and description. A ticket to place may join an open Milestone of the same spec when it serves that outcome. Otherwise it goes in a new one. Closed Milestones stay as they are. Change any of this only when the user asks.

If the order can't hold without moving an assigned ticket, or a blocker outside the input has no Milestone, show the conflict in the proposal and let the user decide.

Write each new Milestone as:

- **Title**: `M<n>: <outcome>`, such as `M1: guest can pay by card`. Continue from the highest `M<n>` in the whole repository, open or closed, starting at `M1`. Number in delivery order.
- **Description**: one line, `Verify by <what to do and what to see>.`
- **Due date**: only when the user gives one.

Before proposing, check every ticket to place against each rule, and each blocking link against the order.

## Approval

Show the Milestones in order. Give each its title, its description and its tickets as `#<n> <title>`, with their open blockers. Mark whether it is new or existing. The grouping is one item, approved or refused as a whole, because its Milestones depend on each other. Ask the yes/no question with the total in it, such as "Create 2 Milestones and place 5 tickets? (yes/no)", or "Place #13 in M5? (yes/no)" when nothing new is created. Mention that the user can ask for a different grouping.

Show the exact change first: the diff, the issue text, or the release notes. Then ask one question, in a paragraph of its own: "<Action> <target>? (yes/no)". Go ahead only on a clear "yes". On any other reply, change nothing and say so. For several items, number them and ask: "Which should I apply? Reply with numbers, `all`, or `none`."

When the reply asks for a different grouping, redraw it, show the full proposal again and ask again. If the request breaks a rule, say which one alongside the new proposal. Create only a grouping the user has seen and approved.

## Create

1. Create each new Milestone in order with `gh api "repos/<owner>/<repo>/milestones" -f title="<title>" -f description="<description>"`. For a due date, add `-f due_on="<YYYY-MM-DD>T12:00:00Z"`.
2. Place its tickets with `gh issue edit <n> <n> --milestone "<title>"`.
3. Read the placed tickets again and confirm that each has its approved Milestone.

If a command fails, stop and report what was created and what remains. A rerun places the rest.

## Closing report

Link each Milestone in **Done** with the tickets placed in it. Under **Skipped**, name open tickets of the same spec left without a Milestone, and any refused proposal. When Milestones have open tickets, suggest `/implement` with the first ticket that has no open blocker. After a refusal, omit **Done** and **Next**.

End with these lines, leaving out any that are empty: **Done**: <what changed, with links> / **Skipped**: <what was left out, and why> / **Next**: `/<skill>`: <one-line reason>.
