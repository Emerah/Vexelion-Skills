# Harness-engineering guidance on AGENTS.md and ARCHITECTURE.md

Research for wayfinder ticket #4 (map: #1). Fetched 2026-12-18.

**Question:** What does OpenAI's "Harness engineering" article prescribe for the role, size, structure, and maintenance of `AGENTS.md` and `ARCHITECTURE.md`, and which related practices should shape skills that maintain these files?

## Sources

- **[HE]** Ryan Lopopolo (OpenAI), "Harness engineering: leveraging Codex in an agent-first world", 2026-02-11. https://openai.com/index/harness-engineering/ (primary; read directly).
- **[MK]** matklad, "ARCHITECTURE.md", 2021-02-06. https://matklad.github.io/2021/02/06/ARCHITECTURE.md.html. [HE] links its phrase "Architecture documentation" to this post, so it is the article's own reference for what that file should be.
- Also linked from [HE], not read here: https://agents.md/ (format), https://cookbook.openai.com/articles/codex_exec_plans (execution plans).

## TL;DR

- `AGENTS.md` is a **table of contents, not an encyclopedia**: about 100 lines, injected into context, mostly pointers to deeper docs. [HE]
- `ARCHITECTURE.md` sits at the repo root next to `AGENTS.md`. It is a **top-level map of domains and package layering**. [HE] gives no more detail and points to matklad: short, bird's-eye view, codemap, invariants, boundaries, cross-cutting concerns, no file links, and rarely changed. [MK]
- The structured `docs/` directory in the repo is the **system of record**. Anything outside the repo "effectively doesn't exist" for the agent. [HE]
- Docs are **checked mechanically** (linters and CI for freshness, cross-links, and structure). A recurring **doc-gardening agent** opens fix-up PRs for stale docs. [HE]

## AGENTS.md

**Role.** It is a map that points elsewhere.
> "give Codex a map, not a 1,000-page instruction manual." [HE]
> "So instead of treating AGENTS.md as the encyclopedia, we treat it as **the table of contents**." [HE]
> "serves primarily as a map, with pointers to deeper sources of truth elsewhere." [HE]

**Size.**
> "A short AGENTS.md (roughly 100 lines) is injected into context" [HE]

This is the only size figure for AGENTS.md. The "file size limits" the article mentions elsewhere are code lints, not doc limits.

**Why one big file fails.** The article tried it and lists the failure modes, which a maintenance skill can treat as anti-patterns:
- "Context is a scarce resource. A giant instruction file crowds out the task, the code, and the relevant docs"
- "When everything is "important," nothing is."
- "It rots instantly. ... A monolithic manual turns into a graveyard of stale rules."
- "It's hard to verify. A single blob doesn't lend itself to mechanical checks" [HE]

**Authorship and maintenance.** "Even the initial AGENTS.md file that directs agents how to work in the repository was itself written by Codex." [HE] The article gives no AGENTS.md-specific update process. It falls under the general knowledge-base mechanisms below. When an agent struggles, the team fixes the missing context in the repo, "always by having Codex itself write the fix." [HE]

## ARCHITECTURE.md

**What [HE] says.** In the layout diagram, `ARCHITECTURE.md` sits at the repo root next to `AGENTS.md`, outside `docs/`. The only prose about it is:
> "Architecture documentation provides a top-level map of domains and package layering." [HE]

The architecture it describes is a layered domain model. "Each business domain is divided into a fixed set of layers", with "strictly validated dependency directions and a limited set of permissible edges". "Cross-cutting concerns (auth, connectors, telemetry, feature flags) enter through a single explicit interface: Providers." [HE] The **rules are enforced by custom linters and structural tests, not by the doc**: "These constraints are enforced mechanically via custom linters ... and structural tests." [HE]

**What the linked reference prescribes [MK].**
- Purpose: put it "next to `README` and `CONTRIBUTING`". It closes the gap between occasional contributors and core developers.
- Size: "Keep it short: every recurring contributor will have to read it."
- Contents: a bird's-eye view of the problem, then a **codemap** of coarse modules and how they relate ("where's the thing that does X?"), then "Explicitly call-out architectural invariants" (including ones that are absences), "Point out boundaries between layers and systems", and finally a separate section on **cross-cutting concerns**.
- Exclusions: how each module works inside (that goes in other docs or inline), and file links: name files and types but "Do not directly link them (links go stale)"; readers find them by symbol search.
- Maintenance: include only things unlikely to change often. "Don't try to keep it synchronized with code. Instead, revisit it a couple of times a year."

