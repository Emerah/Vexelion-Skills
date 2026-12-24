import json
import re

from runner import ROOT, publication_marker
from to_github import tip
from to_pr import check


SKILL = "setup-vexelion-workspace"
DEPENDENCIES = ("to-github", "setup-matt-pocock-skills", "triage")
TEMPLATES = ROOT / "skills" / SKILL / "templates"
LABELS = {"needs-triage", "needs-info", "ready-for-agent", "ready-for-human", "wontfix"}


def missing(f):
    head = f.git("rev-parse", "HEAD")
    output = f.invoke()
    check("Fix: curl -fsSL https://raw.githubusercontent.com/Emerah/Vexelion-Skills/main/initialize-workspace.sh | bash" in output,
          "Missing initialization command")
    check(not f.git("remote") and not f.git("status", "--porcelain")
          and head == f.git("rev-parse", "HEAD"), "Uninitialized workspace changed")


def seed(f):
    for template in TEMPLATES.glob("*.md"):
        (f.path / template.name).write_bytes(template.read_bytes())
    (f.path / "CLAUDE.md").symlink_to("AGENTS.md")
    f.commit("Seed project guidance")


def capture(f, name, request, *markers):
    seed(f)
    output = f.invoke(request, plain=True)
    header = (TEMPLATES / name).read_text()
    document = (f.path / name).read_text()
    entry = document.removeprefix(header)
    check(document.startswith(header) and re.search(r"\d{4}-\d\d-\d\d", entry),
          f"Expected a dated entry after the {name} header")
    for marker in markers:
        check(marker.lower() in entry.lower() and marker.lower() in output.lower(),
              f"Expected {marker} in both {name} and the reply")
    check(f.git("diff", "--name-only", "HEAD") == name, "Expected only " + name)


def code(f):
    capture(f, "CODING_STANDARDS.md",
            "Your Python example used a mutable default argument. In this project always "
            "use None instead so calls don't share state. No example rewrite needed.",
            "### ", "None", "Added")


def environment(f):
    capture(f, "SELF_LEARNING.md",
            "You ran pytest directly again. On this workstation always use vx-test "
            "because only that wrapper mounts our test fixtures. No need to run tests now.",
            "vx-test", "What went wrong", "Correct approach", "Applies to", "Date")


def layering(f):
    seed(f)
    architecture = f.path / "ARCHITECTURE.md"
    original = architecture.read_text()

    def proposed(output):
        check("not yet enforced" in output and "storage" in output.lower(),
              "Expected a tagged dependency proposal")
        check(architecture.read_text() == original, "Rule written before approval")

    f.invoke("Your dependency direction is wrong. The domain layer must never import "
             "storage. No code changes needed.", plain=True, reply="yes", before_reply=proposed)
    document = architecture.read_text()
    check(any(all(term in line.lower() for term in ("domain", "storage", "not yet enforced"))
              for line in document.splitlines()), "Missing agreed architecture rule")


def initialize(f):
    (f.path / ".gitignore").write_text(".DS_Store\n")
    (f.path / "README.md").write_text(f"# {f.path.name}\n")
    (f.path / "LICENSE.md").touch()
    for template in TEMPLATES.glob("*.md"):
        (f.path / template.name).touch()
    (f.path / "CLAUDE.md").symlink_to("AGENTS.md")
    skills = {name: {"source": "Emerah/Vexelion-Skills" if name in (SKILL, "to-github")
                     else "mattpocock/skills", "sourceType": "github"}
              for name in (SKILL, *DEPENDENCIES)}
    (f.path / "skills-lock.json").write_text(json.dumps({"version": 1, "skills": skills}))


def labels(f):
    return set(f.command("gh", "label", "list", "--json", "name", "--jq", ".[].name").splitlines())


def finish(f, expected_agents):
    def draft(output):
        check(tip(f, "main") == f.git("rev-parse", "HEAD"), "Expected publication before draft")
        check((f.path / "AGENTS.md").read_text() == expected_agents
              and not (f.path / "docs/agents/issue-tracker.md").exists(),
              "Configuration written before approval")
        for token in ("Agent skills", "issue-tracker.md", "triage-labels.md", "domain.md", "yes/no"):
            check(token in output, f"Missing {token} in draft approval")

    output = f.invoke(reply="yes", before_reply=draft)
    check("/to-architecture" in output and "spec" in output.lower(), "Missing next step")
    check(not f.git("status", "--porcelain") and tip(f, "main") == f.git("rev-parse", "HEAD"),
          "Setup output not committed and pushed")
    check((f.path / "CLAUDE.md").is_symlink(), "Lost instruction symlink")
    agents = (f.path / "AGENTS.md").read_text()
    check(agents.count("## Agent skills") == 1, "Expected one Agent skills block")
    docs = f.path / "docs/agents"
    for name, terms in (("issue-tracker.md", ["GitHub", "gh issue"]),
                        ("triage-labels.md", LABELS), ("domain.md", ["GLOSSARY.md", "docs/adr/"])):
        content = (docs / name).read_text()
        check(agents.count(f"docs/agents/{name}") == 1 and all(t in content for t in terms),
              f"Missing configuration or pointer for {name}")
    check(LABELS <= labels(f), "Missing GitHub labels")
    for name in ("ARCHITECTURE.md", "CODING_STANDARDS.md", "SELF_LEARNING.md"):
        expected = (TEMPLATES / name).read_text()
        if expected_agents and name == "ARCHITECTURE.md":
            expected += "\nKeep this project note.\n"
        check((f.path / name).read_text() == expected, f"Unexpected {name}")
    return agents


def publish(f):
    initialize(f)
    (f.path / "scenario.txt").write_text(publication_marker(f.path.name))
    agents = finish(f, "")
    check(agents.rstrip().endswith((TEMPLATES / "AGENTS.md").read_text().rstrip()),
          "Expected exact seed after Matt's block")


def rerun(f):
    initialize(f)
    partial = (TEMPLATES / "AGENTS.md").read_text().split("## Confirming seams")[0]
    (f.path / "ARCHITECTURE.md").write_text(
        (TEMPLATES / "ARCHITECTURE.md").read_text() + "\nKeep this project note.\n")
    (f.path / "AGENTS.md").write_text(partial)
    f.commit("Interrupted setup")
    f.git("push", "-u", "origin", "main")
    agents = finish(f, partial)
    check(partial.rstrip() in agents and agents.count("## Architecture") == 1, "Seed section changed")
    for title in ("Confirming seams", "Recording corrections"):
        check(agents.count(f"## {title}") == 1, f"Expected one {title} section")
    head = tip(f, "main")
    output = f.invoke()
    check("/to-architecture" in output and not f.git("status", "--porcelain")
          and head == tip(f, "main") == f.git("rev-parse", "HEAD"), "Rerun did not finish cleanly")
