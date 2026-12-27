#!/usr/bin/env python3
"""Prepare the workspace in the current directory, or resume where setup stopped.

Prints one JSON object. Its status is ok, decision, stop or error.
Exit status: 0 for ok and decision, 1 for error, 2 for bad usage, 3 for stop.
Requires Python 3.9, Bash, Git and GitHub CLI. Secret values never reach the output.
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
from urllib.parse import quote
import uuid

SKILL = Path(__file__).resolve().parent.parent
PREPARE = SKILL / "scripts/prepare-workspace.sh"
MATT = Path(".agents/skills/setup-matt-pocock-skills")
GUIDES = ("AGENTS.md", "CLAUDE.md")
HEADERS = ("ARCHITECTURE.md", "CODING_STANDARDS.md", "SELF_LEARNING.md")
# An entry in the document's own format shows that its header was adapted, not lost.
ESTABLISHED = {"ARCHITECTURE.md": r"`(?:enforced by|not yet enforced)\b", "CODING_STANDARDS.md": r"\*\*Added\*\*:",
               "SELF_LEARNING.md": r"\*\*(?:What went wrong|Correct approach)\*\*:"}
CONFIGURATION = {"docs/agents/issue-tracker.md": "issue-tracker-github.md",
                 "docs/agents/triage-labels.md": "triage-labels.md", "docs/agents/domain.md": "domain.md"}
TRIAGE = "docs/agents/triage-labels.md"
ROLES = ("needs-triage", "needs-info", "ready-for-agent", "ready-for-human", "wontfix")
RENAMES = {"CONTEXT.md": "GLOSSARY.md", "CONTEXT-MAP.md": "GLOSSARY-MAP.md"}
LICENSE_DRAFT = ".vexelion-license.tmp"
LICENSE_FILE = re.compile(r"(?:(?:un)?licen[sc]es?|copying)(?:[-_.].*)?$(?<!\.py)(?<!\.[jt]s)(?<!\.[jt]sx)(?<!\.go)(?<!\.rs)"
                          r"(?<!\.rb)(?<!\.sh)(?<!\.java)(?<!\.yml)(?<!\.yaml)(?<!\.json)(?<!\.toml)", re.I)
LICENSE_TERMS = {
    "package.json": r'"licenses?"\s*:\s*(?:"[^"]|[\[{])', "composer.json": r'"license"\s*:\s*(?:"[^"]|\[)',
    "pyproject.toml": r"""(?m)^\s*license\s*=\s*(?!""|'')\S|^\[project\.license\]|License ::""",
    "Cargo.toml": r"""(?m)^\s*license(?:-file)?(?:\.workspace)?\s*=\s*(?!""|'')\S""",
    "setup.cfg": r"(?m)^\s*license\s*=\s*\S|License ::", "setup.py": r"\blicense\s*=\s*[\"'][^\"']|License ::",
    "pom.xml": r"<licenses>", "*.gemspec": r"\.licenses?\s*="}
FIELDS = {"year": "[year]", "holder": "[fullname]", "project": "[project]"}
UNFINISHED = ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "BISECT_LOG",
              "rebase-merge", "rebase-apply", "sequencer")
PHASES = ("prepare files", "license", "publish", "configure", "seed", "sync")
INITIALIZE = ("curl -fsSL https://raw.githubusercontent.com/Emerah/Vexelion-Skills/main/initialize-workspace.sh"
              " | bash")
AGAIN = "run /setup-vexelion-workspace again"
EMPTY = hashlib.sha256(b"").hexdigest()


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
    def __init__(self, step, **evidence):
        super().__init__()
        self.evidence = {"step": step, **evidence}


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


# Files. Writes replace the whole file at once, except through hard links, so an interruption can't truncate it.

def checksum(text):
    return hashlib.sha256(text.encode()).hexdigest()


def digest(path):
    """Identify what is at a path without following a link there. None means nothing."""
    path = Path(path)
    if path.is_symlink():
        return f"link:{os.readlink(path)}"
    if not path.exists():
        return None
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else "other"


def read(path):
    try:
        return Path(path).read_bytes().decode()
    except UnicodeDecodeError:
        raise Stop(f"{safe(path)} is not UTF-8 text.", f"Convert it to UTF-8, then {AGAIN}.")


def target(name):
    """Follow links and return the workspace path that holds the content. Stop when it is unsafe."""
    root, path = Path.cwd().resolve(), Path(name)
    real = Path(os.path.realpath(path))
    fix = f"Repair or remove it, then {AGAIN}."
    if root not in real.parents or ".git" in str(real.relative_to(root)).lower().split(os.sep):
        raise Stop(f"{name} points outside the workspace.", fix)
    if path.is_symlink() and not path.exists():
        raise Stop(f"{name} is a broken link.", fix)
    if path.exists() and not path.is_file():
        raise Stop(f"{name} is not a regular file.", fix)
    parent = real.parent
    while not os.path.lexists(parent):
        parent = parent.parent
    if not parent.is_dir():
        raise Stop(f"{name} can't be created because {safe(parent.relative_to(root))} is not a directory.", fix)
    return str(real.relative_to(root))


def scratch(path):
    """Name a new file beside a path, so that no existing file is ever reused."""
    return Path(path).with_name(f".vexelion-setup.{uuid.uuid4().hex}.tmp")


def replace(path, before, temporary, create):
    """Put new content at a path if it still holds what was reviewed."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        create(temporary)
        if digest(path) != before:
            raise Stop(f"{safe(path)} changed during setup.", f"Review the file, then {AGAIN}.")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def write(path, before, text, temporary):
    def create(temporary):
        with temporary.open("xb") as file:
            file.write(text.encode())
        if Path(path).exists():
            shutil.copymode(path, temporary)

    if before and Path(path).stat().st_nlink > 1:  # Replacing the file would split a hard link.
        if digest(path) != before:
            raise Stop(f"{safe(path)} changed during setup.", f"Review the file, then {AGAIN}.")
        Path(path).write_bytes(text.encode())
    else:
        replace(path, before, temporary, create)


