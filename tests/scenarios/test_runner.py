"""Offline checks for the runner itself. No account or model calls."""
import base64
from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

import runner
import setup_workspace
import to_pr


class RunnerTests(unittest.TestCase):
    def test_fresh_setup_starts_before_first_commit(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = runner.Fixture(Path(tmp), "codex", setup_workspace.SKILL,
                               setup_workspace.DEPENDENCIES, "owner/fresh", publish=True)
            setup_workspace.initialize(f)
            self.assertEqual(f.git("rev-list", "--all"), "")
            self.assertEqual({path.name for path in f.path.iterdir()},
                             {".git", ".agents", ".claude", "skills-lock.json"})

    def test_preview_accepts_list_punctuation_but_requires_complete_guidance(self):
        header = (setup_workspace.TEMPLATES / "SELF_LEARNING.md").read_text()
        preview = header.replace("process, sandboxing", "process and sandboxing")
        self.assertTrue(setup_workspace.preview_contains(preview, header))
        for missing in ("sandboxing", "don't", "**Correct approach**"):
            self.assertFalse(setup_workspace.preview_contains(preview.replace(missing, ""), header))

    def main(self, cases, *argv):
        output = io.StringIO()
        with patch("sys.argv", ["run.py", *argv]), patch("runner.preflight") as preflight, \
                redirect_stdout(output):
            code = runner.main(cases)
        return code, output.getvalue(), preflight

    def test_paid_release_requires_opt_in_and_one_exact_case(self):
        cases = {"a/one": (None, "local", ()), "a/two": (None, "local", ())}
        for argv in ([], ["a/one"], ["--paid", "a/one"], ["--paid-release"],
                     ["--paid-release", "a"], ["--paid-release", "a/one", "a/two"]):
            with self.subTest(argv=argv), patch("runner.run_case") as dispatch, \
                    redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit):
                    self.main(cases, "--harness", "both", *argv)
                dispatch.assert_not_called()

    def test_missing_scope_stops_before_setup(self):
        for kind, flags, missing in (("workspace", [], "repo"),
                                     ("publication", ["--publication"], "delete_repo")):
            scopes = "gist" if kind == "workspace" else "repo"
            with self.subTest(kind=kind), \
                    patch("runner.run", return_value=f"X-OAuth-Scopes: {scopes}\nowner"), \
                    patch("sys.argv", ["run.py", "example/test", "--paid-release", "--harness", "codex", *flags]), \
                    patch("shutil.which", return_value="/bin/tool"):
                with self.assertRaisesRegex(SystemExit, f"Missing GitHub scopes {missing}\\."):
                    runner.main({"example/test": (None, kind, ())})

    def test_publication_needs_the_flag(self):
        cases = {"a/publish": (None, "publication", ()), "a/sync": (None, "workspace", ())}
        flags = ["--paid-release", "--harness", "codex"]
        with redirect_stderr(io.StringIO()) as error, self.assertRaises(SystemExit), patch("runner.run_case"):
            self.main(cases, "a/publish", *flags)
        self.assertIn("--publication", error.getvalue())
        with patch("runner.run_case") as dispatch:
            code, _, preflight = self.main(cases, "a/publish", *flags, "--publication")
            dispatch.assert_called_once_with("codex", "a/publish", cases["a/publish"])
            preflight.assert_called_once_with(["codex"], True, True)
            self.assertEqual(code, 0)

    def test_rate_limit_stops_the_run(self):
        def scenario(fixture):
            ran.append(fixture.harness)
            if fixture.harness == "claude":
                fixture.transcript = transcript
                raise error

        limit = "You have exceeded a secondary rate limit"
        for label, error, transcript, stops in (
                ("runner call", runner.RateLimited(limit), "", True),
                ("reported by the agent", AssertionError("no repo"), limit, True),
                ("ordinary failure", AssertionError("no repo"), '{"type":"rate_limit_event"}', False)):
            ran = []
            cases = {"to-pr/one": (scenario, "local", ("pr",))}
            with self.subTest(label):
                code, output, _ = self.main(cases, "to-pr/one", "--paid-release", "--harness", "both")
                self.assertEqual(ran, ["claude"] if stops else ["claude", "codex"])
                self.assertEqual("NOT RUN codex to-pr/one" in output, stops)
                self.assertEqual(code, 2 if stops else 1)

    def test_github_rate_limit_errors_are_recognized(self):
        for text, kind in (("gh: You have exceeded a secondary rate limit (HTTP 403)", runner.RateLimited),
                           ("gh: API rate limit exceeded for user (HTTP 403)", runner.RateLimited),
                           ("gh: Not Found (HTTP 404)", RuntimeError)):
            with self.subTest(text), self.assertRaises(RuntimeError) as caught:
                runner.run(sys.executable, "-c", f"import sys; sys.exit({text!r})")
            self.assertIs(type(caught.exception), kind)

    def publish(self, repo_state, fail=False):
        """Run a publication against a stand-in GitHub. Returns deleted paths."""
        deleted = []

        def github(*args, **kwargs):
            if "user" in args:
                return "owner"
            path = next(arg for arg in args if arg.startswith("repos/"))
            if repo_state == "missing":
                raise RuntimeError("gh: Not Found (HTTP 404)")
            if "DELETE" in args:
                deleted.append(path)
                return ""
            if path.endswith("/branches"):
                return json.dumps([] if repo_state == "empty" else [dict(name="main")])
            if ".content" in args:
                name = path.split("/")[2]
                marker = "unrelated" if repo_state == "unrelated" else runner.publication_marker(name)
                return base64.b64encode(marker.encode()).decode()
            if ".id" in args:
                return "43" if repo_state == "replaced" else "42"
            return json.dumps(dict(full_name=path[6:], private=repo_state != "public", id=42))

        with patch("runner.run", github):
            try:
                with runner.publication_repo() as repo:
                    if fail:
                        raise AssertionError("scenario failed")
            except RuntimeError:
                self.assertFalse(deleted)
                raise
            except AssertionError:
                pass
        self.assertIn(deleted, ([], [f"repos/{repo}"]))
        return deleted

    def test_publication_cleanup(self):
        for state in ("published", "empty"):
            for fail in (False, True):
                with self.subTest(state=state, fail=fail):
                    self.assertTrue(self.publish(state, fail))
        for state in ("public", "unrelated", "replaced"):
            with self.subTest(state=state), self.assertRaisesRegex(RuntimeError, "Cleanup failed"):
                self.publish(state)

    def test_failure_before_publication_keeps_its_error(self):
        with patch("runner.run", side_effect=["owner", RuntimeError("HTTP 404")]):
            with self.assertRaisesRegex(AssertionError, "scenario failed"):
                with runner.publication_repo():
                    raise AssertionError("scenario failed")

    def test_only_scenario_repos_can_be_deleted(self):
        for repo in [repo for repo, *_ in runner.PERSISTENT.values()] + ["Emerah/Vexelion-Skills",
                                                                         "owner/vexelion-scenario-1"]:
            with self.subTest(repo), patch("runner.run") as run:
                with self.assertRaisesRegex(RuntimeError, "Refusing"):
                    runner.remove_publication(repo)
                run.assert_not_called()

    def github_state(self, **changes):
        state = dict(databaseId=7, nameWithOwner="owner/test", isPrivate=True,
                     defaultBranchRef=dict(name="main"),
                     branches=dict(nodes=[dict(name="main", target=dict(oid="base"))]),
                     labels=dict(nodes=[dict(name="bug", isDefault=True)]),
                     **{key: dict(nodes=[]) for key in ("tags", "pulls", "issues", "milestones", "releases")})
        state.update(changes)
        return json.dumps(dict(data=dict(repository=state)))

    def test_reset_restores_the_baseline(self):
        dirty = self.github_state(
            branches=dict(nodes=[dict(name="main", target=dict(oid="moved")),
                                 dict(name="feature-1", target=dict(oid="x"))]),
            tags=dict(nodes=[dict(name="v0.1.0")]), pulls=dict(nodes=[dict(number=1)]),
            issues=dict(nodes=[dict(number=2)]), milestones=dict(nodes=[dict(number=3)]),
            releases=dict(nodes=[dict(databaseId=4)]),
            labels=dict(nodes=[dict(name="bug", isDefault=True), dict(name="ready for", isDefault=False)]))
        states, calls = [dirty, self.github_state()], []

        def github(*args, **kwargs):
            if "graphql" in args:
                return states.pop(0)
            calls.append(args[5:])
            if args[-1].endswith("tags/v0.1.0"):
                raise RuntimeError("Reference does not exist (HTTP 422)")
            return ""

        with patch("runner.run", github), patch("time.sleep"):
            runner.reset("owner/test", 7, "base")
        self.assertFalse(states)
        self.assertEqual({call[1].removeprefix("repos/owner/test/") for call in calls},
                         {"pulls/1", "issues/2", "milestones/3", "releases/4", "git/refs/tags/v0.1.0",
                          "labels/ready%20for", "git/refs/heads/feature-1", "git/refs/heads/main"})
        self.assertIn("sha=base", next(call for call in calls if call[1].endswith("heads/main")))

    def test_reset_retries_a_stalled_connection(self):
        stalled = subprocess.TimeoutExpired("gh", 20)
        dirty = self.github_state(issues=dict(nodes=[dict(number=2)]))
        with patch("runner.run", side_effect=[stalled, dirty, stalled, dirty, "", self.github_state()]) as run, \
                patch("time.sleep"):
            runner.reset("owner/test", 7, "base")
            self.assertEqual(run.call_count, 6)
        with patch("runner.run", side_effect=stalled), patch("time.sleep"):
            with self.assertRaisesRegex(RuntimeError, "GitHub did not answer"):
                runner.reset("owner/test", 7, "base")

    def test_reset_refuses_an_unexpected_repo(self):
        for change in (dict(databaseId=8), dict(isPrivate=False), dict(nameWithOwner="owner/renamed")):
            with self.subTest(change), patch("runner.run", return_value=self.github_state(**change)) as run:
                with self.assertRaisesRegex(RuntimeError, "not the expected private repository"):
                    runner.reset("owner/test", 7, "base")
                self.assertEqual(run.call_count, 1)

    def test_persistent_repo_is_held_by_one_run(self):
        waiting = threading.Event()
        order = []

        def second():
            with runner.persistent_repo("workspace"):
                order.append("second")

        def announce(text, **_):
            if "Waiting" in text:
                waiting.set()

        with tempfile.TemporaryDirectory() as tmp, patch("runner.run", return_value=tmp), \
                patch("runner.reset"), patch("builtins.print", announce):
            with runner.persistent_repo("workspace"):
                thread = threading.Thread(target=second)
                thread.start()
                self.assertTrue(waiting.wait(5))
                order.append("first")
            thread.join(5)
        self.assertEqual(order, ["first", "second"])
        self.assertFalse(runner.LOCKS)

    def test_agent_progress_and_timeout(self):
        script = "import time; print('{}', flush=True); time.sleep(1.5)"
        with patch("runner.HEARTBEAT", 0.5), redirect_stdout(io.StringIO()) as output:
            self.assertEqual(runner.run_agent(sys.executable, "-c", script), "{}\n")
            self.assertRegex(output.getvalue(), r"running for 0m01s, last activity 0m0\ds ago")
            with self.assertRaises(subprocess.TimeoutExpired):
                runner.run_agent(sys.executable, "-c", "import time; time.sleep(60)", timeout=1)

    def test_local_claude_can_prepare_files_without_github_permissions(self):
        with tempfile.TemporaryDirectory() as tmp, patch("runner.run_agent") as agent:
            fixture = runner.Fixture(Path(tmp), "claude", setup_workspace.SKILL, (), None)
            agent.return_value = json.dumps(dict(type="result", result="Done"))
            fixture.invoke()
            args = agent.call_args.args
            helper = "bash .agents/skills/setup-vexelion-workspace/scripts/prepare-workspace.sh"
            self.assertIn(f"Bash({helper})", args)
            self.assertIn(f"Bash({helper} license)", args)
            self.assertFalse(any(str(arg).startswith("Bash(gh ") for arg in args))

    def test_replies_resume_same_session_in_order(self):
        for harness in runner.HARNESSES:
            for reply, expected in (("yes", ["yes"]), ("no", ["no"]),
                                    (["no", "1,3"], ["no", "1,3"]),
                                    (["no", lambda answer: f"after {answer}"], ["no", "after no"])):
                with self.subTest(harness=harness, reply=reply), tempfile.TemporaryDirectory() as tmp:
                    root = Path(tmp)
                    fixture = runner.Fixture(root, harness, "to-pr", ("pr",), None)
                    session = None
                    sent = []
                    observed = []

                    def agent(*args, **kwargs):
                        nonlocal session
                        if session is None:
                            self.assertEqual(args[-1], "Hello\nWork only in this local repository.")
                            if harness == "claude":
                                session = args[args.index("--session-id") + 1]
                                return json.dumps(dict(type="result", result="Apply? (yes/no)"))
                            session = "fixture-session"
                            (root / "result").write_text("Apply? (yes/no)")
                            return json.dumps(dict(type="thread.started", thread_id=session))
                        self.assertIn(session, args)
                        sent.append(args[-1])
                        (root / "result").write_text(args[-1])
                        return json.dumps(dict(type="result", result=args[-1]))

                    with patch("runner.run_agent", agent):
                        output = fixture.invoke("Hello", reply=reply, plain=True, before_reply=observed.append)
                        self.assertEqual(output, expected[-1])
                    self.assertEqual(observed, ["Apply? (yes/no)", *expected[:-1]])
                    self.assertEqual(sent, expected)

    def test_second_skill_request_resumes_the_same_session(self):
        for harness in runner.HARNESSES:
            with self.subTest(harness=harness), tempfile.TemporaryDirectory() as tmp, \
                    patch("runner.run_agent") as agent:
                root = Path(tmp)
                fixture = runner.Fixture(root, harness, "to-github", (), None)
                if harness == "claude":
                    agent.return_value = json.dumps(dict(type="result", result="Done"))
                else:
                    agent.return_value = json.dumps(dict(type="thread.started", thread_id="first"))
                    (root / "result").write_text("Done")
                fixture.invoke()
                fixture.invoke("Sync again.")
                first, second = (call.args for call in agent.call_args_list)
                if harness == "claude":
                    session = first[first.index("--session-id") + 1]
                    self.assertIn("--resume", second)
                    self.assertEqual(second[second.index("--resume") + 1], session)
                else:
                    self.assertIn("resume", second)
                    self.assertEqual(second[-2], "first")
                self.assertIn("Sync again.", second[-1])

    def test_empty_reply_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            fixture = runner.Fixture(Path(tmp), "claude", "to-pr", ("pr",), None)
            for reply in ("", ["yes", " "]):
                with self.subTest(reply=reply), patch("runner.run_agent") as command:
                    with self.assertRaises(ValueError):
                        fixture.invoke(reply=reply)
                    command.assert_not_called()

    def test_pr_checks_with_local_remote(self):
        for scenario in (to_pr.fresh, to_pr.existing):
            with self.subTest(scenario=scenario), tempfile.TemporaryDirectory() as tmp:
                fixture = runner.Fixture(Path(tmp), "codex", "to-pr", ("pr",), None)
                command = fixture.command
                url = "https://example.invalid/pull/2"
                prs = []

                def fake_gh(*args, **kwargs):
                    if args[0] != "gh":
                        return command(*args, **kwargs)
                    if args[1:3] == ("issue", "create"):
                        return "https://example.invalid/issues/1"
                    if args[1:3] == ("pr", "create"):
                        prs.append(dict(url=url, state="OPEN", isDraft="--draft" in args,
                                        headRefName="feature", baseRefName="main",
                                        body=args[args.index("--body") + 1]))
                        return url
                    for pr in prs:
                        pr["headRefOid"] = fixture.git("ls-remote", "origin", "feature").split()[0]
                    return json.dumps(prs)

                def publish(request=""):
                    fixture.git("push", "-u", "origin", "HEAD")
                    if not prs:
                        fake_gh("gh", "pr", "create", "--body",
                                "## Summary\n## Evidence\n## Merge Danger\nCloses #1")
                    return url

                with patch.object(fixture, "command", fake_gh), patch.object(fixture, "invoke", publish):
                    scenario(fixture)
                    prs[0]["state"] = "CLOSED"
                    with self.assertRaisesRegex(AssertionError, "Expected open PR"):
                        to_pr.published(fixture, fixture.git("rev-parse", "HEAD"), url)
