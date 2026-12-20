# Vexelion Skills

A pack of agent skills that gets a workspace ready for development and keeps its steering documents useful as the project evolves.

## Language

**Vexelion pack**:
The set of agent skills authored in this project. Depends on **Matt's skill pack** and calls its skills by name.
_Avoid_: Vexelion skills pack, plugin

**Matt's skill pack**:
Matt Pocock's skills, a required dependency of the **Vexelion pack**, reused and never forked.
_Avoid_: Upstream pack, third-party skills

**Living document**:
One of `AGENTS.md`, `ARCHITECTURE.md`, `CODING_STANDARDS.md`, or `SELF_LEARNING.md`, which grow and shrink as the project evolves.
_Avoid_: Project docs, steering files

**Lesson**:
A correction about the working environment (tooling, configuration, process, sandboxing), never about how code is written, that a fresh agent would otherwise repeat; held in `SELF_LEARNING.md` until it moves to a lasting home.
_Avoid_: Learning, note, mistake log

**Coding Standard**:
A rule about how code is written in this project, held in `CODING_STANDARDS.md`; the counterpart of a **Lesson**.
_Avoid_: Convention, style rule, coding rule

**Milestone**:
An ordered group of tickets from one spec, plus any fixes from its own review, that together deliver behaviour the user can verify.
_Avoid_: Phase, sprint, epic

**Claim**:
An unresolved review comment or a failing check on a pull request, which must be verified before the pull request is merged.
_Avoid_: Feedback, review finding, nitpick

**Initiation**:
The whole flow that takes an empty directory to a workspace ready for development work.
_Avoid_: Bootstrap, setup, scaffolding
