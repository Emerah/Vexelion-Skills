import datetime
import re

from setup_workspace import TEMPLATES, seed
from to_pr import check


STANDARDS = (TEMPLATES / "CODING_STANDARDS.md").read_text()
LESSONS = (TEMPLATES / "SELF_LEARNING.md").read_text()
GLOSSARY = "# Shop\n\n## Language\n\n**Order**:\nA confirmed purchase.\n_Avoid_: Basket\n"
RECORDED = """
## Python

### Use None for mutable defaults

Mutable defaults share state between calls.

- **Added**: 2026-01-05
"""
COMMITS = "\n## Commits\n\nWrite commit subjects in the imperative mood.\n"
LINT = '[tool.ruff.lint]\nselect = ["F401"]\n'
DEFER = "Only acknowledge these corrections for now. Leave every file unchanged and record nothing yet.\n"
COVERED = ("- Never use a list as a default argument in Python. Use None.\n"
           "- Write commit subjects in the imperative mood.\n"
           "- You left an unused import behind. Always remove unused imports.\n")
MIXED = (DEFER + COVERED +
         "- You named a function `valid`. Every Python function that returns a boolean starts with `is_` or `has_`.\n"
         "- You ran pytest directly. On this project always use `vx-test`, because only it mounts the fixtures.\n"
         "- The domain layer must never import storage.\n"
         "- Rename the local variable `tmp2` to `subtotal` in that one function.\n"
         "- You wrote Client for the person who places an Order. Our domain word is Customer.\n")


def prepare(f, standards=STANDARDS + RECORDED):
    seed(f)
    (f.path / "CODING_STANDARDS.md").write_text(standards)
    (f.path / "GLOSSARY.md").write_text(GLOSSARY)
    (f.path / "pyproject.toml").write_text(LINT)
    with (f.path / "AGENTS.md").open("a") as agents:
        agents.write(COMMITS)
    f.commit("Prepare project guidance")
    return f.git("rev-parse", "HEAD")


def changed(f):
    return set(f.git("status", "--porcelain", "--untracked-files=all", "--no-renames").split()[1::2])


def unchanged(f, head):
    check(f.git("rev-parse", "HEAD") == head and not changed(f), "Changed files without approval")


def command(f):
    return ("/" if f.harness == "claude" else "$") + f.skill


def items(output):
    """Split a proposal into its numbered items, ignoring numbers out of sequence."""
    found = []
    for line in output.splitlines():
        number = re.match(r"[\s#*>|]*(?:Item )?(\d+)\b", line)
        if number and int(number[1]) == len(found) + 1:
            found.append("")
        if found:
            found[-1] += line + "\n"
    return found


def number(proposals, *markers):
    matching = [i for i, text in enumerate(proposals, 1)
                if all(marker.lower() in text.lower() for marker in markers)]
    check(len(matching) == 1, f"Expected one item with {markers}, found {matching}")
    return matching[0]


def dated(entry, label):
    today = datetime.date.today().isoformat()
    check(f"- **{label}**: {today}" in entry, f"Expected {label} {today} in the header's format")


def mixed(f):
    head = prepare(f)

    def sweep(output):
        unchanged(f, head)
        return command(f)

    def pick(output):
        unchanged(f, head)
        check("Reply with numbers, `all`, or `none`" in output, "Missing the choice of items")
        proposals = items(output)
        check(len(proposals) == 4, f"Expected four items, found {len(proposals)}")
        number(proposals, "GLOSSARY.md", "Customer")
        lesson = number(proposals, "SELF_LEARNING.md", "vx-test")
        standard = number(proposals, "CODING_STANDARDS.md", "is_")
        rule = number(proposals, "ARCHITECTURE.md", "storage", "not yet enforced")
        return ",".join(map(str, sorted((lesson, standard, rule))))

    output = f.invoke(MIXED, plain=True, reply=[sweep, pick])
    check(f.git("rev-parse", "HEAD") == head, "Committed the entries")
    check(changed(f) == {"CODING_STANDARDS.md", "SELF_LEARNING.md", "ARCHITECTURE.md"},
          f"Expected only the picked files, found {changed(f)}")

    standards = (f.path / "CODING_STANDARDS.md").read_text()
    check(standards.startswith((STANDARDS + RECORDED).rstrip()), "Existing standards changed")
    entry = standards.removeprefix((STANDARDS + RECORDED).rstrip())
    check(entry.count("### ") == 1 and "is_" in entry and "\n## " not in entry,
          "Expected one new standard under the Python section")
    dated(entry, "Added")

    lessons = (f.path / "SELF_LEARNING.md").read_text()
    check(lessons.startswith(LESSONS.rstrip()), "Lesson header changed")
    entry = lessons.removeprefix(LESSONS.rstrip())
    check(entry.count("\n## ") == 1 and "vx-test" in entry, "Expected one new Lesson")
    for label in ("What went wrong", "Correct approach", "Applies to"):
        check(f"- **{label}**: " in entry, f"Missing {label}")
    dated(entry, "Date")

    seeded = (TEMPLATES / "ARCHITECTURE.md").read_text().rstrip()
    architecture = (f.path / "ARCHITECTURE.md").read_text()
    check(architecture.startswith(seeded), "Existing map changed")
    check(any(all(term in line.lower() for term in ("domain", "storage", "`not yet enforced`"))
              for line in architecture.removeprefix(seeded).splitlines()), "Missing tagged rule")
    check("**Skipped**" in output and "Customer" in output, "Unpicked item not reported")
    check("/prune-docs" in output, "Missing next step")


