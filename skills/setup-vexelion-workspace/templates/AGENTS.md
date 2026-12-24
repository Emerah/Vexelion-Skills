## Architecture

Read `ARCHITECTURE.md` before adding a module or a dependency between modules: it maps the domains, layers and permitted dependencies.

## Confirming seams

When confirming seams, list the names and signatures of the new public types and functions.

## Recording corrections

At the end of a turn in which one of these happened, record it in the format at the top of the file and show the full entry in your reply:

- **The user corrected how code is written**: add a Coding Standard to `CODING_STANDARDS.md` without asking. Record a rename only when a general rule is behind it; if it settles a domain word, update `GLOSSARY.md` instead.
- **The user corrected how you use the environment (tooling, configuration, process, sandboxing), or your own approach to it failed in a way the code and docs don't explain**: add a Lesson to `SELF_LEARNING.md` without asking, if a fresh agent would repeat the mistake.
- **The user corrected a layering or dependency choice**: propose the rule for `ARCHITECTURE.md`, tagged `not yet enforced`, and write it once the user agrees.