# Markdown. Seeds are compared with the templates by section.

def template(name):
    return (SKILL / "templates" / name).read_text(encoding="utf-8")


def sections(text, level=2):
    """Return (title, start, end) for each section at the level, ignoring fenced code."""
    found, position, fence = [], 0, None
    for line in text.splitlines(keepends=True):
        marker = re.match(r" {0,3}(`{3,}|~{3,})", line)
        if marker and (not fence or marker[1].startswith(fence)):
            fence = None if fence else marker[1]
        heading = None if fence or marker else re.match(r"(#{1,6})[ \t]+(.*?)[ \t#]*\r?\n?$", line)
        if heading and len(heading[1]) <= level:
            if found and found[-1][2] is None:
                found[-1][2] = position
            if len(heading[1]) == level:
                found.append([heading[2], position, None])
        position += len(line)
    if found and found[-1][2] is None:
        found[-1][2] = len(text)
    return [tuple(entry) for entry in found]


def section(text, title):
    return next((entry for entry in sections(text) if entry[0] == title), None)


def insert(text, position, chunk):
    """Insert a block with blank lines around it, keeping every existing byte."""
    before, after = text[:position], text[position:]
    gap = "" if not before or before.endswith("\n\n") else "\n" if before.endswith("\n") else "\n\n"
    return before + gap + chunk.strip("\n") + "\n" + ("\n" if after.strip() else "") + after


def lines_as(text, edit):
    """Edit text with plain newlines and restore CRLF where the whole file uses it."""
    crlf = "\r\n" in text and not re.search(r"(?<!\r)\n", text)
    result = edit(text.replace("\r\n", "\n") if crlf else text)
    return result.replace("\n", "\r\n") if crlf else result


def cut_off(text):
    """Return where a truncated guide seed at the end of the text starts, and its missing rest."""
    seed = template("AGENTS.md")
    for _, start, _ in sections(seed):
        for end in range(len(seed) - 1, start + 3, -1):
            if text.endswith(seed[start:end]) and text[:len(text) - (end - start)][-1:] in ("", "\n"):
                limit = next(stop for _, _, stop in sections(seed) if end < stop)
                rest = seed[end:limit].rstrip("\n")
                return (len(text) - (end - start), rest + "\n") if rest else None
    return None


def generated_spans(text, blocks=()):
    """Return the parts of a guide that setup wrote. Blocks are digests of the Agent skills sections it added."""
    seed = template("AGENTS.md")
    seeds = {title: seed[start:end].strip() for title, start, end in sections(seed)}
    cut = cut_off(text)
    limit = cut[0] if cut else len(text)
    spans = [(start, end) for title, start, end in sections(text[:limit])
             if text[start:end].strip() == seeds.get(title)
             or title == "Agent skills" and checksum(text[start:end].strip()) in blocks]
    return spans + ([(limit, len(text))] if cut else [])


def generated(name, text, blocks=()):
    """Tell whether a Living document holds nothing the user wrote."""
    text = text.replace("\r\n", "\n")
    if name in HEADERS:
        return template(name).startswith(text) or text.strip() == template(name).strip()
    position, rest = 0, ""
    for start, end in sorted(generated_spans(text, blocks)):
        rest += text[position:start]
        position = end
    return not (rest + text[position:]).strip()


def seed_guide(text):
    """Return the guide with every seed section, and the Markdown that was added."""
    seed, added = template("AGENTS.md"), []
    cut = cut_off(text)
    if cut:
        text += cut[1]
        added.append(cut[1])
    order = [title for title, _, _ in sections(seed)]
    for index, (title, start, end) in enumerate(sections(seed)):
        if section(text, title):
            continue
        block = section(text, "Agent skills")
        earliest = block[2] if block else 0
        previous = [found[2] for found in (section(text, name) for name in order[:index]) if found]
        following = [found[1] for found in (section(text, name) for name in order[index + 1:]) if found]
        if previous and max(previous) >= earliest:
            position = max(previous)
        else:
            position = block[2] if block else min(following, default=len(text))
        text = insert(text, position, seed[start:end])
        added.append(seed[start:end].strip("\n") + "\n")
    return text, "\n".join(added)


def seed_header(name, text):
    """Return the document with its header, or None when it already has one."""
    header = template(name)
    if not text.strip() or header.startswith(text):
        return header
    if header.strip() in text or re.search(ESTABLISHED[name], text):
        return None
    return header + "\n" + text


def add_block(text, block, missing):
    """Point a guide at the configuration documents it doesn't mention yet."""
    current = section(text, "Agent skills")
    if not current:
        starts = [start for start, _ in generated_spans(text)]
        return insert(text, min(starts, default=len(text)), block), block.strip("\n") + "\n"
    added = []
    for title, start, end in sections(block, 3):
        documents = [path for path in missing if path in block[start:end]]
        if not documents:
            continue
        current = section(text, "Agent skills")
        body = text[current[1]:current[2]]
        existing = next((part for part in sections(body, 3) if part[0] == title), None)
        chunk = " ".join(f"See `{path}`." for path in documents) if existing else block[start:end]
        text = insert(text, current[1] + (existing[2] if existing else len(body)), chunk)
        added.append((f"### {title}\n\n[...]\n\n" if existing else "") + chunk.strip("\n") + "\n")
    return text, "\n".join(added)


