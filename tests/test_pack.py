from pathlib import Path
import unittest

import yaml


PACK = Path(__file__).resolve().parents[1] / "skills"
# The verb-object pattern needs an explicit vocabulary. Extend it for new verbs.
NAME = r"^(?:(?:to|setup|merge|prune|record)-[a-z]+(?:-[a-z]+)*|milestone-review)$"

# Verbatim from #17, "Naming and shared style".
SHARED = {
    "Approval": 'Show the exact change first: the diff, the issue text, or the release notes. Then ask one question, in a paragraph of its own: "<Action> <target>? (yes/no)". Go ahead only on a clear "yes". On any other reply, change nothing and say so. For several items, number them and ask: "Which should I apply? Reply with numbers, `all`, or `none`."',
    "Stop": 'When a precondition fails, stop before changing anything and print two lines: `<what is wrong>` / `Fix: <the command or action that fixes it>`.',
    "Closing report": 'End with these lines, leaving out any that are empty: **Done**: <what changed, with links> / **Skipped**: <what was left out, and why> / **Next**: `/<skill>`: <one-line reason>.',
}


class SkillPack(unittest.TestCase):
    def test_pack(self):
        directories = sorted(path for path in PACK.iterdir() if path.is_dir())
        self.assertTrue(directories, "No skills found in skills/")
        for directory in directories:
            with self.subTest(skill=directory.name):
                self.check_skill(directory)

    def check_skill(self, directory):
        name = directory.name
        self.assertRegex(name, NAME)
        document = (directory / "SKILL.md").read_text()
        self.assertTrue(document.startswith("---\n"), "Missing frontmatter")
        header, separator, body = document[4:].partition("\n---\n")
        self.assertTrue(separator, "Unclosed frontmatter")
        skill = yaml.safe_load(header)
        codex = yaml.safe_load((directory / "agents/openai.yaml").read_text())

        self.assertEqual(skill["name"], name)
        description = skill["description"]
        self.assertIsInstance(description, str)
        self.assertTrue(description.strip())
        self.assertEqual(codex["interface"]["short_description"], description)

        implicit = name in {"record-corrections", "to-github", "to-pr"}
        self.assertIs(codex["policy"]["allow_implicit_invocation"], implicit)
        if implicit:
            self.assertNotIn("disable-model-invocation", skill)
        else:
            self.assertIs(skill["disable-model-invocation"], True)

        for label, wording in SHARED.items():
            self.assertIn(wording, body.splitlines(), f"Expected {label} wording from #17")
