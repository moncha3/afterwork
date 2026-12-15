import json
import re
import subprocess
import sys
import unittest
from pathlib import Path

from afterwork import __version__
from tools import skill

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills" / "afterwork"
LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")


def frontmatter(text):
    """The small YAML subset the Agent Skills format needs: scalars and one nested map."""
    _, block, body = text.split("---\n", 2)
    fields, parent = {}, None
    for line in block.splitlines():
        key, _, value = line.strip().partition(":")
        value = value.strip().strip('"')
        if line.startswith("  "):
            fields[parent][key] = value
        elif value:
            fields[key] = value
        else:
            parent = key
            fields[key] = {}
    return fields, body


def anchors(text):
    return {
        re.sub(r"[^\w\- ]", "", title.lower()).replace(" ", "-")
        for title in re.findall(r"^#+ (.+)$", text, re.M)
    }


class TestSkill(unittest.TestCase):
    def setUp(self):
        self.text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        self.fields, self.body = frontmatter(self.text)

    def test_frontmatter_follows_the_agent_skills_format(self):
        name = self.fields["name"]
        self.assertEqual(name, SKILL.name)
        self.assertRegex(name, r"^[a-z0-9]+(-[a-z0-9]+)*$")
        self.assertLessEqual(len(name), 64)
        self.assertTrue(0 < len(self.fields["description"]) <= 1024)
        self.assertTrue(0 < len(self.fields["compatibility"]) <= 500)
        self.assertLessEqual(
            set(self.fields),
            {"name", "description", "license", "compatibility", "metadata", "allowed-tools"},
        )
        self.assertLess(len(self.text.splitlines()), 500)

    def test_every_version_matches_the_program(self):
        plugin = json.loads((ROOT / ".claude-plugin/plugin.json").read_text())
        market = json.loads((ROOT / ".claude-plugin/marketplace.json").read_text())
        (entry,) = market["plugins"]
        found = {
            self.fields["metadata"]["version"],
            plugin["version"],
            market["metadata"]["version"],
            entry["version"],
        }
        self.assertEqual(found, {__version__})
        self.assertEqual({plugin["name"], market["name"], entry["name"]}, {SKILL.name})
        self.assertEqual(entry["source"], "./")
        self.assertTrue(market["owner"]["name"])

    def test_bundled_program_is_built_from_this_source(self):
        self.assertEqual(skill.stale(), [], "run python3 -B tools/skill.py --write")
        out = subprocess.check_output(
            [sys.executable, "-I", "-B", str(skill.BUNDLE), "--version"], text=True, timeout=25
        )
        self.assertEqual(out.strip(), __version__)

    def test_links_resolve_one_level_deep(self):
        pages = [SKILL / "SKILL.md", *sorted((SKILL / "references").glob("*.md"))]
        self.assertEqual(len(pages), 5)
        for page in pages:
            text = page.read_text(encoding="utf-8")
            for target in LINK.findall(text):
                if target.startswith(("http://", "https://")):
                    continue
                path, _, fragment = target.partition("#")
                dest = (page.parent / path).resolve() if path else page
                with self.subTest(page=page.name, target=target):
                    self.assertTrue(dest.is_file())
                    self.assertIn(SKILL, dest.parents)
                    if fragment:
                        self.assertIn(fragment, anchors(dest.read_text(encoding="utf-8")))
        for target in LINK.findall(self.body):
            if "/" in target and not target.startswith("http"):
                self.assertTrue(target.startswith("references/"), target)

    def test_documented_commands_exist(self):
        from afterwork.__main__ import parser

        (commands,) = [a.choices for a in parser()._actions if getattr(a, "choices", None)]
        used = set()
        for page in [SKILL / "SKILL.md", *(SKILL / "references").glob("*.md")]:
            text = page.read_text(encoding="utf-8")
            used |= set(re.findall(r'python3 -I -B "\$AW" ([a-z][a-z-]*)', text))
        self.assertTrue({"tidy", "undo", "run", "changes", "origin"} <= used)
        self.assertLessEqual(used, set(commands))

    def test_skill_carries_its_license_and_interface(self):
        self.assertEqual((SKILL / "LICENSE.txt").read_bytes(), (ROOT / "LICENSE").read_bytes())
        meta = (SKILL / "agents" / "openai.yaml").read_text(encoding="utf-8")
        self.assertIn(f"${SKILL.name} ", meta)
        short = re.search(r'short_description: "([^"]+)"', meta).group(1)
        self.assertTrue(25 <= len(short) <= 64)
        for icon in re.findall(r'icon_\w+: "\./([^"]+)"', meta):
            self.assertTrue((SKILL / icon).is_file(), icon)

    def test_readme_banners_exist(self):
        for name in ("README.md", "README.zh-CN.md"):
            text = (ROOT / name).read_text(encoding="utf-8")
            for asset in re.findall(r'(?:src|srcset)="(docs/[^"]+)"', text):
                self.assertTrue((ROOT / asset).is_file(), asset)


if __name__ == "__main__":
    unittest.main()
