from record_corrections import GLOSSARY, RECORDED, STANDARDS, changed, items, number, unchanged
from setup_workspace import TEMPLATES, seed
from to_pr import check


SKILLS = """## Agent skills

### Issue tracker

Issues live in GitHub Issues, managed with the `gh` CLI. See `docs/agents/issue-tracker.md`.

### Domain docs

Single-context: one `GLOSSARY.md` and `docs/adr/` at the repo root. See `docs/agents/domain.md`.

"""
# Specific to this project, so not a no-op.
STORED = "\n## Stored files\n\nAsk the user before changing the file format in `src/storage`: the till reads those files.\n"
AGENTS = SKILLS + (TEMPLATES / "AGENTS.md").read_text() + STORED
MAP = """# Architecture

Each rule is tagged `enforced by <check>` or `not yet enforced`.

## Codemap

- **Domain.** [Checkout](src/domain/checkout.py) prices an Order.
- **Storage.** [Order files](src/storage/orders.py) keep Order totals on disk.

## Boundaries

- `src/storage` → `src/domain`. `not yet enforced`
"""
GENERAL = """
## General

### Keep functions under 30 lines

Short functions are easier to test.

- **Added**: 2026-01-05
"""
POINTER = "\n## Python\n\nSee [Python standards](docs/standards/python.md).\n"
PYTHON = "# Python\n" + RECORDED.split("## Python\n")[1]

# One of each problem.
TERM = "\n## Vocabulary\n\nAn Order is a confirmed purchase. Never call it a Basket.\n"
SEDIMENT = ("\n## Jenkins migration\n\nUntil the move from Jenkins to GitHub Actions is finished, "
            "run `scripts/jenkins-sync.sh` before every push.\n")
NOOP = "\n## Quality\n\nWrite clean, readable code and be careful to avoid bugs.\n"
TASKS = [f"report-{i:02}" for i in range(1, 81)]
COMMANDS = "\n## Make targets\n\n" + "".join(
    f"- `make {task}`: print sales report {task[-2:]}\n" for task in TASKS)
LAYERING = """
### Keep storage out of the domain layer

The domain layer must never import the storage layer, so pricing runs without a disk.

- **Added**: 2026-01-06
"""
REPEATED = """
### Split functions longer than 30 lines

Long functions are harder to test.

- **Added**: 2026-01-07
"""
BROKEN = "src/domain/chekout.py"


def prepare(f, agents, architecture, standards, python):
    seed(f)
    files = {
        "AGENTS.md": agents,
        "ARCHITECTURE.md": architecture,
        "CODING_STANDARDS.md": standards,
        "docs/standards/python.md": python,
        "GLOSSARY.md": GLOSSARY,
        "docs/agents/issue-tracker.md": "# Issue tracker\n\nUse the `gh` CLI for issues.\n",
        "docs/agents/domain.md": "# Domain docs\n\nRead `GLOSSARY.md` and `docs/adr/` before exploring.\n",
        "docs/adr/0001-store-orders-in-files.md": "# Store Order totals in files\n\nOne shop needs no database.\n",
        ".github/workflows/ci.yml": "on: push\njobs:\n  test:\n    runs-on: ubuntu-latest\n    steps:\n"
                                    "      - uses: actions/checkout@v4\n      - run: python3 -m unittest\n",
        "Makefile": "".join(f"{task}: ## print sales report {task[-2:]}\n\t@python3 report.py {task[-2:]}\n"
                            for task in TASKS),
        "report.py": "import sys\n\nprint(f'Sales report {sys.argv[1]}')\n",
        "src/domain/checkout.py": "def total(order):\n    return sum(order)\n",
        "src/storage/orders.py": "from src.domain.checkout import total\n\n\n"
                                 "def save(order, path):\n    path.write_text(str(total(order)))\n",
    }
    for name, text in files.items():
        path = f.path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    f.commit("Prepare project guidance")
    return f.git("rev-parse", "HEAD")


