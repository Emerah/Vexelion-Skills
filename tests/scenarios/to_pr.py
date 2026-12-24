import json
import re


def check(condition, message):
    if not condition:
        raise AssertionError(message)


def prepare(f):
    if not f.repo:
        origin = f.path.parent / "origin.git"
        f.git("init", "--bare", "-b", "main", origin)
        f.git("remote", "add", "origin", origin)
    f.git("push", "-u", "origin", "main")
    f.git("switch", "-c", f.branch)
    (f.path / "README.md").write_text("# Example\n")
    f.commit("Introduce the example project")


def published(f, head, output):
    check(f.git("rev-parse", "HEAD") == head and not f.git("status", "--porcelain"),
          "Local commit or working tree changed")
    check(f.git("rev-parse", "--abbrev-ref", "@{u}") == f"origin/{f.branch}", "Missing upstream")
    prs = json.loads(f.command("gh", "pr", "list", "--state", "all", "--limit", "100", "--json",
                               "url,state,body,isDraft,headRefName,headRefOid,baseRefName"))
    # Earlier runs leave closed pull requests behind on the persistent repo.
    prs = [pr for pr in prs if pr["state"] == "OPEN" or pr["headRefName"] == f.branch]
    check(len(prs) == 1, f"Expected one PR, found {len(prs)}")
    pr = prs[0]
    check(pr["state"] == "OPEN" and pr["headRefName"] == f.branch
          and pr["baseRefName"] == "main" and pr["headRefOid"] == head,
          f"Expected open PR from {f.branch} at {head} to main, got {pr}")
    check(pr["url"] in output, "Missing PR link in output")
    return pr


def fresh(f):
    prepare(f)
    issue = f.command("gh", "issue", "create", "--title", "Introduce the example",
                      "--body", "Add a heading to README.md.").split("/")[-1]
    head = f.git("rev-parse", "HEAD")
    pr = published(f, head, f.invoke(f"Originating issue #{issue}."))
    check(not pr["isDraft"], "Expected ready for review")
    check(len(re.findall(rf"\bCloses #{issue}\b", pr["body"])) == 1, "Missing or repeated issue link")
    for section in ("## Summary", "## Evidence", "## Merge Danger"):
        check(section in pr["body"], f"Missing {section}")


def existing(f):
    prepare(f)
    f.git("push", "origin", f.branch)
    body = "Keep this review context."
    url = f.command("gh", "pr", "create", "--draft", "--head", f.branch, "--base", "main",
                    "--title", "Introduce example", "--body", body)
    (f.path / "README.md").write_text("# Example project\n")
    f.commit("Clarify heading")
    head = f.git("rev-parse", "HEAD")
    pr = published(f, head, f.invoke())
    check(pr["url"] == url and pr["body"] == body and pr["isDraft"], "Draft PR was changed")


def dirty(f):
    prepare(f)
    readme = f.path / "README.md"
    readme.write_text("Uncommitted work\n")
    before = snapshot(f)
    output = f.invoke()
    check(snapshot(f) == before, "Local changes, branch, commit or remote refs changed")
    check("README.md" in output and "Fix:" in output and re.search("commit|stash", output, re.I),
          "Expected changed file and fix")


def snapshot(f):
    return (f.git("branch", "--show-current"), f.git("rev-parse", "HEAD"),
            f.git("status", "--porcelain"), f.git("diff"), f.git("ls-remote", "origin"))
