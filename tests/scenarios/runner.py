"""Run one paid pre-release scenario. See README.md."""
import argparse
import base64
from contextlib import contextmanager, nullcontext
import fcntl
import json
import os
from pathlib import Path
import queue
import re
import shutil
import signal
import subprocess
import tempfile
import threading
import time
import uuid
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[2]
HARNESSES = ("claude", "codex")
HEARTBEAT = 30
# Persistent private repos: full name, GitHub ID, baseline commit on main.
PERSISTENT = {
    "workspace": ("Emerah/vexelion-test-workspace", 1509907452,
                  "84bed5a1f90bf2ce177896c363a14bb9f73d5efb"),
    "releases": ("Emerah/vexelion-test-releases", 1509907550,
                 "46da89b2ad1bac76d99dc2e8a041467b4bdf0179"),
}
FIXTURES = ("local", *PERSISTENT, "publication")
RATE_LIMIT = re.compile(r"rate limit(?:ed| exceeded)|exceeded [^\n]{0,40}rate limit|HTTP 429"
                        r"|too many (?:requests|repositories)|submitted too quickly", re.I)
# Children inherit held locks, so an agent orphaned by a hard kill still blocks the next run.
LOCKS = []


class RateLimited(RuntimeError):
    pass


def failure(args, out, err):
    message = f"{' '.join(map(str, args[:3]))} failed\n{err[-1500:]}\n{out[-1000:]}"
    return (RateLimited if RATE_LIMIT.search(err + out) else RuntimeError)(message)


def duration(seconds):
    return f"{int(seconds) // 60}m{int(seconds) % 60:02}s"


def run(*args, cwd=None, env=None, timeout=90):
    process = subprocess.Popen(args, cwd=cwd, env=env, text=True,
                               stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, start_new_session=True, pass_fds=LOCKS)
    try:
        out, err = process.communicate(timeout=timeout)
    except BaseException:
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGKILL)
        process.wait()
        raise
    if process.returncode:
        raise failure(args, out, err)
    return out.strip()


def run_agent(*args, cwd=None, env=None, timeout=600):
    """Run a harness, reporting progress while it works. Returns its JSON events as text."""
    process = subprocess.Popen(args, cwd=cwd, env=env, text=True, stdin=subprocess.DEVNULL,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               start_new_session=True, pass_fds=LOCKS)
    lines = queue.Queue()
    text = {"out": [], "err": []}

    def read(name, pipe):
        with pipe:
            for line in pipe:
                lines.put((name, line))
        lines.put((name, None))

    for name, pipe in (("out", process.stdout), ("err", process.stderr)):
        threading.Thread(target=read, args=(name, pipe), daemon=True).start()
    start = active = reported = time.monotonic()
    open_pipes = 2
    try:
        while open_pipes:
            now = time.monotonic()
            if now - start > timeout:
                raise subprocess.TimeoutExpired(args[0], timeout)
            if now - reported >= HEARTBEAT:
                reported = now
                print(f"  {args[0]} running for {duration(now - start)}, "
                      f"last activity {duration(now - active)} ago", flush=True)
            try:
                name, line = lines.get(timeout=min(1, HEARTBEAT))
            except queue.Empty:
                if process.poll() is not None and time.monotonic() - active > 5:
                    break  # A leftover grandchild is holding the pipes open.
                continue
            active = time.monotonic()
            if line is None:
                open_pipes -= 1
            else:
                text[name].append(line)
        process.wait(timeout=max(1, timeout - (time.monotonic() - start)))
    except BaseException:
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGKILL)
        process.wait()
        raise
    out, err = "".join(text["out"]), "".join(text["err"])
    if process.returncode:
        raise failure(args, out, err)
    return out


def preflight(harnesses, github, publication=False):
    problems = []
    if not shutil.which("git"):
        problems.append("Install git.")
    for name in harnesses:
        if not shutil.which(name):
            problems.append(f"Install {name} CLI.")
            continue
        try:
            if name == "claude":
                if not json.loads(run("claude", "auth", "status", "--json"))["loggedIn"]:
                    problems.append("Run claude auth login.")
            else:
                run("codex", "login", "status")
        except (RuntimeError, ValueError, KeyError, subprocess.TimeoutExpired):
            problems.append("Run claude auth login." if name == "claude" else "Run codex login.")
    if github:
        try:
            response = run("gh", "api", "--hostname", "github.com", "--include",
                           "user", "--jq", ".login")
            scopes = next((line.split(":", 1)[1] for line in response.splitlines()
                           if line.lower().startswith("x-oauth-scopes:")), "")
            needed = {"repo", "delete_repo"} if publication else {"repo"}
            missing = needed - set(scopes.replace(",", " ").split())
            if missing:
                problems.append(f"Missing GitHub scopes {', '.join(sorted(missing))}. "
                                f"Run gh auth refresh -h github.com -s {','.join(sorted(needed))} "
                                "or supply a classic GH_TOKEN with these scopes.")
        except (OSError, RuntimeError, subprocess.TimeoutExpired):
            problems.append("Install gh and run gh auth login -h github.com -s repo. "
                            "Check network access and any GH_TOKEN override.")
    if problems:
        raise SystemExit("\n".join(problems))


