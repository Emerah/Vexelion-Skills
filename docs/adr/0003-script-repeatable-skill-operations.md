# Move repeatable skill operations into scripts

The Vexelion pack delegates repeatable command sequences and verification to scripts bundled with each skill. The agent interprets intent, makes judgments and obtains the approvals the skill requires. Keeping intermediate results inside scripts reduces model round trips and context use across Claude Code and Codex.

## Consequences

- Use Bash for straightforward command sequences and Python for more complex logic such as parsing, validation and file transformations. Prefer the Python standard library. We accept a Python requirement for skills that use it because these are the project's preferred scripting languages.
- Split a sequence wherever the agent needs to make a decision or ask for approval. For example, a release script can gather changes and check CI, while the agent drafts the notes and obtains approval before publication.
- Bundle every required helper with the skill that uses it. The installer preserves existing skills, so two skills in one workspace can come from different revisions. Shared source can be copied into each distribution.
- Return the evidence needed for the next decision and a concise result. On failure, identify completed changes and remaining work so a rerun can check current state before repeating a write.
- If a required script is missing or fails unexpectedly, stop and explain how to recover. Reconstructing its commands manually would bypass its checks and bring back the model overhead the script removes.
- Test each procedure offline with local fixtures and stand-ins for external services.
