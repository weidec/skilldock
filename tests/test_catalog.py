import io
import json
import re
import tempfile
import unittest
import zipfile
from pathlib import Path

from skilldock.catalog import (
    NAME_RE,
    Catalog,
    SkillError,
    _parse_scalar,
    _parse_yaml_subset,
    load_skill,
    split_frontmatter,
)
from tests.support import EXPECTED_SKILLS, SKILLS_DIR


class FrontmatterTests(unittest.TestCase):
    def test_scalars(self):
        self.assertEqual(_parse_scalar('"hello"'), "hello")
        self.assertEqual(_parse_scalar("'it''s'"), "it's")
        self.assertEqual(_parse_scalar("[会议, 纪要, 行动项]"), ["会议", "纪要", "行动项"])
        self.assertEqual(_parse_scalar("plain text"), "plain text")

    def test_nested_map_and_block_scalar(self):
        data = _parse_yaml_subset(
            "name: demo\n"
            "description: >\n"
            "  first line\n"
            "  second line\n"
            "metadata:\n"
            "  title: 示例\n"
            "  tags: [a, b]\n"
            "  version: \"1.2.3\"\n"
        )
        self.assertEqual(data["name"], "demo")
        self.assertEqual(data["description"], "first line second line\n")
        self.assertEqual(data["metadata"]["title"], "示例")
        self.assertEqual(data["metadata"]["tags"], ["a", "b"])
        self.assertEqual(data["metadata"]["version"], "1.2.3")

    def test_split_requires_frontmatter(self):
        with self.assertRaises(SkillError):
            split_frontmatter("# no frontmatter")
        with self.assertRaises(SkillError):
            split_frontmatter("---\nname: x\n")
        front, body = split_frontmatter("---\nname: x\n---\n\n# Body\n")
        self.assertEqual(front["name"], "x")
        self.assertEqual(body, "# Body")


class BundledCatalogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = Catalog([SKILLS_DIR])

    def test_all_bundled_skills_load(self):
        self.assertEqual(self.catalog.warnings, [])
        self.assertEqual(len(self.catalog), 12)
        self.assertEqual({s.name for s in self.catalog.all()}, EXPECTED_SKILLS)
        for skill in self.catalog.all():
            with self.subTest(skill=skill.name):
                self.assertRegex(skill.name, NAME_RE)
                self.assertLessEqual(len(skill.name), 64)
                self.assertTrue(skill.description)
                self.assertLessEqual(len(skill.description), 1024)
                self.assertGreater(len(skill.body), 1200)
                self.assertEqual(skill.license, "MIT")
                self.assertTrue(skill.title)
                self.assertTrue(skill.category)
                self.assertTrue(skill.tags)
                self.assertGreaterEqual(len(skill.files) + 0, 0)

    def test_four_categories_with_expected_counts(self):
        cats = self.catalog.categories()
        self.assertEqual([c["name"] for c in cats], ["沟通表达", "思考分析", "产品与汇报", "效率方法"])
        self.assertEqual([c["count"] for c in cats], [4, 3, 3, 2])

    def test_five_supporting_reference_files(self):
        with_files = {s.name: [f["path"] for f in s.files] for s in self.catalog.all() if s.files}
        self.assertEqual(
            set(with_files),
            {"meeting-notes", "research-synthesis", "data-analysis", "slide-outline", "contract-review"},
        )
        self.assertIn("references/follow-up-email-example.md", with_files["meeting-notes"])
        self.assertIn("references/evidence-grading.md", with_files["research-synthesis"])
        self.assertIn("references/analysis-playbook.md", with_files["data-analysis"])
        self.assertIn("references/story-arcs.md", with_files["slide-outline"])
        self.assertIn("references/clause-checklist.md", with_files["contract-review"])

    def test_search_english_chinese_and_body(self):
        contract_hits = [s.name for s in self.catalog.search("合同")]
        self.assertEqual(contract_hits[0], "contract-review")
        self.assertIn("email-drafting", contract_hits)  # body match is ranked after the title hit
        self.assertEqual([s.name for s in self.catalog.search("contract")], ["contract-review"])
        self.assertEqual([s.name for s in self.catalog.search("提示词")][0], "prompt-polish")
        meeting = [s.name for s in self.catalog.search("会议")]
        self.assertEqual(meeting[0], "meeting-notes")
        self.assertIn("weekly-report", meeting)  # body match
        self.assertEqual(self.catalog.search("zzzz-nothing"), [])
        self.assertEqual(len(self.catalog.search("")), 12)

    def test_search_category_and_tag_filters(self):
        self.assertEqual(len(self.catalog.search(category="沟通表达")), 4)
        self.assertTrue(all(s.category == "沟通表达" for s in self.catalog.search(category="沟通表达")))
        tagged = [s.name for s in self.catalog.search(tag="CSV")]
        self.assertEqual(tagged, ["data-analysis"])
        combined = [s.name for s in self.catalog.search("会议", category="产品与汇报")]
        self.assertEqual(combined, ["weekly-report"])

    def test_multi_term_is_and(self):
        self.assertEqual([s.name for s in self.catalog.search("合同 风险 审阅")], ["contract-review"])
        self.assertEqual(len(self.catalog.search("合同 风险")), 4)
        self.assertEqual(self.catalog.search("合同 提示词"), [])

    def test_zip_skill(self):
        data = self.catalog.zip_skill("meeting-notes")
        self.assertEqual(data[:2], b"PK")
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            names = zf.namelist()
            self.assertIn("meeting-notes/SKILL.md", names)
            self.assertIn("meeting-notes/references/follow-up-email-example.md", names)
            raw = zf.read("meeting-notes/SKILL.md").decode("utf-8")
            self.assertTrue(raw.startswith("---\nname: meeting-notes\n"))
            self.assertEqual(zf.testzip(), None)
        self.assertEqual(data, self.catalog.zip_skill("meeting-notes"))  # deterministic

    def test_zip_all_has_manifest_and_every_skill(self):
        data = self.catalog.zip_all({"generator": "tests"})
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            names = zf.namelist()
            manifest = json.loads(zf.read("skilldock-manifest.json").decode("utf-8"))
            self.assertEqual(manifest["generator"], "tests")
            self.assertEqual(len(manifest["skills"]), 12)
            self.assertEqual(len([n for n in names if n.endswith("/SKILL.md")]), 12)
            self.assertEqual(len([n for n in names if "/references/" in n]), 5)
            self.assertEqual(zf.testzip(), None)

    def test_file_path_and_traversal_blocked(self):
        path = self.catalog.file_path("meeting-notes", "references/follow-up-email-example.md")
        self.assertTrue(path.is_file())
        for bad in [
            "../email-drafting/SKILL.md",
            "references/../../email-drafting/SKILL.md",
            "/etc/passwd",
            "C:/Windows/win.ini",
            "references\\follow-up-email-example.md",
            "references//follow-up-email-example.md",
            "",
            "no-such-file.md",
            "SKILL.md/../SKILL.md",
            "references/./follow-up-email-example.md",
        ]:
            with self.subTest(path=bad):
                with self.assertRaises(SkillError):
                    self.catalog.file_path("meeting-notes", bad)
        with self.assertRaises(SkillError):
            self.catalog.file_path("missing-skill", "SKILL.md")

    def test_missing_skill_raises(self):
        with self.assertRaises(SkillError):
            self.catalog.zip_skill("nope")


def write_skill(root: Path, name: str, description: str = "A custom skill.", body: str = "# Custom\n\nDo the thing.\n") -> Path:
    folder = root / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "SKILL.md").write_text(
        f"---\nname: {name}\ndescription: {description}\nlicense: MIT\nmetadata:\n  title: {name} title\n  category: 自定义\n  tags: [x, y]\n  order: \"99\"\n---\n\n{body}",
        encoding="utf-8",
    )
    return folder


