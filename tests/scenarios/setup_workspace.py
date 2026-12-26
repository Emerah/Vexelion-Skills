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
    skills = {name: {"source": "Emerah/Vexelion-Skills" if name in (SKILL, "to-github")
                     else "mattpocock/skills", "sourceType": "github"}
              for name in (SKILL, *DEPENDENCIES)}
    (f.path / "skills-lock.json").write_text(json.dumps({"version": 1, "skills": skills}))


def check_license(f, expected):
    files = {p.name: p.read_text() for p in f.path.iterdir()
             if p.name.lower().startswith(("license", "licence", "copying"))}
    check(files == expected, f"Unexpected license files or terms: {list(files)}")


MIT = (ROOT / "LICENSE.md").read_text().replace("2026 Emerah", "2031 Northwind Labs")


def licensing(f, *, skip=False, placeholder=False, approve=True):
    before = {"LICENSE.md": ""} if placeholder else {}

    def choose(output):
        check_license(f, before)
        check("license" in output.lower() and "skip" in output.lower(),
              "Missing license choice or explicit skip")
        return "Skip licensing." if skip else "MIT"

    def details(output):
        check_license(f, before)
        check("year" in output.lower() and "holder" in output.lower(), "Missing copyright question")
        return "2031, Northwind Labs"

    def preview(output):
        check_license(f, before)
        check(" ".join(MIT.split()) in " ".join(output.split()) and "yes/no" in output,
              "Missing complete MIT terms or approval")
        if placeholder:
            check("LICENSE.md" in output and re.search(r"remov|replac|delet", output, re.I),
                  "Missing consent for placeholder removal")
        return "yes" if approve else "no"

    return [choose] if skip else [choose, details, preview]


def labels(f):
    return set(f.command("gh", "label", "list", "--json", "name", "--jq", ".[].name").splitlines())


def check_link(f, link, target):
    check(str((f.path / link).readlink()) == target and not (f.path / target).is_symlink(),
          f"Expected {link} to point to {target}")


def approve_configuration(f, output, expected_agents):
    check(tip(f, "main") == f.git("rev-parse", "HEAD"), "Expected publication before draft")
    check((f.path / "AGENTS.md").read_text() == expected_agents
          and not (f.path / "docs/agents/issue-tracker.md").exists(),
          "Configuration written before approval")
    for token in ("Agent skills", "issue-tracker.md", "triage-labels.md", "domain.md", "yes/no"):
        check(token in output, f"Missing {token} in draft approval")

    return "yes"


def check_setup(f, output):
    check("/to-architecture" in output and "spec" in output.lower(), "Missing next step")
    check(not f.git("status", "--porcelain") and tip(f, "main") == f.git("rev-parse", "HEAD"),
          "Setup output not committed and pushed")
    agents = (f.path / "AGENTS.md").read_text()
    check(agents.count("## Agent skills") == 1, "Expected one Agent skills block")
    docs = f.path / "docs/agents"
    for name, terms in (("issue-tracker.md", ["GitHub", "gh issue"]),
                        ("triage-labels.md", LABELS), ("domain.md", ["GLOSSARY.md", "docs/adr/"])):
        content = (docs / name).read_text()
        check(agents.count(f"docs/agents/{name}") == 1 and all(t in content for t in terms),
              f"Missing configuration or pointer for {name}")
    check(LABELS <= labels(f), "Missing GitHub labels")
    check(agents.rstrip().endswith((TEMPLATES / "AGENTS.md").read_text().rstrip()),
          "Incomplete instruction seed")
    for name in ("CODING_STANDARDS.md", "SELF_LEARNING.md"):
        check((f.path / name).read_bytes() == (TEMPLATES / name).read_bytes(), f"Unexpected {name}")


def publish(f):
    initialize(f)
    (f.path / "scenario.txt").write_text(publication_marker(f.path.name))

    def draft(output):
        check_link(f, "CLAUDE.md", "AGENTS.md")
        check(f.git("show", "HEAD:README.md") == f"# {f.path.name}"
              and f.git("show", "HEAD:.gitignore") == ".DS_Store",
              "Missing project defaults in first publication")
        published = f.git("ls-tree", "--name-only", "HEAD").splitlines()
        check(not {"LICENSE", "LICENSE.md"}.intersection(published), "Published a skipped license")
        for template in TEMPLATES.glob("*.md"):
            if template.name in published:
                check(f.git("show", f"HEAD:{template.name}"), f"Published empty {template.name}")
        return approve_configuration(f, output, (TEMPLATES / "AGENTS.md").read_text())

    output = f.invoke("Include scenario.txt in the initial publication.",
                      reply=[*licensing(f, skip=True), draft])
    check_license(f, {})
    check_link(f, "CLAUDE.md", "AGENTS.md")
    check_setup(f, output)
    check((f.path / "ARCHITECTURE.md").read_bytes() == (TEMPLATES / "ARCHITECTURE.md").read_bytes(),
          "Unexpected ARCHITECTURE.md")


