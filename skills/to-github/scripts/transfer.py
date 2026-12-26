#!/usr/bin/env python3
"""Publish the repository in the current directory to GitHub, or sync its branch.

Prints one JSON object. Its status is ok, decision, stop or error.
Exit status: 0 for ok and decision, 1 for error, 2 for bad usage, 3 for stop.
Requires Python 3.9, Git and GitHub CLI. Secret values never reach the output.
"""
import argparse
from collections import Counter
from contextlib import contextmanager
import hashlib
import json
import math
import mmap
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from typing import NamedTuple
from urllib.parse import quote

MARKER = "vexelion.publication"
MAX_BLOB = 100 * 1024 * 1024  # GitHub rejects larger files.
RERUN = ("Resolve the reported problem, then run /to-github again with the same options. "
         "It checks what is already done first.")
STASH = "Commit or stash the listed changes, then run /to-github again."
FEATURE = "Move the work to a feature branch, then run /to-pr."
UNFINISHED = ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "BISECT_LOG",
              "rebase-merge", "rebase-apply", "sequencer")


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
CONFIG_FILE = re.compile(
    r"(?:^|/)(?:[^/.]+|\.[^/.]+|(?:[^/]*\.)?env(?:\.[^/]+)?"
    r"|[^/]+\.(?:ya?ml|ini|cfg|conf|config|properties|toml|tfvars|txt))$", re.I)
# Any value after a credential word is too risky to repeat in a message.
UNSAFE = re.compile(rb"(?i)(?:" + KEYWORD + rb")[\w-]*[\"']?\s*(?:=>|:=|=|:)\s*\S")
PLACEHOLDER = re.compile(
    rb"(?i)^(?:example|dummy|fake|sample|your|test|my)|EXAMPLE(?:KEY)?$|change[_-]?me|placeholder|xxxx|redacted"
    rb"|(?<![a-z0-9])(?:example|dummy|fake|sample|your|test)(?![a-z0-9])"
    rb"|^[$<{/]|^https?:|\$\{|\{\{|\(\)")
WORDS = re.compile(rb"(?:[A-Za-z]+|\d{1,4})(?:[-_./:](?:[A-Za-z]+\d?|\d{1,4}))+")
SECRET_FILE = re.compile(
    r"(?:^|/)(?:id_(?:rsa|dsa|ecdsa|ed25519)|\.git-credentials|\.netrc|\.pypirc|\.htpasswd"
    r"|\.aws/credentials|(?!debug\.keystore$)[^/]+\.(?:p12|pfx|jks|keystore|kdbx|ppk))$", re.I)
ENV_FILE = re.compile(r"(?:^|/)(?![^/]*(?:example|sample|template|dist)[^/]*$)"
                      r"(?:[^/]*\.env|\.env\.[^/]+)$", re.I)
ENV_VALUE = re.compile(rb"^[ \t]*(?:export[ \t]+)?[A-Za-z_][\w.]*[ \t]*=[ \t]*(?!\"\"|'')[^\s#]", re.M)
LFS_POINTER = re.compile(rb"\Aversion https://git-lfs\.github\.com/spec/v1\n(?:.*\n)*?oid sha256:([a-f0-9]{64})\n")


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


def secret_kinds(data, config=False):
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        data = data[:].decode("utf-16", "ignore").encode()
    kinds = {kind for kind, pattern in TOKENS if pattern.search(data)}
    for kind, pattern in ASSIGNED + [CONFIG_LINE] * config:
        if any(map(plausible, pattern.finditer(data))):
            kinds.add(kind)
    return kinds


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


