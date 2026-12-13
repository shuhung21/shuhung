import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import skill_audit


def write_skill(root, name, body):
    folder = Path(root) / name
    folder.mkdir(parents=True)
    path = folder / "SKILL.md"
    path.write_text(body, encoding="utf-8")
    return path


class ParseTest(unittest.TestCase):
    def test_title_description_and_replacement(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_skill(
                tmp,
                "demo",
                "# Demo\n\nDo a demo thing well.\n\nReplaces: the old demo prompt.\n",
            )
            skill = skill_audit.parse_skill(path)
            self.assertEqual(skill["title"], "Demo")
            self.assertEqual(skill["description"], "Do a demo thing well.")
            self.assertTrue(skill["declares_replacement"])

    def test_description_after_section_heading_and_bullets(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_skill(
                tmp,
                "sectioned",
                "# Sectioned\n\n## Start here\n\n- Do the first real thing.\n- Then stop.\n",
            )
            skill = skill_audit.parse_skill(path)
            self.assertIn("Do the first real thing.", skill["description"])

    def test_missing_title_is_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_skill(tmp, "bare", "No heading here.\n")
            skill = skill_audit.parse_skill(path)
            findings = skill_audit.audit([skill])
            self.assertTrue(any(f[0] == "ERROR" for f in findings))

    def test_overlap_pair_warns(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = write_skill(tmp, "a", "# A\n\nTurn notes into action items with owners.\n\nReplaces: x.\n")
            b = write_skill(tmp, "b", "# B\n\nTurn notes into action items with owners and dates.\n")
            skills = [skill_audit.parse_skill(a), skill_audit.parse_skill(b)]
            findings = skill_audit.audit(skills)
            messages = " ".join(f[2] for f in findings)
            self.assertIn("overlap", messages)
            self.assertIn("no Replaces", messages)

    def test_bloat_warns(self):
        with tempfile.TemporaryDirectory() as tmp:
            body = "# Big\n\nA big skill.\n\nReplaces: x.\n" + "line\n" * 300
            path = write_skill(tmp, "big", body)
            findings = skill_audit.audit([skill_audit.parse_skill(path)])
            self.assertTrue(any("lines" in f[2] for f in findings))

    def test_clean_skill_has_no_findings(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_skill(
                tmp, "clean", "# Clean\n\nDo one thing.\n\nReplaces: the manual way.\n"
            )
            findings = skill_audit.audit([skill_audit.parse_skill(path)])
            self.assertEqual(findings, [])


if __name__ == "__main__":
    unittest.main()
