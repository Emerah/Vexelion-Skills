"""Run paid, on-demand skill scenarios. See README.md."""
import argparse
import base64
from contextlib import contextmanager, nullcontext
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import tempfile
import uuid

ROOT = Path(__file__).resolve().parents[2]
HARNESSES = ("claude", "codex")


def run(*args, cwd=None, env=None, timeout=90):
    process = subprocess.Popen(args, cwd=cwd, env=env, text=True,
                               stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, start_new_session=True)
    try:
        out, err = process.communicate(timeout=timeout)
    except BaseException:
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGKILL)
        process.wait()
        raise
    if process.returncode:
        raise RuntimeError(f"{' '.join(map(str, args[:3]))} failed\n{err[-1500:]}\n{out[-1000:]}")
    return out.strip()


def preflight(harnesses, github):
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
            missing = {"repo", "delete_repo"} - set(scopes.replace(",", " ").split())
            if missing:
                problems.append(f"Missing GitHub scopes {', '.join(sorted(missing))}. "
                                "Run gh auth refresh -h github.com -s repo,delete_repo "
                                "or supply a classic GH_TOKEN with both scopes.")
        except (OSError, RuntimeError, subprocess.TimeoutExpired):
            problems.append("Install gh and run gh auth login -h github.com -s repo,delete_repo. "
                            "Check network access and any GH_TOKEN override.")
    if problems:
        raise SystemExit("\n".join(problems))


def publication_marker(name):
    return "Publication test " + " ".join(name[i:i + 4] for i in range(0, len(name), 4))


@contextmanager
def private_repo(publish=False):
    name = f"vexelion-scenario-{uuid.uuid4().hex}"

    def api(*args):
        return run("gh", "api", "--hostname", "github.com", *args)

    if publish:
        owner = api("user", "--jq", ".login")
        repo = f"{owner}/{name}"
        print(f"  Expecting publication to {repo}", flush=True)
        try:
            yield repo
        finally:
            created = json.loads(api(f"repos/{repo}"))
            if created["full_name"] != repo or not created["private"]:
                raise RuntimeError(f"Unexpected publication. Inspect {repo}")
            # Only remove a repo containing this run's unique marker.
            marker = api(f"repos/{repo}/contents/scenario.txt", "--jq", ".content")
            if base64.b64decode(marker).decode() != publication_marker(name):
                raise RuntimeError(f"Publication marker mismatch. Inspect {repo}")
            remove_repo(api, repo, created["id"])
        return

    # Defer an interrupt until we know which repository to remove.
    interrupted = []
    handlers = {sig: signal.signal(sig, lambda signum, frame: interrupted.append(signum))
                for sig in (signal.SIGINT, signal.SIGTERM)}
    print(f"  Creating private repository {name}", flush=True)
    try:
        created = json.loads(api("user/repos", "-f", f"name={name}", "-F", "private=true"))
        repo = created["full_name"]
        if repo.split("/")[-1] != name or not created["private"]:
            raise RuntimeError(f"Unexpected repository returned by GitHub. Inspect {repo}")
    finally:
        for sig, handler in handlers.items():
            signal.signal(sig, handler)
    try:
        print(f"  Created {repo} (id {created['id']})", flush=True)
        if interrupted:
            raise KeyboardInterrupt
        yield repo
    finally:
        remove_repo(api, repo, created["id"])


def remove_repo(api, repo, expected_id):
    try:
        path = f"repos/{repo}"
        if api(path, "--jq", ".id") != str(expected_id):
            raise RuntimeError("Repository identity changed")
        api("--method", "DELETE", path)
    except Exception as error:
        raise RuntimeError(f"Cleanup failed. Inspect https://github.com/{repo} "
                           f"(expected id {expected_id}) before manual removal. {error}") from error


