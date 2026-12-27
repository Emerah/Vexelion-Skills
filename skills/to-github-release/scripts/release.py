#!/usr/bin/env python3
"""Inspect main for a release, check a proposal, then publish it as approved.

Prints one JSON object. Its status is ok, decision, stop or error.
Exit status: 0 for ok and decision, 1 for error, 2 for bad usage, 3 for stop.
Requires Python 3.9, Git and GitHub CLI. Secret values never reach the output.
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
from typing import NamedTuple

MAIN = "refs/heads/main"
AGAIN = "Run /to-github-release again to inspect the current main."
CI_INTERVAL, CI_START, CI_LIMIT = 30, 5 * 60, 30 * 60  # Seconds.
MAX_FILE = 2 * 1024 ** 3  # GitHub rejects larger attachments.
MAX_NOTES = 125000
PROTECTION = r"GH006|GH013|protected branch|rule violation"
PROTECTED_FIX = ("On a branch, set the version in the listed files and run /to-pr. "
                 "Once it is merged, run /to-github-release again.")
HEADINGS = {"Breaking": "breaking", "Added": "feature", "Fixed": "other", "Changed": "other"}
PROPOSAL = {"notes": str, "version": str, "prerelease": (bool, str), "attachments": list,
            "attribution": dict, "version_files": list}
# These can hold a version too, in forms this script doesn't edit.
OTHER_FILES = ("composer.json", "setup.py", "setup.cfg", "pom.xml", "build.gradle", "build.gradle.kts",
               "mix.exs", "Chart.yaml", "manifest.json", ".claude-plugin/plugin.json", "*.gemspec")

CHECKS = """query($owner: String!, $name: String!, $oid: GitObjectID!, $cursor: String) {
  repository(owner: $owner, name: $name) { object(oid: $oid) { ... on Commit { statusCheckRollup { state
    contexts(first: 100, after: $cursor) { nodes {
      ... on CheckRun { name status conclusion detailsUrl }
      ... on StatusContext { context state targetUrl } }
      pageInfo { hasNextPage endCursor } } } } } } }"""
MERGED = """query($owner: String!, $name: String!, $cursor: String) {
  repository(owner: $owner, name: $name) {
    pullRequests(states: MERGED, baseRefName: "main", first: 100, after: $cursor) {
      nodes { number mergeCommit { oid } } pageInfo { hasNextPage endCursor } } } }"""
ASSOCIATED = "... on Commit { associatedPullRequests(first: 20) { nodes { number state mergeCommit { oid } } } }"
DETAILS = "number title url body labels(first: 20) { nodes { name } } closingIssuesReferences(first: 50) " \
          "{ nodes { number title url state repository { nameWithOwner } } }"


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


def attempt(*args, text=None):
    # Own session, so an interruption also ends hooks and transports.
    source = subprocess.DEVNULL if text is None else subprocess.PIPE
    with subprocess.Popen(args, env=ENV, stdin=source, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, start_new_session=True) as process:
        try:
            out, err = process.communicate(None if text is None else text.encode("utf-8", "replace"))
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


def run(*args, **options):
    result = attempt(*args, **options)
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


def evidence(text, limit=1000):
    """Return text with credential lines withheld, cut to the limit."""
    text = str(text or "").encode("utf-8", "replace").decode("utf-8").strip()
    if "PRIVATE KEY" in text:
        return "[withheld: possible credential]"
    text = re.sub(r"(://)[^/\s@]+@", r"\1", text)
    text = "\n".join("[line withheld: possible credential]" if secret_kinds(line.encode("utf-8", "replace"))
                     else line for line in text.splitlines())
    return text if len(text) <= limit else text[:limit] + "\n[rest cut]"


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


def digest(value):
    return hashlib.sha256(json.dumps(value).encode()).hexdigest()[:16]




# Versions.

class Version(NamedTuple):
    core: tuple
    pre: str
    build: str
    prefix: str
    given: str = ""  # An existing tag written with fewer numbers, such as v1.4.

    def __str__(self):
        return ".".join(map(str, self.core)) + f"-{self.pre}" * bool(self.pre) + f"+{self.build}" * bool(self.build)

    @property
    def tag(self):
        return self.given or f"{self.prefix}{self}"

    @property
    def rank(self):
        """Order by SemVer precedence. A pre-release comes before its release."""
        parts = tuple((0, int(part), "") if part.isdigit() else (1, 0, part) for part in self.pre.split("."))
        return self.core, not self.pre, parts


VERSION = re.compile(r"(?P<prefix>(?:(?:release|version)[-/_]?)?[vV]?)"
                     r"(?P<core>(?:0|[1-9]\d*)(?:\.(?:0|[1-9]\d*)){2})"
                     r"(?:-(?P<pre>(?:0|[1-9]\d*|\d*[A-Za-z-][\dA-Za-z-]*)"
                     r"(?:\.(?:0|[1-9]\d*|\d*[A-Za-z-][\dA-Za-z-]*))*))?"
                     r"(?:\+(?P<build>[\dA-Za-z-]+(?:\.[\dA-Za-z-]+)*))?", re.A)


def parse_version(text):
    match = VERSION.fullmatch(text)
    return match and Version(tuple(map(int, match["core"].split("."))), match["pre"] or "",
                             match["build"] or "", match["prefix"])


def parse_short_tag(text):
    """Read a tag such as v1.4 as 1.4.0, keeping its own spelling."""
    match = re.fullmatch(r"[vV]?\d+(\.\d+)?", text, re.A)
    version = match and parse_version(text + (".0" if match[1] else ".0.0"))
    return version and version._replace(given=text)


def next_core(last, change):
    """Return the next version numbers. Before 1.0.0, a breaking change raises the minor number."""
    (major, minor, patch), pre = last.core, last.pre
    if change == "breaking" and major:
        # A pre-release already carries the numbers of the release it leads to.
        return (major, 0, 0) if pre and not minor and not patch else (major + 1, 0, 0)
    if change in ("breaking", "feature"):
        return (major, minor, 0) if pre and not patch else (major, minor + 1, 0)
    return (major, minor, patch) if pre else (major, minor, patch + 1)


def python_version(version):
    """Return the version as Python tools write it, or None when they have no equivalent."""
    match = re.fullmatch(r"(\d+\.\d+\.\d+)(?:-?(alpha|a|beta|b|rc)\.?(\d+))?", version)
    if not match:
        return None
    return match[1] + (match[2][0].replace("r", "rc") + match[3] if match[2] else "")


# Version files. Edits replace only the version, so the formatting survives.

def json_edit(text, keys, new):
    """Replace one value in JSON text and return the new text."""
    expected = json.loads(text)
    node = expected
    for key in keys[:-1]:
        node = node[key]
    old, node[keys[-1]] = node[keys[-1]], new
    for match in re.finditer(r'"%s"\s*:\s*(%s)' % (re.escape(keys[-1]), re.escape(json.dumps(old))), text):
        edited = text[:match.start(1)] + json.dumps(new) + text[match.end(1):]
        if json.loads(edited) == expected:
            return edited
    raise ValueError("version not found")


INHERITED = re.compile(r"(?m)^[ \t]*version(?:\.workspace[ \t]*=[ \t]*true"
                       r"|[ \t]*=[ \t]*\{[ \t]*workspace[ \t]*=[ \t]*true)")
HEADER = re.compile(r"(?m)^[ \t]*\[\[?[\w.\"' -]+\]\]?[ \t]*(?:#.*)?\r?$")


def toml_table(text, table):
    """Return the bounds of a table's own keys."""
    header = re.search(r"(?m)^[ \t]*\[[ \t]*%s[ \t]*\][ \t]*(?:#.*)?\r?$" % re.escape(table), text)
    if not header:
        return None
    following = HEADER.search(text, header.end())
    return header.end(), following.start() if following else len(text)