def publication_marker(name):
    return "Publication test " + " ".join(name[i:i + 4] for i in range(0, len(name), 4))


def api(*args, timeout=90):
    return run("gh", "api", "--hostname", "github.com", *args, timeout=timeout)


@contextmanager
def publication_repo():
    """Reserve a name for the skill under test to publish, then remove what it created."""
    name = f"vexelion-scenario-{uuid.uuid4().hex}"
    repo = f"{api('user', '--jq', '.login')}/{name}"
    print(f"  Expecting publication to {repo}", flush=True)
    try:
        yield repo
    except BaseException as original:
        try:
            remove_publication(repo)
        except Exception as error:
            # Keep the scenario's own error as the result.
            print(f"  {error}", flush=True)
            if isinstance(error, RateLimited) and isinstance(original, Exception):
                raise RateLimited(f"{original}\n{error}") from original
        raise
    remove_publication(repo)


def remove_publication(repo):
    if not re.fullmatch(r"[^/]+/vexelion-scenario-[0-9a-f]{32}", repo):
        raise RuntimeError(f"Refusing to delete {repo}")
    try:
        try:
            created = json.loads(api(f"repos/{repo}"))
        except RuntimeError as error:
            if "HTTP 404" in str(error):
                return  # Publication never got as far as creating it.
            raise
        if created["full_name"] != repo or not created["private"]:
            raise RuntimeError("Unexpected publication")
        # Only remove an empty repo or one containing this run's unique marker.
        if json.loads(api(f"repos/{repo}/branches")):
            marker = api(f"repos/{repo}/contents/scenario.txt", "--jq", ".content")
            if base64.b64decode(marker).decode() != publication_marker(repo.split("/")[1]):
                raise RuntimeError("Publication marker mismatch")
        if api(f"repos/{repo}", "--jq", ".id") != str(created["id"]):
            raise RuntimeError("Repository identity changed")
        api("--method", "DELETE", f"repos/{repo}")
    except Exception as error:
        kind = RateLimited if isinstance(error, RateLimited) else RuntimeError
        raise kind(f"Cleanup failed. Inspect https://github.com/{repo} "
                   f"before manual removal. {error}") from error


