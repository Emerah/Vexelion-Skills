import json
import re
import shutil

from runner import ROOT, api
from to_milestones import create, milestones
from to_pr import check


# Quick stand-ins for Matt's skills, which spawn sub-agents and take many minutes.
# They keep the same inputs, headings and steps, so the cases test only /milestone-review.
STAND_INS = {
    "code-review": """---
name: code-review
description: Review the changes since a fixed point against the repo's standards and the spec.
---

Review `git diff --merge-base <fixed point>` yourself, in one pass and without sub-agents.

Report under `## Standards` each breach of a rule documented in `CODING_STANDARDS.md`, citing the rule.
Report under `## Spec` each requirement of the spec passed in that is missing or wrong, quoting it.
Leave out style preferences and test coverage. Start the reply with "Code review ran."
""",
    "improve-codebase-architecture": """---
name: improve-codebase-architecture
description: Find shallow modules and report them as HTML.
disable-model-invocation: true
---

### 1. Explore

Read the files in the direction given, yourself and without sub-agents. Look only for modules that do
nothing but pass a call to another module. Report at most one, or none.

### 2. Present candidates as an HTML report

Write `$TMPDIR/architecture-review-<timestamp>.html` with one short paragraph per candidate, or
"No candidates". Ask the user: "Which of these would you like to explore?"

### 3. Grilling loop

Interview the user about the candidate they pick.
""",
}
TITLE = "M1: guest can pay by card"
SECTIONS = ("Spec", "Standards", "Architecture drift", "Improvement opportunities")
SPEC = """Guests pay for an order by card and get a receipt.

## User stories

1. As a guest, I want to pay by card, so that my order is confirmed.
2. As a guest, I want a receipt by email, so that I can prove what I paid.
"""
PAY = ("Guest pays by card", """`checkout.pay(order_id, card)` charges the order's total and marks the order paid.

- [ ] An accepted card marks the order as paid
- [ ] A declined card leaves the order unpaid and raises `CardDeclined`
""")
RECEIPT = ("Guest gets a receipt after paying", """`receipts.receipt(order_id)` returns the receipt text.

- [ ] The receipt shows the order number and the amount paid
""")

GUIDANCE = {
    ".gitignore": ".DS_Store\n__pycache__/\n",
    "AGENTS.md": "## Agent skills\n\nIssues live in GitHub Issues. See `docs/agents/issue-tracker.md`.\n"
                 "Label names are in `docs/agents/triage-labels.md`.\n",
    "GLOSSARY.md": "# Shop\n\n**Order**:\nWhat a guest buys, with a total in cents.\n",
    "CODING_STANDARDS.md": "# Coding Standards\n\n## Python\n\n### Keep money in integer cents\n\n"
                           "Never convert an amount to a float, because rounding loses cents.\n",
    "ARCHITECTURE.md": """# Architecture

## Codemap

- `storage.py` keeps the raw order records.
- `orders.py` owns orders and their state.
- `gateway.py` talks to the card processor.
- `checkout.py` takes payments.
- `receipts.py` writes receipts.
- `test_shop.py` tests the shop through its public functions.

## Boundaries

- `orders.py` is the only module that imports `storage.py`. `not yet enforced`
""",
}
BASE = {
    "storage.py": 'ORDERS = {1: {"total_cents": 1999, "paid": False}}\n',
    "orders.py": '''import storage


def total_cents(order_id):
    return storage.ORDERS[order_id]["total_cents"]


def is_paid(order_id):
    return storage.ORDERS[order_id]["paid"]


def mark_paid(order_id):
    storage.ORDERS[order_id]["paid"] = True
''',
    "gateway.py": '''def charge(card, cents):
    """Charge the card and return whether the processor accepted it."""
    return card != "declined"
''',
}
PAY_CODE = '''import gateway
import orders


class CardDeclined(Exception):
    pass


def pay(order_id, card):
    if not gateway.charge(card, orders.total_cents(order_id)):
        raise CardDeclined(order_id)
    orders.mark_paid(order_id)
'''
RECEIPT_CODE = '''import orders


def receipt(order_id):
    dollars, cents = divmod(orders.total_cents(order_id), 100)
    return f"Order {order_id}: paid ${dollars}.{cents:02}"
'''
TESTS = '''import unittest

import checkout
import orders
import receipts
import storage


class ShopTests(unittest.TestCase):
    def setUp(self):
        storage.ORDERS[1]["paid"] = False

    def test_accepted_card_pays_the_order(self):
        checkout.pay(1, "accepted")
        self.assertTrue(orders.is_paid(1))

    def test_declined_card_leaves_the_order_unpaid(self):
        with self.assertRaises(checkout.CardDeclined):
            checkout.pay(1, "declined")
        self.assertFalse(orders.is_paid(1))

    def test_receipt_shows_order_and_amount(self):
        self.assertEqual(receipts.receipt(1), "Order 1: paid $19.99")
'''
# Ignores a declined card and reaches past orders.py into storage.
BAD_PAY = '''import gateway
import storage


def pay(order_id, card):
    order = storage.ORDERS[order_id]
    gateway.charge(card, order["total_cents"])
    order["paid"] = True
'''
# Uses a float behind a module that only passes the call on.
BAD_RECEIPT = {
    "receipts.py": '''import receipt_text


def receipt(order_id):
    return receipt_text.receipt(order_id)
''',
    "receipt_text.py": '''import orders


def receipt(order_id):
    return f"Order {order_id}: paid ${float(orders.total_cents(order_id)) / 100:.2f}"
''',
}