def toml_string(text, bounds, key):
    """Match a plain string value, with the value as group 1 or 2."""
    pattern = re.compile(r"(?m)^[ \t]*%s[ \t]*=[ \t]*(?:\"([^\"\r\n]*)\"|'([^'\r\n]*)')" % re.escape(key))
    return pattern.search(text, *bounds) if bounds else None


def toml_name(text, table):
    match = toml_string(text, toml_table(text, table), "name")
    return match and match[match.lastindex]


def lock_packages(text):
    """Yield (name, version match, source line) for each package in a TOML lockfile."""
    starts = [match.start() for match in re.finditer(r"(?m)^\[\[package\]\]", text)] + [len(text)]
    for bounds in zip(starts, starts[1:]):
        name, version = (toml_string(text, bounds, key) for key in ("name", "version"))
        source = re.compile(r"(?m)^source[ \t]*=(.*)").search(text, *bounds)
        if name and version:
            yield name[name.lastindex], version, source and source[1]


def replace_spans(text, matches, new):
    for match in sorted(matches, key=lambda match: -match.start()):
        start, end = match.span(match.lastindex)
        text = text[:start] + new + text[end:]
    return text


class VersionFiles:
    """The version files at the project root that this script can update."""

    def __init__(self):
        self.texts, self.found = {}, {}
        self.tracked = set(run("git", "ls-files", "-z").split("\0"))
        self.others = [path for path in run("git", "ls-files", "-z", "--", *(
            f":(glob){name}" for name in OTHER_FILES)).split("\0") if path]
        for path in ("package.json", "pyproject.toml", "Cargo.toml", "VERSION", "version.txt"):
            if path in self.tracked:
                version = None if Path(path).is_symlink() else self.guard(path, self.version)
                if version:
                    self.found[path] = version
                else:
                    self.others.append(path)
        self.others = [path for path in self.others if self.may_hold_version(path)]

    @staticmethod
    def may_hold_version(path):
        try:
            return "version" in path.lower() or b"version" in Path(path).read_bytes().lower()
        except OSError:
            return True

    @staticmethod
    def guard(path, action, *args):
        try:
            return action(path, *args)
        except (ValueError, KeyError, TypeError, AttributeError, IndexError, OSError):
            raise Stop(f"The version in {path} could not be read or updated safely.",
                       "Correct the file with /to-pr, then run /to-github-release again.")

    def read(self, path):
        if path not in self.texts:
            self.texts[path] = Path(path).read_bytes().decode("utf-8")
        return self.texts[path]

    def manifest_versions(self, path):
        text = self.read(path)
        tables = {"pyproject.toml": ("project", "tool.poetry"), "Cargo.toml": ("package", "workspace.package")}[path]
        return [match for match in (toml_string(text, toml_table(text, table), "version") for table in tables) if match]

    def version(self, path):
        """Return the file's own version, or None if it holds none."""
        text = self.read(path)
        if path == "package.json":
            version = json.loads(text).get("version")
        elif path.endswith(".toml"):
            matches = self.manifest_versions(path)
            version = matches[0][matches[0].lastindex] if matches else None
        else:
            version = text.strip() if VERSION.fullmatch(text.strip()) else None
        return version if isinstance(version, str) and version else None

    def edits(self, version, paths):
        """Return the listed changes and the new text of each changed file."""
        changes, texts = [], {}
        for path in paths:
            new = str(version)
            if path == "pyproject.toml":
                new = python_version(new)
                if not new:
                    raise Stop(f"{version} has no equivalent Python version for pyproject.toml.",
                               "Choose a pre-release such as rc.1, beta.1 or alpha.1.")
            for name, old, text in self.guard(path, self.edit, new):
                if text != self.texts[name]:
                    changes.append({"path": name, "old": safe(old), "new": new})
                    texts[name] = text
        return changes, texts

    def edit(self, path, new):
        """Yield (path, old version, new text) for a manifest and its lockfiles."""
        text, old = self.read(path), self.found[path]
        if path == "package.json":
            yield path, old, text if old == new else json_edit(text, ["version"], new)
            for lock in ("package-lock.json", "npm-shrinkwrap.json"):
                if lock in self.tracked:
                    yield self.edit_npm_lock(lock, new)
        elif path == "pyproject.toml":
            same = python_version(old) == new
            yield path, old, text if same else replace_spans(text, self.manifest_versions(path), new)
            if "uv.lock" in self.tracked:
                plain = lambda name: re.sub(r"[-_.]+", "-", name or "").lower()
                own = plain(toml_name(text, "project"))
                yield self.edit_lock("uv.lock", new, lambda name, _, source: plain(name) == own and re.search(
                    r"\b(?:editable|virtual|directory)\s*=\s*\"\.\"", source or ""))
        elif path == "Cargo.toml":
            yield path, old, replace_spans(text, self.manifest_versions(path), new)
            if "Cargo.lock" in self.tracked:
                names = self.cargo_names()
                yield self.edit_lock("Cargo.lock", new, lambda name, _, source: name in names and not source)
        else:
            yield path, old, text if old == new else text.replace(
                old, (parse_version(old).prefix if parse_version(old) else "") + new, 1)

    def edit_npm_lock(self, lock, new):
        text = self.read(lock)
        data, old = json.loads(text), None
        for keys in (["version"], ["packages", "", "version"]):
            node = data
            for key in keys:
                node = node.get(key) if isinstance(node, dict) else None
            if node and node != new:
                old, text = old or node, json_edit(text, keys, new)
        return lock, old or new, text

    def edit_lock(self, lock, new, own):
        text = self.read(lock)
        matches = [match for name, match, source in lock_packages(text) if own(name, match, source)]
        stale = [match for match in matches if match[match.lastindex] != new]
        return lock, stale[0][stale[0].lastindex] if stale else new, replace_spans(text, stale, new)

    def cargo_names(self):
        """Return the packages that take their version from the root Cargo.toml."""
        root = self.read("Cargo.toml")
        names = {toml_name(root, "package")} if toml_string(root, toml_table(root, "package"), "version") else set()
        if toml_string(root, toml_table(root, "workspace.package"), "version"):
            for path in self.tracked:
                if path == "Cargo.toml" or path.endswith("/Cargo.toml"):
                    text = self.read(path)
                    bounds = toml_table(text, "package")
                    if bounds and INHERITED.search(text, *bounds):
                        names.add(toml_name(text, "package"))
        return names - {None}