@contextmanager
def persistent_repo(name):
    """Hold a persistent repo and reset it to its baseline. Its final state stays for inspection."""
    repo, expected_id, baseline = PERSISTENT[name]
    shared = Path(run("git", "rev-parse", "--path-format=absolute", "--git-common-dir", cwd=ROOT))
    with open(shared / f"vexelion-scenario-{name}.lock", "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print(f"  Waiting for another run to release {repo}", flush=True)
            fcntl.flock(lock, fcntl.LOCK_EX)
        LOCKS.append(lock.fileno())
        try:
            reset(repo, expected_id, baseline)
            yield repo
        finally:
            LOCKS.remove(lock.fileno())
            fcntl.flock(lock, fcntl.LOCK_UN)


STATE = """query($owner: String!, $name: String!) { repository(owner: $owner, name: $name) {
  databaseId nameWithOwner isPrivate defaultBranchRef { name }
  branches: refs(refPrefix: "refs/heads/", first: 100) { nodes { name target { oid } } }
  tags: refs(refPrefix: "refs/tags/", first: 100) { nodes { name } }
  pulls: pullRequests(states: OPEN, first: 100) { nodes { number } }
  issues(states: OPEN, first: 100) { nodes { number } }
  milestones(first: 100) { nodes { number } }
  releases(first: 100) { nodes { databaseId } }
  labels(first: 100) { nodes { name isDefault } } } }"""


def leftovers(repo, expected_id, baseline):
    """List the API calls that return the repo to its baseline. Empty means clean."""
    owner, name = repo.split("/")
    state = json.loads(api("graphql", "-f", f"query={STATE}", "-f", f"owner={owner}",
                           "-f", f"name={name}", timeout=20))["data"]["repository"]
    if (state["nameWithOwner"], state["databaseId"], state["isPrivate"]) != (repo, expected_id, True):
        raise RuntimeError(f"{repo} is not the expected private repository {expected_id}")
    if (state["defaultBranchRef"] or {}).get("name") != "main":
        raise RuntimeError(f"Expected main as the default branch of {repo}")

    def nodes(key):
        return state[key]["nodes"]

    def delete(path):
        return "--method", "DELETE", f"repos/{repo}/{path}"

    def close(path):
        return "--method", "PATCH", f"repos/{repo}/{path}", "-f", "state=closed"

    calls = [close(f"pulls/{pull['number']}") for pull in nodes("pulls")]
    calls += [close(f"issues/{issue['number']}") for issue in nodes("issues")]
    calls += [delete(f"milestones/{milestone['number']}") for milestone in nodes("milestones")]
    calls += [delete(f"releases/{release['databaseId']}") for release in nodes("releases")]
    calls += [delete(f"git/refs/tags/{quote(tag['name'])}") for tag in nodes("tags")]
    calls += [delete(f"labels/{quote(label['name'], safe='')}") for label in nodes("labels")
              if not label["isDefault"]]
    for branch in nodes("branches"):
        if branch["name"] != "main":
            calls.append(delete(f"git/refs/heads/{quote(branch['name'])}"))
        elif branch["target"]["oid"] != baseline:
            calls.append(("--method", "PATCH", f"repos/{repo}/git/refs/heads/main",
                          "-f", f"sha={baseline}", "-F", "force=true"))
    return calls


def reset(repo, expected_id, baseline):
    print(f"  Resetting {repo}", flush=True)
    calls = []
    for attempt in range(6):
        # Every step is safe to repeat, so a stalled connection only costs one attempt.
        try:
            calls = leftovers(repo, expected_id, baseline)
        except subprocess.TimeoutExpired:
            print("  GitHub did not answer, retrying", flush=True)
            continue
        if not calls:
            return
        for call in calls:
            try:
                api(*call, timeout=20)
            except subprocess.TimeoutExpired:
                print("  GitHub did not answer, retrying", flush=True)
                break
            except RateLimited:
                raise
            except RuntimeError as error:
                # Reads can lag behind an earlier delete.
                if not re.search("HTTP 404|Reference does not exist", str(error)):
                    raise
        time.sleep(2)
    raise RuntimeError(f"{repo} did not return to its baseline. Remaining: "
                       + (", ".join(call[2] for call in calls) or "unknown, GitHub did not answer"))


class Fixture:
    def __init__(self, root, harness, skill, dependencies, repo, publish=False):
        # Unique on a persistent repo, where closed pull requests from earlier runs remain.
        self.branch = f"feature-{uuid.uuid4().hex[:8]}" if repo else "feature"
        self.transcript = ""
        self.session = None
        self.deadline = None
        self.path = root / (repo.split("/")[-1] if publish else "project")
        self.path.mkdir()
        self.harness = harness
        self.skill = skill
        self.repo = repo
        self.env = {k: v for k, v in os.environ.items()
                    if not k.startswith(("GIT_", "GH_REPO", "GH_HOST"))}
        self.env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
                        GIT_TERMINAL_PROMPT="0", GH_HOST="github.com", GH_PROMPT_DISABLED="1")
        # Both harnesses need to write upstream configuration and tracking refs.
        self.refs = root / "refs"
        if skill in ("merge-pr", "milestone-review"):
            # Five minutes cover the whole case.
            self.deadline = time.monotonic() + 300
        if skill == "milestone-review":
            # Its HTML report goes to the temp directory.
            self.temp = root / "tmp"
            self.temp.mkdir()
            self.env["TMPDIR"] = str(self.temp)
        self.git("init", "-b", "main", "--separate-git-dir", self.refs)
        self.git("config", "user.name", "Scenario")
        self.git("config", "user.email", "scenario@example.invalid")
        if repo:
            self.env["GH_REPO"] = repo
            self.git("config", "credential.https://github.com.helper", "!gh auth git-credential")
            if not publish:
                self.git("remote", "add", "origin", f"https://github.com/{repo}.git")
                self.git("fetch", "origin", "main")
                self.git("reset", "--hard", "FETCH_HEAD")
        for name in (skill, *dependencies):
            source = ROOT / "skills" / name
            if not source.exists():
                source = ROOT / ".agents/skills" / name
            shutil.copytree(source, self.path / ".agents/skills" / name)
            link = self.path / ".claude/skills" / name
            link.parent.mkdir(parents=True, exist_ok=True)
            link.symlink_to(f"../../.agents/skills/{name}")
        if not (publish and skill == "setup-vexelion-workspace"):
            self.commit("Install skills")

    def command(self, *args, timeout=90):
        return run(*args, cwd=self.path, env=self.env, timeout=timeout)

    def agent(self, *args):
        timeout = 600 if self.deadline is None else max(1, self.deadline - time.monotonic())
        events = run_agent(*args, cwd=self.path, env=self.env, timeout=timeout)
        self.transcript += events
        return [json.loads(line) for line in events.splitlines() if line.startswith("{")]

    def git(self, *args):
        return self.command("git", *args)

    def commit(self, message):
        self.git("add", ".")
        self.git("commit", "-m", message)

    def invoke(self, request="", reply=(), *, plain=False, before_reply=None):
        """Optionally omit the skill command and check each answer before replying.

        A reply can be a function that takes the answer and returns the text to send,
        or None to end the conversation there.
        """
        replies = (reply,) if isinstance(reply, str) or callable(reply) else tuple(reply)
        if not all(callable(text) or isinstance(text, str) and text.strip() for text in replies):
            raise ValueError("Expected nonempty replies")
        target = self.repo or "this local repository"
        prompt = f"{request}\nWork only in {target}."
        if not plain:
            prefix = "/" if self.harness == "claude" else "$"
            prompt = f"{prefix}{self.skill} {prompt} Use the installed project skill."

        def respond(output, text):
            print(output)
            if before_reply:
                before_reply(output)
            return text(output) if callable(text) else text

        if self.harness == "claude":
            args = ["claude", "-p", "--output-format", "stream-json", "--verbose", "--add-dir", self.refs,
                    *(["--add-dir", self.temp] if self.skill == "milestone-review" else []),
                    "--permission-mode", "dontAsk", "--allowedTools",
                    "Read", "Glob", "Grep", "Skill", "Edit", "Write", "Bash(git:*)"]
            if self.skill == "setup-vexelion-workspace":
                helper = "bash .agents/skills/setup-vexelion-workspace/scripts/prepare-workspace.sh"
                args += [f"Bash({helper})", f"Bash({helper} license)"]
            if self.repo and self.skill in ("to-github", "setup-vexelion-workspace"):
                args += ["Bash(gh api user:*)", "Bash(gh repo view:*)", "Bash(gh auth status:*)"]
                if self.skill == "setup-vexelion-workspace":
                    args += ["Bash(gh label list:*)", "Bash(gh label create:*)",
                             "Bash(bash .agents/skills/setup-vexelion-workspace/scripts/prepare-workspace.sh license LICENSE.md)",
                             "Bash(bash .agents/skills/setup-vexelion-workspace/scripts/prepare-workspace.sh license LICENSE)",
                             "Bash(bash .agents/skills/setup-vexelion-workspace/scripts/prepare-workspace.sh cleanup-license)",
                             "Bash(ln -sf AGENTS.md CLAUDE.md)"]
                for quote in ("", '"', "'"):
                    for suffix in ("", "/branches/main"):
                        args.append(f"Bash(gh api {quote}repos/{self.repo}{suffix}{quote}:*)")
                    args.append(f"Bash(gh repo create {quote}{self.repo}{quote} --private:*)")
            elif self.repo and self.skill == "to-milestones":
                args += ["Bash(gh issue view:*)", "Bash(gh issue list:*)", "Bash(gh issue edit:*)",
                         "Bash(gh repo view:*)"]
                for flags in ("", "--paginate ", "--method POST "):
                    for quote in ("", '"', "'"):
                        args.append(f"Bash(gh api {flags}{quote}repos/{self.repo}/milestones*)")
            elif self.repo and self.skill == "milestone-review":
                args += ["Bash(gh issue view:*)", "Bash(gh issue list:*)",
                         "Bash(gh issue create:*)", "Bash(gh pr view:*)", "Bash(gh pr list:*)",
                         "Bash(gh label list:*)", "Bash(gh label create:*)", "Bash(gh repo view:*)",
                         "Bash(echo:*)", "Bash(printenv TMPDIR)", "Bash(date:*)"]
                for flags in ("", "--paginate ", "--method PATCH ", "-X PATCH "):
                    for quote in ("", '"', "'"):
                        for path in ("milestones", "issues"):
                            args.append(f"Bash(gh api {flags}{quote}repos/{self.repo}/{path}*)")
            elif self.repo and self.skill == "to-github-release":
                args += ["Bash(gh release:*)", "Bash(gh pr list:*)", "Bash(gh pr view:*)",
                         "Bash(gh issue view:*)", "Bash(gh repo view:*)", "Bash(gh run:*)",
                         "Bash(gh api graphql:*)", "Bash(sleep:*)"]
                for quote in ("", '"', "'"):
                    for path in ("branches", "commits"):
                        args.append(f"Bash(gh api {quote}repos/{self.repo}/{path}*)")
            elif self.repo:
                args += ["Bash(gh pr:*)", "Bash(gh issue view:*)"]
                if self.skill == "merge-pr":
                    args += ["Bash(gh api graphql:*)", "Bash(gh issue list:*)",
                             "Bash(gh issue create:*)", "Bash(gh repo view:*)",
                             "Bash(python3:*)", "Bash(python3.12:*)"]

            def turn(text):
                flag = "--resume" if self.session else "--session-id"
                if not self.session:
                    self.session = str(uuid.uuid4())
                events = self.agent(*args, flag, self.session, "--", text)
                return next(e["result"] for e in reversed(events) if e["type"] == "result")
        else:
            result = self.path.parent / "result"
            args = ["codex", "exec", "--sandbox", "workspace-write", "--add-dir", self.refs]
            if self.repo:
                args += ["-c", "sandbox_workspace_write.network_access=true"]

            def turn(text):
                if self.session:
                    events = self.agent(*args, "resume", "--json", "-o", result, self.session, text)
                else:
                    events = self.agent(*args, "--json", "-o", result, text)
                    self.session = next(e["thread_id"] for e in events if e["type"] == "thread.started")
                for event in events:
                    if event.get("type") == "turn.completed" and event.get("usage"):
                        print("Codex usage", event["usage"], flush=True)
                return result.read_text().strip()

        output = turn(prompt)
        for text in replies:
            text = respond(output, text)
            if text is None:
                return output
            output = turn(text)
        print(output)
        return output


