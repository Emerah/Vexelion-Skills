#!/usr/bin/env python3
"""Inspect a pull request, then settle its Claims, merge it and sync main.

Prints one JSON object. Its status is ok, decision, stop or error.
Exit status: 0 for ok and decision, 1 for error, 2 for bad usage, 3 for stop.
Requires Python 3.9, Git 2.38 and GitHub CLI. Secret values never reach the output.
"""
import argparse
from collections import Counter
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import time

MAIN = "refs/heads/main"
AGAIN = "Run /merge-pr again to inspect the current pull request."
FAILED = {"FAILURE", "TIMED_OUT", "STARTUP_FAILURE", "ACTION_REQUIRED", "ERROR"}
OUTCOMES = {"fixed": "commit", "planned": "issue", "new-issue": "issue", "not-reproducible": None}
PROTECTION = r"GH006|GH013|protected branch|branch policy|rule violation|required status|review is required"

COMMENTS = "comments(first: 50, after: $after) { nodes { id body url viewerDidAuthor author { login } } " \
           "pageInfo { hasNextPage endCursor } }"
THREADS = """query($owner: String!, $name: String!, $number: Int!, $cursor: String, $after: String) {
  repository(owner: $owner, name: $name) { pullRequest(number: $number) {
    page: reviewThreads(first: 100, after: $cursor) {
      nodes { id isResolved isOutdated path line originalLine %s } pageInfo { hasNextPage endCursor } } } } }""" % COMMENTS
THREAD = "query($id: ID!, $after: String) { node(id: $id) { ... on PullRequestReviewThread { %s } } }" % COMMENTS
CHECKS = """query($owner: String!, $name: String!, $oid: GitObjectID!, $cursor: String) {
  repository(owner: $owner, name: $name) { object(oid: $oid) { ... on Commit { statusCheckRollup {
    page: contexts(first: 100, after: $cursor) { nodes {
      ... on CheckRun { id name conclusion detailsUrl title summary checkSuite { workflowRun { workflow { name } } } }
      ... on StatusContext { id context state description targetUrl } }
      pageInfo { hasNextPage endCursor } } } } } } }"""
PR_COMMENTS = """query($owner: String!, $name: String!, $number: Int!, $cursor: String) {
  repository(owner: $owner, name: $name) { pullRequest(number: $number) {
    page: comments(first: 100, after: $cursor) { nodes { body viewerDidAuthor }
      pageInfo { hasNextPage endCursor } } } } }"""
REPLY = """mutation($thread: ID!, $body: String!) {
  addPullRequestReviewThreadReply(input: {pullRequestReviewThreadId: $thread, body: $body}) { comment { url } }
  resolveReviewThread(input: {threadId: $thread}) { thread { isResolved } } }"""
MARKER = "<!-- vexelion:merge-pr"
RESOLVE = "mutation($thread: ID!) { resolveReviewThread(input: {threadId: $thread}) { thread { isResolved } } }"


# Secret detection. Patterns run on bytes so any file can be scanned.

TOKENS = [(kind, re.compile(pattern)) for kind, pattern in (
    ("GitHub token", rb"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})"),
    ("GitLab token", rb"\bglpat-[\w-]{20,}"),
    ("AWS access key", rb"\b(?:AKIA|ASIA)(?![A-Z0-9]{0,9}EXAMPLE)[A-Z0-9]{16}\b"),
    ("Google credential", rb"\b(?:AIza[\w-]{35}|ya29\.[\w-]{20,}|GOCSPX-[\w-]{20,})"),
    ("Slack credential", rb"\b(?:xox[abeoprs]-|xapp-)[\w-]{10,}"
                         rb"|hooks\.slack\.com/services/T\w+/B\w+/\w+"),
    ("Stripe key", rb"\b(?:[sr]k_live_|whsec_)[A-Za-z0-9]{16,}"),
    ("API key", rb"(?<![\w-])sk-(?=[\w-]*\d)(?=[\w-]*[A-Z])[\w-]{20,}"),
    ("Package registry token", rb"\b(?:npm_[A-Za-z0-9]{36}|pypi-[\w-]{50,})"),
    ("Service token", rb"\b(?:hf_[A-Za-z0-9]{30,}|dop_v1_[a-f0-9]{64}|shpat_[a-fA-F0-9]{32}"
                      rb"|SG\.[\w-]{16,}\.[\w-]{16,})"),
    ("JSON Web Token", rb"\beyJ[\w-]{10,}\.eyJ[\w-]{10,}\.[\w-]{10,}"),
    ("private key", rb"-----BEGIN [A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?-----[\s\S]{0,300}?[A-Za-z0-9+/=]{40}"
                    rb"|PuTTY-User-Key-File-\d"),
)]
# These need a plausible value, so placeholders and code don't count.
PASSWORD = rb"passw(?:or)?d|passphrase|pwd"
KEYWORD = PASSWORD + rb"|secret|token|(?:api|access|account|private|auth|shared)[_-]?key"
ASSIGNED = [
    ("credential in a URL", re.compile(
        rb"[A-Za-z][A-Za-z0-9+.-]{1,20}://[^\s:/@\"']{0,100}:(?P<value>[^\s/@\"']{5,200})@")),
    ("authorization header", re.compile(
        rb"(?i)\b(?:bearer|basic)\s{1,5}(?P<value>[\w.~+/=-]{16,500})")),
    ("credential assignment", re.compile(
        rb"(?i)(?P<key>" + KEYWORD + rb")(?:[_-]?(?:key|value))?[\"']?\s{0,5}(?:=>|:=|=|:)\s{0,5}"
        rb"(?P<quote>[\"'])(?P<value>[^\"'\s]{8,200})(?P=quote)")),
    ("credential assignment", re.compile(
        rb"(?i)(?P<key>" + KEYWORD + rb")(?:[_-]?(?:key|value))?[\"']?\s{0,5}(?:=>|:=|=|:)\s{0,5}"
        rb"(?P<value>[a-z0-9+/=_-]{16,200})(?![\w.(\[])")),
]
# Configuration files hold bare values, which would look like code elsewhere.
CONFIG_LINE = ("credential assignment", re.compile(
    rb"(?im)^[ \t-]*(?:export[ \t]+)?[\w.-]*?(?P<key>" + KEYWORD + rb")(?:[_-]?(?:key|value))?"
    rb"[ \t]*[=:][ \t]*(?P<value>[^\s\"'][^\s\"']{7,199})[ \t]*\r?$"))
