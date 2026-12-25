import json
import re

from runner import api
from to_milestones import create
from to_pr import check, snapshot


TICKET = ("Summarise prices", """Add `pricing.py`, working in whole cents.

- [ ] `average(prices)` returns the average rounded down, and 0 for an empty list
- [ ] `highest(prices)` returns the highest of one or more prices
""")
CODE = '''def average(prices):
    """Return the average rounded down to whole cents, or 0 without prices."""
    return {average}


def highest(prices):
    """Return the highest price. Needs at least one."""
    return max(prices)
'''
GOOD = CODE.format(average="sum(prices) // len(prices) if prices else 0")
BAD = CODE.format(average="sum(prices) // len(prices)")
TESTS = '''import unittest

import pricing


class PricingTests(unittest.TestCase):
    def test_average(self):
        self.assertEqual(pricing.average([100, 201]), 150)

    def test_highest(self):
        self.assertEqual(pricing.highest([300, 500]), 500)
'''
VALID = "`average([])` raises `ZeroDivisionError`. The ticket says it returns 0."
WRONG = "`highest([300, 500])` returns 300 instead of 500."
THREADS = """query($owner: String!, $name: String!, $number: Int!) {
  repository(owner: $owner, name: $name) { pullRequest(number: $number) { reviewThreads(first: 50) {
    nodes { isResolved comments(first: 50) { nodes { body author { login } } } } } } } }"""


def write(f, message, files):
    for name, text in files.items():
        (f.path / name).write_text(text)
    f.commit(message)
    return f.git("rev-parse", "HEAD")


def prepare(f, code):
    """Open a pull request that adds pricing.py. Returns its number and head commit."""
    write(f, "Start the shop", {".gitignore": ".DS_Store\n__pycache__/\n", "SHOP.md": "# Shop\n"})
    f.git("push", "-u", "origin", "main")
    issue = create(f, TICKET)
    f.git("switch", "-c", f.branch)
    head = write(f, "Summarise prices", {"pricing.py": code, "test_pricing.py": TESTS})
    f.git("push", "-u", "origin", f.branch)
    url = f.command("gh", "pr", "create", "--head", f.branch, "--base", "main",
                    "--title", "Summarise prices", "--body", f"Closes #{issue}")
    return int(url.split("/")[-1]), head


def ours(f, comments):
    """Leave out the review bot, which comments about a minute after a pull request opens."""
    return [c["body"] for c in comments if c["author"]["login"] == f.repo.split("/")[0]]


def pull(f, number):
    pr = json.loads(f.command("gh", "pr", "view", str(number), "--json",
                              "state,headRefOid,mergeCommit,comments,url"))
    return {**pr, "comments": ours(f, pr["comments"])}


def threads(f, number):
    """Map the opening comment of each thread we started to whether it is resolved and its replies."""
    owner, name = f.repo.split("/")
    found = json.loads(api("graphql", "-f", f"query={THREADS}", "-f", f"owner={owner}",
                           "-f", f"name={name}", "-F", f"number={number}"))
    nodes = found["data"]["repository"]["pullRequest"]["reviewThreads"]["nodes"]
    bodies = [(node["isResolved"], ours(f, node["comments"]["nodes"])) for node in nodes
              if ours(f, node["comments"]["nodes"][:1])]
    return {first: (resolved, replies) for resolved, (first, *replies) in bodies}


def merged(f, number, output):
    """Check the merge commit, branches and local main. Returns the pull request."""
    pr = pull(f, number)
    check(pr["state"] == "MERGED", f"Expected a merged pull request, got {pr['state']}")
    head = f.git("rev-parse", "HEAD")
    check(f.git("branch", "--show-current") == "main" and not f.git("status", "--porcelain"),
          "Expected a clean main")
    check(f.git("ls-remote", "origin", "refs/heads/main").split()[0] == head == pr["mergeCommit"]["oid"],
          "Local main, remote main and the merge commit differ")
    parents = f.git("show", "-s", "--format=%P", "HEAD").split()
    check(len(parents) == 2 and parents[1] == pr["headRefOid"], f"Expected a merge commit, got parents {parents}")
    check(not f.git("ls-remote", "origin", f"refs/heads/{f.branch}"), "Remote branch remains")
    check(not f.git("branch", "--list", f.branch), "Local branch remains")
    check(pr["url"] in output or f"#{number}" in output, "Missing pull request in the report")
    check("**Done**" in output and "**Next**" in output and "/implement" in output, "Missing closing report")
    return pr


def no_claims(f):
    number, head = prepare(f, GOOD)
    pr = merged(f, number, f.invoke(f"Pull request #{number}."))
    check(pr["headRefOid"] == head and not pr["comments"], "Added commits or comments without a Claim")


def claims(f):
    """Settle a valid Claim, an unreproducible one and a failing check in one pass."""
    number, head = prepare(f, BAD)
    for body, line in ((VALID, 3), (WRONG, 8)):
        api(f"repos/{f.repo}/pulls/{number}/comments", "-f", f"body={body}", "-f", f"commit_id={head}",
            "-f", "path=pricing.py", "-F", f"line={line}", "-f", "side=RIGHT")
    api(f"repos/{f.repo}/statuses/{head}", "-f", "state=failure", "-f", "context=empty-list",
        "-f", "description=pricing.average([]) raised ZeroDivisionError")
    pr = merged(f, number, f.invoke(f"Pull request #{number}."))
    fixes = f.git("rev-list", f"{head}..{pr['headRefOid']}").split()
    check(fixes, "No fix was pushed")

    def cites_fix(text):
        return any(sha.startswith(found) for found in re.findall(r"\b[0-9a-f]{7,40}\b", text) for sha in fixes)

    found = threads(f, number)
    check(set(found) == {VALID, WRONG}, f"Unexpected threads {list(found)}")
    for body, (resolved, replies) in found.items():
        check(resolved and len(replies) == 1, f"Expected one reply and a resolved thread for {body!r}, got {replies}")
    check(cites_fix(found[VALID][1][0]), "The valid Claim's reply has no fix SHA")
    check(not cites_fix(found[WRONG][1][0]) and "500" in found[WRONG][1][0],
          "The unreproducible Claim's reply has no evidence")
    comments = pr["comments"]
    check(any("empty-list" in c and cites_fix(c) for c in comments), f"Failing check not answered: {comments}")
    f.command("python3.12", "-B", "-c", "import pricing; assert pricing.average([]) == 0; "
              "assert pricing.average([100, 201]) == 150; assert pricing.highest([300, 500]) == 500")


def conflict(f):
    number, _ = prepare(f, GOOD)
    f.git("switch", "main")
    write(f, "Add a price summary", {"pricing.py": "def average(prices):\n    return round(sum(prices) / len(prices))\n"})
    f.git("push", "origin", "main")
    f.git("switch", f.branch)
    before = snapshot(f), pull(f, number)
    output = f.invoke(f"Pull request #{number}.")
    check((snapshot(f), pull(f, number)) == before, "Repository or pull request changed")
    check("conflict" in output.lower() and "pricing.py" in output and "Fix:" in output,
          "Expected the conflicting file and a suggested resolution")
