from pathlib import Path
import subprocess
import tempfile
import unittest

SKILL = Path(__file__).resolve().parents[1] / "skills/setup-vexelion-workspace"
SCRIPT = SKILL / "scripts/prepare-workspace.sh"


class PrepareWorkspace(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.project = Path(temp.name) / "My Project"
        self.project.mkdir()
        self.agents = self.project / "AGENTS.md"
        self.claude = self.project / "CLAUDE.md"

    def prepare(self, *args, success=True):
        result = subprocess.run(["bash", SCRIPT, *args], cwd=self.project,
                                capture_output=True, text=True)
        self.assertEqual(result.returncode == 0, success, result.stderr)

    def test_fresh_defaults_share_instructions_and_leave_licensing_undecided(self):
        self.prepare()
        self.assertEqual((self.project / "README.md").read_text(), "# My Project\n")
        self.assertEqual((self.project / ".gitignore").read_text(), ".DS_Store\n")
        self.assertFalse(self.agents.is_symlink())
        self.assertEqual(self.agents.read_bytes(), (SKILL / "templates/AGENTS.md").read_bytes())
        self.assertEqual(self.claude.readlink(), Path("AGENTS.md"))
        self.assertEqual(list(self.project.glob("LICENSE*")), [])

    def test_resume_links_to_existing_claude_and_preserves_edits_on_rerun(self):
        self.claude.write_text("Local instructions\n")
        readme = self.project / "README.md"
        readme.symlink_to("intro.md")
        self.prepare()
        self.assertEqual(self.agents.readlink(), Path("CLAUDE.md"))
        self.assertEqual(self.agents.read_text(), "Local instructions\n")
        self.claude.write_text("Updated instructions\n")
        ignore = self.project / ".gitignore"
        ignore.write_text("build/\n")
        self.prepare()
        self.assertEqual(self.agents.readlink(), Path("CLAUDE.md"))
        self.assertEqual(self.agents.read_text(), "Updated instructions\n")
        self.assertEqual(readme.readlink(), Path("intro.md"))
        self.assertFalse(readme.exists())
        self.assertEqual(ignore.read_text(), "build/\n")

    def test_independent_instructions_remain_separate(self):
        self.agents.write_text("Codex\n")
        self.claude.write_text("Claude\n")
        self.prepare()
        for path, original in ((self.agents, "Codex\n"), (self.claude, "Claude\n")):
            self.assertFalse(path.is_symlink())
            self.assertEqual(path.read_text(), original)

    def test_repair_broken_instruction_link_before_resuming(self):
        self.agents.symlink_to("guide.md")
        self.prepare(success=False)
        self.assertEqual(list(self.project.iterdir()), [self.agents])
        (self.project / "guide.md").write_text("Team guide\n")
        self.prepare()
        self.assertEqual(self.agents.readlink(), Path("guide.md"))
        self.assertEqual(self.claude.readlink(), Path("AGENTS.md"))
        self.assertEqual(self.claude.read_text(), "Team guide\n")

    def check_approved_license(self, *replacement):
        draft = self.project / ".vexelion-license.tmp"
        terms = (SKILL / "templates/MIT.txt").read_text().replace(
            "<year> <holder>", "2026 Example Org")
        draft.write_text(terms)
        self.prepare("license", *replacement)
        self.prepare()
        license_file = self.project / "LICENSE"
        self.assertEqual(list(self.project.glob("LICENSE*")), [license_file])
        self.assertEqual(license_file.read_text(), terms)
        self.assertFalse(draft.exists())

    def test_approved_license_matches_preview_after_rerun(self):
        self.check_approved_license()

    def test_legacy_placeholder_requires_explicit_replacement(self):
        legacy = self.project / "LICENSE.md"
        legacy.touch()
        self.prepare()
        self.assertEqual(legacy.read_bytes(), b"")
        draft = self.project / ".vexelion-license.tmp"
        draft.write_text("Pending terms\n")
        self.prepare("license", success=False)
        self.assertEqual(legacy.read_bytes(), b"")
        self.assertFalse((self.project / "LICENSE").exists())
        self.assertEqual(draft.read_text(), "Pending terms\n")

    def test_approved_legacy_replacement_leaves_only_extensionless_license(self):
        (self.project / "LICENSE.md").touch()
        self.check_approved_license("LICENSE.md")

    def test_approved_replacement_of_empty_extensionless_license(self):
        (self.project / "LICENSE").touch()
        self.check_approved_license("LICENSE")

    def test_terms_added_since_approval_are_never_overwritten(self):
        license_file = self.project / "LICENSE.md"
        license_file.write_text("Existing terms\n")
        draft = self.project / ".vexelion-license.tmp"
        draft.write_text("Proposed terms\n")
        self.prepare("license", "LICENSE.md", success=False)
        self.assertEqual(license_file.read_text(), "Existing terms\n")
        self.assertFalse((self.project / "LICENSE").exists())
        self.assertEqual(draft.read_text(), "Proposed terms\n")

    def test_empty_draft_cannot_create_a_license(self):
        (self.project / ".vexelion-license.tmp").write_text("  \n")
        self.prepare("license", success=False)
        self.assertEqual(list(self.project.glob("LICENSE*")), [])