class CustomCatalogTests(unittest.TestCase):
    def test_extra_directory_adds_and_overrides(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_skill(root, "my-skill")
            override = write_skill(root, "meeting-notes", body="# Overridden\n\nCustom body overrides bundled skill.\n")
            (override / "notes.txt").write_text("hello\n", encoding="utf-8")
            catalog = Catalog([SKILLS_DIR, root])
            self.assertEqual(len(catalog), 13)
            self.assertEqual(catalog.get("my-skill").title, "my-skill title")
            self.assertEqual(catalog.get("my-skill").source, "custom")
            self.assertEqual(catalog.get("meeting-notes").source, "custom")
            self.assertIn("Custom body overrides", catalog.get("meeting-notes").body)
            notes_file = catalog.get("meeting-notes").files
            self.assertEqual([f["path"] for f in notes_file], ["notes.txt"])
            self.assertIn(notes_file[0]["size"], (6, 7))
            self.assertTrue(any("overrides" in w for w in catalog.warnings))

    def test_invalid_skills_become_warnings_not_crashes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_skill(root, "Good-Skill")  # invalid name
            mismatch = root / "wrong-folder"
            mismatch.mkdir()
            (mismatch / "SKILL.md").write_text("---\nname: right-name\ndescription: x\n---\n\nBody\n", encoding="utf-8")
            (root / "empty").mkdir()
            (root / "empty" / "SKILL.md").write_text("no frontmatter", encoding="utf-8")
            write_skill(root, "valid-one")
            catalog = Catalog([SKILLS_DIR, root])
            self.assertIn("valid-one", catalog.skills)
            self.assertEqual(len(catalog.warnings), 3)
            self.assertEqual(len(catalog), 13)

    def test_loader_validation_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / "bad-desc"
            folder.mkdir()
            (folder / "SKILL.md").write_text("---\nname: bad-desc\n---\n\nBody\n", encoding="utf-8")
            with self.assertRaisesRegex(SkillError, "description"):
                load_skill(folder)
            folder2 = root / "wrong"
            folder2.mkdir()
            (folder2 / "SKILL.md").write_text("---\nname: other\ndescription: x\n---\n\nBody\n", encoding="utf-8")
            with self.assertRaisesRegex(SkillError, "folder name"):
                load_skill(folder2)
            folder3 = root / "no-body"
            folder3.mkdir()
            (folder3 / "SKILL.md").write_text("---\nname: no-body\ndescription: x\n---\n", encoding="utf-8")
            with self.assertRaisesRegex(SkillError, "instructions"):
                load_skill(folder3)
            long_desc = "x" * 1025
            folder4 = write_skill(root, "too-long", description=long_desc)
            with self.assertRaisesRegex(SkillError, "1024"):
                load_skill(folder4)

    def test_symlink_directories_are_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            outside = write_skill(Path(tmp) / "outside", "linked-skill")
            link = root / "linked-skill"
            try:
                link.symlink_to(outside, target_is_directory=True)
            except (OSError, NotImplementedError):
                self.skipTest("symlinks are not available on this account")
            catalog = Catalog([SKILLS_DIR, root])
            self.assertNotIn("linked-skill", catalog.skills)
            self.assertTrue(any("symlink" in w for w in catalog.warnings))

    def test_symlink_file_is_not_listed_or_served(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = write_skill(root, "link-file")
            secret = Path(tmp) / "secret.txt"
            secret.write_text("secret", encoding="utf-8")
            try:
                (folder / "leak.txt").symlink_to(secret)
            except (OSError, NotImplementedError):
                self.skipTest("symlinks are not available on this account")
            catalog = Catalog([SKILLS_DIR, root])
            skill = catalog.get("link-file")
            self.assertEqual(skill.files, [])
            with self.assertRaises(SkillError):
                catalog.file_path("link-file", "leak.txt")


if __name__ == "__main__":
    unittest.main()
