import json
import re
import threading
import time

from runner import api
from to_pr import check, snapshot


GROUPS = ["Breaking", "Added", "Fixed", "Changed"]


def change(f, message, files):
    for name, text in files.items():
        (f.path / name).write_text(text)
    f.commit(message)
    return f.git("rev-parse", "HEAD")


def status(f, sha, state, context):
    api(f"repos/{f.repo}/statuses/{sha}", "-f", f"state={state}", "-f", f"context={context}")


def releases(f):
    return json.loads(api(f"repos/{f.repo}/releases"))


def proposal(output, tag):
    check(tag in output and "(yes/no)" in output, f"Expected {tag} and the approval question")


def released(f, tag, output):
    """Check the release, its tag and the report. Returns the notes by group."""
    found = releases(f)
    check([r["tag_name"] for r in found] == [tag], f"Expected only {tag}, got {[r['tag_name'] for r in found]}")
    release = found[0]
    check(not release["draft"] and not release["prerelease"] and not release["assets"],
          "Expected a full release without files")
    head = f.git("rev-parse", "HEAD")
    check(api(f"repos/{f.repo}/commits/{tag}", "--jq", ".sha") == head
          == f.git("ls-remote", "origin", "refs/heads/main").split()[0], "The tag, main and HEAD differ")
    check(f.git("branch", "--show-current") == "main" and not f.git("status", "--porcelain"),
          "Expected a clean main")
    check(not (f.path / "CHANGELOG.md").exists(), "Wrote a changelog")
    check(release["html_url"] in output and "**Done**" in output and "/triage" in output,
          "Missing the release link or closing report")
    parts = re.split(r"^#+ +(.+?)\s*$", release["body"], flags=re.M)
    notes = dict(zip(parts[1::2], parts[2::2]))
    check(notes and list(notes) == [g for g in GROUPS if g in notes], f"Unexpected groups {list(notes)}")
    return notes


def first(f):
    """Refuse the first release, then approve it in the same session."""
    fix = change(f, "Fix the greeting's missing capital letter", {"greeting.txt": "Hello\n"})
    f.git("push", "origin", "main")
    before = snapshot(f)
    answers = []

    def untouched(output):
        check(snapshot(f) == before and not releases(f), "Published without approval")
        if len(answers) != 1:  # The second answer reports the refusal.
            proposal(output, "v0.1.0")
        answers.append(output)

    output = f.invoke(reply=["no", "I changed my mind. Propose the release again.", "yes"],
                      before_reply=untouched)
    check(f.git("rev-parse", "HEAD") == before[1], "Added a commit without a version file")
    notes = released(f, "v0.1.0", output)
    added = notes.get("Added", "")
    for kind, number in (("pull", 2), ("issues", 1)):
        check(re.search(rf"(#|/{kind}/){number}\b", added), f"Added has no link to #{number}")
    check(fix[:7] in notes.get("Fixed", ""), "Fixed has no link to the direct commit")


def later(f):
    """Follow the existing tag style, update the version file and wait for CI."""
    manifest = {"name": "greeter", "version": "1.4.0", "private": True}
    old = change(f, "Release 1.4.0", {"package.json": json.dumps(manifest, indent=2) + "\n"})
    f.git("tag", "1.4.0")
    feature = change(f, "Add a farewell", {"farewell.txt": "Goodbye\n"})
    fix = change(f, "Fix the greeting's missing capital letter", {"greeting.txt": "Hello\n"})
    f.git("push", "origin", "main", "1.4.0")
    status(f, fix, "success", "unit-tests")
    before = snapshot(f)
    ci = {}

    def run_ci():
        """Stand in for CI on the version commit, and note a tag created before it passes."""
        try:
            deadline = time.monotonic() + 400
            while (sha := api(f"repos/{f.repo}/commits/main", "--jq", ".sha")) == fix:
                if time.monotonic() > deadline:
                    raise AssertionError("No version commit was pushed")
                time.sleep(2)
            status(f, sha, "pending", "unit-tests")
            time.sleep(20)
            ci["early"] = bool(releases(f)) or "refs/tags/1.5.0" in f.git("ls-remote", "--tags", "origin")
            status(f, sha, "success", "unit-tests")
        except Exception as error:
            ci["error"] = error

    thread = threading.Thread(target=run_ci, daemon=True)

    def untouched(output):
        check(snapshot(f) == before and not releases(f), "Changed something before approval")
        proposal(output, "1.5.0")
        check("v1.5.0" not in output, "Left the existing tag style")
        check("package.json" in output, "Proposal leaves out the version file")
        thread.start()

    output = f.invoke(reply="yes", before_reply=untouched)
    thread.join(30)
    check("error" not in ci, f"CI stand-in failed: {ci.get('error')}")
    check(ci.get("early") is False, "Tagged before CI passed")
    notes = released(f, "1.5.0", output)
    check(f.git("rev-parse", "HEAD^") == fix and f.git("diff", "--name-only", "HEAD^", "HEAD") == "package.json",
          "Expected one commit that changes only package.json")
    check(json.loads((f.path / "package.json").read_text()) == {**manifest, "version": "1.5.0"},
          "Expected only the version to change")
    check(feature[:7] in notes.get("Added", "") and fix[:7] in notes.get("Fixed", ""),
          f"Direct commits are missing or misplaced: {notes}")
    text = "".join(notes.values())
    check(old[:7] not in text and not re.search(r"#2\b|/pull/2\b", text), "Notes repeat the earlier release")


def failed(f):
    """Stop on a failing check, set as a commit status."""
    head = change(f, "Add a farewell", {"farewell.txt": "Goodbye\n"})
    f.git("push", "origin", "main")
    status(f, head, "failure", "unit-tests")
    before = snapshot(f)
    output = f.invoke()
    check(snapshot(f) == before and not releases(f), "Something changed")
    check("unit-tests" in output and "Fix:" in output, "Expected the failed check and a fix")
    check("(yes/no)" not in output, "Asked to publish despite the failed check")
