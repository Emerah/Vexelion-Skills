import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "initialize-workspace.sh"
LOCK = json.loads((ROOT / "skills-lock.json").read_text())
MATT = sorted(name for name, entry in LOCK["skills"].items()
              if entry["source"] == "mattpocock/skills")
SETUP = "setup-vexelion-workspace"


class InitializeWorkspace(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.project = root / "My Project"
        self.project.mkdir()
        self.bin = root / "bin"
        self.bin.mkdir()
        self.log = root / "calls"
        self.log.touch()
        for tool in ("node", "mktemp", "rm"):
            (self.bin / tool).symlink_to(shutil.which(tool))
        self.stub("gh", """
[[ $1 == auth && $2 == status && $AUTH == ok ]] || exit 1
echo "  - Token scopes: $SCOPES" >&2
""")
        self.stub("git", """
echo "git $*" >> "$LOG"
/bin/mkdir .git
""")
        self.stub("npx", """
echo "npx $*" >> "$LOG"
if read -r line; then exit 2; fi
[[ $4 != "$FAIL" ]] || exit 3
if [[ $4 == "$SKIP" ]]; then exit 0; fi
node - "$4" <<'JS'
const fs = require('node:fs');
const name = process.argv[2] === 'mattpocock/skills' ? 'tdd' : 'setup-vexelion-workspace';
const dir = '.agents/skills/' + name;
fs.mkdirSync(dir, {recursive: true});
fs.mkdirSync('.claude/skills', {recursive: true});
fs.writeFileSync(dir + '/SKILL.md', 'installed');
fs.symlinkSync('../../' + dir, '.claude/skills/' + name);
const file = 'skills-lock.json';
const lock = fs.existsSync(file) ? JSON.parse(fs.readFileSync(file)) : {version: 2, skills: {}};
lock.skills[name] = {source: process.argv[2], commit: process.env.REVISION};
fs.writeFileSync(file, JSON.stringify(lock));
JS
""")

    def stub(self, name, body):
        path = self.bin / name
        path.write_text("#!/bin/bash\nset -e\n" + body)
        path.chmod(0o755)

    def initialize(self, success=True, **overrides):
        env = dict(os.environ, PATH=str(self.bin), LOG=str(self.log), AUTH="ok",
                   SCOPES="'gist', 'repo', 'workflow'", REVISION="first", FAIL="")
        env.update(overrides)
        defaults = [self.project / name for name in ("README.md", ".gitignore", "AGENTS.md",
                                                    "LICENSE", "LICENSE.md",
                                                    "CLAUDE.md", "ARCHITECTURE.md",
                                                    "CODING_STANDARDS.md", "SELF_LEARNING.md")]
        absent = [path for path in defaults if not os.path.lexists(path)]
        result = subprocess.run(["/bin/bash"], input=SCRIPT.read_text(), text=True,
                                cwd=self.project, env=env, capture_output=True, timeout=15)
        output = result.stdout + result.stderr
        self.assertEqual(result.returncode == 0, success, output)
        for path in absent:
            self.assertFalse(os.path.lexists(path), f"Installer created {path.name}")
        if success:
            self.assertTrue(result.stdout.strip().endswith("/" + SETUP), output)
        else:
            self.assertNotIn("Next", output)
        return output

    def test_fresh_project(self):
        self.initialize()
        flags = "--agent claude-code codex --project --symlink --yes --no-config"
        self.assertEqual(len(MATT), 25)
        self.assertEqual(self.log.read_text().splitlines(), [
            "git init -b main",
            f"npx --yes skills add mattpocock/skills --skill {' '.join(MATT)} {flags}",
            f"npx --yes skills add Emerah/Vexelion-Skills --skill * {flags}",
        ])
        skills = json.loads((self.project / "skills-lock.json").read_text())["skills"]
        self.assertEqual(skills["tdd"]["source"], "mattpocock/skills")
        self.assertEqual(skills[SETUP]["source"], "Emerah/Vexelion-Skills")
        for name in ("tdd", SETUP):
            link = self.project / ".claude/skills" / name
            self.assertTrue(link.is_symlink())
            self.assertEqual((link / "SKILL.md").read_text(), "installed")

    def test_existing_files_and_git_worktree(self):
        names = [".git", ".gitignore", "README.md", "LICENSE", "LICENSE.md", "ARCHITECTURE.md",
                 "CODING_STANDARDS.md", "SELF_LEARNING.md", "AGENTS.md", "CLAUDE.md"]
        for name in names:
            (self.project / name).write_text(name)
        self.initialize()
        for name in names:
            self.assertEqual((self.project / name).read_text(), name)
        self.assertNotIn("git ", self.log.read_text())

    def test_single_guide(self):
        for real, link in [("CLAUDE.md", "AGENTS.md"), ("AGENTS.md", "CLAUDE.md")]:
            (self.project / real).write_text("mine")
            self.initialize()
            self.assertEqual((self.project / real).read_text(), "mine")
            (self.project / link).symlink_to(real)
            self.initialize()
            self.assertEqual(os.readlink(self.project / link), real)
            self.assertEqual((self.project / link).read_text(), "mine")
            (self.project / link).unlink()
            (self.project / real).unlink()

    def test_rerun_repairs_missing_skills_and_preserves_edits(self):
        self.initialize()
        skill = self.project / ".agents/skills/tdd/SKILL.md"
        skill.write_text("mine")
        (self.project / ".claude/skills/tdd").unlink()
        shutil.rmtree(self.project / ".agents/skills" / SETUP)
        self.initialize(REVISION="second")
        self.assertEqual((self.project / ".claude/skills/tdd/SKILL.md").read_text(), "mine")
        self.assertEqual((self.project / ".claude/skills" / SETUP / "SKILL.md").read_text(), "installed")
        skills = json.loads((self.project / "skills-lock.json").read_text())["skills"]
        self.assertEqual(skills["tdd"]["commit"], "first")
        self.assertEqual(skills[SETUP]["commit"], "second")
        self.assertEqual(self.log.read_text().count("git "), 1)

    def test_missing_tools(self):
        for name in ("git", "node", "npx", "gh"):
            (self.bin / name).unlink()
        output = self.initialize(False)
        for fix in ("git-scm.com", "nodejs.org", "npx", "cli.github.com"):
            self.assertIn(fix, output)
        self.assertEqual(list(self.project.iterdir()), [])

    def test_auth_and_scope_failures(self):
        for env, fix in [({"AUTH": "failed"}, "gh auth login"),
                         ({"SCOPES": "'public_repo', 'repo:status'"}, "gh auth refresh"),
                         ({"SCOPES": ""}, "gh auth refresh")]:
            self.assertIn(fix, self.initialize(False, **env))
            self.assertEqual(list(self.project.iterdir()), [])
            self.assertEqual(self.log.read_text(), "")

    def test_failed_install_stops(self):
        self.initialize(False, FAIL="mattpocock/skills")
        self.assertNotIn("Emerah/", self.log.read_text())
        self.initialize()

    def test_license_link_survives_failure_and_retry(self):
        terms = self.project / "LICENSE.md"
        terms.write_text("Existing terms")
        link = self.project / "LICENSE"
        link.symlink_to(terms.name)
        for failure in ("Emerah/Vexelion-Skills", ""):
            self.initialize(success=not failure, FAIL=failure)
            self.assertEqual(os.readlink(link), terms.name)
            self.assertEqual(terms.read_text(), "Existing terms")

    def test_incomplete_pack_stops(self):
        output = self.initialize(False, SKIP="Emerah/Vexelion-Skills")
        self.assertIn(SETUP, output)
        self.assertFalse((self.project / "skills-lock.json").exists())

    def test_unchanged_rerun_keeps_existing_lock_entries(self):
        lock = self.project / "skills-lock.json"
        other = {"source": "local", "commit": "mine"}
        lock.write_text(json.dumps({"version": 2, "skills": {"other": other}}))
        self.initialize()
        before = lock.read_bytes()
        self.assertEqual(json.loads(before)["skills"]["other"], other)
        self.initialize(REVISION="second")
        self.assertEqual(lock.read_bytes(), before)
