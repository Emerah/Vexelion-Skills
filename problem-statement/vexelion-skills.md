# Vexelion Skills

## Problem Statement

### Initiation

Every time I start a new project or start working on someone else's code, I setup my workspace a certain way so my coding agent won't feel stranded in a dessert, having to figure out its environment every time a new session starts.This setup is multi-step process that takes time and is tidy to do by hand every time.

Following are a set of steps I take every new project in order, from start to ready.

- initialize git `git init -b main` in repo root.
- create a `.gitignore` with only ".DB_Store" [ropo/.gitignore]
- create a `README.md` with only the project title `# Title` [repo/README.md]
- create an empty license file `LICENSE.md` [repo/LICENSE.md]
- create an empty agents file `AGENTS.md`, and create a `CLAUDE.md` symlinked to it [repo/AGENTS.md] + [repo/CLAUDE.md]
- create an empty architecture file `ARCHITECTURE.md` [repo/ARCHITECTURE.md]
- create an empty standards file `CODING_STANDARDS.md` [repo/CODING_STANDARDS.md]
- create an empty learning file `SELF_LEARNING.md` [repo/SELF_LEARNING.md]
- - install a set of matt's skills pack 27 skills locally to the project `repo/.agents/skills`. and create `repo/.claude/skills` where skills are also symlinked to skills in `.agents/skills`
- run `setup-matt-pocock-skills` inside a session to setup issue tracker, default triage labels, and domain modeling.
- run `setup-vexelion-workspace` [this step is new and is the main topic of this project]
- finally, publish repo to Github remote.

as you can see how this long process could sometimes put me off and delays my appetite for starting new work.

That is the mechanical part of my development workflow making the workspace ready for the work I'm about to begin.

### Gaps

Now you must have noticed that the agents, architecture, coding standards, and self learning files are created empty. That is because the 4 documents are living documents that can grow or shrink during development, and every project has its own nature, and may have its own requirements, and rules.

Matt's skills pack has been the main driver in my development for quite some time now, and I really like it and will continue to use it. however I have identified some gaps that I want to fill by creating a few extra skills to fill those gaps. self learning, architecture, coding standards, agent instructions beyond matt's skills' own configurations, Github operations, and may be more, are gaps I want to fill with my own set of skills

## Goal

design and implement solution to automate work initiation process and make it faster and fill the current gaps identified by the user.

### Suggested Vexelion Skills

`AGENTS.md` and `ARCHITECTURE.md`: the function of both files is well explained in this article by OpenAI: https://openai.com/index/harness-engineering/, and that is how I want to use them.
`CODING_STANDARDS.md`: needs a good discussion before deciding what goes in there and how to structure it for different programming languages.
`SELF_LEARNING.md`: an important aspect of self improving is learning from past mistakes. every time the agent encounters an issue that needed correction, the agent should record a note on what the issue was and the correct approach so we do not encounter it again. AGENTS.ms must have an instruction for this. also user can invoke `to-learned-lesson` skill at will, to do the same thing.

Vexelion skills pack provides a set of skills and instructions to handle the 4 living documents during the development process, offers a set of skills to handle Github related operations, and installs a set of third party skills to handle development workflow. [matt pocock skills: https://github.com/mattpocock/skills

- `to-github`: publishes repo to github, link it to remote/origin, and sync local and remote.
- `to-architecture`: takes a completed spec and use it to fill out `ARCHITECTURE.md`
- `to-plan`: take an implementation ticket/github-issue. does the exploration/search/and information collecting required for a correct implementation of the ticket and returns an execution plan the implementing agent follows.
- `to-milestones`: takes a spec or a group of tickets and group them into vertical, verifiable milestones.
- `milestone-review`: before closing a milestone, reviews the entire milestone code against spec, coding standards, and architecture and return bugs and improvement opportunities through `improve-codebase-architecture` and `code-review` skills
- `to-pr`: uses skill `pr` to write a pr body, then publishes the par on github.
- `merge-pr`: checks a published pr for reviewer comments. verifies and handles the reviewers claims if any exit and reproducible, and fixes the issues before it merges the pr to main and brings local repo and remote in sync.
- `to-github-release`: users run this skill when they want to publish a tagged release on Github.
- `to-learned-lesson`: users may choose to run this skill at the end of every session. it records obstacles met, and mistakes made and corrections in `SELF_LEARNING.md`.
- `improve-environment`: internally uses skill `retro` and outputs a priority graded html report of retro findings.
- `prune-docs`: uses 3 rules to prune project documents: 
	• instructions, pointers, rules etc have a `single source of truth` in the project docs
	• no sediments. rules that were once true but no longer relevant to the project
	• no op instructions or rules that adds nothing. they usually instruct the agent to do something it would do on its own without the instruction. like `before commiting, add a commit message`

we need to accurately define the responsibilities of each of these skills before you write them.