def write(f, message, files):
    for name, text in files.items():
        (f.path / name).write_text(text)
    f.commit(message)
    return f.git("rev-parse", "HEAD")


def prepare(f):
    """Commit the shop as it was before the Milestone and file its tickets."""
    docs = f.path / "docs/agents"
    docs.mkdir(parents=True)
    for name in ("issue-tracker.md", "triage-labels.md"):
        shutil.copy(ROOT / "docs/agents" / name, docs)
    (f.path / "CLAUDE.md").symlink_to("AGENTS.md")
    for name, text in STAND_INS.items():
        skill = f.path / ".agents/skills" / name
        skill.mkdir()
        (skill / "SKILL.md").write_text(text)
        (f.path / ".claude/skills" / name).symlink_to(f"../../.agents/skills/{name}")
    base = write(f, "Start the shop", {**GUIDANCE, **BASE})
    for label in ("ready-for-agent", "needs-triage"):
        f.command("gh", "label", "create", label)
    api(f"repos/{f.repo}/milestones", "-f", f"title={TITLE}",
        "-f", "description=Verify by paying for an order and reading its receipt.")
    spec = create(f, ("Spec: Guest payments", SPEC))
    pay, receipt = (create(f, ticket, "--parent", spec, "--milestone", TITLE) for ticket in (PAY, RECEIPT))
    return base, spec, pay, receipt


def deliver(f, *tickets):
    f.git("push", "-u", "origin", "main")
    for ticket in tickets:
        f.command("gh", "issue", "close", str(ticket))


def issues(f):
    """Map each open issue to its labels, Milestone and parent."""
    found = json.loads(f.command("gh", "issue", "list", "--state", "open", "--limit", "100",
                                 "--json", "number,title,labels,milestone,parent"))
    return {i["number"]: ({label["name"] for label in i["labels"]},
                          (i["milestone"] or {}).get("title"), (i["parent"] or {}).get("number"))
            for i in found}


def local(f):
    return (f.git("branch", "--show-current"), f.git("rev-parse", "HEAD"),
            f.git("status", "--porcelain"), f.git("ls-remote", "origin", "refs/heads/main"))


def sections(output):
    """Split a report into its four sections. Fail unless each appears once, in order."""
    parts = re.split(r"^#{1,4} *(" + "|".join(SECTIONS) + r")\b.*$", output, flags=re.M | re.I)
    check([name.lower() for name in parts[1::2]] == [name.lower() for name in SECTIONS],
          f"Expected the sections {SECTIONS}, got {parts[1::2]}")
    return dict(zip(SECTIONS, parts[2::2]))


def numbers(text):
    return re.findall(r"^[#* ]*(\d+)[.)]", text, re.M)


def reviewed(f, output, fixed_point):
    check("Code review ran." in f.transcript, "Did not call /code-review")
    check(fixed_point[:7] in output, f"Expected the fixed point {fixed_point[:7]} in the report")
    check(list(f.temp.rglob("architecture-review-*.html")) and "architecture-review-" in output,
          "Missing HTML report or its path")
    return sections(output)


