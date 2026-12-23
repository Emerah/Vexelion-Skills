# Follow `setup-matt-pocock-skills` in place during Initiation

`/setup-vexelion-workspace` configures **Matt's skill pack** by reading `.agents/skills/setup-matt-pocock-skills/SKILL.md` and following it, passing fixed answers (GitHub issue tracker, default triage labels, single-context domain docs). It still shows Matt's draft blocks for the user to approve. We can't invoke the skill directly because it sets `disable-model-invocation: true`, which stops one skill from calling it. Following the file keeps Initiation to one command after the script and reuses Matt's skill without copying it. That flag exists to stop the skill from triggering on its own, not to forbid a deliberate step the user started.

## Considered Options

- **Stop and print the command**: `/setup-vexelion-workspace` pauses after publishing, the user types `/setup-matt-pocock-skills …`, then reruns `/setup-vexelion-workspace`; rejected because it splits Initiation into three commands.
- **Publish from the script, user runs both skills**: rejected for the same reason, and it moves publishing out of `to-github`.

## Consequences

If Matt renames or moves the skill, the path breaks. Tracking name changes in Matt's skill pack is out of scope; the read fails, and rerunning `initialize-workspace.sh` reinstalls Matt's skills.

Claude Code refuses a Skill tool call to a skill with this flag and tells the agent not to replicate its workflow by other means, so `/setup-vexelion-workspace` must read the file and never try the Skill tool first. An agent that sees that message may refuse to continue; we accept that risk to keep Initiation to one command after the script.
