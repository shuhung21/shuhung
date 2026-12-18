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

    def test_frontmatter_only_skill_parses(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_skill(
                tmp,
                "fm",
                "---\nname: Frontmatter Demo\ndescription: Do a demo thing well.\n---\n\nBody text.\n\nReplaces: the old demo prompt.\n",
            )
            skill = skill_audit.parse_skill(path)
            self.assertEqual(skill["title"], "Frontmatter Demo")
            self.assertEqual(skill["description"], "Do a demo thing well.")
            findings = skill_audit.audit([skill])
            self.assertEqual(findings, [])

    def test_frontmatter_description_wins_and_feeds_overlap(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = write_skill(
                tmp,
                "a",
                "---\nname: A\ndescription: Turn notes into action items with owners.\n---\n\n# A\n\nUnrelated body paragraph.\n\nReplaces: x.\n",
            )
            b = write_skill(
                tmp, "b", "# B\n\nTurn notes into action items with owners and dates.\n"
            )
            skills = [skill_audit.parse_skill(a), skill_audit.parse_skill(b)]
            self.assertEqual(
                skills[0]["description"], "Turn notes into action items with owners."
            )
            messages = " ".join(f[2] for f in skill_audit.audit(skills))
            self.assertIn("overlap", messages)

    def test_unclosed_frontmatter_falls_back_to_heading(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_skill(
                tmp,
                "broken",
                "---\nname: Never Closed\n\n# Real Title\n\nReal description.\n\nReplaces: x.\n",
            )
            skill = skill_audit.parse_skill(path)
            self.assertEqual(skill["title"], "Real Title")
            self.assertEqual(skill["description"], "Real description.")

    def test_skill_yaml_description_used_without_frontmatter(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_skill(
                tmp, "yamlonly", "# Yaml Only\n\nBody paragraph here.\n\nReplaces: x.\n"
            )
            (path.parent / "skill.yaml").write_text(
                "name: yamlonly\ndescription: Trigger text from yaml.\n",
                encoding="utf-8",
            )
            skill = skill_audit.parse_skill(path)
            self.assertEqual(skill["description"], "Trigger text from yaml.")
            self.assertEqual(skill["description_source"], "skill.yaml")

    def test_frontmatter_beats_skill_yaml(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_skill(
                tmp,
                "both",
                "---\nname: Both\ndescription: Frontmatter wins.\n---\n\n# Both\n\nBody.\n\nReplaces: x.\n",
            )
            (path.parent / "skill.yaml").write_text(
                "description: Yaml loses.\n", encoding="utf-8"
            )
            skill = skill_audit.parse_skill(path)
            self.assertEqual(skill["description"], "Frontmatter wins.")
            self.assertEqual(skill["description_source"], "frontmatter")

    def test_clean_skill_has_no_findings(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_skill(
                tmp, "clean", "# Clean\n\nDo one thing.\n\nReplaces: the manual way.\n"
            )
            findings = skill_audit.audit([skill_audit.parse_skill(path)])
            self.assertEqual(findings, [])


class GateFixtureTest(unittest.TestCase):
    """Pairs a sane overlap check must separate.

    These exist because the check once failed the boilerplate case:
    comparing body paragraphs scored two unrelated skills at 0.53,
    above the 0.35 threshold. A check never seen to fail on a
    deliberate violation is decoration, so each fixture asserts the
    verdict, not just that the code ran.
    """

    BOILERPLATE = (
        "Saved travel preferences live in the profile; read them before "
        "searching, then compare options and book the best fit."
    )

    def _overlap_messages(self, skills):
        return [f for f in skill_audit.audit(skills) if "overlap" in f[2]]

    def test_identical_descriptions_must_flag(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = write_skill(
                tmp,
                "flights",
                "---\nname: Flights\ndescription: Book flights and compare fares.\n---\n\nReplaces: x.\n",
            )
            b = write_skill(
                tmp,
                "flights-copy",
                "---\nname: Flights Copy\ndescription: Book flights and compare fares.\n---\n\nReplaces: x.\n",
            )
            skills = [skill_audit.parse_skill(a), skill_audit.parse_skill(b)]
            self.assertTrue(self._overlap_messages(skills))

    def test_disjoint_descriptions_must_pass(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = write_skill(
                tmp,
                "flights",
                "---\nname: Flights\ndescription: Book flights and compare fares.\n---\n\nReplaces: x.\n",
            )
            b = write_skill(
                tmp,
                "transcribe",
                "---\nname: Transcribe\ndescription: Transcribe recordings into text with timestamps.\n---\n\nReplaces: x.\n",
            )
            skills = [skill_audit.parse_skill(a), skill_audit.parse_skill(b)]
            self.assertEqual(self._overlap_messages(skills), [])

    def test_shared_boilerplate_body_different_triggers_must_pass(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = write_skill(
                tmp,
                "flights",
                "---\nname: Flights\ndescription: Book flights, compare fares, airlines, cabin and seat.\n---\n\n# Flights\n\n"
                + self.BOILERPLATE
                + "\n\nReplaces: x.\n",
            )
            b = write_skill(
                tmp,
                "hotels",
                "---\nname: Hotels\ndescription: Book hotels, compare rooms, brands and beds.\n---\n\n# Hotels\n\n"
                + self.BOILERPLATE
                + "\n\nReplaces: x.\n",
            )
            skills = [skill_audit.parse_skill(a), skill_audit.parse_skill(b)]
            self.assertEqual(self._overlap_messages(skills), [])

    def test_body_only_boilerplate_still_flags_known_limit(self):
        # With no frontmatter or skill.yaml trigger text, the body is
        # all there is, and shared boilerplate still reads as overlap.
        # This asserts the current behavior so the limit stays visible
        # instead of silently changing.
        with tempfile.TemporaryDirectory() as tmp:
            a = write_skill(
                tmp,
                "flights",
                "# Flights\n\n" + self.BOILERPLATE + " Flights, fares, airlines.\n\nReplaces: x.\n",
            )
            b = write_skill(
                tmp,
                "hotels",
                "# Hotels\n\n" + self.BOILERPLATE + " Hotels, rooms, brands.\n\nReplaces: x.\n",
            )
            skills = [skill_audit.parse_skill(a), skill_audit.parse_skill(b)]
            self.assertTrue(self._overlap_messages(skills))


if __name__ == "__main__":
    unittest.main()