# Any value after a credential word is too risky to repeat in a message.
UNSAFE = re.compile(rb"(?i)(?:" + KEYWORD + rb")[\w-]*[\"']?\s*(?:=>|:=|=|:)\s*\S")
PLACEHOLDER = re.compile(
    rb"(?i)^(?:example|dummy|fake|sample|your|test|my)|EXAMPLE(?:KEY)?$|change[_-]?me|placeholder|xxxx|redacted"
    rb"|(?<![a-z0-9])(?:example|dummy|fake|sample|your|test)(?![a-z0-9])"
    rb"|^[$<{/]|^https?:|\$\{|\{\{|\(\)")
WORDS = re.compile(rb"(?:[A-Za-z]+|\d{1,4})(?:[-_./:](?:[A-Za-z]+\d?|\d{1,4}))+")


def plausible(match):
    value, key = match["value"], match.groupdict().get("key") or b""
    if PLACEHOLDER.search(value) or not re.search(rb"[A-Za-z]", value):
        return False
    if re.fullmatch(PASSWORD, key, re.I):
        # People choose passwords, so word-like values count too.
        return bool(re.search(rb"[^A-Za-z_./:-]", value)) and not re.search(rb"[()\[\]{}]", value)
    if WORDS.fullmatch(value) or not re.search(rb"\d", value):
        return False
    entropy = -sum(n / len(value) * math.log2(n / len(value)) for n in Counter(value).values())
    return entropy >= 2.75


def secret_kinds(data):
    kinds = {kind for kind, pattern in TOKENS if pattern.search(data)}
    return kinds | {kind for kind, pattern in ASSIGNED + [CONFIG_LINE]
                    if any(map(plausible, pattern.finditer(data)))}


def safe(text):
    """Return text fit to show. Withhold all of it when any part looks like a credential."""
    data = str(text).encode("utf-8", "replace")
    data = re.sub(rb"(://)[^/\s@]+@", rb"\1", data)
    if b"PRIVATE KEY" in data or UNSAFE.search(data) or secret_kinds(data):
        return "[withheld: possible credential]"
    return data.decode("utf-8", "replace")


# Results and processes.

class Stop(Exception):
    def __init__(self, problem, fix, **evidence):
        super().__init__(problem)
        self.problem, self.fix, self.evidence = problem, fix, evidence


class Failure(Exception):
    pass


class Decision(Exception):
    def __init__(self, **evidence):
        super().__init__()
        self.evidence = evidence


def environment():
    env = {key: value for key, value in os.environ.items()
           if key not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY",
                          "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_NAMESPACE", "GH_REPO")}
    env.update(LC_ALL="C", GIT_TERMINAL_PROMPT="0", GIT_NO_REPLACE_OBJECTS="1",
               GH_HOST="github.com", GH_PROMPT_DISABLED="1", NO_COLOR="1")
    return env


ENV = environment()


def attempt(*args):
    # Own session, so an interruption also ends hooks and transports.
    with subprocess.Popen(args, env=ENV, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, start_new_session=True) as process:
        try:
            out, err = process.communicate()
        except BaseException:
            for kill, wait in ((signal.SIGTERM, 5), (signal.SIGKILL, None)):
                try:
                    os.killpg(process.pid, kill)
                    process.wait(wait)
                except (ProcessLookupError, PermissionError):
                    break
                except subprocess.TimeoutExpired:
                    pass
            raise
    return subprocess.CompletedProcess(args, process.returncode, os.fsdecode(out), os.fsdecode(err))


def run(*args):
    result = attempt(*args)
    if result.returncode:
        detail = safe(result.stderr.strip() or result.stdout.strip())[-600:]
        raise Failure(f"{' '.join(args[:2])} failed with status {result.returncode}: {detail}")
    return result.stdout


def git(*args):
    return run("git", *args).strip()


def git_path(name):
    return Path(git("rev-parse", "--git-path", name)).absolute()


def listing(items, limit):
    items = list(items)
    shown = [safe(item) for item in items[:limit]]
    return shown + [f"and {len(items) - limit} more"] if len(items) > limit else shown


def evidence(text, limit=4000, tail=False):
    """Return text with credential lines withheld, cut to the limit."""
    text = str(text or "").strip()
    if "PRIVATE KEY" in text:
        return "[withheld: possible credential]"
    text = re.sub(r"(://)[^/\s@]+@", r"\1", text)
    text = "\n".join("[line withheld: possible credential]" if secret_kinds(line.encode("utf-8", "replace"))
                     else line for line in text.splitlines())
    if len(text) <= limit:
        return text
    return "[earlier text cut]\n" + text[-limit:] if tail else text[:limit] + "\n[rest cut, see the link]"


# GitHub.

def graphql(query, **variables):
    fields = []
    for key, value in variables.items():
        if value is not None:
            fields += ["-F" if isinstance(value, int) else "-f", f"{key}={value}"]
    return json.loads(run("gh", "api", "graphql", "-f", f"query={query}", *fields))["data"]


def is_ancestor(old, new):
    result = attempt("git", "merge-base", "--is-ancestor", old, new)
    if result.returncode not in (0, 1):
        raise Failure("git merge-base failed: " + safe(result.stderr.strip())[-300:])
    return result.returncode == 0


def tip_of(branch):
    result = attempt("git", "rev-parse", "-q", "--verify", f"refs/heads/{branch}^{{commit}}")
    return result.stdout.strip() if result.returncode == 0 else None


def digest(value):
    return hashlib.sha256(json.dumps(value).encode()).hexdigest()[:16]