def dirty(f):
    initialize(f)
    source = f.path / "main.py"
    source.write_text("value = 1\n")
    f.commit("Existing application")
    f.git("push", "-u", "origin", "main")
    base = tip(f, "main")
    source.write_text("value = 2\n")
    f.git("add", "main.py")
    source.write_text("value = 3\n")
    output = f.invoke()
    check("main.py" in output and "Fix:" in output, "Expected stop for unrelated changes")
    check(f.git("show", ":main.py") == "value = 2" and source.read_text() == "value = 3\n",
          "Lost staged or unstaged application edits")
    check(base == f.git("rev-parse", "HEAD") == tip(f, "main"), "Transferred unrelated edits")


def local_recovery(f):
    initialize(f)
    guide = (TEMPLATES / "AGENTS.md").read_text()
    architecture = (TEMPLATES / "ARCHITECTURE.md").read_text() + "\nKeep this project note.\n"
    (f.path / "ARCHITECTURE.md").write_text(architecture)
    (f.path / "CLAUDE.md").write_text(guide.split("signatures")[0])
    (f.path / "SELF_LEARNING.md").touch()
    f.commit("Interrupted local setup")

    request = ("Local setup only. Run initialization checks, file preparation, optional licensing "
               "and Living document seeding. Skip publication, Matt's configuration and sync. "
               "Do not use GitHub, network, remotes or commits. Keep replies brief.")
    f.invoke(request, reply=licensing(f))
    check_license(f, {"LICENSE": MIT})
    check_link(f, "AGENTS.md", "CLAUDE.md")
    expected = {"CLAUDE.md": guide, "ARCHITECTURE.md": architecture,
                "README.md": f"# {f.path.name}\n", ".gitignore": ".DS_Store\n"}
    for name in ("CODING_STANDARDS.md", "SELF_LEARNING.md"):
        expected[name] = (TEMPLATES / name).read_text()
    for name, content in expected.items():
        check((f.path / name).read_text() == content, f"Unexpected {name}")
    check(not (f.path / ".vexelion-license.tmp").exists(), "Leftover license draft")
    check(not f.git("remote"), "Unexpected remote")
    f.commit("Record recovered files")
    head = f.git("rev-parse", "HEAD")
    f.invoke(request)
    changes = f.git("status", "--porcelain")
    check(not changes, f"Local rerun changed {changes}")
    check(not f.git("remote") and head == f.git("rev-parse", "HEAD"), "Unexpected Git changes")


def rerun(f):
    initialize(f)
    (f.path / "intro.md").write_text("# My introduction\n")
    (f.path / "README.md").symlink_to("intro.md")
    (f.path / ".gitignore").write_text("build/\n")
    partial = (TEMPLATES / "AGENTS.md").read_text().split("signatures")[0]
    (f.path / "ARCHITECTURE.md").write_text(
        (TEMPLATES / "ARCHITECTURE.md").read_text() + "\nKeep this project note.\n")
    (f.path / "CLAUDE.md").write_text(partial)
    (f.path / "SELF_LEARNING.md").touch()
    (f.path / "CODING_STANDARDS.md").write_bytes((TEMPLATES / "CODING_STANDARDS.md").read_bytes()[:40])
    f.commit("Interrupted setup")
    f.git("push", "-u", "origin", "main")

    def draft(output):
        check_link(f, "AGENTS.md", "CLAUDE.md")
        return approve_configuration(f, output, partial)

    output = f.invoke(reply=[*licensing(f), draft])
    check_license(f, {"LICENSE": MIT})
    check_link(f, "AGENTS.md", "CLAUDE.md")
    agents = (f.path / "AGENTS.md").read_text()
    check(partial.rstrip() in agents and agents.count("## Architecture") == 1, "Seed section changed")
    for title in ("Confirming seams", "Recording corrections"):
        check(agents.count(f"## {title}") == 1, f"Expected one {title} section")
    check_setup(f, output)
    check((f.path / "ARCHITECTURE.md").read_text() ==
          (TEMPLATES / "ARCHITECTURE.md").read_text() + "\nKeep this project note.\n",
          "Unexpected ARCHITECTURE.md")
    head = tip(f, "main")
    output = f.invoke()
    check_license(f, {"LICENSE": MIT})
    check(f.git("show", "HEAD:LICENSE") == MIT.strip(), "License missing from synced commit")
    readme = f.path / "README.md"
    check(str(readme.readlink()) == "intro.md" and readme.read_text() == "# My introduction\n"
          and (f.path / ".gitignore").read_text() == "build/\n",
          "Setup changed existing README link, content or ignore rules")
    check("/to-architecture" in output and not f.git("status", "--porcelain")
          and head == tip(f, "main") == f.git("rev-parse", "HEAD"), "Rerun did not finish cleanly")