**Tension to note.** [MK] says to sync rarely and not to link. [HE] says docs are "cross-linked" and checked by CI and a recurring gardener. A skill has to choose: either keep ARCHITECTURE.md stable and link-light ([MK]) and let lints carry the volatile rules ([HE]), or let it link and use CI to catch broken links.

## Related practices

### Repo docs as system of record
> "The repository's knowledge base lives in a structured docs/ directory treated as the system of record." [HE]
> "From the agent's point of view, anything it can't access in-context while running effectively doesn't exist. Knowledge that lives in Google Docs, chat threads, or people's heads are not accessible to the system." [HE]

Layout shown in [HE]:
```
AGENTS.md
ARCHITECTURE.md
docs/
├── design-docs/      (index.md, core-beliefs.md, ...)
├── exec-plans/       (active/, completed/, tech-debt-tracker.md)
├── generated/        (db-schema.md)
├── product-specs/    (index.md, new-user-onboarding.md, ...)
├── references/       (*-llms.txt for dependencies)
├── DESIGN.md  FRONTEND.md  PLANS.md  PRODUCT_SENSE.md
└── QUALITY_SCORE.md  RELIABILITY.md  SECURITY.md
```
- "Design documentation is catalogued and indexed, including verification status", plus "a set of core beliefs that define agent-first operating principles."
- "A quality document grades each product domain and architectural layer, tracking gaps over time."
- "Plans are treated as first-class artifacts." Small changes get ephemeral plans. Complex work gets checked-in execution plans "with progress and decision logs". "Active plans, completed plans, and known technical debt are all versioned and co-located". [HE]
- Knowledge from review comments, refactor PRs, and bugs is "captured as documentation updates or encoded directly into tooling." [HE]

### Progressive disclosure
> "This enables progressive disclosure: agents start with a small, stable entry point and are taught where to look next, rather than being overwhelmed up front." [HE]

AGENTS.md is the entry point. Indexes (`design-docs/index.md`, `product-specs/index.md`) are the second level.

### Mechanical enforcement
> "We enforce this mechanically. Dedicated linters and CI jobs validate that the knowledge base is up to date, cross-linked, and structured correctly." [HE]
- "Because the lints are custom, we write the error messages to inject remediation instructions into agent context." [HE]
- "When documentation falls short, we promote the rule into code." "Human taste is captured once, then enforced continuously on every line of code." [HE]

### Doc gardening and entropy cleanup
> "A recurring "doc-gardening" agent scans for stale or obsolete documentation that does not reflect the real code behavior and opens fix-up pull requests." [HE]
- "Golden principles": "opinionated, mechanical rules that keep the codebase legible and consistent for future agent runs", encoded in the repo. [HE]
- Background Codex tasks run "on a regular cadence" to "scan for deviations, update quality grades, and open targeted refactoring pull requests. Most of these can be reviewed in under a minute and automerged." This replaced a manual Friday "AI slop" cleanup, which "didn't scale". Debt is "almost always better to pay ... down continuously in small increments". [HE]

## Caveats stated by the author
- "This behavior depends heavily on the specific structure and tooling of this repository and should not be assumed to generalize without similar investment". [HE]
- The repo was fully agent-generated and high-throughput. Its merge practices "would be irresponsible in a low-throughput environment." [HE]
- How architectural coherence holds up over years is listed as an open question. [HE]

## Implications for skills that maintain these files (inference, not from sources)
- An AGENTS.md skill should aim for about 100 lines made mostly of pointers. It should move detail into `docs/` and refuse to grow the file into a manual.
- An ARCHITECTURE.md skill should produce a bird's-eye view, a codemap, invariants, boundaries, and cross-cutting concerns. It should name files rather than link them, and record only stable facts.
- A gardening or check mode fits both sources: find stale claims (doc vs. code), broken pointers, and orphaned docs, then propose small fix-up diffs. Rules that can be checked should move into lints whose messages tell the agent how to fix the problem.