class Merge:
    def __init__(self, options):
        self.options = options
        self.done, self.remaining, self.notes = [], [], []
        self.links, self.record, self.number = {}, None, None

    def finish(self, step=None, description=None):
        """Record a completed step, so a later run can still report it."""
        if step in self.remaining:
            self.remaining.remove(step)
        if description and description not in self.done:
            self.done.append(description)
        self.record["done"] = self.done
        self.save()

    def resume(self):
        """Return how to continue. Settlement needs the state to find its saved outcomes."""
        if self.record and "outcomes" in self.record:
            return f"run `/merge-pr {self.number} --state {self.record['state']}`"
        return f"run `/merge-pr {self.number}` again" if self.number else "run /merge-pr again"

    # Local state

    def check_local(self):
        for command, link in (("git", "https://git-scm.com"), ("gh", "https://cli.github.com")):
            if not shutil.which(command):
                raise Stop(f"{command} is not installed.", f"Install it from {link}, then run /merge-pr again.")
        version = re.search(r"(\d+)\.(\d+)", git("--version"))
        if not version or tuple(map(int, version.groups())) < (2, 38):
            raise Stop("Git 2.38 or later is required.", "Update Git, then run /merge-pr again.")
        root = attempt("git", "rev-parse", "--show-toplevel")
        if root.returncode:
            raise Stop("The current directory is not a Git working tree Git can use: "
                       + safe(root.stderr.strip())[-300:], "Run /merge-pr from the project's Git root.")
        if Path(root.stdout.rstrip("\n")).resolve() != Path.cwd().resolve():
            raise Stop("The current directory is not the Git root.", f"Run /merge-pr from {safe(root.stdout.strip())}.")
        login = attempt("gh", "api", "user", "--jq", ".login")
        if login.returncode:
            raise Stop("GitHub login check failed: " + safe(login.stderr.strip())[-300:],
                       "Check your connection and run `gh auth login --hostname github.com --scopes repo`.")
        self.login = login.stdout.strip()
        self.name = self.destination()
        self.owner, self.short = self.name.split("/")
        self.branch = git("branch", "--show-current")

    def destination(self):
        """Read origin's single GitHub repository."""
        names = {}
        for flags in ((), ("--push",)):
            result = attempt("git", "remote", "get-url", *flags, "--all", "origin")
            urls = result.stdout.split()
            match = len(urls) == 1 and re.fullmatch(
                r"(?:https://(?:[^/@]+@)?github\.com(?::443)?/|(?:[^/@]+@)?github\.com:/?"
                r"|ssh://(?:[^/@]+@)?(?:github\.com(?::22)?|ssh\.github\.com:443)/)"
                r"([\w.-]+/[\w.-]+?)(?:\.git)?/?", urls[0], re.I)
            if not match:
                raise Stop("origin does not have one GitHub fetch URL and one GitHub push URL.",
                           "Point origin at a single github.com repository, or publish with /to-github.")
            names[match.group(1).lower()] = match.group(1)
        if len(names) != 1:
            raise Stop("origin fetches from and pushes to different repositories.",
                       "Use one repository for both with `git remote set-url`.")
        self.ssh = not urls[0].lower().startswith("https:")
        return names.popitem()[1]

    def require_clean_tree(self):
        lines = [line for line in run("git", "status", "--porcelain", "--untracked-files=all").splitlines() if line]
        if lines:
            raise Stop("The working tree has uncommitted changes.",
                       f"Commit or stash the listed files, then {self.resume()}.",
                       paths=listing((line[3:] for line in lines), 100))

    # The record lets an interrupted run resume without repeating writes.

    def load(self):
        try:
            record = json.loads(self.file.read_text())
        except FileNotFoundError:
            return None
        return record if record.get("repository") == self.name.lower() else None

    def save(self):
        temporary = self.file.with_suffix(".tmp")
        try:
            temporary.write_text(json.dumps(self.record))
            temporary.replace(self.file)
        except OSError:
            raise Stop("The Git directory is not writable, so progress can't be recorded.",
                       "Allow writes to .git, then run /merge-pr again.")

    # Pull request

    def find(self):
        given = self.options.pull_request
        if given:
            match = re.fullmatch(r"#?(\d+)|https://github\.com/([\w.-]+/[\w.-]+)/pull/(\d+)(?:[/?#].*)?", given)
            if not match:
                raise Stop("The pull request is not a number or a GitHub URL.", "Pass its number, for example 12.")
            if match[2] and match[2].lower() != self.name.lower():
                raise Stop(f"That pull request belongs to {match[2]}, and origin is {self.name}.",
                           "Run /merge-pr from a clone of that repository.")
            return int(match[1] or match[3])
        if not self.branch:
            raise Stop("HEAD is detached, so there is no current pull request.", "Pass the pull request number.")
        ref = self.setting("merge", self.branch)
        match = re.fullmatch(r"refs/pull/(\d+)/head", ref)
        if match:
            return int(match[1])
        fork = bool(ref) and self.setting("remote", self.branch) != "origin"
        name = ref.replace("refs/heads/", "", 1) if fork else self.branch
        found = json.loads(run("gh", "pr", "list", "-R", self.name, "--state", "open", "--head", name,
                               "--json", "number,isCrossRepository"))
        found = [pr["number"] for pr in found if pr["isCrossRepository"] == fork]
        if len(found) != 1:
            raise Stop(f"{safe(self.branch)} has {len(found) or 'no'} open pull request{'s' * (len(found) > 1)}.",
                       "Pass the pull request number." if found else "Run /to-pr, or pass a pull request number.")
        return found[0]

    @staticmethod
    def setting(key, branch):
        return attempt("git", "config", "--get", f"branch.{branch}.{key}").stdout.strip()

    def view(self):
        result = attempt("gh", "pr", "view", str(self.number), "-R", self.name, "--json",
                         "number,url,title,body,state,isDraft,isCrossRepository,baseRefName,headRefName,headRefOid,"
                         "headRepository,headRepositoryOwner,mergeCommit,mergeStateStatus,reviewDecision,"
                         "closingIssuesReferences")
        if result.returncode:
            if "Could not resolve to a PullRequest" in result.stderr:
                raise Stop(f"Pull request #{self.number} does not exist in {self.name}.", "Open one with /to-pr.")
            raise Failure("gh pr view failed: " + safe(result.stderr.strip())[-300:])
        return json.loads(result.stdout)

    def require_open(self):
        pr = self.pr
        if pr["state"] != "OPEN":
            raise Stop(f"Pull request #{self.number} is {pr['state'].lower()}.", "Open a new one with /to-pr.")
        if pr["isDraft"]:
            raise Stop(f"Pull request #{self.number} is a draft.", f"Run `gh pr ready {self.number}`.")
        if pr["baseRefName"] != "main":
            raise Stop(f"Pull request #{self.number} targets {safe(pr['baseRefName'])}, not main.",
                       f"Run `gh pr edit {self.number} --base main`.")

    def local_branch(self):
        """Return the local branch that holds this pull request, if any."""
        name, fork = self.pr["headRefName"], self.pr["isCrossRepository"]
        if not fork:
            return name if tip_of(name) else None
        for candidate in (name, f"{self.pr['headRepositoryOwner']['login']}/{name}"):
            ref = self.setting("merge", candidate)
            if candidate != "main" and tip_of(candidate) and (
                    ref == f"refs/pull/{self.number}/head"
                    or ref == f"refs/heads/{name}" and self.setting("remote", candidate) != "origin"):
                return candidate
        return None

    def fetch(self):
        git("fetch", "--no-tags", "--no-recurse-submodules", "origin", f"+{MAIN}:refs/remotes/origin/main")
        self.main = git("rev-parse", "refs/remotes/origin/main")

    def require_mergeable(self, head):
        result = attempt("git", "merge-tree", "--write-tree", "--name-only", "--no-messages", "-z", self.main, head)
        if result.returncode == 1:
            raise Stop(f"Pull request #{self.number} conflicts with main.",
                       "Run `git merge origin/main` on the branch and resolve the listed files.",
                       conflicts=listing([path for path in result.stdout.split("\0")[1:] if path], 100),
                       main=self.main, head=head)
        if result.returncode:
            raise Failure("git merge-tree failed: " + safe(result.stderr.strip())[-300:])

    # Claims

    def pages(self, query, *path, **variables):
        cursor = None
        while True:
            node = graphql(query, owner=self.owner, name=self.short, cursor=cursor, **variables)["repository"]
            for key in path:
                node = node and node[key]
            if not node:
                return
            yield from node["page"]["nodes"]
            if not node["page"]["pageInfo"]["hasNextPage"]:
                return
            cursor = node["page"]["pageInfo"]["endCursor"]

    def threads(self):
        """Return every review thread with all its comments."""
        found = list(self.pages(THREADS, "pullRequest", number=self.number))
        for thread in found:
            page = thread["comments"]
            thread["comments"] = page["nodes"]
            while page["pageInfo"]["hasNextPage"]:
                page = graphql(THREAD, id=thread["id"], after=page["pageInfo"]["endCursor"])["node"]["comments"]
                thread["comments"] += page["nodes"]
        return found

    def failure(self, check):
        """Return the evidence for a failed check: the end of its log, or its own summary."""
        url = check.get("detailsUrl") or check.get("targetUrl") or ""
        summary = "\n".join(filter(None, (check.get("title"), check.get("summary"), check.get("description"))))
        job = re.match(r"https://github\.com/" + re.escape(self.name) + r"/actions/runs/\d+/job/(\d+)", url, re.I)
        log = ""
        if job:
            result = attempt("gh", "run", "view", "-R", self.name, "--job", job[1], "--log-failed")
            lines = [re.sub(r"^\ufeff?\d{4}-\d\d-\d\dT[\d:.]+Z ?", "", line.split("\t", 2)[-1])
                     for line in result.stdout.splitlines()]
            errors = [index for index, line in enumerate(lines) if line.startswith("##[error]")]
            log = "\n".join(lines[:errors[-1] + 1] if errors else lines)
            if not log:
                summary += "\nThe failed log is not available: " + safe(result.stderr.strip() or "it is empty")[-300:]
        return {"url": safe(url), "evidence": evidence(log, tail=True) if log else evidence(summary)}

    def collect(self, head):
        claims, outdated = [], []
        for thread in self.threads():
            if thread["isResolved"]:
                continue
            entry = {"path": safe(thread["path"]), "line": thread["line"] or thread["originalLine"]}
            kept = {"thread": thread["id"], "seen": self.seen(thread),
                    "marker": digest([thread["id"], self.seen(thread)]),
                    "origin": digest(["issue", self.number, thread["id"]])}
            if thread["isOutdated"]:
                url = thread["comments"][0]["url"] if thread["comments"] else None
                outdated.append(({"id": f"O{len(outdated) + 1}", **entry, "url": url}, kept))
            else:
                claims.append(({"id": f"T{len(claims) + 1}", **entry, "comments": [
                    {"author": (comment["author"] or {}).get("login", "ghost"), "body": evidence(comment["body"]),
                     "url": comment["url"]} for comment in thread["comments"]]}, kept))
        failed = [check for check in self.pages(CHECKS, "object", "statusCheckRollup", oid=head)
                  if (check.get("conclusion") or check.get("state")) in FAILED]
        answered = self.answered() if failed else set()
        pending = [check for check in failed if digest(["check", check["id"]]) not in answered]
        if len(pending) < len(failed):
            self.notes.append(f"{len(failed) - len(pending)} failing check(s) were answered in an earlier run.")
        for index, check in enumerate(pending, 1):
            workflow = ((check.get("checkSuite") or {}).get("workflowRun") or {}).get("workflow") or {}
            name = safe(" / ".join(filter(None, (workflow.get("name"), check.get("name") or check.get("context")))))
            claims.append(({"id": f"C{index}", "check": name, **self.failure(check)},
                           {"check": name, "marker": digest(["check", check["id"]]),
                            "origin": digest(["issue", self.number, name])}))
        return claims, outdated

    @staticmethod
    def seen(thread):
        """Identify the reviewed comments, leaving out replies this script posted."""
        return [digest([comment["id"], comment["body"]]) for comment in thread["comments"]
                if not (comment["viewerDidAuthor"] and MARKER in comment["body"])]

    def answered(self):
        """Return the markers of the replies already posted to the pull request."""
        return {found for comment in self.pages(PR_COMMENTS, "pullRequest", number=self.number)
                if comment["viewerDidAuthor"] for found in re.findall(MARKER + r" (\w+) -->", comment["body"])}

    def inspect(self):
        self.require_open()
        self.require_clean_tree()
        head, local = self.pr["headRefOid"], self.local_branch()
        self.fetch()
        git("fetch", "--no-tags", "--no-recurse-submodules", "origin", f"refs/pull/{self.number}/head")
        if attempt("git", "cat-file", "-e", f"{head}^{{commit}}").returncode:
            raise Stop("The pull request head changed during the inspection.", AGAIN)
        unpushed = git("log", "--format=%h %s", f"{head}..refs/heads/{local}").splitlines() if local else []
        if unpushed:
            previous = self.load()
            resume = (f" To resume the interrupted run instead, run `/merge-pr {self.number} --state {previous['state']}`."
                      if previous and previous["head"] == head else "")
            raise Stop(f"{safe(local)} has {len(unpushed)} unpushed commit(s).", "Run /to-pr." + resume,
                       commits=listing(unpushed, 20))
        self.require_mergeable(head)
        claims, outdated = self.collect(head)
        self.record = {"repository": self.name.lower(), "head": head, "local": local,
                       "claims": {shown["id"]: kept for shown, kept in claims},
                       "outdated": {shown["id"]: {**kept, "where": f"{shown['path']}:{shown['line']} {shown['url']}"}
                                    for shown, kept in outdated}}
        self.record["state"] = digest([self.number, self.record])
        if not claims:
            if outdated:
                self.notes += ["Left outdated thread unresolved: " + kept["where"]
                               for kept in self.record["outdated"].values()]
                self.record["outdated"] = {}
            self.record["outcomes"] = {"claims": {}, "issues": {}}
            self.save()
            if not self.options.inspect:
                return
        self.save()
        if claims and (git("rev-parse", "HEAD") != head or self.branch != local):
            run("gh", "pr", "checkout", str(self.number), "-R", self.name)
            self.record["local"] = git("branch", "--show-current")
            self.finish(description=f"Checked out {safe(self.record['local'])}")
            if git("rev-parse", "HEAD") != head:
                raise Stop("The checked-out branch does not match the pull request head.", AGAIN)
        raise Decision(
            pull_request=self.number, url=self.pr["url"], title=safe(self.pr["title"]),
            body=evidence(self.pr["body"]), head=head, branch=self.record["local"],
            closes=[issue["url"] for issue in self.pr["closingIssuesReferences"]], state=self.record["state"],
            claims=[shown for shown, _ in claims], outdated=[shown for shown, _ in outdated])

    # Prepared outcomes

    def outcomes(self):
        """Read and check the agent's outcomes. A resumed run can reuse the saved ones."""
        if not self.options.outcomes:
            if "outcomes" not in self.record:
                raise Stop("No outcomes were given for the Claims.", "Pass them with --outcomes.")
            return self.record["outcomes"]
        try:
            text = sys.stdin.read() if self.options.outcomes == "-" else Path(self.options.outcomes).read_text()
            given = json.loads(text)
            claims, issues = given["claims"], given.get("issues", {})
            wrong = [key for key in {*claims, *self.record["claims"]}
                     if key not in claims or key not in self.record["claims"]]
            for key, claim in claims.items():
                field = OUTCOMES.get(claim["outcome"], "outcome")
                reference = claim.get(field) if field else None
                valid = (field != "outcome" and isinstance(claim["reply"], str) and claim["reply"].strip()
                         and (claim["outcome"] != "fixed" or re.fullmatch(r"[0-9a-f]{7,40}", str(reference)))
                         and (claim["outcome"] != "planned" or type(reference) is int)
                         and (claim["outcome"] != "new-issue" or reference in issues))
                if not valid:
                    wrong.append(key)
            used = {claim.get("issue") for claim in claims.values() if claim["outcome"] == "new-issue"}
            wrong += [key for key, issue in issues.items() if key not in used
                      or not all(isinstance(issue[part], str) and issue[part].strip() for part in ("title", "body"))]
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
            raise Stop(f"The outcomes could not be read ({type(error).__name__}).",
                       "Pass JSON in the documented form with --outcomes.")
        if wrong:
            raise Stop("Some outcomes are missing, unknown or incomplete.",
                       "Give every returned Claim one complete outcome.", outcomes=listing(sorted(set(wrong)), 100))
        texts = [claim["reply"] for claim in claims.values()]
        texts += [issue[part] for issue in issues.values() for part in ("title", "body")]
        if any("PRIVATE KEY" in text or secret_kinds(text.encode("utf-8", "replace")) for text in texts):
            raise Stop("A reply or issue contains a possible credential.", "Remove it, then pass the outcomes again.")
        return {"claims": claims, "issues": issues}

    # Settlement

    def settle(self):
        """Apply the outcomes. Every step checks what an earlier run already did."""
        record = self.record
        merged = self.pr["state"] == "MERGED"
        if not merged:
            self.require_open()
        self.require_clean_tree()
        outcomes = self.outcomes()
        fixes = [claim for claim in outcomes["claims"].values() if claim["outcome"] == "fixed"]
        # Cleanup deletes the local branch, so after the merge the saved target counts.
        self.target = record.get("pushed") or merged and record.get("target") or self.new_head(fixes)
        if self.pr["headRefOid"] not in (record["head"], self.target):
            raise Stop("The pull request head changed after the inspection.", AGAIN,
                       reviewed=record["head"], current=self.pr["headRefOid"])
        if merged and self.pr["headRefOid"] != self.target:
            raise Stop(f"Pull request #{self.number} was merged without the fixes.",
                       "Open a new pull request for them with /to-pr.", merged=self.pr["headRefOid"], fixes=self.target)
        self.fetch()
        # Once everything is answered and merged, later comments can't hold up the cleanup.
        settled = merged and record.get("settled")
        if settled:
            self.links = dict(enumerate(record["links"]))
        else:
            threads, stale = self.recheck_threads(merged)
            self.check_references(outcomes, fixes, merged)
        if not merged:
            self.require_mergeable(self.target)
        record.update(outcomes=outcomes, target=self.target)
        self.save()

        pushing = self.target != record["head"] and not record.get("pushed")
        answers = [] if settled else [key for key in outcomes["claims"] if key not in stale]
        self.remaining = (["push fixes"] * pushing + [f"create issue {key}" for key in outcomes["issues"] if not settled]
                          + [f"answer {key}" for key in answers]
                          + ["resolve outdated threads"] * bool(record["outdated"] and not settled)
                          + ["merge"] * (not merged) + ["delete remote branch", "sync main", "delete local branch"])
        if self.pr["isCrossRepository"]:
            self.remaining.remove("delete remote branch")
        if pushing:
            self.push()
        if not settled:
            self.create_issues(outcomes["issues"], outcomes["claims"])
            self.answer({key: outcomes["claims"][key] for key in answers}, threads, stale)
            record.update(settled=True, links=sorted(set(self.links.values())))
            self.save()
        if merged:
            self.finish(description=self.merged_text())
        else:
            self.merge()
        return self.clean_up()

    def new_head(self, fixes):
        """Return the commit to merge: the inspected head, or the local tip that adds the fixes."""
        head, local = self.record["head"], self.record["local"]
        tip = tip_of(local) if local else None
        if not fixes:
            if tip and tip != head and not is_ancestor(tip, head):
                raise Stop(f"{safe(local)} has commits that no outcome mentions.",
                           "Mark the Claims they fix as `fixed`, or remove the commits.")
            return head
        if not tip or not is_ancestor(head, tip):
            raise Stop("The local branch no longer builds on the inspected pull request head.", AGAIN)
        return tip

    def recheck_threads(self, merged):
        """Return the current threads, and the reviewed ones that changed when it is too late to stop."""
        current = {thread["id"]: thread for thread in self.threads()}
        stale = [key for key, kept in {**self.record["claims"], **self.record["outdated"]}.items()
                 if "thread" in kept and (kept["thread"] not in current
                                          or self.seen(current[kept["thread"]]) != kept["seen"])]
        if stale and merged:
            self.notes.append(f"Review threads changed after the inspection and were left alone: {', '.join(stale)}.")
        elif stale:
            raise Stop("Some review threads changed after the inspection.", AGAIN, threads=stale)
        known = {kept.get("thread") for group in ("claims", "outdated") for kept in self.record[group].values()}
        new = [thread for thread in current.values() if not thread["isResolved"] and not thread["isOutdated"]
               and thread["id"] not in known]
        if new:
            self.notes.append(f"{len(new)} review thread(s) arrived after the inspection and were left open.")
        return current, stale

    def check_references(self, outcomes, fixes, merged):
        """Resolve each cited commit and issue before anything is written."""
        for claim in fixes:
            result = attempt("git", "rev-parse", "-q", "--verify", f"{claim['commit']}^{{commit}}")
            commit = result.stdout.strip()
            if (result.returncode or not is_ancestor(commit, self.target)
                    or not merged and is_ancestor(commit, self.main)):
                raise Stop(f"{claim['commit']} is not a commit of this pull request.",
                           "Cite the commit that holds the fix.")
            claim["commit"] = commit
        for number in {claim["issue"] for claim in outcomes["claims"].values() if claim["outcome"] == "planned"}:
            result = attempt("gh", "api", f"repos/{self.name}/issues/{number}")
            if result.returncode and "HTTP 404" not in result.stderr:
                raise Failure("GitHub issue check failed: " + safe(result.stderr.strip())[-300:])
            issue = json.loads(result.stdout) if not result.returncode else {}
            if not issue or issue["state"] != "open" and not merged or "pull_request" in issue:
                raise Stop(f"#{number} is not an open issue.", "Cite the open issue that plans the work.")
            self.links[number] = issue["html_url"]

    def push_target(self):
        """Return the repository to push to: origin, or the fork that owns the branch."""
        if not self.pr["isCrossRepository"]:
            return "origin"
        repository = self.pr["headRepository"]
        if not repository:
            raise Stop("The fork behind this pull request no longer exists.", "Ask its author to open a new one.")
        full = f"{self.pr['headRepositoryOwner']['login']}/{repository['name']}"
        return f"git@github.com:{full}.git" if self.ssh else f"https://github.com/{full}.git"

    def remote_tip(self, remote):
        ref = f"refs/heads/{self.pr['headRefName']}"
        for line in git("ls-remote", "--heads", remote, ref).splitlines():
            commit, name = line.split("\t")
            if name == ref:
                return commit
        return None

    def push(self):
        remote, branch = self.push_target(), self.pr["headRefName"]
        result = attempt("git", "-c", "push.followTags=false", "push", "--recurse-submodules=no", remote,
                         f"{self.target}:refs/heads/{branch}")
        tip = self.remote_tip(remote)
        if tip != self.target:
            if tip != self.record["head"]:
                raise Stop("The pull request branch changed on GitHub before the push.", AGAIN)
            detail = safe(result.stderr.strip())[-600:]
            if re.search(r"push protection|cannot contain secrets", result.stderr, re.I):
                raise Stop("GitHub found a secret in the fixes.",
                           "Remove it from the new commits, rotate the credential, then "
                           f"{self.resume()}.")
            if re.search(PROTECTION + r"|permission|denied", result.stderr, re.I):
                raise Stop(f"GitHub rejected the push to {safe(branch)}: {detail}",
                           f"Get push access or meet the rule, then {self.resume()}.")
            raise Failure(f"git push failed: {detail}")
        self.record["pushed"] = self.target
        self.finish("push fixes", f"Pushed fixes up to {self.target[:7]}")

    def create_issues(self, issues, claims):
        if not issues:
            return
        existing = {}
        for line in run("gh", "api", "--paginate", f"repos/{self.name}/issues?state=all&creator={self.login}&per_page=100",
                        "--jq", f'.[] | select(.body // "" | contains("{MARKER}")) | {{body, html_url}}').splitlines():
            issue = json.loads(line)
            for marker in re.findall(MARKER + r" (\w+) -->", issue["body"]):
                existing[marker] = issue["html_url"]
        for key, issue in issues.items():
            # Mark the issue with each Claim it covers, so a later run recognizes it.
            origins = [self.record["claims"][name]["origin"] for name, claim in claims.items()
                       if claim["outcome"] == "new-issue" and claim["issue"] == key]
            url = next((existing[origin] for origin in origins
                        if origin in existing and existing[origin] not in self.links.values()), None)
            if not url:
                markers = "\n".join(f"{MARKER} {origin} -->" for origin in dict.fromkeys(origins))
                url = run("gh", "issue", "create", "-R", self.name, "--title", issue["title"].strip(), "--body",
                          f"{issue['body'].strip()}\n\nFound in {self.pr['url']}.\n\n{markers}").split()[-1]
            self.links[key] = url
            self.finish(f"create issue {key}", f"Issue {url}")

    def reply(self, claim):
        text = claim["reply"].strip()
        if claim["outcome"] == "fixed":
            return f"Fixed in {claim['commit']}. {text}"
        if claim["outcome"] == "not-reproducible":
            return text
        verb = "Planned" if claim["outcome"] == "planned" else "Tracked"
        return f"{verb} in {self.links[claim['issue']]}. {text}"

    def answer(self, claims, threads, stale):
        checks = any("check" in self.record["claims"][key] for key in claims)
        answered = self.answered() if checks else set()
        for key, claim in claims.items():
            kept, text = self.record["claims"][key], self.reply(claim)
            marker = f"{MARKER} {kept['marker']} -->"
            if "check" in kept:
                if kept["marker"] not in answered:
                    run("gh", "pr", "comment", str(self.number), "-R", self.name,
                        "--body", f"{kept['check']}: {text}\n\n{marker}")
            else:
                thread = threads[kept["thread"]]
                replied = any(comment["viewerDidAuthor"] and marker in comment["body"] for comment in thread["comments"])
                if not replied and not thread["isResolved"]:
                    graphql(REPLY, thread=thread["id"], body=f"{text}\n\n{marker}")
                elif not thread["isResolved"]:
                    graphql(RESOLVE, thread=thread["id"])
                elif not replied:
                    self.notes.append(f"{key} was already resolved by someone else, so it got no reply.")
            self.finish(f"answer {key}", f"{key}: {text.splitlines()[0][:200]}")
        outdated = [kept for key, kept in self.record["outdated"].items() if key not in stale]
        for kept in outdated:
            if not threads[kept["thread"]]["isResolved"]:
                graphql(RESOLVE, thread=kept["thread"])
        for kept in outdated:
            self.finish("resolve outdated threads", "Resolved outdated thread " + kept["where"])
        self.finish("resolve outdated threads")

    # Merge

    def merge(self):
        for last in (False, True):
            result = attempt("gh", "pr", "merge", str(self.number), "-R", self.name, "--merge",
                             "--match-head-commit", self.target)
            if self.confirm(accepted=not result.returncode):
                return
            if not result.returncode:
                raise Stop(f"GitHub accepted the merge of #{self.number} but has not completed it.",
                           f"Wait for the merge queue or auto-merge, then {self.resume()}.")
            head = self.pr["headRefOid"]
            if head not in (self.target, self.record["head"]):
                raise Stop("The pull request head changed before the merge.", AGAIN,
                           reviewed=self.target, current=head)
            self.fetch()
            self.require_mergeable(self.target)
            # After a push, GitHub can show the old head or still be working out mergeability.
            retry = not last and self.record.get("pushed") and (head != self.target or re.search(
                r"head branch was modified|head sha|not mergeable(?!:)", result.stderr, re.I))
            if re.search(PROTECTION, result.stderr, re.I) or not retry and self.pr["mergeStateStatus"] == "BLOCKED":
                self.explain_block(result)
            if not retry:
                raise Failure("gh pr merge failed: " + safe(result.stderr.strip())[-600:])
            time.sleep(3)  # GitHub hasn't caught up with the push. Try once more.

    def confirm(self, accepted):
        """Return whether GitHub shows the merge, allowing it a moment after it was accepted."""
        for delay in (1, 2, 0) if accepted else (0,):
            self.pr = self.view()
            if self.pr["state"] == "MERGED":
                self.finish("merge", self.merged_text())
                if self.pr["headRefOid"] != self.target:
                    raise Stop("GitHub merged a different head than the reviewed one.",
                               "Review the merge on GitHub before cleaning up.", merged=self.pr["headRefOid"])
                return True
            time.sleep(delay)
        return False

    def merged_text(self):
        return f"Merged #{self.number} as {self.pr['mergeCommit']['oid'][:7]}"

    def explain_block(self, result):
        rules = attempt("gh", "api", f"repos/{self.name}/rules/branches/main", "--jq", "[.[].type] | unique | .[]")
        raise Stop(f"A branch rule blocks the merge: {safe(result.stderr.strip())[-400:]}",
                   "Meet the rule, then run /merge-pr again.", review=self.pr["reviewDecision"],
                   rules=listing(rules.stdout.split(), 20) if not rules.returncode else [])

    # Cleanup

    def clean_up(self):
        if "delete remote branch" in self.remaining:
            self.delete_remote()
        local = self.record["local"]
        self.fetch()
        merge = self.pr["mergeCommit"]["oid"]
        if not is_ancestor(merge, self.main):
            raise Stop("main on GitHub does not contain the merge commit yet.", f"Wait a moment, then {self.resume()}.")
        old = tip_of("main")
        if old and not is_ancestor(old, self.main):
            raise Stop("Local main has commits that are not on GitHub.",
                       f"Move them to a branch, then {self.resume()}.",
                       commits=listing(git("log", "--format=%h %s", f"{self.main}..{MAIN}").splitlines(), 20))
        if git("branch", "--show-current") != "main":
            git("switch", "--quiet", *(("main",) if old else ("--create", "main", "--track", "origin/main")))
            self.finish(description="Switched to main")
        git("-c", "merge.autoStash=false", "merge", "--ff-only", "--no-overwrite-ignore", "--quiet", self.main)
        self.finish("sync main", f"Synced main to {self.main[:7]}")
        tip = tip_of(local) if local and local != "main" else None
        if tip and is_ancestor(tip, self.target):
            # The tip is part of the merge. -d alone could compare it with a stale upstream.
            result = attempt("git", "branch", "-D", local)
            if result.returncode:
                self.notes.append(f"Kept local branch {safe(local)}: {safe(result.stderr.strip())[-200:]}")
                self.finish("delete local branch")
            else:
                self.finish("delete local branch", f"Deleted local branch {safe(local)}")
        else:
            if tip:
                self.notes.append(f"Kept local branch {safe(local)}, which has commits outside the merge.")
            self.finish("delete local branch")
        if self.pr["isCrossRepository"]:
            self.notes.append("Left the fork's branch to its owner.")
        result = {"pull_request": self.number, "url": self.pr["url"], "merge_commit": merge,
                  "issues": sorted(set(self.links.values())), "closed": self.milestones()}
        self.file.unlink(missing_ok=True)
        return result

    def delete_remote(self):
        branch = self.pr["headRefName"]
        tip = self.remote_tip("origin")
        if tip == self.target:
            # The lease keeps the branch if someone pushes to it meanwhile.
            result = attempt("git", "push", f"--force-with-lease=refs/heads/{branch}:{tip}", "origin",
                             f":refs/heads/{branch}")
            tip = self.remote_tip("origin")
            if tip == self.target:
                raise Failure("Deleting the remote branch failed: " + safe(result.stderr.strip())[-300:])
        if tip:
            self.notes.append(f"Kept remote branch {safe(branch)}, which has commits outside the merge.")
        self.finish("delete remote branch", None if tip else f"Remote branch {safe(branch)} is gone")

    def milestones(self):
        """Return each closing issue with the open tickets left in its Milestone."""
        closing, found = self.pr["closingIssuesReferences"], []
        urls = {issue["url"] for issue in closing}
        for issue in closing:
            repository = re.sub(r"^https://github\.com/|/issues/\d+$", "", issue["url"])
            result = attempt("gh", "api", f"repos/{repository}/issues/{issue['number']}")
            if result.returncode:
                self.notes.append(f"The Milestone of #{issue['number']} could not be read.")
                continue
            milestone = json.loads(result.stdout)["milestone"]
            entry = {"issue": issue["url"]}
            if milestone:
                rest = attempt("gh", "api", "--paginate", f"repos/{repository}/issues?state=open&per_page=100"
                               f"&milestone={milestone['number']}", "--jq",
                               ".[] | select(.pull_request | not) | .html_url")
                if rest.returncode:
                    self.notes.append(f"The open tickets of Milestone {safe(milestone['title'])} could not be read.")
                    continue
                # The closing issues can take a moment to close.
                rest = [url for url in rest.stdout.split() if url not in urls]
                entry.update(milestone=safe(milestone["title"]), open_tickets=len(rest), tickets=listing(rest, 5))
            found.append(entry)
        return found

    def execute(self):
        self.check_local()
        self.number = self.find()
        self.file = git_path(f"vexelion-merge-pr-{self.number}.json")
        self.pr = self.view()
        if self.options.state:
            record = self.load()
            if not record or record["state"] != self.options.state:
                raise Stop("The given state does not match the last inspection.", AGAIN)
            self.record = record
        else:
            previous = self.load()
            if self.pr["state"] == "MERGED" and previous and "outcomes" in previous:
                self.record = previous  # An earlier run merged it and still has cleanup left.
            else:
                self.inspect()
        self.done = self.record.get("done", [])
        return self.settle()