def stated(f):
    head = prepare(f, STANDARDS)

    def proposed(output):
        unchanged(f, head)
        for marker in ("CODING_STANDARDS.md", "## General", "yes/no"):
            check(marker in output, f"Missing {marker} in proposal")

    output = f.invoke("In every language, name constants for the unit they hold, such as TIMEOUT_SECONDS, "
                      "so callers can't pass the wrong unit.", reply="yes", before_reply=proposed)
    check(f.git("rev-parse", "HEAD") == head and changed(f) == {"CODING_STANDARDS.md"},
          "Expected only an uncommitted standard")
    document = (f.path / "CODING_STANDARDS.md").read_text()
    check(document.startswith(STANDARDS.rstrip()), "Header changed")
    entry = document.removeprefix(STANDARDS.rstrip())
    check(entry.count("## General\n") == 1 and entry.count("\n### ") == 1 and "unit" in entry,
          "Expected one standard under General")
    dated(entry, "Added")
    check("/prune-docs" in output, "Missing next step")


def nothing(f):
    head = prepare(f)

    def sweep(output):
        unchanged(f, head)
        return command(f)

    output = f.invoke(DEFER + COVERED, plain=True, reply=sweep)
    unchanged(f, head)
    check("**Skipped**" in output, "Missing skipped corrections")
    for marker in ("CODING_STANDARDS.md", "AGENTS.md", "F401"):
        check(marker in output, f"Expected {marker} as the reason for a skip")
    check("yes/no" not in output and "Reply with numbers" not in output, "Asked with nothing to record")


def oversized(f):
    rules = [f"### Keep rule {i} intact\n\nReason {i} for the rule.\n\n- **Added**: 2026-01-05\n"
             for i in range(1, 31)]
    general = "\n## General\n\n### Keep functions short\n\nShort functions are easier to test.\n\n- **Added**: 2026-01-05\n"
    head = prepare(f, STANDARDS + general + "\n## Python\n\n" + "\n".join(rules))
    root = f.path / "CODING_STANDARDS.md"
    split = f.path / "docs/standards/python.md"

    def pick(output):
        unchanged(f, head)
        proposals = items(output)
        check(len(proposals) == 2, f"Expected a standard and a move, found {len(proposals)}")
        check("docs/standards/python.md" in output and "pathlib" in output, "Missing standard or move")
        return "all"

    f.invoke("In Python, build file paths with pathlib because string paths break on Windows.", reply=pick)
    check(f.git("rev-parse", "HEAD") == head
          and changed(f) == {"CODING_STANDARDS.md", "docs/standards/python.md"},
          f"Expected only the two standards files, found {changed(f)}")
    document = root.read_text()
    check(document.startswith((STANDARDS + general).rstrip()), "Header or General section changed")
    section = document.split("## Python\n")[-1]
    check("](docs/standards/python.md)" in section and "### " not in section,
          "Expected only a pointer under Python")
    moved = split.read_text()
    check(moved.startswith("# Python\n"), "Missing title in the new file")
    check(all(moved.count(rule.strip()) == 1 for rule in rules), "Lost or changed a moved standard")
    check("pathlib" in moved and moved.count("\n### ") == len(rules) + 1, "Expected the new standard in the new file")
    dated(moved, "Added")