def attempt(*args, env=None, stdin=subprocess.DEVNULL):
    # Own session, so an interruption also ends hooks and transports.
    with subprocess.Popen(args, env={**ENV, **(env or {})}, stdin=stdin, stdout=subprocess.PIPE,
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


def run(*args, **options):
    result = attempt(*args, **options)
    if result.returncode:
        detail = safe(result.stderr.strip() or result.stdout.strip())[-600:]
        raise Failure(f"{' '.join(args[:2])} failed with status {result.returncode}: {detail}")
    return result.stdout


def git(*args, **options):
    return run("git", *args, **options).strip()


def git_path(name):
    return Path(git("rev-parse", "--git-path", name)).absolute()


def listing(items, limit):
    items = list(items)
    shown = [safe(item) for item in items[:limit]]
    return shown + [f"and {len(items) - limit} more"] if len(items) > limit else shown


# Scanning. Every new version of every file counts, including later deletions.

def raw_entries(output):
    """Yield (path, object) for each new blob in raw -z diff output."""
    fields = iter(output.split("\0"))
    for header in fields:
        if header.startswith(":"):
            _, mode, _, new, _ = header.split(" ")
            path = next(fields)
            if set(new) != {"0"} and mode != "160000":
                yield path, new


def scan(entries, commits=(), env=None):
    """Return hits and gaps as {path, kind} records, without any content."""
    paths, hits, gaps = {}, set(), set()
    for path, name in entries:
        paths.setdefault(name, set()).add(path)
        if secret_kinds(os.fsencode(path)):
            hits.add((path, "credential in a file name"))
    with tempfile.TemporaryFile() as requests, tempfile.TemporaryFile() as errors:
        requests.write("".join(f"{name}\n" for name in [*paths, *commits]).encode())
        requests.seek(0)
        with subprocess.Popen(["git", "cat-file", "--batch"], stdin=requests, stderr=errors,
                              stdout=subprocess.PIPE, env={**ENV, **(env or {})}) as process:
            for name in [*paths, *commits]:
                where = paths.get(name) or {f"commit {name[:7]}"}
                header = process.stdout.readline().split()
                if len(header) != 3:
                    gaps.update((path, "object unavailable") for path in where)
                    if len(header) != 2:
                        break
                    continue
                size = int(header[2])
                if size > MAX_BLOB:
                    left = size
                    while left:
                        chunk = process.stdout.read(min(left, 1 << 20))
                        if not chunk:
                            break
                        left -= len(chunk)
                    gaps.update((path, "larger than GitHub's 100 MB limit") for path in where)
                else:
                    data = process.stdout.read(size)
                    if len(data) != size:
                        raise Failure("The secret scan ended early.")
                    found, complete = scan_data(data, name not in paths or any(map(CONFIG_FILE.search, where)))
                    hits.update((path, kind) for path in where for kind in found)
                    if not complete:
                        gaps.update((path, "Git LFS content not available locally") for path in where)
                    if name in paths:
                        for path in where:
                            if SECRET_FILE.search(path) and data.strip():
                                hits.add((path, "secret file"))
                            elif ENV_FILE.search(path) and ENV_VALUE.search(data):
                                hits.add((path, "populated environment file"))
                process.stdout.read(1)
        if process.returncode:
            raise Failure("The secret scan could not read every Git object.")
    return hits, gaps


def scan_data(data, config):
    pointer = LFS_POINTER.match(data)
    if not pointer:
        return secret_kinds(data, config), True
    oid = pointer.group(1).decode()
    stored = Path(git("rev-parse", "--git-common-dir"), "lfs/objects", oid[:2], oid[2:4], oid)
    if not stored.is_file():
        return set(), False
    if not stored.stat().st_size:
        return set(), True
    with stored.open("rb") as file, mmap.mmap(file.fileno(), 0, access=mmap.ACCESS_READ) as content:
        return secret_kinds(content, config), True


def require_clean_scan(hits, gaps):
    def records(found):
        lines = [f"{path}: {kind}" for path, kind in sorted(found)]
        return listing(lines, 50)

    if hits:
        raise Stop("The secret scan found possible credentials.",
                   "Remove them from the changes and from outgoing history, rotate any exposed "
                   "credential, then run /to-github again.", secrets=records(hits))
    if gaps:
        raise Stop("The secret scan could not check everything.",
                   "Make the listed content available locally or remove it from the changes and "
                   "outgoing history, then run /to-github again.", unscanned=records(gaps))


def scan_outgoing(tip, head):
    if tip is None and git("rev-parse", "--is-shallow-repository") == "true":
        raise Stop("The secret scan needs the full history, and this clone is shallow.",
                   "Run `git fetch --unshallow`, then run /to-github again.")
    revisions = [head] + ([f"^{tip}"] if tip else [])
    commits = git("rev-list", *revisions).split()
    if not commits:
        return
    with tempfile.TemporaryFile() as source:
        source.write("".join(f"{commit}\n" for commit in commits).encode())
        source.seek(0)
        changes = run("git", "diff-tree", "--stdin", "--no-commit-id", "-r", "-m", "--root",
                      "--raw", "--no-abbrev", "--no-renames", "-z", stdin=source)
    require_clean_scan(*scan(raw_entries(changes), commits))


# Local state.

def current_head():
    result = attempt("git", "rev-parse", "-q", "--verify", "HEAD^{commit}")
    return result.stdout.strip() if result.returncode == 0 else None


def changed_paths():
    """Return changed paths, dirty nested repositories, and paths staged in a different version."""
    fields = iter(run("git", "status", "--porcelain=v2", "-z", "--untracked-files=all",
                      "--ignore-submodules=none").split("\0"))
    paths, nested, unmerged, partial = [], [], [], []
    for field in fields:
        if not field:
            continue
        kind = field[0]
        path = field[2:] if kind == "?" else field.split(" ", {"1": 8, "2": 9, "u": 10}[kind])[-1]
        if path in paths or kind in "12" and "." not in field.split(" ")[1]:
            partial.append(path)
        paths.append(path)
        if kind == "2":
            paths.append(next(fields))
        if kind == "u":
            unmerged.append(path)
        elif path.endswith("/") or kind in "12" and re.match(r"S.(?:M.|.U)", field.split(" ")[2]):
            nested.append(path)
    if unmerged:
        raise Stop("Some files have unresolved conflicts.",
                   "Resolve the listed conflicts, then run /to-github again.", paths=listing(unmerged, 100))
    return list(dict.fromkeys(paths)), nested, partial


@contextmanager
def snapshot(head):
    """Build the tree a full commit would hold, using a temporary index and object store."""
    with tempfile.TemporaryDirectory() as directory:
        index = Path(directory, "index")
        objects = Path(directory, "objects")
        objects.mkdir()
        original = git_path("index")
        if original.exists():
            shutil.copyfile(original, index)
        env = {"GIT_INDEX_FILE": str(index), "GIT_OBJECT_DIRECTORY": str(objects),
               "GIT_ALTERNATE_OBJECT_DIRECTORIES": json.dumps(str(git_path("objects")), ensure_ascii=False)}
        base = head or git("hash-object", "-w", "-t", "tree", os.devnull, env=env)
        staged = git("write-tree", env=env)
        git("add", "-A", env=env)
        tree = git("write-tree", env=env)
        changes = "".join(run("git", "diff-tree", "-r", "--raw", "--no-abbrev", "--no-renames", "-z",
                              base, version, env=env) for version in (staged, tree))
        yield tree, changes, env


# Workflow.

class Publication(NamedTuple):
    """The first publication this workspace started, recorded until it is verified."""
    repository: str
    visibility: str

    def matches(self, name):
        return self.repository.lower() == name.lower()


class Transfer:
    def __init__(self, options):
        self.options = options
        self.done = []
        self.remaining = []
        self.hook_changes = []
        self.notes = []

    def finish(self, step, description):
        self.remaining.remove(step)
        self.done.append(description)

    # Preconditions

    def check_local(self):
        for command, link in (("git", "https://git-scm.com"), ("gh", "https://cli.github.com")):
            if not shutil.which(command):
                raise Stop(f"{command} is not installed.", f"Install it from {link}, then run /to-github again.")
        root = attempt("git", "rev-parse", "--show-toplevel")
        if root.returncode:
            raise Stop("The current directory is not a Git working tree Git can use: "
                       + safe(root.stderr.strip())[-300:], "Run /to-github from the project's Git root.")
        if Path(root.stdout.rstrip("\n")).resolve() != Path.cwd().resolve():
            raise Stop("The current directory is not the Git root.",
                       f"Run /to-github from {safe(root.stdout.strip())}.")
        self.branch = git("branch", "--show-current")
        if not self.branch:
            raise Stop("HEAD is detached.", "Switch to a branch, then run /to-github again.")
        if secret_kinds(os.fsencode(self.branch)):
            raise Stop("The branch name looks like a credential.", "Rename the branch and rotate the credential.")
        self.ref = f"refs/heads/{self.branch}"
        unfinished = [name for name in UNFINISHED if git_path(name).exists()]
        if unfinished:
            raise Stop(f"An unfinished Git operation is in progress ({', '.join(unfinished)}).",
                       "Finish or abort it, then run /to-github again.")
        login = attempt("gh", "api", "user", "--jq", ".login")
        if login.returncode:
            raise Stop("GitHub login check failed: " + safe(login.stderr.strip())[-300:],
                       "Check your connection and run `gh auth login --hostname github.com --scopes repo`.")
        self.login = login.stdout.strip()
        self.head = current_head()
        self.paths, self.nested, self.partial = changed_paths()

    def repository(self, full_name):
        """Return repository details, or None on a confirmed 404."""
        result = attempt("gh", "api", f"repos/{full_name}")
        if result.returncode == 0:
            return json.loads(result.stdout)
        if "HTTP 404" in result.stderr:
            return None
        raise Failure("GitHub repository check failed: " + safe(result.stderr.strip())[-300:])

    def marker(self):
        value = attempt("git", "config", "--local", "--get", MARKER).stdout.split()
        return Publication(*value) if len(value) == 2 and value[0].count("/") == 1 else None

    def destination(self):
        """Read origin's single GitHub repository."""
        names = set()
        for flags in ((), ("--push",)):
            urls = git("remote", "get-url", *flags, "--all", "origin").splitlines()
            match = len(urls) == 1 and re.fullmatch(
                r"(?:https://(?:[^/@]+@)?github\.com(?::443)?/|(?:[^/@]+@)?github\.com:/?"
                r"|ssh://(?:[^/@]+@)?(?:github\.com(?::22)?|ssh\.github\.com:443)/)"
                r"([\w.-]+/[\w.-]+?)(?:\.git)?/?", urls[0], re.I)
            if not match:
                raise Stop("origin does not have one GitHub fetch URL and one GitHub push URL.",
                           "Point origin at a single github.com repository with `git remote set-url`.")
            names.add(match.group(1).lower())
            name = match.group(1)
        if len(names) != 1:
            raise Stop("origin fetches from and pushes to different repositories.",
                       "Use one repository for both with `git remote set-url`.")
        return name

    def plan(self):
        self.origin = "origin" in git("remote").split("\n")
        started = self.marker()
        if self.origin:
            self.plan_sync(started)
        else:
            self.plan_publish(started)

    def plan_publish(self, started):
        # Without overrides, continue the publication that was started.
        owner, name = started.repository.split("/") if started else (self.login, Path.cwd().name)
        owner, name = self.options.owner or owner, self.options.name or name
        self.visibility = self.options.visibility or (started.visibility if started else "private")
        if not re.fullmatch(r"[\w.-]+", owner + name, re.A) or name in (".", ".."):
            raise Stop(f"{safe(owner)}/{safe(name)} is not a valid GitHub repository name.",
                       "Choose a name with only letters, digits, `.`, `_` and `-`.")
        self.name = f"{owner}/{name}"
        self.tip, self.publishing = None, True
        if started and not started.matches(self.name) and self.repository(started.repository):
            raise Stop(f"An unfinished publication already created {started.repository}.",
                       f"Finish it with that owner and name, or run `git config --unset-all {MARKER}` to drop it.")
        existing = self.repository(self.name)
        self.created = False
        if existing:
            ours = started and started.matches(self.name) and started.matches(existing["full_name"])
            if not ours or json.loads(run("gh", "api", f"repos/{self.name}/branches")):
                raise Stop(f"{self.name} already exists on GitHub.",
                           f"Choose another name, for example {name}-2.")
            if existing["visibility"] != self.visibility:
                raise Stop(f"The interrupted publication created {self.name} as {existing['visibility']}, "
                           f"not {self.visibility}.",
                           f"Ask for {existing['visibility']} visibility, or change it on GitHub.")
            self.created = True
        if not self.head and not self.paths:
            raise Stop("There is nothing to publish.", "Add a file, then run /to-github again.")
        try:  # Opening for update changes nothing. A sandbox can make this file read-only.
            git_path("config").open("r+b").close()
        except OSError:
            raise Stop("Git's configuration file is not writable, so origin can't be added.",
                       "Allow writes to .git/config, for example by running outside the sandbox, "
                       "then run /to-github again.")
        self.remaining = ["create repository", "add origin", "push", "verify remote branch"]
        if self.created:
            self.remaining.remove("create repository")

    def plan_sync(self, started):
        self.name = self.destination()
        if self.paths and not self.wants_commit():
            raise Stop("The working tree has uncommitted changes.", STASH,
                       paths=listing(self.paths, len(self.paths)))
        if not self.head:
            raise Stop("The branch has no local commit.", "Create the first commit, then run /to-github again.")
        existing = self.repository(self.name)
        if not existing:
            raise Stop(f"{self.name} is not reachable on GitHub.",
                       "Check origin and your access to the repository.")
        self.name, self.visibility = existing["full_name"], existing["visibility"]
        self.publishing = bool(started) and started.matches(self.name)
        wanted = "/".join((self.options.owner or self.name.split("/")[0],
                           self.options.name or self.name.split("/")[1]))
        if wanted.lower() != self.name.lower():
            raise Stop(f"origin already points to {self.name}, not {safe(wanted)}.",
                       "Leave out the owner and name, or change origin first.")
        visibility = self.options.visibility or (started.visibility if self.publishing else self.visibility)
        if visibility != self.visibility:
            raise Stop(f"{self.name} is {self.visibility}, not {visibility}.",
                       "Change the visibility on GitHub, or ask for the current one.")
        self.tip = self.fetch_tip()
        if self.tip and self.branch == "main":
            protected = run("gh", "api", f"repos/{self.name}/branches/main", "--jq", ".protected").strip()
            if protected != "false":
                raise Stop("main is protected.", FEATURE)
        self.remaining = ["push", "verify remote branch"]
        if self.tip:
            self.behind = self.compare()
            if self.behind and self.paths:
                raise Stop(f"{self.branch} is {self.behind} commit(s) behind GitHub and has uncommitted changes.",
                           "Stash the changes, run /to-github to sync, then reapply them.",
                           paths=listing(self.paths, len(self.paths)))
            if self.behind:
                self.remaining.insert(0, "fast-forward")

    def operation(self):
        return "publish" if self.publishing else "sync"

    def wants_commit(self):
        return self.options.commit or self.options.state or self.options.message

    # Remote branch

    def remote_tip(self):
        for line in git("ls-remote", "--heads", "origin", self.ref).splitlines():
            name, ref = line.split("\t")
            if ref == self.ref:
                return name
        return None

    def fetch_tip(self):
        if not self.remote_tip():
            return None
        git("fetch", "--no-tags", "--no-recurse-submodules", "origin", self.ref)
        return git("rev-parse", "FETCH_HEAD^{commit}")

    def compare(self):
        """Return how far the branch is behind. Stop when both sides have commits."""
        behind, ahead = map(int, git("rev-list", "--left-right", "--count", f"{self.tip}...{self.head}").split())
        if behind and ahead:
            def side(revisions):
                commits = [line.split(" ", 1) for line in git("log", "--format=%h %s", revisions).splitlines()]
                return listing((f"{name} {safe(subject)}" for name, subject in commits), 20)

            raise Stop(f"{self.branch} has diverged: {ahead} local and {behind} remote commits.",
                       f"Run `git fetch origin {self.branch}` and `git merge FETCH_HEAD`, resolve any "
                       "conflicts, then run /to-github again.",
                       local=side(f"{self.tip}..{self.head}"), remote=side(f"{self.head}..{self.tip}"))
        return behind

    # Commit

    def commit(self):
        if self.nested:
            raise Stop("Nested repositories or submodules have changes a commit here can't include.",
                       "Commit, ignore or move the listed repositories first.", paths=listing(self.nested, 100))
        with snapshot(self.head) as (tree, changes, env):
            require_clean_scan(*scan(raw_entries(changes), env=env))
        if self.partial:
            raise Stop("Some files have staged content that differs from the working tree.",
                       "Stage or unstage the listed files so one version remains, then run /to-github again.",
                       paths=listing(self.partial, 100))
        if self.head and tree == git("rev-parse", f"{self.head}^{{tree}}"):
            raise Stop("The listed files show as changed, but committing them changes nothing.",
                       "Check them with `git status` and `git diff`, then restore or unstage them.",
                       paths=listing(self.paths, 100))
        # Bind the approval to the reviewed content and destination.
        facts = [self.name.lower(), self.visibility, self.branch, self.head, self.tip, tree]
        state = hashlib.sha256(json.dumps(facts).encode()).hexdigest()[:16]
        if not self.options.state:
            raise Decision(operation=self.operation(), repository=self.name,
                           visibility=self.visibility, branch=self.branch, state=state,
                           changed=len(self.paths), paths=listing(self.paths, 100))
        if self.options.state != state:
            raise Stop("The changes, branch or destination differ from what was reviewed.",
                       "Run /to-github again to review the current changes.")
        if secret_kinds("\n\n".join(self.options.message).encode("utf-8", "replace"), config=True):
            raise Stop("The commit message contains a possible credential.",
                       "Reword the message and rotate the credential.")
        self.remaining.insert(0, "commit")
        index = git_path("index")
        backup = index.read_bytes() if index.exists() else None
        try:
            git("add", "-A")
            if git("write-tree") != tree:
                raise Stop("The files changed while they were being staged.",
                           "Run /to-github again to review the current changes.")
            git("commit", "--quiet", *(part for text in self.options.message for part in ("-m", text)))
        except BaseException:
            if current_head() == self.head:
                self.restore(index, backup)
            else:
                self.finish("commit", f"Committed {git('rev-parse', '--short', 'HEAD')}")
            raise
        previous, self.head = self.head, current_head()
        self.finish("commit", f"Committed {self.head[:7]}")
        parents = git("rev-list", "--parents", "-n", "1", self.head).split()[1:]
        if parents != ([previous] if previous else []):
            raise Stop("A hook changed the branch history during the commit.",
                       "Review the new commits, then run /to-github again.")
        self.hook_changes = [path for path in run(
            "git", "diff-tree", "-r", "--name-only", "--no-renames", "-z", tree, self.head).split("\0") if path]
        self.require_clean_tree("Commit hooks left uncommitted changes.")

    @staticmethod
    def restore(index, backup):
        if backup is None:
            index.unlink(missing_ok=True)
            return
        temporary = index.with_name("index.vexelion")
        temporary.write_bytes(backup)
        temporary.replace(index)

    @staticmethod
    def require_clean_tree(problem):
        paths = changed_paths()[0]
        if paths:
            raise Stop(problem, STASH, paths=listing(paths, 100))

    # Transfer

    def create(self):
        if not self.created:
            git("config", "--local", MARKER, f"{self.name} {self.visibility}")
            result = attempt("gh", "repo", "create", self.name, f"--{self.visibility}")
            if result.returncode:
                detail = safe(result.stderr.strip())[-300:]
                if "already exists" in result.stderr:
                    git("config", "--local", "--unset-all", MARKER)
                    raise Stop(f"{self.name} already exists on GitHub.", "Choose another name.")
                raise Failure(f"gh repo create failed: {detail}")
            self.finish("create repository", f"Created {self.visibility} repository {self.name}")
        for delay in (1, 2, 0):  # A new repository can take a moment to appear.
            details = self.repository(self.name)
            if details or not delay:
                break
            time.sleep(delay)
        if (not details or details["full_name"].lower() != self.name.lower()
                or details["visibility"] != self.visibility):
            raise Stop(f"GitHub does not show {self.name} as a {self.visibility} repository.",
                       "Check the repository on GitHub, then run /to-github again.")
        self.name = details["full_name"]
        git("remote", "add", "origin", f"https://github.com/{self.name}.git")
        self.finish("add origin", "Added origin")
        if self.destination().lower() != self.name.lower():
            raise Stop("Local Git configuration sends origin to another repository.",
                       "Remove the URL rewrite, then run /to-github again.")

    def fast_forward(self):
        git("-c", "merge.autoStash=false", "merge", "--ff-only", "--no-overwrite-ignore", "--quiet", self.tip)
        self.head = current_head()
        self.finish("fast-forward", f"Fast-forwarded {self.behind} commit(s) to {self.head[:7]}")
        if self.head != self.tip:
            raise Stop("HEAD does not match the fetched branch after the fast-forward.",
                       "Review the branch, then run /to-github again.")
        self.require_clean_tree("The fast-forward left uncommitted changes.")

    def push(self):
        if self.head == self.tip:
            self.remaining.remove("push")
        else:
            # Push the scanned commit by ID, so a later local change can't slip in.
            result = attempt("git", "-c", "push.followTags=false", "push", "--recurse-submodules=no",
                             "origin", f"{self.head}:{self.ref}")
            if result.returncode:
                self.explain_rejection(result)
            self.finish("push", f"Pushed {self.head[:7]} to {self.branch}")
        self.track()

    def track(self):
        """Set the upstream branch. The transfer stands without it, so a failure is only noted."""
        for key, value in ((f"branch.{self.branch}.remote", "origin"), (f"branch.{self.branch}.merge", self.ref)):
            def saved():
                return attempt("git", "config", "--local", "--get", key).stdout.strip() == value

            if not saved():
                attempt("git", "config", "--local", key, value)
                if not saved():
                    self.notes.append(f"Upstream tracking was not saved. Run `git branch -u origin/{self.branch}`.")
                    return

    def explain_rejection(self, result):
        detail = safe(result.stderr.strip())[-600:]
        if re.search(r"push protection|cannot contain secrets", result.stderr, re.I):
            raise Stop("GitHub found a secret in the push.",
                       "Remove it from outgoing history, rotate the credential, then run /to-github again.")
        if re.search(r"GH006|GH013|protected branch", result.stderr, re.I):
            raise Stop(f"Protection rules rejected the push to {self.branch}.", FEATURE)
        current = self.fetch_tip()
        if current == self.head:
            return  # The push landed although the command failed.
        if current and current != self.tip:
            self.tip = current
            self.compare()
            raise Stop(f"{self.branch} changed on GitHub during the sync.", "Run /to-github again.")
        raise Failure(f"git push failed: {detail}")

    def verify(self):
        remote = self.remote_tip()
        if remote != self.head or current_head() != self.head:
            raise Stop(f"{self.branch} on GitHub does not match HEAD after the transfer.",
                       "Run /to-github again to compare both sides.")
        self.remaining.remove("verify remote branch")
        if self.publishing:  # A leftover marker is harmless once origin exists.
            attempt("git", "config", "--local", "--unset-all", MARKER)

    def execute(self):
        self.check_local()
        self.plan()
        if self.head:
            scan_outgoing(self.tip, self.head)
        if self.paths:
            previous = self.head
            self.commit()
            scan_outgoing(previous, self.head)  # Includes anything hooks added.
        elif self.options.state:
            raise Stop("The reviewed changes are no longer uncommitted.",
                       "Run /to-github again to transfer the current commits.")
        if not self.origin:
            self.create()
        elif "fast-forward" in self.remaining:
            self.fast_forward()
        self.push()
        self.verify()
        return {"operation": self.operation(), "repository": self.name,
                "visibility": self.visibility, "branch": self.branch, "head": self.head,
                "url": f"https://github.com/{self.name}/tree/{quote(self.branch)}",
                "hook_changes": listing(self.hook_changes, 100), "notes": self.notes}


def report(status, code, **fields):
    # An empty field carries no evidence.
    print(json.dumps({"status": status, **{key: value for key, value in fields.items() if value}},
                     ensure_ascii=False))
    return code


def interrupt(*_):
    raise KeyboardInterrupt


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    parser.add_argument("--owner", help="repository owner, default the GitHub login")
    parser.add_argument("--name", help="repository name, default the directory name")
    parser.add_argument("--visibility", choices=("private", "public", "internal"))
    parser.add_argument("--commit", action="store_true", help="the user or calling skill asked for a commit")
    parser.add_argument("--state", help="the reviewed state from a decision result")
    parser.add_argument("--message", action="append", help="commit message paragraph, repeatable")
    options = parser.parse_args()
    if bool(options.state) != bool(options.message):
        parser.error("--state and --message go together")
    sys.stdout.reconfigure(encoding="utf-8")
    signal.signal(signal.SIGTERM, interrupt)
    transfer = Transfer(options)
    progress = lambda: {"done": transfer.done, "remaining": transfer.remaining}
    try:
        return report("ok", 0, **transfer.execute(), **progress())
    except Decision as decision:
        return report("decision", 0, **decision.evidence)
    except Stop as stop:
        return report("stop", 3, problem=stop.problem, fix=stop.fix, **stop.evidence,
                      **(progress() if transfer.done else {}))
    except KeyboardInterrupt:
        problem = "The transfer was interrupted."
    except Failure as failure:
        problem = str(failure)
    except Exception as error:  # The message could quote file content.
        problem = f"Unexpected {type(error).__name__} in transfer.py."
    return report("error", 1, problem=problem, fix=RERUN, **progress())


if __name__ == "__main__":
    if sys.version_info < (3, 9):
        sys.exit(report("stop", 3, problem="Python 3.9 or later is required.",
                        fix="Install a current Python 3, then run /to-github again."))
    sys.exit(main())