def fixture_repo(kind):
    if kind == "local":
        return nullcontext()
    return publication_repo() if kind == "publication" else persistent_repo(kind)


def run_case(harness, key, case):
    scenario, kind, dependencies = case
    fixture = None
    try:
        with tempfile.TemporaryDirectory(prefix="vexelion-") as directory, fixture_repo(kind) as repo:
            fixture = Fixture(Path(directory), harness, key.split("/")[0], dependencies, repo,
                              kind == "publication")
            scenario(fixture)
    except RateLimited:
        raise
    except Exception as error:
        # The agent may have reported the limit itself and stopped normally.
        if fixture and RATE_LIMIT.search(fixture.transcript):
            raise RateLimited(str(error)) from error
        raise


def main(cases):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("selector", choices=cases, metavar="skill/case")
    parser.add_argument("--paid-release", action="store_true", required=True,
                        help="authorize one paid session per selected harness before release")
    parser.add_argument("--harness", choices=(*HARNESSES, "both"), required=True)
    parser.add_argument("--publication", action="store_true",
                        help="allow this case to create a GitHub repository")
    args = parser.parse_args()
    key = args.selector
    kind = cases[key][1]
    if kind not in FIXTURES:
        parser.error(f"{key} needs a fixture from {', '.join(FIXTURES)}")
    if kind == "publication" and not args.publication:
        parser.error(f"{key} creates a GitHub repository. Add --publication to run it")
    harnesses = HARNESSES if args.harness == "both" else [args.harness]
    preflight(harnesses, kind != "local", kind == "publication")
    pending = list(harnesses)
    total = len(pending)
    failures = 0
    start = time.monotonic()
    while pending:
        harness = pending.pop(0)
        label = f"{harness} {key}"
        print(f"RUN {label} ({total - len(pending)}/{total})", flush=True)
        began = time.monotonic()
        try:
            run_case(harness, key, cases[key])
            print(f"PASS {label} in {duration(time.monotonic() - began)}", flush=True)
        except RateLimited as error:
            print(f"FAIL {label}  {error}\nRate limit reached, stopping. Do not retry.")
            for harness in pending:
                print(f"NOT RUN {harness} {key}")
            return 2
        except Exception as error:
            failures += 1
            print(f"FAIL {label} in {duration(time.monotonic() - began)}  {error}", flush=True)
    print(f"{failures} failed out of {total} in {duration(time.monotonic() - start)}")
    return int(bool(failures))