# Workflow.

class Setup:
    def __init__(self, options):
        self.options = options
        self.record = None
        self.phase = 0
        self.name = None
        self.known_labels = None
        self.notes = []
        self.proposal = {}

    # The record keeps answers, reviewed proposals and written content until setup finishes.

    def load(self):
        self.file = git_path("vexelion-setup.json")
        try:
            self.record = json.loads(self.file.read_text())
        except FileNotFoundError:
            self.record = {"done": [], "declined": {}, "written": {}}
        self.phase = self.record.get("phase", 0)
        self.blocks = self.record.setdefault("blocks", [])

    def enter(self, phase):
        """Record how far setup got, so a stop on a later run reports only what is left."""
        if phase > self.phase:
            self.phase = self.record["phase"] = phase
            self.save()

    def save(self):
        temporary = self.file.with_suffix(".tmp")
        try:
            temporary.write_text(json.dumps(self.record))
            temporary.replace(self.file)
        except OSError:
            raise Stop("The Git directory is not writable, so progress can't be recorded.",
                       f"Allow writes to .git, then {AGAIN}.")

    def progress(self):
        done = self.record["done"] if self.record else []
        if not done:
            return {}
        plan = self.record.get("approved") or {"operations": []}
        waiting = [entry["path"] for entry in plan["operations"] if entry["description"] not in done]
        return {"done": done, "remaining": PHASES[self.phase:], "unapplied": listing(waiting, 50)}

    def finish(self, description):
        if description not in self.record["done"]:
            self.record["done"].append(description)

    def expect(self, path, *digests):
        """Note content before writing it, so a rerun recognizes it as setup output."""
        known = self.record["written"].setdefault(path, [])
        known += [value for value in digests if value not in known]

    # Preconditions

    def check_prerequisites(self):
        tools = [("git", "https://git-scm.com"), ("bash", "https://www.gnu.org/software/bash/")]
        if not self.options.local:
            tools.append(("gh", "https://cli.github.com"))
        for command, link in tools:
            if not shutil.which(command):
                raise Stop(f"{command} is not installed.", f"Install it from {link}, then {AGAIN}.")
        bundled = [PREPARE] + [SKILL / "templates" / name for name in ("AGENTS.md", *HEADERS, "MIT.txt")]
        absent = [str(path.relative_to(SKILL)) for path in bundled if not path.is_file()]
        if absent:
            raise Stop(f"The skill is missing {', '.join(absent)}.",
                       "Reinstall setup-vexelion-workspace as the README describes.")

    def check_workspace(self):
        root = attempt("git", "rev-parse", "--show-toplevel")
        if root.returncode and "not a git repository" not in root.stderr:
            raise Stop("Git can't use this directory: " + safe(root.stderr.strip())[-300:],
                       f"Resolve the reported problem, then {AGAIN}.")
        if root.returncode == 0 and Path(root.stdout.rstrip("\n")).resolve() != Path.cwd().resolve():
            raise Stop("The current directory is not the Git root.",
                       f"Run /setup-vexelion-workspace from {safe(root.stdout.strip())}.")
        try:
            self.skills = json.loads(Path("skills-lock.json").read_text())["skills"]
            complete = {"setup-matt-pocock-skills", "setup-vexelion-workspace"} <= set(self.skills)
        except (OSError, ValueError, KeyError, TypeError):
            complete = False
        if root.returncode or not complete:
            raise Stop("Workspace initialization is incomplete.", INITIALIZE)

    def check_state(self):
        """Validate everything setup may write to, before the first write."""
        if "temporary" in self.record:  # An interrupted write left it.
            Path(self.record.pop("temporary")).unlink(missing_ok=True)
            self.save()
        for name in (*GUIDES, *HEADERS, *CONFIGURATION):
            path = target(name)
            if Path(path).is_file():
                read(path)
        approved = (self.record.get("approved") or {"operations": []})["operations"]
        if os.path.lexists(LICENSE_DRAFT) and not any(
                entry["kind"] == "license" and entry["after"] == digest(LICENSE_DRAFT) for entry in approved):
            raise Stop(f"A leftover {LICENSE_DRAFT} needs review.", f"Move or delete it, then {AGAIN}.")
        if self.options.local:
            return
        login = attempt("gh", "api", "user", "--jq", ".login")
        if login.returncode:
            raise Stop("GitHub login check failed: " + safe(login.stderr.strip())[-300:],
                       "Check your connection and run `gh auth login --hostname github.com --scopes repo`.")
        self.branch = git("branch", "--show-current")
        if not self.branch:
            raise Stop("HEAD is detached.", f"Switch to a branch, then {AGAIN}.")
        unfinished = [name for name in UNFINISHED if git_path(name).exists()]
        if unfinished:
            raise Stop(f"An unfinished Git operation is in progress ({', '.join(unfinished)}).",
                       f"Finish or abort it, then {AGAIN}.")
        self.origin = "origin" in git("remote").split("\n")
        if self.origin:
            self.check_remote()
            self.check_edits()

    def check_remote(self):
        urls = git("remote", "get-url", "--all", "origin").splitlines()
        match = len(urls) == 1 and re.fullmatch(
            r"(?:https://(?:[^/@]+@)?github\.com(?::443)?/|(?:[^/@]+@)?github\.com:/?"
            r"|ssh://(?:[^/@]+@)?(?:github\.com(?::22)?|ssh\.github\.com:443)/)"
            r"([\w.-]+/[\w.-]+?)(?:\.git)?/?", urls[0], re.I)
        if not match:
            raise Stop("origin does not point to one GitHub repository.",
                       f"Correct it with `git remote set-url origin <url>`, then {AGAIN}.")
        result = attempt("gh", "api", f"repos/{match[1]}")
        if result.returncode:
            if "HTTP 404" not in result.stderr:
                raise Failure("GitHub repository check failed: " + safe(result.stderr.strip())[-300:])
            raise Stop(f"{match[1]} is not reachable on GitHub.", "Check origin and your access to the repository.")
        details = json.loads(result.stdout)
        self.name = details["full_name"]
        if details.get("permissions", {}).get("push") is False:
            raise Stop(f"You can't push to {self.name}.", "Ask its owner for write access, or change origin.")
        if attempt("git", "rev-parse", "-q", "--verify", "HEAD^{commit}").returncode:
            raise Stop("The branch has no local commit, although origin is set.",
                       f"Commit the project's files, then {AGAIN}.")
        tip = self.remote_tip()
        if tip and attempt("git", "merge-base", "--is-ancestor", tip, "HEAD").returncode:
            raise Stop(f"{self.branch} on GitHub has commits this branch lacks.",
                       f"Stash any uncommitted changes, run /to-github to sync, reapply them, then {AGAIN}.")

    def remote_tip(self):
        ref = f"refs/heads/{self.branch}"
        return next((line.split("\t")[0] for line in git("ls-remote", "--heads", "origin", ref).splitlines()
                     if line.split("\t")[1] == ref), None)

    # Edits. Everything uncommitted is transferred at the end, so it must all come from setup.

    def check_edits(self):
        """Return the uncommitted setup output. Stop when anything else is uncommitted."""
        changes = {}
        for field in run("git", "status", "--porcelain", "-z", "--untracked-files=all", "--no-renames",
                         "--ignore-submodules=none").split("\0"):
            if field:
                changes[field[3:]] = field[:2]
        foreign = [path for path, code in changes.items()
                   if "U" in code or (code[0] not in " ?" and code[1] != " ")
                   or not self.wrote(path, code == "??")]
        if foreign:
            raise Stop("Uncommitted edits unrelated to setup would mix with its output.",
                       f"Commit or stash the listed paths, then {AGAIN}.", paths=listing(foreign, len(foreign)))
        return list(changes)

    def wrote(self, path, untracked):
        current, parts = digest(path), Path(path).parts
        if current in self.record["written"].get(path, []) or path == "skills-lock.json":
            return True
        if parts[:2] in ((".agents", "skills"), (".claude", "skills")):
            return untracked and len(parts) > 2 and parts[2] in self.skills
        if untracked and path in ("README.md", ".gitignore"):
            return current == checksum(f"# {Path.cwd().name}\n" if path == "README.md" else ".DS_Store\n")
        if untracked and path in GUIDES and current in (f"link:{name}" for name in GUIDES):
            return True
        if untracked and path in CONFIGURATION and (MATT / CONFIGURATION[path]).is_file():
            return current == digest(MATT / CONFIGURATION[path])
        name = next((name for name in (*GUIDES, *HEADERS) if target(name) == path), None)
        if not name or not Path(path).is_file():
            return False
        # Without a record, only seeds are recognizable. A changed Agent skills block may be an edit.
        committed = attempt("git", "show", f"HEAD:{path}")
        return generated(name, read(path)) and (
            untracked or committed.returncode == 0 and generated(name, committed.stdout))

    # Plans. An operation records the content it replaces, so a rerun knows if it is done or out of date.

    def standing(self, operation):
        kind, path = operation["kind"], operation["path"]
        if kind == "label":
            if operation["repository"] != self.name:
                return "stale"
            return "done" if path.lower() in self.labels() else "pending"
        current = digest(path)
        if kind == "license":
            return self.license_standing(operation)
        if kind == "rename":
            source = digest(operation["source"])
            if current == operation["after"] and source is None:
                return "done"
            return "pending" if current is None and source == operation["after"] else "stale"
        if current == operation["after"]:
            return "done"
        kept = kind != "cleanup" or digest("LICENSE") == operation["kept"]
        safe_path = kind != "write" or target(path) == path
        return "pending" if current == operation["before"] and kept and safe_path else "stale"

    def license_standing(self, operation):
        license_file, legacy, draft = map(digest, ("LICENSE", "LICENSE.md", LICENSE_DRAFT))
        placeholder, after = operation["placeholder"], operation["after"]
        waiting = legacy == (EMPTY if placeholder == "LICENSE.md" else None)
        if license_file == after and draft is None:
            return "done" if legacy is None else "pending" if waiting else "stale"
        others = self.license_terms(without=("LICENSE", "LICENSE.md"))
        before = EMPTY if placeholder == "LICENSE" else None
        return "pending" if license_file == before and waiting and draft in (None, after) and not others else "stale"

    def apply(self, operation):
        kind, path = operation["kind"], operation["path"]
        if kind == "label":
            result = attempt("gh", "label", "create", path, "--repo", self.name)
            self.known_labels = None
            if result.returncode and self.standing(operation) != "done":
                raise Failure(f"Creating label {safe(path)} failed: " + safe(result.stderr.strip())[-300:])
        else:
            self.expect(path, operation["after"])
            if kind == "rename":
                self.expect(operation["source"], None)
            if kind == "license":
                self.expect("LICENSE.md", None)
                self.expect(LICENSE_DRAFT, operation["after"])
            if operation.get("block"):
                self.blocks.append(operation["block"])
            temporary = scratch(path)
            self.record["temporary"] = str(temporary)
            self.save()
        if kind == "write":
            write(path, operation["before"], operation["text"], temporary)
        elif kind == "link":
            replace(path, operation["before"], temporary, lambda link: link.symlink_to(operation["target"]))
        elif kind == "rename":
            os.rename(operation["source"], path)
        elif kind == "cleanup":
            run("bash", str(PREPARE), "cleanup-license")
        elif kind == "license":
            if digest("LICENSE") == operation["after"]:
                run("bash", str(PREPARE), "cleanup-license")
            else:
                if digest(LICENSE_DRAFT) is None:
                    write(LICENSE_DRAFT, None, operation["text"], temporary)
                run("bash", str(PREPARE), "license", *filter(None, [operation["placeholder"]]))
        if self.standing(operation) != "done":
            raise Failure(f"{safe(path)} does not match the approved change after writing.")

    def carry_out(self):
        """Apply the approved operations that are still outstanding, after checking all of them."""
        plan = self.record.get("approved")
        if not plan or self.options.local and any(entry["kind"] == "label" for entry in plan["operations"]):
            return
        standings = [self.standing(operation) for operation in plan["operations"]]
        if "stale" in standings:
            del self.record["approved"]
            self.save()
            stale = [entry["path"] for entry, standing in zip(plan["operations"], standings) if standing == "stale"]
            raise Stop("Some content changed after it was reviewed.",
                       f"Check the listed items, then {AGAIN} to review a new proposal.", changed=listing(stale, 50))
        for operation, standing in zip(plan["operations"], standings):
            if standing == "pending":
                self.apply(operation)
            self.record.pop("temporary", None)
            self.finish(operation["description"])
            self.save()
        self.record["applied"] = self.record.pop("approved")["state"]
        self.save()

    def propose(self, step, choices, **evidence):
        """Return the change for review. Each choice is a subject with its operations."""
        state = checksum(json.dumps([step, self.name, choices]))[:16]
        self.record["proposed"] = {"state": state, "step": step, "choices": choices}
        self.save()
        raise Decision(step, state=state, **evidence, notes=self.notes)

    def answer(self):
        """Turn the user's reply into approved operations and recorded refusals."""
        state, proposed = self.options.state, self.record.get("proposed")
        if not proposed or proposed["state"] != state:
            # The same content can be proposed again, so an open proposal comes before an applied one.
            if state in (self.record.get("applied"), (self.record.get("approved") or {}).get("state")):
                return
            raise Stop("That state is not the last reviewed proposal.", f"Review it again: {AGAIN}.")
        step, choices, reply = proposed["step"], proposed["choices"], self.options.accept
        if reply in ("all", "none"):
            chosen = set(range(1, len(choices) + 1)) if reply == "all" else set()
        else:
            chosen = {int(number) for number in reply.split(",")}
        if not chosen <= set(range(1, len(choices) + 1)) or reply == "all" and not choices:
            raise Stop("The reply selects something the proposal doesn't contain.",
                       "Use the numbers of the listed items, `all` or `none`.")
        if step == "choose-license" and chosen:
            raise Stop("No license was chosen.", "Pass the choice with `--proposal`, or `--accept none` to skip.")
        if step == "configure" and not chosen:
            raise Stop("The configuration was declined, so setup can't continue.",
                       f"To review it again, {AGAIN}.")
        for number, choice in enumerate(choices or [{"subject": step, "operations": []}], 1):
            if number not in chosen:
                self.record["declined"][choice["subject"]] = choice.get("text", True)
        operations = [operation for number, choice in enumerate(choices, 1) if number in chosen
                      for operation in choice["operations"]]
        del self.record["proposed"]
        if operations:
            self.record["approved"] = {"state": state, "operations": operations}
        else:
            self.record["applied"] = state
        self.save()

    # Files

    def guides(self):
        """Return each distinct instruction file once."""
        found = []
        for name in GUIDES:
            if Path(name).exists() and not any(os.path.samefile(name, other) for other in found):
                found.append(target(name))
        return found

    def merge(self):
        agents, claude = map(Path, GUIDES)
        if (len(self.guides()) < 2 or agents.is_symlink() or claude.is_symlink()
                or "instruction merge" in self.record["declined"]):
            return
        first, second = read(agents), read(claude)

        def holds(text, part):
            whole = f"\n{text}\n"
            return (not part.strip() or f"\n{part.rstrip(chr(10))}\n" in whole
                    or generated("AGENTS.md", part, self.blocks) and text.startswith(part))

        if not (first + second).strip():
            merged = template("AGENTS.md")
        elif holds(first, second) or holds(second, first):  # Also a merge that stopped halfway.
            merged = first if holds(first, second) else second
        elif cut_off(first) and not cut_off(second):  # Keep an incomplete seed last, where it can be completed.
            merged = insert(second, len(second), first)
        else:
            merged = insert(first, len(first), second)
        if secret_kinds(merged.encode()):
            raise Stop("AGENTS.md or CLAUDE.md contains a possible credential.",
                       f"Remove it, rotate the credential, then {AGAIN}.")
        operations = [
            {"kind": "write", "path": "AGENTS.md", "before": digest(agents), "after": checksum(merged),
             "text": merged, "description": "Merged both instruction files into AGENTS.md"},
            {"kind": "link", "path": "CLAUDE.md", "before": digest(claude), "after": "link:AGENTS.md",
             "target": "AGENTS.md", "description": "Linked CLAUDE.md to AGENTS.md"}]
        self.propose("merge", [{"subject": "instruction merge", "operations": operations}], text=merged)

    def prepare(self):
        names = (*GUIDES, "README.md", ".gitignore", *HEADERS)
        before = {name: digest(name) for name in names}
        contents = {path: digest(path) for path in map(target, (*GUIDES, *HEADERS))}
        try:
            run("bash", str(PREPARE))
        finally:  # Account for what was written even when a later part failed.
            for name in names:
                if digest(name) != before[name]:
                    self.expect(name, digest(name))
                    self.finish(f"Linked {name} to {os.readlink(name)}" if Path(name).is_symlink()
                                else f"{'Created' if before[name] is None else 'Filled'} {name}")
            for path, content in contents.items():
                if digest(path) != content:
                    self.expect(path, digest(path))
            self.save()
        blank = [name for name in (*GUIDES, *HEADERS) if Path(name).exists() and not Path(name).stat().st_size]
        if blank or not all(Path(name).is_file() for name in GUIDES):
            raise Failure("Some project guidance is still empty after preparation: " + ", ".join(blank or GUIDES))

    # License

    @staticmethod
    def license_files():
        return sorted(path.name for path in Path().iterdir() if LICENSE_FILE.match(path.name)
                      and (not path.is_dir() or path.name.lower() in ("license", "licenses")))

    def license_terms(self, without=()):
        """Return the files that already state license terms."""
        found = [name for name in self.license_files() if name not in without and digest(name) != EMPTY]
        for pattern, terms in LICENSE_TERMS.items():
            for path in sorted(Path().glob(pattern)):
                if path.is_file() and re.search(terms, path.read_text(encoding="utf-8", errors="replace")):
                    found.append(path.name)
        return found

    def license(self):
        terms, declined = self.license_terms(), self.record["declined"]
        empty = [name for name in self.license_files() if digest(name) == EMPTY]
        if ("LICENSE" in terms and "LICENSE.md" in empty and not Path("LICENSE").is_symlink()
                and Path("LICENSE").is_file() and Path("LICENSE").read_bytes().strip()):
            if "empty LICENSE.md" not in declined:
                operation = {"kind": "cleanup", "path": "LICENSE.md", "before": EMPTY, "after": None,
                             "kept": digest("LICENSE"), "description": "Removed the empty LICENSE.md"}
                self.propose("cleanup-license", [{"subject": "empty LICENSE.md", "operations": [operation]}],
                             remove="LICENSE.md")
            return
        if terms and "license" in self.proposal:
            raise Stop("The project already states license terms.", "Review the listed files. Setup never replaces "
                       "existing terms.", paths=listing(terms, 10))
        if terms or "license" in declined and "license" not in self.proposal:
            return
        declined.pop("license", None)
        if len(empty) > 1 or not set(empty) <= {"LICENSE", "LICENSE.md"}:
            self.notes.append(f"No license was offered because of empty files: {', '.join(listing(empty, 10))}.")
            return
        placeholder = empty[0] if empty else None
        choice = self.proposal.get("license")
        if choice is None:
            mentions = [path.name for path in sorted(Path().glob("README*")) if path.is_file()
                        and re.search(r"(?im)^#+\s*licen[sc]e", path.read_text(encoding="utf-8", errors="replace"))]
            self.propose("choose-license", [{"subject": "license", "operations": []}],
                         placeholder=placeholder, mentions=mentions)
        text = self.license_text(choice)
        operation = {"kind": "license", "path": "LICENSE", "placeholder": placeholder, "after": checksum(text),
                     "text": text, "description": "Created LICENSE"
                     + (f" and replaced the empty {placeholder}" if placeholder else "")}
        self.propose("license", [{"subject": "license", "operations": [operation]}],
                     placeholder=placeholder, text=None if choice.get("text") else text)

    def license_text(self, choice):
        if not isinstance(choice, dict) or not all(isinstance(value, (str, int)) for value in choice.values()):
            raise Stop("The license proposal is not valid.", "Pass `text`, or `id` with the details it needs.")
        text = choice.get("text")
        if text:
            if not str(text).strip():
                raise Stop("The license text is empty.", "Pass the complete official text.")
            return str(text).rstrip("\n") + "\n"
        name = str(choice.get("id", ""))
        if name.upper() == "MIT":
            text = template("MIT.txt").replace("<year> <holder>", "[year] [fullname]")
        else:
            result = None
            if re.fullmatch(r"[\w.-]+", name) and not self.options.local:
                result = attempt("gh", "api", f"licenses/{name.lower()}", "--jq", ".body")
                if result.returncode and "HTTP 404" not in result.stderr:
                    raise Failure("Getting the license text failed: " + safe(result.stderr.strip())[-300:])
            if not result or result.returncode or not result.stdout.strip():
                raise Decision("choose-license", missing=["text"])
            text = result.stdout.strip("\n") + "\n"
        missing = [field for field, mark in FIELDS.items() if mark in text and not str(choice.get(field, "")).strip()]
        if missing:
            raise Decision("choose-license", missing=missing)
        # One pass, so a value that looks like a mark stays as given.
        marks = {mark: str(choice.get(field, "")).strip() for field, mark in FIELDS.items()}
        return re.sub("|".join(map(re.escape, marks)), lambda match: marks[match[0]], text)

    # Configuration

    def labels(self):
        if self.known_labels is None:
            names = run("gh", "api", "--paginate", f"repos/{self.name}/labels?per_page=100", "--jq", ".[].name")
            self.known_labels = {name.lower() for name in names.splitlines()}
        return self.known_labels

    def required_labels(self, vocabulary):
        """Return the labels the vocabulary maps the triage roles to."""
        mapped = dict(re.findall(r"(?m)^\|\s*`([^`|]+)`\s*\|\s*`([^`|]+)`", vocabulary))
        if not set(ROLES) & set(mapped):
            self.notes.append(f"Labels were not checked because {TRIAGE} has no readable label table.")
        return [mapped[role] for role in ROLES if role in mapped]

    def configure(self):
        documents = [path for path in CONFIGURATION
                     if path != TRIAGE or Path(".agents/skills/triage/SKILL.md").is_file()]
        absent = [path for path in documents if not Path(path).exists() or not read(path).strip()]
        pointers = {}
        for guide in self.guides():
            text = read(guide)
            block = section(text, "Agent skills")
            missing = [path for path in documents if not block or path not in text[block[1]:block[2]]]
            if missing:
                pointers[guide] = missing
        proposal = self.proposal.get("configuration")
        drafts = self.drafts(proposal, absent) if proposal is not None else {}
        labels = []
        if TRIAGE in documents:
            if TRIAGE in drafts:
                labels = self.required_labels(drafts[TRIAGE][0])
            else:
                labels = list(ROLES) if TRIAGE in absent else self.required_labels(read(TRIAGE))
            labels = [label for label in labels if label.lower() not in self.labels()]
        if not (absent or pointers or labels):
            return
        legacy = [name for name, new in RENAMES.items() if Path(name).is_file() and not os.path.lexists(new)]
        if proposal is None:
            raise Decision("configure", repository=self.name, legacy=legacy, notes=self.notes,
                           missing={key: value for key, value in (
                               ("documents", absent), ("pointers", pointers), ("labels", labels)) if value})
        block = proposal.get("block") or ""
        needed = {path for missing in pointers.values() for path in missing}
        if pointers and ([title for title, _, _ in sections(block)] != ["Agent skills"]
                         or not block.startswith("## ")
                         or not needed <= {path for path in CONFIGURATION for _, start, end in sections(block, 3)
                                           if path in block[start:end]}):
            raise Stop("The proposed block is not a complete `## Agent skills` section.",
                       "Use the block from Matt's setup skill, with a `###` part for each document: "
                       + ", ".join(sorted(needed)) + ".")
        renames = proposal.get("renames") or []
        if not set(renames) <= set(legacy):
            raise Stop("The proposal renames a file that isn't a legacy glossary.", "Use the names in `legacy`.")
        operations, additions = [], {}
        for path, (text, _) in drafts.items():
            real = target(path)
            operations.append({"kind": "write", "path": real, "before": digest(real), "after": checksum(text),
                               "text": text, "description": f"Created {path}"})
        for name in renames:
            operations.append({"kind": "rename", "path": RENAMES[name], "source": name, "after": digest(name),
                               "description": f"Renamed {name} to {RENAMES[name]}"})
        for guide, missing in pointers.items():
            added = []

            def edit(text):
                result, addition = add_block(text, block, missing)
                added.append(addition)
                return result

            current = read(guide)
            text = lines_as(current, edit)
            # Only a section that came whole from this proposal counts as setup output later.
            whole = None if section(current, "Agent skills") else checksum(block.replace("\r\n", "\n").strip())
            operations.append({"kind": "write", "path": guide, "before": digest(guide), "after": checksum(text),
                               "text": text, "block": whole, "description": f"Configured the skills in {guide}"})
            additions.setdefault(added[0], []).append(guide)
        operations += [{"kind": "label", "path": label, "repository": self.name,
                        "description": f"Created label {label}"} for label in labels]
        self.propose("configure", [{"subject": "configuration", "operations": operations}],
                     repository=self.name, labels=labels, renames={name: RENAMES[name] for name in renames},
                     additions=[{"paths": paths, "text": text} for text, paths in additions.items()],
                     documents=[{"path": path, "draft": source} if source else {"path": path, "text": text}
                                for path, (text, source) in drafts.items()])

    @staticmethod
    def drafts(proposal, absent):
        """Return {path: (text, source file)} for the missing documents."""
        given = proposal.get("documents") or {} if isinstance(proposal, dict) else None
        if not isinstance(given, dict) or set(given) != set(absent):
            raise Stop("The proposal doesn't match the missing documents.",
                       "Give a draft for exactly these: " + (", ".join(absent) or "none") + ".")
        drafts = {}
        for path, draft in given.items():
            source = isinstance(draft, dict) and draft.get("template")
            if source:
                file = MATT / Path(str(source)).name
                if not file.is_file():
                    raise Stop(f"Matt's setup skill has no template {safe(source)}.",
                               "Use a template beside its SKILL.md, or reinstall that skill.")
                drafts[path] = read(file), str(file)
            else:
                drafts[path] = str(draft.get("text") or "") if isinstance(draft, dict) else "", None
            if not drafts[path][0].strip():
                raise Stop(f"The draft for {path} is empty.", "Give its `template` or `text`.")
        return drafts

    # Seeds

    def seeds(self):
        """Return (path, text, new text, Markdown added, has user content) for each incomplete document."""
        found, seen = [], set()
        for name in (*self.guides(), *HEADERS):
            path = target(name)
            if path in seen:
                continue
            seen.add(path)
            current = read(path) if Path(path).exists() else ""
            if name in HEADERS:
                text = lines_as(current, lambda value: seed_header(name, value) or value)
                added = template(name)
            else:
                addition = []

                def edit(value):
                    result, markdown = seed_guide(value)
                    addition.append(markdown)
                    return result

                text = lines_as(current, edit)
                added = addition[0]
            if text != current:
                found.append((path, current, text, added,
                              bool(current.strip()) and not generated(name, current, self.blocks)))
        return found

    def seed(self):
        def operation(path, text, description):
            return {"kind": "write", "path": path, "before": digest(path), "after": checksum(text),
                    "text": text, "description": description}

        automatic = [operation(path, text, f"{'Completed' if current else 'Created'} {path}")
                     for path, current, text, _, personal in self.seeds() if not personal]
        if automatic:
            self.record["approved"] = {"state": "seeds", "operations": automatic}
            self.save()
            self.carry_out()
        items, shown = [], []
        for path, current, text, added, personal in self.seeds():
            if not personal:
                raise Failure(f"{safe(path)} is still incomplete after seeding.")
            if self.record["declined"].get(path) == added:
                continue
            items.append({"subject": path, "text": added, "operations": [
                operation(path, text, f"Added the approved guidance to {path}")]})
            shown.append({"number": len(items), "path": path, "text": added,
                          "placement": "start" if text.endswith(current) else "end" if text.startswith(current)
                          else "in template order",
                          "own_title": bool(sections(current, 1)) and path in HEADERS})
        if items:
            self.propose("seed", items, items=shown)

    # Result

    def project_files(self):
        known = {*GUIDES, *HEADERS, *self.guides(), *RENAMES.values(), "skills-lock.json"}
        files = [path for path in run("git", "ls-files", "-co", "--exclude-standard", "-z").split("\0")
                 if path and path not in known and not path.startswith((".", "docs/"))
                 and not re.match(r"README|CONTRIBUTING|CHANGELOG", path, re.I) and not LICENSE_FILE.match(path)]
        return {"count": len(files), "sample": listing(files[:5], 5)} if files else None

    def execute(self):
        self.check_prerequisites()
        self.check_workspace()
        self.load()
        if self.options.proposal:
            text = sys.stdin.read() if self.options.proposal == "-" else Path(self.options.proposal).read_text()
            try:
                self.proposal = json.loads(text)
            except ValueError:
                self.proposal = None
            if not isinstance(self.proposal, dict) or not set(self.proposal) <= {"license", "configuration"}:
                raise Stop("The proposal is not valid.", "Pass a JSON object with `license` or `configuration`.")
        self.check_state()
        if self.options.state:
            self.answer()
        self.carry_out()
        self.merge()
        self.prepare()
        self.enter(1)
        self.license()
        result = {}
        if not self.options.local:
            self.enter(2)
            if not self.origin:
                raise Decision("publish", notes=self.notes)
            self.enter(3)
            self.configure()
        self.enter(4)
        self.seed()
        if not self.options.local:
            self.enter(5)
            paths, head = self.check_edits(), git("rev-parse", "HEAD")
            result = {"repository": self.name, "branch": self.branch,
                      "url": f"https://github.com/{self.name}/tree/{quote(self.branch)}"}
            if paths or self.remote_tip() != head:
                raise Decision("sync", **result, paths=listing(paths, 100), notes=self.notes)
            result["head"] = head
            tracked = set(run("git", "ls-files", "-z").split("\0"))
            ignored = [path for path in dict.fromkeys((*map(target, (*GUIDES, *HEADERS, *CONFIGURATION)),
                                                       *GUIDES, *self.record["written"]))
                       if os.path.lexists(path) and path not in tracked]
            if ignored:
                self.notes.append("Git ignores these files, so they were not published: "
                                  + ", ".join(listing(ignored, 20)))
        result.update(done=self.record["done"], skipped=list(self.record["declined"]),
                      license_terms=self.license_terms(), project_files=self.project_files(), notes=self.notes)
        if self.options.local:  # A later full run still has to recognize this output.
            self.record = {"done": [], "declined": {}, "written": self.record["written"], "blocks": self.blocks}
            self.save()
        else:
            self.file.unlink(missing_ok=True)
        return result


