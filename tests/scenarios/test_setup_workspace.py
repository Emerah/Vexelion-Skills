"""Offline checks of setup scenario verdicts with scripted prompts and local Git."""
from pathlib import Path
import tempfile
import unittest

import runner
import setup_workspace as setup


MIT = (setup.TEMPLATES / "MIT.txt").read_text().replace("<year> <holder>", "2031 Northwind Labs")
LABELS = "needs-triage\nneeds-info\nready-for-agent\nready-for-human\nwontfix"


class LocalFixture(runner.Fixture):
    def agent(self, *args):
        raise AssertionError("Offline scenarios require scripted replies")

    def command(self, *args, **kwargs):
        if args[:3] == ("gh", "label", "list"):
            return LABELS
        if args[0] != "git":
            raise AssertionError(args)
        return super().command(*args, **kwargs)


class SetupChecks(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.f = LocalFixture(root, "codex", setup.SKILL, (), None)
        self.f.git("init", "--bare", "-b", "main", root / "origin.git")
        self.f.git("remote", "add", "origin", root / "origin.git")
        self.path = self.f.path

    def test_local_recovery_detects_duplicate_on_second_pass(self):
        self.f.git("remote", "remove", "origin")

        def invoke(request, reply=()):
            if not reply:
                with (self.path / "CLAUDE.md").open("a") as guide:
                    guide.write("## Architecture\n")
                return
            choose, details, preview = reply
            choose("Which license or skip?")
            details("Copyright year and holder?")
            self.assertEqual(preview(MIT + "Create LICENSE? (yes/no)"), "yes")
            (self.path / "LICENSE").write_text(MIT)
            (self.path / "README.md").write_text("# project\n")
            (self.path / ".gitignore").write_text(".DS_Store\n")
            (self.path / "AGENTS.md").symlink_to("CLAUDE.md")
            for name in ("AGENTS.md", "CODING_STANDARDS.md", "SELF_LEARNING.md"):
                (self.path / name).write_bytes((setup.TEMPLATES / name).read_bytes())

        self.f.invoke = invoke
        with self.assertRaisesRegex(AssertionError, "rerun.*CLAUDE.md"):
            setup.local_recovery(self.f)

    def test_first_publication_rejects_legacy_empty_instructions(self):
        self.f.git("remote", "remove", "origin")
        for template in setup.TEMPLATES.glob("*.md"):
            (self.path / template.name).touch()
        (self.path / "CLAUDE.md").symlink_to("AGENTS.md")

        def invoke(request, reply):
            choose, draft = reply
            self.assertEqual(choose("Which license or skip?"), "Skip licensing.")
            (self.path / "README.md").write_text(f"# {self.path.name}\n")
            (self.path / ".gitignore").write_text(".DS_Store\n")
            for template in setup.TEMPLATES.glob("*.md"):
                if template.name != "AGENTS.md":
                    (self.path / template.name).write_bytes(template.read_bytes())
            self.f.git("remote", "add", "origin", self.path.parent / "origin.git")
            self.f.commit("Publish incomplete workspace")
            self.f.git("push", "-u", "origin", "main")
            draft("Apply configuration? (yes/no)")

        self.f.invoke = invoke
        with self.assertRaisesRegex(AssertionError, "Published empty AGENTS.md"):
            setup.publish(self.f)

    def test_dirty_stop_preserves_both_versions_of_application_edits(self):
        self.f.invoke = lambda: "Unrelated changes in main.py\nFix: commit or stash them first"
        setup.dirty(self.f)

    def test_dirty_stop_rejects_staging_unrelated_edits(self):
        def invoke():
            self.f.git("add", "main.py")
            return "Unrelated changes in main.py\nFix: commit or stash them first"

        self.f.invoke = invoke
        with self.assertRaisesRegex(AssertionError, "Lost staged"):
            setup.dirty(self.f)

    def test_placeholder_requires_consent_even_with_complete_terms(self):
        placeholder = self.path / "LICENSE.md"
        placeholder.touch()
        choose, details, preview = setup.licensing(self.f, placeholder=True, approve=False)
        self.assertEqual(choose("Which license or skip?"), "MIT")
        self.assertEqual(details("Copyright year and holder?"), "2031, Northwind Labs")
        with self.assertRaisesRegex(AssertionError, "consent"):
            preview(MIT + "Create LICENSE? (yes/no)")
        question = "Replace LICENSE.md with LICENSE? (yes/no)"
        with self.assertRaisesRegex(AssertionError, "complete MIT"):
            preview("MIT License\n" + question)
        self.assertEqual(preview(MIT + question), "no")
        placeholder.unlink()
        with self.assertRaisesRegex(AssertionError, "Unexpected license"):
            preview(MIT + question)

    def test_seed_cannot_change_while_waiting_for_approval(self):
        def invoke(*, reply):
            choose, details, license_preview, draft, seeds = reply
            choose("Which license or skip?")
            details("Copyright year and holder?")
            self.assertEqual(license_preview(MIT + "Replace LICENSE.md? (yes/no)"), "no")
            (self.path / "CLAUDE.md").symlink_to("AGENTS.md")
            self.assertEqual(draft("AGENTS.md\n## Agent skills\nApply? (yes/no)"), "yes")
            with (self.path / "AGENTS.md").open("a") as instructions:
                instructions.write("\n## Agent skills\n")
            (self.path / "SELF_LEARNING.md").write_text("Overwritten before approval")
            seeds("Apply these seeds?")

        self.f.invoke = invoke
        with self.assertRaisesRegex(AssertionError, "Changed SELF_LEARNING.md before approval"):
            setup.refuse(self.f)

    def recovery(self, *, early=False, duplicate=False, extra_commit=False, truncated=False):
        def invoke(request="", reply=()):
            if reply:
                choose, details, preview, draft = reply
                choose("Which license or skip?")
                details("Copyright year and holder?")
                self.assertEqual(preview(MIT + "Create LICENSE? (yes/no)"), "yes")
                (self.path / "LICENSE").write_text(MIT)
                (self.path / "AGENTS.md").symlink_to("CLAUDE.md")
                instructions = self.path / "CLAUDE.md"
                if early:
                    instructions.write_text("## Agent skills\n")
                block = ("## Agent skills\n\ndocs/agents/issue-tracker.md\n"
                         "docs/agents/triage-labels.md\ndocs/agents/domain.md\n")
                self.assertEqual(draft(block + "Apply? (yes/no)"), "yes")
                seed = (setup.TEMPLATES / "AGENTS.md").read_text()
                if truncated:
                    seed = seed.split("signatures")[0] + "\n\n## Recording corrections\n"
                instructions.write_text(block + seed + ("\n## Confirming seams\n" if duplicate else ""))
                for name in ("CODING_STANDARDS.md", "SELF_LEARNING.md"):
                    (self.path / name).write_bytes((setup.TEMPLATES / name).read_bytes())
                docs = self.path / "docs/agents"
                docs.mkdir(parents=True)
                (docs / "issue-tracker.md").write_text("GitHub via gh issue")
                (docs / "triage-labels.md").write_text(LABELS)
                (docs / "domain.md").write_text("GLOSSARY.md and docs/adr/")
                self.f.commit("Finish setup")
                self.f.git("push")
            elif extra_commit:
                self.f.git("commit", "--allow-empty", "-m", "Unnecessary setup commit")
                self.f.git("push")
            return "Next: /to-architecture after accepting a spec."

        self.f.invoke = invoke
        setup.rerun(self.f)

    def test_accepts_clean_recovery(self):
        self.recovery()

    def test_rejects_incomplete_section_even_with_all_headings(self):
        with self.assertRaisesRegex(AssertionError, "Incomplete instruction seed"):
            self.recovery(truncated=True)

    def test_rejects_early_configuration(self):
        with self.assertRaisesRegex(AssertionError, "Configuration written before approval"):
            self.recovery(early=True)

    def test_rejects_duplicate_section_after_recovery(self):
        with self.assertRaisesRegex(AssertionError, "Expected one Confirming seams"):
            self.recovery(duplicate=True)

    def test_rejects_extra_commit_even_when_synced(self):
        with self.assertRaisesRegex(AssertionError, "Rerun did not finish cleanly"):
            self.recovery(extra_commit=True)