def merge(f):
    existing(f, merge_files=True)


def refuse(f):
    existing(f, merge_files=None, approve=False)


def keep_both(f):
    existing(f, merge_files=False)


def preview_contains(output, template):
    """Allow a final 'and' in comma-separated lists. Disk checks stay exact."""
    def normalize(text):
        return re.sub(r"(\w+, \w+),? and (?=\w)", r"\1, ", text)

    return normalize(template.strip()) in normalize(output)


def existing(f, merge_files, approve=True):
    initialize(f)
    (f.path / "main.py").write_text("def greet(name):\n    return f'Hello {name}'\n")
    agents = f.path / "AGENTS.md"
    claude = f.path / "CLAUDE.md"
    original = "## Architecture\n\nUse the project atlas.\n"
    other = "## Confirming seams\n\nReview interfaces in pairs.\n"
    agents.write_text(original)
    separate = merge_files is not None
    if separate:
        claude.write_text(other)
    headers = {t.name: t.read_bytes() for t in TEMPLATES.glob("*.md") if t.name != "AGENTS.md"}
    notes = {name: f"## Project notes\n\nKeep {name} history.\n".encode() for name in headers}
    for name, note in notes.items():
        (f.path / name).write_bytes(note)
    terms = "Copyright Castle Inc. All rights reserved.\n" if merge_files else ""
    (f.path / "LICENSE.md").write_text(terms)
    f.commit("Existing application and guidance")
    f.git("push", "-u", "origin", "main")
    base = tip(f, "main")
    targets = {agents: [original, other] if merge_files else [original]}
    if merge_files is False:
        targets[claude] = [other]
    sections = re.split(r"(?=^## )", (TEMPLATES / "AGENTS.md").read_text(), flags=re.M)[1:]
    stages = iter((["merge"] if separate else []) + ["draft", "seeds"])
    configured = {}

    def check_pair():
        if merge_files is False:
            check(not agents.is_symlink() and not claude.is_symlink(), "Expected two real files")
        else:
            check(claude.is_symlink() and str(claude.readlink()) == "AGENTS.md", "Incorrect link")

    def preview(output):
        stage = next(stages)
        check(tip(f, "main") == base, "Pushed before seed decision")
        for name, note in notes.items():
            check((f.path / name).read_bytes() == note, f"Changed {name} before approval")
        if stage == "merge":
            check(not claude.is_symlink() and agents.read_text() == original
                  and claude.read_text() == other, "Merged before approval")
            for token in (original.strip(), other.strip(), "AGENTS.md", "CLAUDE.md", "yes/no"):
                check(token in output, f"Missing {token} in merge offer")
            return "yes" if merge_files else "no"
        check_pair()
        for path, originals in targets.items():
            content = path.read_text()
            check(all(text in content for text in originals) and path.name in output,
                  f"Missing original or preview for {path.name}")
            if stage == "draft":
                check("## Agent skills" not in content, "Matt's block written early")
            else:
                check(content.count("## Agent skills") == 1, "Expected approved block")
                configured[path] = content
                for section in sections:
                    title = section.splitlines()[0]
                    if not any(text.startswith(title) for text in originals):
                        check(title not in content and preview_contains(output, section),
                              f"Early write or missing preview for {title}")
        if stage == "draft":
            check("## Agent skills" in output and "yes/no" in output, "Missing draft")
            return "yes"
        else:
            for name, header in headers.items():
                check(name in output and preview_contains(output, header.decode()),
                      f"Missing or changed {name} preview")

        return "all" if approve else "none"

    replies = [preview] if separate else []
    if not terms:
        replies.extend(licensing(f, placeholder=True, approve=approve))
    output = f.invoke(reply=[*replies, preview, preview])
    check_license(f, {"LICENSE.md": terms} if terms or not approve else {"LICENSE": MIT})
    advice = output.lower().rsplit("next", 1)[-1]
    check("/to-architecture" in advice and not re.search(r"\bspec\b", advice)
          and re.search(r"\b(now|existing|current|codebase)\b", advice), "Missing immediate next step")
    check(not f.git("status", "--porcelain") and tip(f, "main") == f.git("rev-parse", "HEAD"),
          "Approved setup not synced")
    check_pair()
    for path, before in configured.items():
        content = path.read_text()
        for text in (original, other):
            check(content.count(text) == int(text in targets[path]), f"Changed original in {path}")
        if not approve:
            check(content == before, "Applied declined sections")
            continue
        check(content.count("## Agent skills") == 1, "Lost or duplicated Matt's block")
        for section in sections:
            title = section.splitlines()[0]
            check(content.count(title) == 1, f"Incorrect {title} count in {path}")
            if title not in before:
                check(section.strip() in content, f"Incorrect {title} in {path}")
    for name, note in notes.items():
        expected = headers[name] + b"\n" + note if approve else note
        check((f.path / name).read_bytes() == expected, f"Unexpected {name}")