class Release:
    def __init__(self, options):
        self.options = options
        self.done, self.remaining, self.warnings = [], [], []
        self.record = None

    def finish(self, step=None, description=None):
        """Record a completed step, so a later run can still report it."""
        if step in self.remaining:
            self.remaining.remove(step)
        if description and description not in self.done:
            self.done.append(description)
        self.record.update(done=self.done, remaining=self.remaining)
        self.save()

    def resume(self):
        """Return how to continue. Publication needs the state to find what was approved."""
        if self.record and self.record.get("started"):
            return f"run `/to-github-release --state {self.record['state']}`"
        return "run /to-github-release again"

    # Local state

    def check_local(self):
        for command, link in (("git", "https://git-scm.com"), ("gh", "https://cli.github.com")):
            if not shutil.which(command):
                raise Stop(f"{command} is not installed.",
                           f"Install it from {link}, then run /to-github-release again.")
        root = attempt("git", "rev-parse", "--show-toplevel")
        if root.returncode:
            raise Stop("The current directory is not a Git working tree Git can use: "
                       + safe(root.stderr.strip())[-300:], "Run /to-github-release from the project's Git root.")
        if Path(root.stdout.rstrip("\n")).resolve() != Path.cwd().resolve():
            raise Stop("The current directory is not the Git root.",
                       f"Run /to-github-release from {safe(root.stdout.strip())}.")
        login = attempt("gh", "api", "user", "--jq", ".login")
        if login.returncode:
            raise Stop("GitHub login check failed: " + safe(login.stderr.strip())[-300:],
                       "Check your connection and run `gh auth login --hostname github.com --scopes repo`.")
        self.name = self.destination()
        self.owner, self.short = self.name.split("/")
        self.file = git_path("vexelion-release.json")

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
        return names.popitem()[1]

    def require_main(self):
        branch = git("branch", "--show-current")
        if branch != "main":
            raise Stop(f"The current branch is {safe(branch)}, not main." if branch else "HEAD is detached.",
                       f"Run `git switch main`, then {self.resume()}.")
        lines = [line for line in run("git", "status", "--porcelain", "--untracked-files=all").splitlines() if line]
        if lines:
            raise Stop("The working tree has uncommitted changes.",
                       f"Commit or stash the listed files, then {self.resume()}.",
                       paths=listing((line[3:] for line in lines), 100))

    def fetch(self):
        result = attempt("git", "fetch", "--tags", "--no-recurse-submodules", "origin",
                         f"+{MAIN}:refs/remotes/origin/main")
        clobbered = re.findall(r"(\S+)\s+\(would clobber existing tag\)", result.stderr)
        if clobbered:
            raise Stop("Some local tags differ from the ones on GitHub.",
                       f"Delete the wrong local tags with `git tag -d <tag>`, then {self.resume()}.",
                       tags=listing(clobbered, 20))
        if result.returncode:
            raise Failure("git fetch failed: " + safe(result.stderr.strip())[-600:])
        self.main = git("rev-parse", "refs/remotes/origin/main")

    def require_synchronized(self, head):
        if head == self.main:
            return

        def side(revisions):
            return listing(git("log", "--format=%h %s", revisions).splitlines(), 20)

        previous = self.load()
        resume = (f" To resume the interrupted release instead, run `/to-github-release --state {previous['state']}`."
                  if previous and previous.get("started") and previous.get("commit", previous.get("tree")) else "")
        ahead, behind = side(f"{self.main}..{head}"), side(f"{head}..{self.main}")
        problem = ("main and GitHub have diverged." if ahead and behind else
                   "Local main has commits that are not on GitHub." if ahead else
                   "GitHub has commits that local main lacks.")
        raise Stop(problem, "Run /to-github." + resume, local=ahead, remote=behind)

    # The record keeps the evidence and the approved proposal, so an interrupted run can resume.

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
                       f"Allow writes to .git, then {self.resume()}.")

    # Range

    def last_version(self, head, without=None):
        """Return the highest version tag reachable from the commit."""
        tags = [tag for tag in git("tag", "--merged", head).splitlines() if tag != without]
        # Short tags such as v1 often move along with full versions, so they only count without any.
        versions = (list(filter(None, map(parse_version, tags))) or list(filter(None, map(parse_short_tag, tags))))
        if not versions and not without:
            odd = [tag for tag in tags if re.match(r"[vV]?\d", tag)]
            if odd:
                self.warnings.append("Ignored tags that are not SemVer versions: " + ", ".join(listing(odd, 10)))
        return max(versions, key=lambda version: version.rank, default=None)

    def remote_tag(self, tag):
        """Return the commit a tag on GitHub points to, or None without the tag."""
        found = dict(reversed(line.split("\t")) for line in git(
            "ls-remote", "origin", f"refs/tags/{tag}", f"refs/tags/{tag}^{{}}").splitlines())
        return found.get(f"refs/tags/{tag}^{{}}") or found.get(f"refs/tags/{tag}")

    # Checks

    def checks(self, commit):
        """Return the combined CI state, or None without CI, and the checks that hold it back."""
        failed, running, cursor = [], [], None
        while True:
            found = graphql(CHECKS, owner=self.owner, name=self.short, oid=commit, cursor=cursor)["repository"]
            rollup = found["object"] and found["object"]["statusCheckRollup"]
            if not rollup or rollup["state"] == "SUCCESS":
                return (rollup and rollup["state"]), [], []
            for check in rollup["contexts"]["nodes"]:
                result = check.get("conclusion") or check.get("state") or check["status"]
                url = check.get("detailsUrl") or check.get("targetUrl")
                text = f"{check.get('name') or check.get('context')}: {result.lower()}" + f" {url}" * bool(url)
                if result in ("PENDING", "EXPECTED") or "status" in check and check["status"] != "COMPLETED":
                    running.append(text)
                elif result not in ("SUCCESS", "NEUTRAL", "SKIPPED"):
                    failed.append(text)
            if not rollup["contexts"]["pageInfo"]["hasNextPage"]:
                return rollup["state"], listing(failed, 20), listing(running, 20)
            cursor = rollup["contexts"]["pageInfo"]["endCursor"]

    def require_ci(self, commit):
        """Stop unless CI passed. Return whether the commit has CI at all."""
        state, failed, running = self.checks(commit)
        if state in (None, "SUCCESS"):
            return bool(state)
        if state in ("FAILURE", "ERROR"):
            raise Stop(f"CI failed on {commit[:7]}.", f"Fix the failed checks, then {self.resume()}.",
                       failed=failed, running=running)
        raise Stop(f"CI is still running on {commit[:7]}.", f"Wait for the checks to finish, then {self.resume()}.",
                   failed=failed, running=running)

    # Changes

    def merged(self):
        """Yield every pull request merged into main as (number, merge commit)."""
        cursor = None
        while True:
            page = graphql(MERGED, owner=self.owner, name=self.short, cursor=cursor)["repository"]["pullRequests"]
            yield from ((pr["number"], pr["mergeCommit"]["oid"]) for pr in page["nodes"] if pr["mergeCommit"])
            if not page["pageInfo"]["hasNextPage"]:
                return
            cursor = page["pageInfo"]["endCursor"]

    def batches(self, items, size, field):
        """Look up many objects with few requests. Yields (item, result)."""
        for start in range(0, len(items), size):
            batch = items[start:start + size]
            fields = " ".join(f"f{index}: {field(item)}" for index, item in enumerate(batch))
            query = "query($owner: String!, $name: String!) { repository(owner: $owner, name: $name) { %s } }" % fields
            found = graphql(query, owner=self.owner, name=self.short)["repository"]
            yield from ((item, found[f"f{index}"]) for index, item in enumerate(batch))

    def gather(self, head, last):
        """Account for every first-parent commit by a pull request, as a direct commit or as ambiguous."""
        revisions = f"{last.tag}..{head}" if last else head
        contained = set(git("rev-list", revisions).split())
        fields = run("git", "log", "--first-parent", "-z", "--format=%H%x1f%P%x1f%h%x1f%s%x1f%b", revisions)
        commits = [entry.split("\x1f") for entry in fields.split("\0") if entry]
        every = dict(self.merged())
        numbers = {number for number, merge in every.items() if merge in contained}
        merges = {every[number] for number in numbers}
        order = {commit[0]: index for index, commit in enumerate(commits)}
        parents = {commit[0]: commit[1].split() for commit in commits}
        direct, ambiguous = [], []
        rest = {commit[0]: commit for commit in commits if commit[0] not in merges}
        associated = self.batches(list(rest), 50, lambda oid: f'object(oid: "{oid}") {{ {ASSOCIATED} }}')
        for oid, found in associated:
            _, _, short, subject, body = rest[oid]
            candidates = {pr["number"]: pr for pr in found["associatedPullRequests"]["nodes"] if pr["state"] == "MERGED"}
            mentioned = re.search(r"\(#(\d+)\)$", subject)
            reason = None
            if len(candidates) > 1:
                reason = "several pull requests contain it"
            elif candidates:
                number, pr = candidates.popitem()
                candidates = {number: pr}
                merge = (pr["mergeCommit"] or {}).get("oid")
                # A rebase merge puts its commits on main just before the one GitHub records.
                if number in numbers and merge in order and order[oid] > order[merge] and len(parents[merge]) == 1:
                    continue
                reason = f"it belongs to #{number}, which was not rebased onto main in this range"
            elif mentioned and int(mentioned[1]) in every:
                candidates, reason = {int(mentioned[1]): None}, "only its title names the pull request"
            entry = {"commit": short, "subject": evidence(subject, 300)}
            if reason:
                ambiguous.append({**entry, "candidates": sorted(candidates), "reason": reason})
            else:
                direct.append({**entry, "body": evidence(body, 500)})
        wanted = sorted(numbers | {number for entry in ambiguous for number in entry["candidates"]})
        limit = max(200, min(1000, 60000 // max(1, len(wanted))))
        details = []
        for number, pr in self.batches(wanted, 25, lambda number: f"pullRequest(number: {number}) {{ {DETAILS} }}"):
            details.append({
                "number": number, "title": evidence(pr["title"], 300), "url": pr["url"],
                "labels": [safe(label["name"]) for label in pr["labels"]["nodes"]],
                "body": evidence(pr["body"], limit), "candidate_only": number not in numbers,
                "closes": [{"number": issue["number"], "title": evidence(issue["title"], 300), "url": issue["url"],
                            "still_open": issue["state"] == "OPEN"}
                           for issue in pr["closingIssuesReferences"]["nodes"]]})
        return [{key: value for key, value in pr.items() if value} for pr in details], direct, ambiguous

    def inspect(self):
        self.require_main()
        self.fetch()
        head = git("rev-parse", "HEAD")
        self.require_synchronized(head)
        if git("rev-parse", "--is-shallow-repository") == "true":
            raise Stop("This clone is shallow, so the changes since the last release can't be listed.",
                       "Run `git fetch --unshallow`, then run /to-github-release again.")
        last = self.last_version(head)
        if last and not self.remote_tag(last.tag):
            raise Stop(f"The last version tag, {last.tag}, is not on GitHub.",
                       f"Push it with `git push origin {last.tag}`, or delete it with `git tag -d {last.tag}`.")
        if last and not git("rev-list", "-n", "1", f"{last.tag}..{head}"):
            previous = self.load()
            begun = previous and previous.get("started") and previous["tag"] == last.tag
            raise Stop(f"There are no commits since {last.tag}.",
                       f"Run `/to-github-release --state {previous['state']}` to finish checking that release."
                       if begun else "Merge the next change with /merge-pr first.")
        has_ci = self.require_ci(head)
        files = VersionFiles()
        pull_requests, direct, ambiguous = self.gather(head, last)
        facts = {"repository": self.name.lower(), "head": head, "last": last.tag if last else None, "ci": has_ci,
                 "warnings": self.warnings,
                 "pull_requests": pull_requests, "direct": direct, "ambiguous": ambiguous}
        self.record = {**facts, "inspected": digest(facts)}
        self.save()
        raise Decision(
            state=self.record["inspected"], repository=self.name, commit=head, last_tag=self.record["last"],
            first_release=not last, no_ci=not has_ci, pull_requests=pull_requests, direct_commits=direct,
            ambiguous=ambiguous, version_files=[{"path": path, "version": safe(version)}
                                                for path, version in files.found.items()],
            other_version_files=files.others, warnings=self.warnings)

    # Proposal

    def read_proposal(self):
        try:
            text = sys.stdin.read() if self.options.proposal == "-" else Path(self.options.proposal).read_text()
            given = json.loads(text)
            wrong = [key for key, value in given.items()
                     if key not in PROPOSAL or not isinstance(value, PROPOSAL[key])]
            wrong += [key for key in ("attachments", "version_files") if key not in wrong
                      and not all(isinstance(item, str) for item in given.get(key, []))]
        except (OSError, ValueError, AttributeError) as error:
            raise Stop(f"The proposal could not be read ({type(error).__name__}).",
                       "Pass JSON in the documented form with --proposal.")
        if wrong or not given.get("notes", "").strip():
            raise Stop("The proposal has missing, unknown or invalid fields.",
                       "Pass JSON in the documented form with --proposal.", fields=listing(sorted(wrong) or ["notes"], 20))
        return given

    @staticmethod
    def check_notes(notes):
        """Return the biggest kind of change, taken from the headings."""
        if "PRIVATE KEY" in notes or secret_kinds(notes.encode("utf-8", "replace")):
            raise Stop("The notes contain a possible credential.", "Remove it, then propose the release again.")
        if len(notes) > MAX_NOTES:
            raise Stop(f"The notes are longer than GitHub's {MAX_NOTES} characters.", "Shorten them.")
        headings = re.findall(r"(?m)^## +(.+?)[ \t]*$", notes)
        if not headings or headings != [name for name in HEADINGS if name in headings]:
            raise Stop("The notes don't use the release headings.",
                       "Use `## Breaking`, `## Added`, `## Fixed` and `## Changed`, once each, in this order.",
                       headings=listing(headings, 20))
        return HEADINGS[headings[0]], headings[0]

    def choose_version(self, given, last, change, heading):
        """Return the version and the reason for its number."""
        prefix = last.prefix if last else "v"
        wanted = given.get("prerelease")
        label = "rc" if wanted is True else wanted
        if label and not re.fullmatch(r"[A-Za-z][\dA-Za-z-]*", label):
            raise Stop("The pre-release name is not valid.", "Use a word such as rc, beta or alpha.")
        if "version" in given:
            version = parse_version(given["version"].strip())
            if not version:
                raise Stop(f"{safe(given['version'])} is not a full SemVer version.",
                           "Give a version such as 1.5.0 or 1.5.0-rc.1.")
            version, reason = version._replace(prefix=prefix), "you chose this version"
            named = isinstance(wanted, str) and not version.pre
        else:
            version = Version(next_core(last, change) if last else (0, 1, 0), "", "", prefix)
            reason = f"the biggest change since {last.tag} is under {heading}" if last else "it is the first release"
            named = bool(label)
        if named and label:
            count = re.fullmatch(re.escape(label) + r"\.(\d+)", last.pre) if last and last.core == version.core else None
            version = version._replace(pre=f"{label}.{int(count[1]) + 1 if count else 1}")
        elif "version" not in given and version.core == (1, 0, 0):
            raise Stop(f"The next version is {prefix}1.0.0, which only the user can ask for.",
                       "Ask whether to release it, then propose again with that `version`.")
        if last and version.rank < last.rank:
            self.warnings.append(f"{version} is lower than the last version, {last.tag}.")
        return version, reason

    def attribute(self, given):
        """Return the pull requests and direct commits to cover, with every ambiguous commit resolved."""
        given = given.get("attribution", {})
        ambiguous = {entry["commit"]: entry for entry in self.record["ambiguous"]}
        wrong = [commit for commit, entry in ambiguous.items()
                 if given.get(commit) != "direct" and (type(given.get(commit)) is not int
                                                       or given[commit] not in entry["candidates"])]
        wrong += [commit for commit in given if commit not in ambiguous]
        if wrong:
            raise Stop("Some ambiguous commits have no valid attribution.",
                       "Give each one a candidate pull request number or `direct`.", commits=listing(wrong, 100))
        chosen = {number for number in given.values() if number != "direct"}
        return ([pr for pr in self.record["pull_requests"] if not pr.get("candidate_only") or pr["number"] in chosen],
                [entry["commit"] for entry in self.record["direct"]]
                + [commit for commit in ambiguous if given[commit] == "direct"])

    def unmentioned(self, notes, given):
        """Return the changes and closed issues the notes leave out."""
        pull_requests, direct = self.attribute(given)
        shas = re.findall(r"\b[0-9a-f]{7,40}\b", notes)

        def named(number, url):
            repository = re.sub(r"^https://github\.com/|/(?:issues|pull)/\d+$", "", url)
            local = repository.lower() == self.name.lower()
            return re.search((r"(?<![\w-])" if local else re.escape(repository)) + rf"#{number}\b"
                             rf"|{re.escape(url)}\b", notes, re.I)

        missing = []
        for pr in pull_requests:
            if not named(pr["number"], pr["url"]):
                missing.append(f"#{pr['number']} {pr['title']}")
            else:
                missing += [f"#{pr['number']} closes {issue['url']}" for issue in pr.get("closes", [])
                            if not named(issue["number"], issue["url"])]
        subjects = {entry["commit"]: entry["subject"] for entry in self.record["direct"] + self.record["ambiguous"]}
        return missing + [f"{commit} {subjects[commit]}" for commit in direct
                          if not any(sha.startswith(commit) or commit.startswith(sha) for sha in shas)]

    def attachment(self, given):
        path = Path(given).expanduser().absolute()
        try:
            size = path.stat().st_size
            hashed = hashlib.sha256()
            with path.open("rb") as file:
                for chunk in iter(lambda: file.read(1 << 20), b""):
                    hashed.update(chunk)
        except OSError as error:
            raise Stop(f"{safe(given)} can't be attached ({type(error).__name__}).", "Name a readable file.")
        if not 0 < size < MAX_FILE or "#" in str(path):
            raise Stop(f"GitHub can't attach {safe(given)}.",
                       "Use a file with content, under 2 GiB and without `#` in its path.")
        return {"path": str(path), "size": size, "sha256": hashed.hexdigest()}

    def require_unprotected(self, changes):
        protected = run("gh", "api", f"repos/{self.name}/branches/main", "--jq", ".protected").strip()
        if protected != "false":
            raise Stop("main is protected, so the version can't be committed to it directly.", PROTECTED_FIX,
                       version_changes=changes)

    def require_current(self):
        """Stop if main or the last version changed since the inspection."""
        self.require_main()
        head = git("rev-parse", "HEAD")
        if head != self.record["head"] or self.main != head:
            raise Stop("main changed after the inspection.", AGAIN,
                       inspected=self.record["head"], local=head, remote=self.main)
        self.require_last()

    def require_last(self):
        last = self.last_version(self.record["head"], without=self.record.get("tag") or "-")
        if (last.tag if last else None) != self.record["last"]:
            raise Stop("The version tags changed after the inspection.", AGAIN, last_tag=last.tag if last else None)

    def propose(self):
        record = self.record
        if record.get("commit"):
            raise Stop(f"Publishing {record['tag']} already created a version commit.",
                       f"To finish it, {self.resume()}. To change it, run /to-github-release without a state.")
        given = self.read_proposal()
        self.fetch()
        for key in ("tag", "state", "started", "tree"):
            record.pop(key, None)
        self.require_current()
        notes = given["notes"].strip()
        change, heading = self.check_notes(notes)
        missing = self.unmentioned(notes, given)
        last = record["last"] and (parse_version(record["last"]) or parse_short_tag(record["last"]))
        self.warnings += record["warnings"]
        version, reason = self.choose_version(given, last, change, heading)
        if self.remote_tag(version.tag) or self.find_release(version.tag):
            raise Stop(f"{version.tag} already exists on GitHub as a tag, release or draft.",
                       "Choose another version, or remove the existing one on GitHub.")
        if git("tag", "--list", version.tag):
            raise Stop(f"{version.tag} already exists as a local tag.",
                       f"Delete it with `git tag -d {version.tag}`, or choose another version.")
        files = VersionFiles()
        paths = given.get("version_files", list(files.found))
        unknown = [path for path in paths if path not in files.found]
        if unknown:
            raise Stop("Some version files can't be updated.", "Choose from the returned `version_files`.",
                       paths=listing(unknown, 20))
        changes, _ = files.edits(version, paths)
        if changes:
            self.require_unprotected(changes)
        attachments = [self.attachment(path) for path in given.get("attachments", [])]
        if len({Path(item["path"]).name for item in attachments}) < len(attachments):
            raise Stop("Two attachments have the same file name.", "Rename one of them.")
        record.update(tag=version.tag, version=str(version), notes=notes, version_files=paths, changes=changes,
                      prerelease=bool(version.pre or given.get("prerelease")), attachments=attachments)
        record["state"] = digest([record[key] for key in (
            "inspected", "tag", "notes", "prerelease", "changes", "attachments")])
        self.save()
        raise Decision(
            state=record["state"], tag=version.tag, reason=reason, prerelease=record["prerelease"],
            commit=record["head"], version_commit=f"Release {version.tag}" if changes else None,
            version_changes=changes, attachments=[{"path": safe(item["path"]), "size": item["size"]}
                                                  for item in attachments],
            unmentioned=missing, other_version_files=files.others, warnings=self.warnings)

    # Publication

    def find_release(self, tag):
        """Return the release or draft with this tag, or None."""
        result = attempt("gh", "api", f"repos/{self.name}/releases/tags/{tag}")
        if result.returncode == 0:
            return json.loads(result.stdout)
        if "HTTP 404" not in result.stderr:
            raise Failure("GitHub release check failed: " + safe(result.stderr.strip())[-300:])
        # Drafts have no tag yet, so only the list shows them.
        drafts = run("gh", "api", "--paginate", f"repos/{self.name}/releases?per_page=100",
                     "--jq", ".[] | select(.draft) | @json").splitlines()
        return next((draft for draft in map(json.loads, drafts) if draft["tag_name"] == tag), None)

    def require_ours(self, release, target):
        """Stop unless an existing release or draft is the approved one."""
        plain = lambda text: [line.rstrip() for line in (text or "").strip().splitlines()]
        if (plain(release["body"]) != plain(self.record["notes"]) or release["name"] != self.record["tag"]
                or release["prerelease"] != self.record["prerelease"]
                or release["draft"] and release["target_commitish"] != target):
            raise Stop(f"{self.record['tag']} already exists on GitHub with other content.",
                       "Review it on GitHub. Remove it or choose another version, then run /to-github-release again.",
                       url=release["html_url"])

    def missing_files(self, release):
        """Return the approved attachments the release lacks. GitHub can rename files, so compare content."""
        uploaded = [(asset["size"], asset.get("digest")) for asset in release["assets"] if asset["state"] == "uploaded"]
        missing = []
        for item in self.record["attachments"]:
            match = next((asset for asset in uploaded if asset[0] == item["size"]
                          and asset[1] in (None, f"sha256:{item['sha256']}")), None)
            if match:
                uploaded.remove(match)
            else:
                missing.append(item["path"])
        return missing

    def require_same_files(self):
        changed = [item["path"] for item in self.record["attachments"] if self.attachment(item["path"]) != item]
        if changed:
            raise Stop("Some attachments changed after they were proposed.", AGAIN, paths=listing(changed, 20))

    def publish(self):
        """Publish the approved proposal. Every step checks what an earlier run already did."""
        record, tag = self.record, self.record["tag"]
        self.fetch()
        head, target = record["head"], record.get("commit") or record["head"]
        release, tagged = self.find_release(tag), self.remote_tag(tag)
        if not record.get("pushed"):
            if record.get("tree") and not record.get("commit") and git("rev-parse", "HEAD") != head:
                self.adopt()  # An earlier run was interrupted right after the commit.
                target = record["commit"]
            if record.get("commit") and self.main != head and is_ancestor(target, self.main):
                self.pushed(target)
        committing = bool(record["changes"]) and not record.get("commit")
        if (release or tagged) and (committing or bool(record["changes"]) and not record.get("pushed")
                                    or tagged not in (None, target)):
            raise Stop(f"{tag} already exists on GitHub and does not point to the approved commit.",
                       "Remove it or choose another version, then run /to-github-release again.", points_to=tagged)
        if release:
            self.require_ours(release, target)
        published = record["published"] = bool(release) and not release["draft"]
        if record.get("pushed") or published:
            if not is_ancestor(target, self.main):
                raise Stop("main on GitHub no longer contains the release commit.", AGAIN, commit=target)
        elif committing:
            self.require_current()
            self.require_ci(head)
        else:
            self.require_main()
            if git("rev-parse", "HEAD") != target or self.main != head:
                raise Stop("main changed after the approval.", self.undo() if record.get("commit") else AGAIN,
                           approved=head, remote=self.main)
        if not published:
            self.require_last()
            self.require_same_files()
        record["started"] = True
        self.save()

        self.remaining = (["commit version"] * committing
                          + ["push version commit"] * (bool(record["changes"]) and not record.get("pushed"))
                          + ["wait for CI"] * (not published) + ["publish release"] * (not published) + ["verify tag"])
        if committing:
            self.commit_version()
            target = record["commit"]
        fresh = "push version commit" in self.remaining
        if fresh:
            self.push(target)
        if not published:
            self.wait_for_ci(target, fresh)
            self.create(target)
        return self.verify(target)

    def undo(self):
        """Return how to drop the unpushed version commit without losing later local commits."""
        head, current = self.record["head"], git("rev-parse", "HEAD")
        commit = self.record.get("commit")
        if git("rev-list", f"{head}..{current}").split() == [current]:
            drop = f"Run `git reset --keep {head[:7]}` to drop the local version commit, then run"
        elif commit and is_ancestor(commit, current):
            drop = (f"Local commits follow the version commit. Run `git rebase --onto {head[:7]} {commit[:7]}` "
                    "to drop only the version commit, then run")
        else:
            drop = "Review the local commits, then run"
        return f"{drop} /to-github and /to-github-release again."

    def untagged(self):
        """Return the link of a version commit that is on main without its release."""
        record = self.record or {}
        if record.get("pushed") and not record.get("published"):
            return f"https://github.com/{self.name}/commit/{record['commit']}"
        return None

    def pushed(self, target):
        self.record["pushed"] = True
        self.finish("push version commit", f"Pushed version commit {target[:7]} to main")

    def commit_version(self):
        record = self.record
        version = parse_version(record["version"])
        changes, texts = VersionFiles().edits(version, record["version_files"])
        if changes != record["changes"]:
            raise Stop("The version files changed after they were proposed.", AGAIN)
        self.require_unprotected(changes)
        paths, head = list(texts), record["head"]
        try:
            for path, text in texts.items():
                Path(path).write_bytes(text.encode("utf-8"))
            git("add", "--", *paths)
            tree = git("write-tree")
            changed = run("git", "diff-tree", "-r", "--name-only", "--no-renames", "-z", head, tree).split("\0")
            if set(filter(None, changed)) != set(paths):
                raise Stop("Other changes were staged along with the version.", AGAIN, paths=listing(changed, 20))
            record["tree"] = tree
            self.save()
            git("commit", "--quiet", "-m", f"Release {record['tag']}")
        except BaseException:
            if git("rev-parse", "HEAD") == head:
                # These files matched HEAD before this run changed them.
                git("restore", f"--source={head}", "--staged", "--worktree", "--", *paths)
                record.pop("tree", None)
                self.save()
            raise
        self.adopt()

    def adopt(self):
        """Accept HEAD as the version commit only if it holds exactly the approved changes."""
        record, commit = self.record, git("rev-parse", "HEAD")
        parents = git("rev-list", "--parents", "-n", "1", commit).split()[1:]
        if parents != [record["head"]] or git("rev-parse", f"{commit}^{{tree}}") != record["tree"]:
            raise Stop("The local version commit differs from the approved changes. A Git hook may have changed it.",
                       f"Review it with `git log -p {record['head'][:7]}..HEAD`. " + self.undo())
        record["commit"] = commit
        self.finish("commit version", f"Committed Release {record['tag']} as {commit[:7]}")
        self.require_main()

    def push(self, target):
        result = attempt("git", "-c", "push.followTags=false", "push", "--recurse-submodules=no", "origin",
                         f"{target}:{MAIN}")
        tip = git("ls-remote", "origin", MAIN).split("\t")[0]
        if tip != target:
            self.fetch()
            if is_ancestor(target, self.main):
                return self.pushed(target)  # The push landed, and someone else pushed right after it.
            if re.search(PROTECTION, result.stderr, re.I):
                branch = f"release-{self.record['version']}"
                raise Stop("Protection rules rejected the push to main: " + safe(result.stderr.strip())[-400:],
                           f"Move the version commit to a branch with `git switch -c {branch}` and "
                           f"`git branch -f main {self.record['head'][:7]}`, then run /to-pr. Once it is merged, "
                           "run /to-github-release again.")
            if tip != self.record["head"]:
                raise Stop("main changed on GitHub before the push.", self.undo(), remote=tip)
            raise Failure("git push failed: " + safe(result.stderr.strip())[-600:])
        self.pushed(target)

    def wait_for_ci(self, target, fresh):
        """Wait for CI on the version commit. An unchanged main only needs one check."""
        if not self.record["changes"]:
            self.require_ci(target)
            return self.finish("wait for CI")
        start, wait = time.monotonic(), fresh and self.record["ci"]
        while True:
            if wait:
                time.sleep(CI_INTERVAL)
            wait = True
            state, failed, running = self.checks(target)
            elapsed = time.monotonic() - start
            problem = None
            if state == "SUCCESS" or not state and not self.record["ci"]:
                return self.finish("wait for CI", "CI passed" if state else None)
            if state in ("FAILURE", "ERROR"):
                problem = "CI failed"
            elif not state and elapsed >= CI_START:
                problem = f"No check started within {CI_START // 60} minutes"
            elif elapsed >= CI_LIMIT:
                problem = f"CI did not finish within {CI_LIMIT // 60} minutes"
            if problem:
                raise Stop(f"{problem} on version commit {target[:7]}, which is on main without a tag.",
                           f"Once CI passes on that commit, {self.resume()}. If a fix needs new commits, "
                           "run /to-github-release without a state after they are on main.",
                           failed=failed, running=running)

    def create(self, target):
        record, tag = self.record, self.record["tag"]
        # The wait can be long, so look again before writing.
        release, tagged = self.find_release(tag), self.remote_tag(tag)
        if tagged not in (None, target):
            raise Stop(f"{tag} was created on GitHub for another commit.",
                       "Review that tag, then run /to-github-release again.", points_to=tagged)
        result = None
        if not release:
            self.require_same_files()
            result = attempt("gh", "release", "create", tag, "-R", self.name, "--target", target, "--title", tag,
                             "--notes-file", "-", *["--prerelease"] * record["prerelease"],
                             *(item["path"] for item in record["attachments"]), text=record["notes"])
            release = self.find_release(tag)
            if not release:
                raise Failure("gh release create failed: " + safe(result.stderr.strip())[-600:]
                              if result.returncode else "GitHub does not show the new release yet.")
        self.require_ours(release, target)
        if release["draft"]:
            if result and result.returncode:
                raise Failure("gh release create left a draft: " + safe(result.stderr.strip())[-600:])
            missing = self.missing_files(release)
            if missing:
                run("gh", "release", "upload", tag, "-R", self.name, "--clobber", *missing)
            run("gh", "release", "edit", tag, "-R", self.name, "--draft=false", "--target", target)
        record["published"] = True
        self.finish("publish release", f"Published {tag}")

    def verify(self, target):
        tag = self.record["tag"]
        for delay in (1, 2, 0):  # A new tag can take a moment to appear.
            tagged = self.remote_tag(tag)
            if tagged or not delay:
                break
            time.sleep(delay)
        if tagged:
            git("fetch", "--no-tags", "origin", f"refs/tags/{tag}:refs/tags/{tag}")
            tagged = git("rev-parse", f"refs/tags/{tag}^{{commit}}")
        release = self.find_release(tag)
        if tagged != target or not release or release["draft"]:
            raise Stop(f"{tag} is not published at the approved commit.",
                       "Review the release and its tag on GitHub before anyone uses it.",
                       expected=target, points_to=tagged)
        self.require_ours(release, target)
        missing = self.missing_files(release)
        if missing:
            raise Stop(f"{tag} is published without some attachments.",
                       f"Attach the listed files with `gh release upload {tag} <file>`, then {self.resume()}.",
                       url=release["html_url"], paths=listing(missing, 20))
        self.finish("verify tag", f"Verified that {tag} points to {target[:7]}")
        commit = self.record.get("commit")
        result = {"tag": tag, "url": release["html_url"], "commit": target, "prerelease": self.record["prerelease"],
                  "version_commit": f"https://github.com/{self.name}/commit/{commit}" if commit else None,
                  "attachments": [safe(asset["name"]) for asset in release["assets"]]}
        self.file.unlink(missing_ok=True)
        return result

    def execute(self):
        self.check_local()
        if not self.options.state:
            return self.inspect()
        record = self.load()
        states = {record.get("state"), *([record["inspected"]] if self.options.proposal else [])} if record else ()
        if self.options.state not in states:
            if record and self.options.state == record["inspected"]:
                raise Stop("This state has no approved proposal yet.", "Pass a proposal with --proposal.")
            raise Stop("The given state does not match the last inspection or proposal.", AGAIN)
        self.record = record
        if self.options.proposal:
            return self.propose()
        self.done, self.remaining = record.get("done", []), record.get("remaining", [])
        return self.publish()


def report(status, code, **fields):
    # An empty field carries no evidence.
    print(json.dumps({"status": status, **{key: value for key, value in fields.items() if value}},
                     ensure_ascii=False))
    return code


def interrupt(*_):
    raise KeyboardInterrupt


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    parser.add_argument("--state", help="the state from the last decision result")
    parser.add_argument("--proposal", help="JSON file with the proposed release, or - for standard input")
    options = parser.parse_args()
    if options.proposal and not options.state:
        parser.error("--proposal needs --state")
    sys.stdout.reconfigure(encoding="utf-8")
    signal.signal(signal.SIGTERM, interrupt)
    release = Release(options)
    progress = lambda: {"done": release.done, "remaining": release.remaining, "untagged_commit": release.untagged()}
    try:
        return report("ok", 0, **release.execute(), **progress(), warnings=release.warnings)
    except Decision as decision:
        return report("decision", 0, **decision.evidence)
    except Stop as stop:
        return report("stop", 3, problem=stop.problem, fix=stop.fix, **stop.evidence,
                      **(progress() if release.done else {}))
    except KeyboardInterrupt:
        problem = "The run was interrupted."
    except Failure as failure:
        problem = str(failure)
    except Exception as error:  # The message could quote file content.
        problem = f"Unexpected {type(error).__name__} in release.py."
    return report("error", 1, problem=problem, fix=f"Resolve the reported problem, then {release.resume()}. "
                  "It checks what is already done first.", **progress())


if __name__ == "__main__":
    if sys.version_info < (3, 9):
        sys.exit(report("stop", 3, problem="Python 3.9 or later is required.",
                        fix="Install a current Python 3, then run /to-github-release again."))
    sys.exit(main())