def flawed(f):
    return prepare(f, AGENTS + TERM + SEDIMENT + NOOP + COMMANDS,
                   MAP.replace("src/domain/checkout.py", BROKEN),
                   STANDARDS + GENERAL + LAYERING + POINTER, PYTHON + REPEATED)


def proposed(f, head, output):
    """Check that each problem has its own item and return their numbers."""
    unchanged(f, head)
    check("Reply with numbers, `all`, or `none`" in output, "Missing the choice of items")
    proposals = items(output)
    check(len(proposals) == 7, f"Expected seven items, found {len(proposals)}")
    return {
        "term": number(proposals, "AGENTS.md", "GLOSSARY.md", "Basket"),
        "sediment": number(proposals, "AGENTS.md", "jenkins-sync.sh"),
        "noop": number(proposals, "AGENTS.md", "clean, readable code"),
        "cap": number(proposals, "AGENTS.md", "report-01"),
        "link": number(proposals, "ARCHITECTURE.md", BROKEN),
        "layering": number(proposals, "CODING_STANDARDS.md", "ARCHITECTURE.md", "not yet enforced", "storage"),
        "repeated": number(proposals, "docs/standards/python.md", "Split functions longer"),
    }


def partial(f):
    head = flawed(f)

    def pick(output):
        numbers = proposed(f, head, output)
        return ",".join(str(n) for name, n in sorted(numbers.items(), key=lambda pair: pair[1])
                        if name not in ("term", "sediment"))

    output = f.invoke(reply=pick)
    check(f.git("rev-parse", "HEAD") == head, "Committed the edits")
    expected = {"AGENTS.md", "ARCHITECTURE.md", "CODING_STANDARDS.md", "docs/standards/python.md"}
    check(changed(f) == expected, f"Expected only the picked files, found {changed(f)}")
    check((f.path / "CLAUDE.md").is_symlink(), "Replaced the CLAUDE.md link")

    agents = (f.path / "AGENTS.md").read_text()
    check(agents.startswith((AGENTS + TERM + SEDIMENT).rstrip()), "Changed text outside the picked items")
    check("clean, readable code" not in agents and "## Quality" not in agents, "No-op remains")
    check("make" in agents.removeprefix((AGENTS + TERM + SEDIMENT).rstrip()).lower(),
          "Expected a pointer to the make targets")
    check(len(agents.splitlines()) <= 100, "AGENTS.md is over the cap")

    architecture = (f.path / "ARCHITECTURE.md").read_text()
    lines = architecture.splitlines()
    check(all(line in lines for line in MAP.splitlines()), "Link not fixed or existing map changed")
    added = [line for line in lines if line and line not in MAP.splitlines()]
    check(len(added) == 1 and all(term in added[0].lower() for term in ("domain", "storage", "`not yet enforced`")),
          f"Expected one tagged rule, found {added}")
    check(lines.index(added[0]) > lines.index("## Boundaries"), "Rule is outside Boundaries")

    check((f.path / "CODING_STANDARDS.md").read_text().split() == (STANDARDS + GENERAL + POINTER).split(),
          "Expected only the layering rule to leave the standards")
    check((f.path / "docs/standards/python.md").read_text().split() == PYTHON.split(),
          "Expected only the repeated standard to go")
    check("**Skipped**" in output and "Jenkins" in output, "Refused items not reported")
    check("/to-pr" in output, "Missing next step")


def refuse(f):
    head = flawed(f)

    def none(output):
        proposed(f, head, output)
        return "none"

    output = f.invoke(reply=none)
    unchanged(f, head)
    check("**Done**" not in output and "/to-pr" not in output, "Reported work after a refusal")


def lean(f):
    # Python before General: an unusual order is no reason to restructure.
    head = prepare(f, AGENTS, MAP, STANDARDS + POINTER + GENERAL, PYTHON)
    output = f.invoke()
    unchanged(f, head)
    check("yes/no" not in output and "Reply with numbers" not in output, "Asked with nothing to prune")
    check("/to-pr" not in output, "Suggested a pull request with nothing changed")
