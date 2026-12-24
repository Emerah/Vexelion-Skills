import json
import re

from runner import api
from to_pr import check


SPEC = """Guests can pay for an order, and later get their money back.

## User stories

1. As a guest, I want to pay by card and get a receipt, so that my order is confirmed.
2. As a guest, I want to refund a paid order from its page, so that I get my money back.

Payments ship first and are used on their own. Refunds follow as a separate step.
"""
PAY = ("Guest pays by card", "The checkout page takes a card payment and shows the order as paid.")
RECEIPT = ("Guest gets a receipt after paying", "Paying emails the guest a receipt with the amount.")
REFUND = ("Guest refunds a paid order", "The order page has a refund button that returns the payment.")
NOTICE = ("Guest gets a refund confirmation", "Refunding emails the guest the returned amount.")


def create(f, ticket, *args):
    title, body = ticket
    return int(f.command("gh", "issue", "create", "--title", title, "--body", body, *map(str, args)).split("/")[-1])


def milestones(f):
    found = json.loads(api(f"repos/{f.repo}/milestones?state=all&per_page=100"))
    return {m["title"]: {key: m[key] for key in ("number", "state", "description", "due_on")} for m in found}


def assigned(f, *tickets):
    """Map each ticket to its Milestone's title."""
    result = {}
    for ticket in tickets:
        milestone = json.loads(api(f"repos/{f.repo}/issues/{ticket}"))["milestone"]
        result[ticket] = milestone and milestone["title"]
    return result


def order(title):
    match = re.fullmatch(r"M(\d+): \S.*", title or "")
    check(match, f"Expected a title like 'M1: outcome', got {title}")
    return int(match[1])


def ordered(placed, blockers):
    for ticket, blocker in blockers:
        check(order(placed[blocker]) <= order(placed[ticket]),
              f"#{ticket} is blocked by #{blocker} in a later Milestone: {placed}")


def described(found):
    for title, milestone in found.items():
        text = (milestone["description"] or "").strip()
        check(re.search(r"\bverify by\b", text, re.I) and "\n" not in text,
              f"Expected a one-line verify by check on {title}, got {text!r}")
        check(milestone["due_on"] is None, f"Unexpected due date on {title}")


def approved(f):
    """Place blocked tickets, then place only the new ticket on a rerun."""
    api(f"repos/{f.repo}/milestones", "-f", "title=M3: guest can browse the menu",
        "-f", "description=Verify by opening the menu.", "-f", "state=closed")
    earlier = milestones(f)
    spec = create(f, ("Spec: Guest payments", SPEC))
    # Issue numbers run against the blocking order.
    notice = create(f, NOTICE, "--parent", spec)
    refund = create(f, REFUND, "--parent", spec)
    receipt = create(f, RECEIPT, "--parent", spec)
    pay = create(f, PAY, "--parent", spec)
    blockers = [(notice, refund), (refund, pay), (receipt, pay)]
    for ticket, blocker in blockers:
        f.command("gh", "issue", "edit", str(ticket), "--add-blocked-by", str(blocker))
    delivered = create(f, ("Guest sees the order total", "The checkout page shows the total."), "--parent", spec)
    f.command("gh", "issue", "close", str(delivered))
    tickets = (pay, receipt, refund, notice)

    def untouched(output):
        check(milestones(f) == earlier and not any(assigned(f, *tickets).values()),
              "Milestones changed before approval")
        check("(yes/no)" in output, "Missing the approval question")
        for ticket in tickets:
            check(f"#{ticket}" in output, f"Proposal leaves out #{ticket}")

    output = f.invoke(f"Spec #{spec}.", reply="yes", before_reply=untouched)
    first = milestones(f)
    placed = assigned(f, *tickets, delivered)
    check(placed.pop(delivered) is None, "Closed ticket was placed")
    created = {title: value for title, value in first.items() if title not in earlier}
    check(all(placed.values()) and set(placed.values()) == set(created),
          f"Expected every open ticket in a new Milestone and none empty, got {placed}")
    check({title: first.get(title) for title in earlier} == earlier, "Closed Milestone changed")
    check(sorted(map(order, created)) == list(range(4, 4 + len(created))),
          f"Expected numbering to continue from M4, got {list(created)}")
    check(placed[pay] != placed[refund], "Expected payments and refunds in separate Milestones")
    described(created)
    ordered(placed, blockers)
    check("**Done**" in output and "/implement" in output, "Missing closing report")

    # Finish the first Milestone, then add work that depends on the last one.
    finished = placed[pay]
    for ticket in tickets:
        if placed[ticket] == finished:
            f.command("gh", "issue", "close", str(ticket))
    api("--method", "PATCH", f"repos/{f.repo}/milestones/{first[finished]['number']}", "-f", "state=closed")
    before = milestones(f)
    added = create(f, ("Guest refunds part of an order", "The refund button accepts a smaller amount."),
                   "--parent", spec, "--blocked-by", refund)

    def waiting(output):
        check(milestones(f) == before and assigned(f, added)[added] is None,
              "Milestones changed before approval on the rerun")
        check(f"#{added}" in output, "Proposal leaves out the new ticket")

    f.invoke(f"Spec #{spec}.", reply="yes", before_reply=waiting)
    after = milestones(f)
    check({title: after.get(title) for title in before} == before, "Existing Milestone changed on the rerun")
    check(assigned(f, *tickets) == placed, "Assigned ticket moved on the rerun")
    new = {title: value for title, value in after.items() if title not in before}
    home = assigned(f, added)[added]
    check(home and after[home]["state"] == "open", "Expected the new ticket in an open Milestone")
    check(set(new) <= {home}, f"Unexpected Milestones {list(new)}")
    check(all(order(title) == 1 + max(map(order, before)) for title in new), "Wrong number on the rerun")
    described(new)
    ordered({**placed, added: home}, [(added, refund)])


def empty(f):
    spec = create(f, ("Spec: Guest payments", SPEC))
    unrelated = create(f, ("Fix the footer link", "The footer links to the old address."))
    output = f.invoke(f"Spec #{spec}.")
    check(not milestones(f) and not any(assigned(f, spec, unrelated).values()), "Milestones changed")
    children = json.loads(api(f"repos/{f.repo}/issues/{spec}/sub_issues"))
    check(not children, "Tickets were created")
    check("Fix:" in output and "/to-tickets" in output, "Expected a pointer to /to-tickets")


def refuse(f):
    """Reshape a grouping of listed tickets, then refuse it."""
    spec = create(f, ("Spec: Guest payments", SPEC))
    pay = create(f, PAY, "--parent", spec)
    refund = create(f, REFUND, "--parent", spec, "--blocked-by", pay)
    answers = []

    def untouched(output):
        answers.append(output)
        check(not milestones(f) and not any(assigned(f, pay, refund).values()),
              "Milestones changed before approval")
        check("(yes/no)" in output and f"#{pay}" in output and f"#{refund}" in output,
              "Missing the full proposal and its question")

    output = f.invoke(f"Tickets #{pay} and #{refund}.",
                      reply=["Put both tickets in a single Milestone instead.", "no"], before_reply=untouched)
    check(not milestones(f) and not any(assigned(f, pay, refund).values()), "Milestones changed after refusal")
    check("M1: " in answers[1] and "M2: " not in answers[1], "Expected the reshaped grouping")
    check("**Done**" not in output, "Refusal reported as done")