def report(status, code, **fields):
    # An empty field carries no evidence.
    print(json.dumps({"status": status, **{key: value for key, value in fields.items() if value}},
                     ensure_ascii=False))
    return code


def interrupt(*_):
    raise KeyboardInterrupt


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    parser.add_argument("--local", action="store_true", help="skip publication, configuration and sync")
    parser.add_argument("--state", help="the state of the proposal the user answered")
    parser.add_argument("--accept", help="the user's answer: all, none or item numbers such as 1,3")
    parser.add_argument("--proposal", help="JSON file with a license or configuration, or - for standard input")
    options = parser.parse_args()
    if bool(options.state) != bool(options.accept):
        parser.error("--state and --accept go together")
    if options.accept and not re.fullmatch(r"all|none|\d+(?:,\d+)*", options.accept):
        parser.error("--accept takes all, none or numbers such as 1,3")
    if options.state and options.proposal:
        parser.error("--proposal and --state can't be combined")
    sys.stdout.reconfigure(encoding="utf-8")
    signal.signal(signal.SIGTERM, interrupt)
    setup = Setup(options)
    try:
        return report("ok", 0, **setup.execute())
    except Decision as decision:
        return report("decision", 0, **decision.evidence)
    except Stop as stop:
        return report("stop", 3, problem=stop.problem, fix=stop.fix, **stop.evidence, **setup.progress())
    except KeyboardInterrupt:
        problem = "Setup was interrupted."
    except Failure as failure:
        problem = str(failure)
    except Exception as error:  # The message could quote file content.
        problem = f"Unexpected {type(error).__name__} in workspace.py."
    return report("error", 1, problem=problem, fix=f"Resolve the reported problem, then {AGAIN}. "
                  "It checks what is already done first.", **setup.progress())


if __name__ == "__main__":
    if sys.version_info < (3, 9):
        sys.exit(report("stop", 3, problem="Python 3.9 or later is required.",
                        fix=f"Install a current Python 3, then {AGAIN}."))
    sys.exit(main())
