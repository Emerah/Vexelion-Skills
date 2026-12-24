"""Offline checks for the runner itself. No account or model calls."""
import base64
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import runner
import to_pr


class RunnerTests(unittest.TestCase):
    def test_missing_scope_stops_before_setup(self):
        with patch("runner.run", return_value="X-OAuth-Scopes: repo\nowner"), \
                patch("sys.argv", ["run.py", "--harness", "codex"]), \
                patch("shutil.which", return_value="/bin/tool"):
            with self.assertRaisesRegex(SystemExit, "gh auth refresh.*delete_repo"):
                runner.main({"example/test": (None, True, ())})

    def test_repo_removed_even_on_failure(self):
        repos = {"owner/existing": 1}

        def github(*args):
            if "user/repos" in args:
                name = args[args.index("-f") + 1].removeprefix("name=")
                self.assertTrue(name.startswith("vexelion-scenario-"))
                self.assertIn("private=true", args)
                repo = f"owner/{name}"
                repos[repo] = 2
                return json.dumps(dict(full_name=repo, private=True, id=2))
            if "DELETE" in args:
                del repos[args[-1].removeprefix("repos/")]
                return ""
            return str(repos[args[-3].removeprefix("repos/")])

        with patch("runner.run", github):
            with self.assertRaisesRegex(RuntimeError, "scenario failed"):
                with runner.private_repo() as repo:
                    self.assertIn(repo, repos)
                    raise RuntimeError("scenario failed")
        self.assertEqual(repos, {"owner/existing": 1})

    def test_publish_cleanup_requires_private_repo_and_marker(self):
        for private, valid in ((True, True), (False, True), (True, False)):
            deleted = []

            def github(*args):
                if "user" in args:
                    return "owner"
                if "DELETE" in args:
                    deleted.append(args[-1])
                elif ".id" in args:
                    return "42"
                elif ".content" in args:
                    marker = runner.publication_marker(args[-3].split("/")[2]) if valid else "unrelated"
                    return base64.b64encode(marker.encode()).decode()
                else:
                    return json.dumps(dict(full_name=args[-1][6:], private=private, id=42))

            with self.subTest(private=private, valid=valid), patch("runner.run", github):
                if private and valid:
                    with runner.private_repo(publish=True) as repo:
                        self.assertFalse(deleted)
                    self.assertEqual(deleted, [f"repos/{repo}"])
                else:
                    with self.assertRaises(RuntimeError), runner.private_repo(publish=True):
                        pass
                    self.assertFalse(deleted)

    def test_cleanup_refuses_a_replaced_repo(self):
        def github(*args):
            if "user/repos" in args:
                name = args[args.index("-f") + 1].removeprefix("name=")
                return json.dumps(dict(full_name=f"owner/{name}", private=True, id=2))
            self.assertNotIn("DELETE", args)
            return "3"

        with patch("runner.run", github), self.assertRaisesRegex(RuntimeError, "identity changed"):
            with runner.private_repo():
                pass

    def test_replies_resume_same_session_in_order(self):
        for harness in runner.HARNESSES:
            for reply, expected in (("yes", ["yes"]), ("no", ["no"]),
                                    (["no", "1,3"], ["no", "1,3"])):
                with self.subTest(harness=harness, reply=reply), tempfile.TemporaryDirectory() as tmp:
                    root = Path(tmp)
                    fixture = runner.Fixture(root, harness, "to-pr", ("pr",), None)
                    session = None
                    sent = []

                    def agent(*args, **kwargs):
                        nonlocal session
                        if session is None:
                            if harness == "claude":
                                session = args[args.index("--session-id") + 1]
                                return "Apply? (yes/no)"
                            session = "fixture-session"
                            (root / "result").write_text("Apply? (yes/no)")
                            return json.dumps(dict(type="thread.started", thread_id=session))
                        self.assertIn(session, args)
                        sent.append(args[-1])
                        (root / "result").write_text(args[-1])
                        return args[-1]

                    with patch.object(fixture, "command", agent):
                        self.assertEqual(fixture.invoke(reply=reply), expected[-1])
                    self.assertEqual(sent, expected)

    def test_empty_reply_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            fixture = runner.Fixture(Path(tmp), "claude", "to-pr", ("pr",), None)
            for reply in ("", ["yes", " "]):
                with self.subTest(reply=reply), patch.object(fixture, "command") as command:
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