class Fixture:
    def __init__(self, root, harness, skill, dependencies, repo, publish=False):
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
        self.git("init", "-b", "main", "--separate-git-dir", self.refs)
        self.git("config", "user.name", "Scenario")
        self.git("config", "user.email", "scenario@example.invalid")
        if repo:
            self.env["GH_REPO"] = repo
            self.git("config", "credential.https://github.com.helper", "!gh auth git-credential")
            if not publish:
                self.git("remote", "add", "origin", f"https://github.com/{repo}.git")
        for name in (skill, *dependencies):
            source = ROOT / "skills" / name
            if not source.exists():
                source = ROOT / ".agents/skills" / name
            shutil.copytree(source, self.path / ".agents/skills" / name)
            link = self.path / ".claude/skills" / name
            link.parent.mkdir(parents=True, exist_ok=True)
            link.symlink_to(f"../../.agents/skills/{name}")
        self.commit("Install skills")

    def command(self, *args, timeout=90):
        return run(*args, cwd=self.path, env=self.env, timeout=timeout)

    def git(self, *args):
        return self.command("git", *args)

    def commit(self, message):
        self.git("add", ".")
        self.git("commit", "-m", message)

    def invoke(self, request="", reply=()):
        """Send the request, then each reply as a new turn. Returns the last answer."""
        replies = (reply,) if isinstance(reply, str) else tuple(reply)
        if not all(isinstance(text, str) and text.strip() for text in replies):
            raise ValueError("Expected nonempty replies")
        target = self.repo or "this local repository"
        prompt = f" {request}\nWork only in {target}. Use the installed project skill."
        if self.harness == "claude":
            session = str(uuid.uuid4())
            args = ["claude", "-p", "--add-dir", self.refs,
                    "--permission-mode", "dontAsk", "--allowedTools",
                    "Read", "Glob", "Grep", "Skill", "Edit", "Write", "Bash(git:*)"]
            if self.repo and self.skill == "to-github":
                args += ["Bash(gh api user:*)", "Bash(gh repo view:*)", "Bash(gh auth status:*)"]
                for quote in ("", '"', "'"):
                    for suffix in ("", "/branches/main"):
                        args.append(f"Bash(gh api {quote}repos/{self.repo}{suffix}{quote}:*)")
                    args.append(f"Bash(gh repo create {quote}{self.repo}{quote} --private:*)")
            elif self.repo:
                args += ["Bash(gh pr:*)", "Bash(gh issue view:*)"]
            output = self.command(*args, "--session-id", session, "--",
                                  f"/{self.skill}{prompt}", timeout=600)
            for text in replies:
                print(output)
                output = self.command(*args, "--resume", session, "--", text, timeout=600)
        else:
            result = self.path.parent / "result"
            args = ["codex", "exec", "--sandbox", "workspace-write", "--add-dir", self.refs]
            if self.repo:
                args += ["-c", "sandbox_workspace_write.network_access=true"]
            events = self.command(*args, "--json", "-o", result, f"${self.skill}{prompt}", timeout=600)
            if replies:
                session = next(e["thread_id"] for e in map(json.loads, events.splitlines())
                               if e["type"] == "thread.started")
            for text in replies:
                print(result.read_text())
                self.command(*args, "resume", "-o", result, session, text, timeout=600)
            output = result.read_text().strip()
        print(output)
        return output


def main(cases):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("selector", nargs="?", help="skill or skill/scenario")
    parser.add_argument("--harness", choices=(*HARNESSES, "both"), default="both")
    args = parser.parse_args()
    selected = [key for key in cases if args.selector in (None, key, key.split("/")[0])]
    if not selected:
        parser.error("Choose a skill or one of " + ", ".join(cases))
    harnesses = HARNESSES if args.harness == "both" else [args.harness]
    preflight(harnesses, any(cases[key][1] for key in selected))
    failures = 0
    for harness in harnesses:
        for key in selected:
            scenario, github, dependencies = cases[key]
            label = f"{harness} {key}"
            print(f"RUN {label}", flush=True)
            try:
                with tempfile.TemporaryDirectory(prefix="vexelion-") as directory:
                    publish = github == "publish"
                    with private_repo(publish) if github else nullcontext() as repo:
                        scenario(Fixture(Path(directory), harness, key.split("/")[0], dependencies, repo, publish))
                print(f"PASS {label}", flush=True)
            except Exception as error:
                failures += 1
                print(f"FAIL {label}  {error}", flush=True)
    print(f"{failures} failed out of {len(selected) * len(harnesses)}")
    return int(bool(failures))
