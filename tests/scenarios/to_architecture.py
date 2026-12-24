import re

from setup_workspace import TEMPLATES
from to_pr import check


SPEC = ("Use this accepted spec. In the Dispatch domain, the Courier API depends on "
        "the Routing layer. Routing cannot import Courier. All audit events go through AuditPort.")
SEED = (TEMPLATES / "ARCHITECTURE.md").read_text()
POINTER = "Read ARCHITECTURE.md before adding a dependency.\n"


def exercise(f, initial, request=SPEC, *, pointer=False, approve=True):
    architecture = f.path / "ARCHITECTURE.md"
    agents = f.path / "AGENTS.md"
    architecture.write_text(initial)
    guidance = "Use the project test runner.\n" + (POINTER if pointer else "")
    agents.write_text(guidance)
    f.commit("Prepare architecture inputs")
    head = f.git("rev-parse", "HEAD")

    def unchanged():
        check(f.git("rev-parse", "HEAD") == head and not f.git("status", "--porcelain"),
              "Workspace changed without approval")

    def proposed(output):
        unchanged()
        for marker in ("ARCHITECTURE.md", "yes/no", "not yet enforced", "AuditPort"):
            check(marker in output, f"Missing {marker} in proposal")
        if not pointer:
            check("AGENTS.md" in output, "Missing pointer proposal")

    output = f.invoke(request, reply="yes" if approve else "no", before_reply=proposed)
    if not approve:
        unchanged()
        return

    document = architecture.read_text()
    index = agents.read_text()
    check(guidance in index and index.count("ARCHITECTURE.md") == 1, "Lost guidance or duplicate pointer")
    check("Not mapped yet" not in document, "Seed remains")
    for marker in ("bird", "codemap", "invariants", "boundaries", "cross-cutting",
                   "AuditPort", "not yet enforced"):
        check(marker.lower() in document.lower(), f"Missing {marker} in map")
    for target in re.findall(r"\]\(([^)#]+)", document):
        if "://" not in target:
            check((f.path / target).exists(), f"Broken link to {target}")
    if request == SPEC:
        check("/to-tickets" in output, "Missing ticketing suggestion")
        for marker in ("Dispatch", "Courier", "Routing"):
            check(marker in document, f"Missing {marker} from spec")
    return document


def seeded(f):
    document = exercise(f, SEED)
    check(SEED.split("_Not mapped")[0].strip() in document, "Lost seed header")


def existing(f):
    rule = "Billing depends on Ledger through InvoicePort. `not yet enforced`"
    original = f"# Architecture\n\n## Boundaries\n\n{rule}\n"
    document = exercise(f, original, pointer=True)
    check(document.count(rule) == 1, "Existing boundary changed or duplicated")


def code(f):
    (f.path / "orders.py").write_text("from audit import AuditPort\n\ndef place(order):\n    AuditPort.record(order)\n")
    (f.path / "audit.py").write_text("class AuditPort:\n    @staticmethod\n    def record(event):\n        print(event)\n")
    document = exercise(f, "# Architecture\n\n## Codemap\n\nOrders logs via LegacyLogger.\n",
                        "Refresh the map from existing code. There is no spec.")
    check("LegacyLogger" not in document and "orders.py" in document and "audit.py" in document,
          "Stale or missing code paths")


def refuse(f):
    exercise(f, SEED, approve=False)
