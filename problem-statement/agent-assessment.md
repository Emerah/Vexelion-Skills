I've read the problem statement. It covers two separate problems, and I think they need different solutions:

1. Bootstrap. These are the fixed steps: git, the stub files, the CLAUDE.md symlink, installing Matt's skills and publishing. A script should do them, not an agent, so they're fast and give the same result every time. A thin setup-vexelion-skills skill would run the script and then handle the steps that need judgment.
2. Living-document and workflow skills. These need judgment, so they belong in skills: the 4 documents, the GitHub operations, and review and learning.

Issues I spotted

- Typo: .DB_Store should be .DS_Store. [correct it to .DS_Store]
- Existing repos: for "someone else's code", bootstrap must never overwrite an existing README.md or .gitignore. It should only create what's missing, and running it twice should be safe. [yes]
- Empty LICENSE.md: publishing to GitHub with an empty license is odd. Should to-github ask which license to use? [yes]
- Third-party dependencies: pr, retro and code-review may not be in Matt's pack. I need to check which skills actually exist there, and decide whether to pin a version.
- Overlap with Matt's skills: to-milestones may overlap to-issues, and to-plan may overlap built-in plan mode. Each Vexelion skill should state clearly what it adds that those don't.
- Issue tracker: Matt's setup lets you choose GitHub or local issues. to-plan, to-milestones and milestone-review have to work with whichever you choose.
- Naming: milestone-review and merge-pr don't follow the to-* pattern. That's fine if it's deliberate: to-* produces an artifact, the others perform an action.

Proposed positions

- AGENTS.md: following the harness-engineering article, keep it short (about 100 lines). It acts as a map that points to the other documents, not a manual. It also contains the rule for recording self-learning entries.
- ARCHITECTURE.md: a high-level map of the code: modules, boundaries, how data flows, and where things live.
- CODING_STANDARDS.md: an index, plus one file per language (for example docs/standards/<lang>.md). It would only hold rules that linters and formatters can't enforce, because anything a tool can enforce should be a tool rule.
- SELF_LEARNING.md: each entry follows a fixed format: symptom, root cause, correct approach, scope. Entries should graduate into AGENTS.md, the standards, or a lint rule, and prune-docs then removes them. Otherwise the file just keeps growing.
- Agent support: since the setup uses AGENTS.md and .agents/skills, I'd write the skills so they work with any coding agent, not only Claude Code.
- Outward actions: to-github, merge-pr and to-github-release all change things on GitHub, so each should ask for confirmation before doing so. They'd use the gh command-line tool.

Questions to settle first

1. Distribution: should the Vexelion skills be installed globally, copied into each project like Matt's, or shipped as a Claude Code plugin?
2. Milestones: GitHub milestones, labels, or a local file?
3. merge-pr autonomy: may it fix reviewer issues and merge without you, or should it stop for approval before merging?
4. Starting point: I suggest pinning down each skill's responsibilities first (inputs, outputs, side effects, what it must not do) and leaving the bootstrap script for last. Agree?