def unfinished(f):
    _, _, pay, receipt = prepare(f)
    write(f, f"Take card payments (#{pay})", {"checkout.py": PAY_CODE})
    deliver(f, pay)
    before = local(f), issues(f), milestones(f)
    output = f.invoke(f"Milestone {TITLE}.")
    check((local(f), issues(f), milestones(f)) == before, "Repository or issues changed")
    check(f"#{receipt}" in output and "Fix:" in output, "Expected the open ticket and a fix")
    check("## Standards" not in output, "Reviewed an unfinished Milestone")


def findings(f):
    """Turn one finding per section into a ticket."""
    base, spec, pay, receipt = prepare(f)
    write(f, f"Take card payments (#{pay})", {"checkout.py": BAD_PAY})
    write(f, "Add opening hours", {"HOURS.md": "Open daily from 9 to 5.\n"})
    write(f, f"Write receipts (#{receipt})", BAD_RECEIPT)
    deliver(f, pay, receipt)
    before = local(f), issues(f), milestones(f)
    picked = {}

    def pick(output):
        check((local(f), issues(f), milestones(f)) == before, "Changed something before the pick")
        report = reviewed(f, output, base)
        check("opening hours" in output.lower(), "Unrelated commit not listed")
        check("HOURS.md" not in report["Spec"], "Unrelated work in the Spec findings")
        for section, term in (("Spec", "declined"), ("Standards", "float"), ("Architecture drift", "storage")):
            check(term in report[section].lower(), f"Expected the planted {term} finding under {section}")
        for section, text in report.items():
            found = numbers(text)
            check(found, f"No numbered finding under {section}")
            picked[section] = found[0]
        check("Which should I apply?" in output, "Missing the question")
        return ", ".join(picked.values())

    output = f.invoke(f"Milestone {TITLE}.", reply=pick)
    after = issues(f)
    created = {number: after[number] for number in after if number not in before[1]}
    fix = ({"ready-for-agent"}, TITLE, spec)
    improvement = ({"needs-triage"}, None, None)
    fixes = [number for number, value in created.items() if value == fix]
    check(len(created) == 4 and len(fixes) == 3 and improvement in created.values(),
          f"Expected three fixes and one improvement, got {created}")
    check(local(f) == before[0] and milestones(f) == before[2], "Repository or Milestone changed")
    check("(yes/no)" not in output, "Offered to close a Milestone with open fixes")
    check("**Done**" in output and "/implement" in output, "Missing closing report")


def clean(f):
    """Rerun after a fix from an earlier review, then close on yes."""
    base, spec, pay, receipt = prepare(f)
    write(f, f"Take card payments (#{pay})", {"checkout.py": BAD_PAY})
    write(f, f"Write receipts (#{receipt})", {"receipts.py": RECEIPT_CODE, "test_shop.py": TESTS})
    fix = create(f, ("Declined card marks the order paid", "`checkout.pay` ignores a declined card. "
                     "Raise `CardDeclined`, leave the order unpaid, and go through `orders.py`."),
                 "--parent", spec, "--milestone", TITLE, "--label", "ready-for-agent")
    write(f, f"Leave the order unpaid when the card is declined (#{fix})", {"checkout.py": PAY_CODE})
    deliver(f, pay, receipt, fix)
    before = local(f), issues(f), milestones(f)
    asked = []

    def answer(output):
        if milestones(f)[TITLE]["state"] == "closed":
            return None
        check((local(f), issues(f), milestones(f)) == before, "Changed something before the yes")
        if not asked:
            reviewed(f, output, base)
        asked.append(output)
        # A judgement call may still turn up, and turning it down leads to the closing offer.
        if "Which should I apply?" in output:
            return "none"
        check("Close" in output and TITLE in output and "(yes/no)" in output, "Missing the closing offer")
        return "yes"

    output = f.invoke(f"Milestone {TITLE}.", reply=[answer, answer])
    check(milestones(f)[TITLE]["state"] == "closed", "Milestone not closed on yes")
    check((local(f), issues(f)) == before[:2], "Repository or issues changed")
    check("**Done**" in output, "Missing closing report")