def report(status, code, **fields):
    # An empty field carries no evidence. A count of zero does.
    print(json.dumps({"status": status, **{key: value for key, value in fields.items() if value or value == 0}},
                     ensure_ascii=False))
    return code


def interrupt(*_):
    raise KeyboardInterrupt


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    parser.add_argument("pull_request", nargs="?", help="number or URL, default the current branch's")
    parser.add_argument("--inspect", action="store_true", help="return the inspected state even without Claims")
    parser.add_argument("--state", help="the inspected state from a decision result")
    parser.add_argument("--outcomes", help="JSON file with an outcome for every Claim, or - for standard input")
    options = parser.parse_args()
    if options.outcomes and not options.state:
        parser.error("--outcomes needs --state")
    if options.inspect and options.state:
        parser.error("--inspect and --state exclude each other")
    sys.stdout.reconfigure(encoding="utf-8")
    signal.signal(signal.SIGTERM, interrupt)
    merge = Merge(options)
    progress = lambda: {"done": merge.done, "remaining": merge.remaining}
    try:
        return report("ok", 0, **merge.execute(), **progress(), notes=merge.notes)
    except Decision as decision:
        return report("decision", 0, **decision.evidence, notes=merge.notes)
    except Stop as stop:
        return report("stop", 3, problem=stop.problem, fix=stop.fix, **stop.evidence,
                      **(progress() if merge.done else {}))
    except KeyboardInterrupt:
        problem = "The run was interrupted."
    except Failure as failure:
        problem = str(failure)
    except Exception as error:  # The message could quote file content.
        problem = f"Unexpected {type(error).__name__} in merge.py."
    return report("error", 1, problem=problem, fix=f"Resolve the reported problem, then {merge.resume()}. "
                  "It checks what is already done first.", **progress())


if __name__ == "__main__":
    if sys.version_info < (3, 9):
        sys.exit(report("stop", 3, problem="Python 3.9 or later is required.",
                        fix="Install a current Python 3, then run /merge-pr again."))
    sys.exit(main())
