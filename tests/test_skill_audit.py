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
                "---\nname: Frontmatter Demo\ndescription: Do a demo thing well. Use when a demo is asked for.\n---\n\nBody text.\n\nReplaces: the old demo prompt.\n",
            )
            skill = skill_audit.parse_skill(path)
            self.assertEqual(skill["title"], "Frontmatter Demo")
            self.assertEqual(
                skill["description"], "Do a demo thing well. Use when a demo is asked for."
            )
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
        # Clean now means: trigger description in frontmatter stating
        # when the skill applies, plus a Replaces declaration.
        with tempfile.TemporaryDirectory() as tmp:
            path = write_skill(
                tmp,
                "clean",
                "---\nname: Clean\ndescription: Do one thing. Use when that one thing is needed.\n---\n\nReplaces: the manual way.\n",
            )
            findings = skill_audit.audit([skill_audit.parse_skill(path)])
            self.assertEqual(findings, [])


class RatchetTest(unittest.TestCase):
    """The ratchet must fail on a deliberate regression, not just run.

    Each test pairs a baseline with a changed collection and asserts
    the verdict: same numbers pass, worse numbers fail, loosened
    thresholds fail even when the numbers look unchanged, better
    numbers pass. A baseline that cannot be read is an error, never
    a silent pass.
    """

    CLEAN = (
        "---\nname: {name}\ndescription: {desc} Use when the user asks.\n---\n\n"
        "Replaces: the manual way.\n"
    )

    def _skills(self, tmp, specs):
        return [
            skill_audit.parse_skill(
                write_skill(tmp, name, self.CLEAN.format(name=name.title(), desc=desc))
            )
            for name, desc in specs
        ]

    def _baseline(self, tmp, specs, **kwargs):
        skills = self._skills(tmp, specs)
        return skill_audit.build_baseline(skills, skill_audit.audit(skills), **kwargs)

    def test_same_collection_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            specs = [("alpha", "Sort invoices by date."), ("beta", "Book meeting rooms.")]
            baseline = self._baseline(tmp + "/before", specs)
            skills = self._skills(tmp + "/after", specs)
            violations, _ = skill_audit.compare_ratchet(
                baseline, skills, skill_audit.audit(skills)
            )
            self.assertEqual(violations, [])

    def test_new_warning_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            specs = [("alpha", "Sort invoices by date.")]
            baseline = self._baseline(tmp + "/before", specs)
            worse = [skill_audit.parse_skill(write_skill(tmp + "/after", "alpha", "# Alpha\n\nSort invoices by date.\n"))]
            violations, _ = skill_audit.compare_ratchet(
                baseline, worse, skill_audit.audit(worse)
            )
            self.assertTrue(any("warnings increased" in v for v in violations))
            self.assertTrue(any("`alpha`" in v for v in violations))

    def test_loosened_max_lines_fails_even_with_same_numbers(self):
        with tempfile.TemporaryDirectory() as tmp:
            specs = [("alpha", "Sort invoices by date.")]
            baseline = self._baseline(tmp + "/before", specs)
            skills = self._skills(tmp + "/after", specs)
            violations, _ = skill_audit.compare_ratchet(
                baseline, skills, skill_audit.audit(skills), max_lines=300
            )
            self.assertTrue(any("max-lines loosened" in v for v in violations))

    def test_loosened_overlap_threshold_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            specs = [("alpha", "Sort invoices by date.")]
            baseline = self._baseline(tmp + "/before", specs)
            skills = self._skills(tmp + "/after", specs)
            violations, _ = skill_audit.compare_ratchet(
                baseline, skills, skill_audit.audit(skills), overlap_threshold=0.5
            )
            self.assertTrue(any("overlap threshold loosened" in v for v in violations))

    def test_improvement_passes_and_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            dirty = [skill_audit.parse_skill(write_skill(tmp + "/before", "alpha", "# Alpha\n\nSort invoices by date.\n"))]
            baseline = skill_audit.build_baseline(dirty, skill_audit.audit(dirty))
            clean = self._skills(tmp + "/after", [("alpha", "Sort invoices by date.")])
            violations, improvements = skill_audit.compare_ratchet(
                baseline, clean, skill_audit.audit(clean)
            )
            self.assertEqual(violations, [])
            self.assertTrue(any("warnings decreased" in i for i in improvements))

    def test_new_overlap_pair_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            specs = [("alpha", "Sort invoices by date."), ("beta", "Book meeting rooms.")]
            baseline = self._baseline(tmp + "/before", specs)
            copied = self._skills(
                tmp + "/after",
                [("alpha", "Sort invoices by date."), ("beta", "Sort invoices by date.")],
            )
            violations, _ = skill_audit.compare_ratchet(
                baseline, copied, skill_audit.audit(copied)
            )
            self.assertTrue(any("new overlap pair" in v for v in violations))

    def test_cli_ratchet_exit_codes(self):
        import json as _json

        with tempfile.TemporaryDirectory() as tmp:
            write_skill(tmp, "alpha", self.CLEAN.format(name="Alpha", desc="Sort invoices by date."))
            baseline_path = Path(tmp) / "baseline.json"
            self.assertEqual(
                skill_audit.main([tmp, "--baseline", str(baseline_path)]), 0
            )
            self.assertTrue(_json.loads(baseline_path.read_text(encoding="utf-8")))
            self.assertEqual(skill_audit.main([tmp, "--ratchet", str(baseline_path)]), 0)
            write_skill(tmp, "beta", "# Beta\n\nBook meeting rooms.\n")
            self.assertEqual(skill_audit.main([tmp, "--ratchet", str(baseline_path)]), 1)

    def test_cli_missing_baseline_is_error_not_pass(self):
        with tempfile.TemporaryDirectory() as tmp:
            write_skill(tmp, "alpha", self.CLEAN.format(name="Alpha", desc="Sort invoices by date."))
            missing = Path(tmp) / "nope.json"
            self.assertEqual(skill_audit.main([tmp, "--ratchet", str(missing)]), 2)


class TriggerContractTest(unittest.TestCase):
    """The contract check must catch a description quietly losing
    its trigger text.

    Deliberate violation: a skill whose frontmatter description is
    removed, so the audit falls back to the body first paragraph.
    Before this check, every count stayed the same and the ratchet
    passed that regression (found 2026-12-19, experiment 2). Each
    test asserts the verdict on that violation and on the clean
    control, not just that the code ran.
    """

    def _messages(self, path):
        findings = skill_audit.audit([skill_audit.parse_skill(path)])
        return " ".join(f[2] for f in findings)

    def test_body_fallback_warns(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_skill(
                tmp,
                "bodyonly",
                "# Body Only\n\nSort invoices by date.\n\nReplaces: x.\n",
            )
            self.assertIn("fell back to body", self._messages(path))

    def test_no_trigger_conditions_warns(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_skill(
                tmp,
                "notrigger",
                "---\nname: No Trigger\ndescription: Sort invoices by date and amount.\n---\n\nReplaces: x.\n",
            )
            messages = self._messages(path)
            self.assertIn("no trigger conditions", messages)
            self.assertNotIn("fell back to body", messages)

    def test_trigger_description_passes_both_checks(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_skill(
                tmp,
                "good",
                "---\nname: Good\ndescription: Sort invoices. Use when the user asks to sort invoices.\n---\n\nReplaces: x.\n",
            )
            self.assertEqual(self._messages(path), "")

    def test_chinese_trigger_wording_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_skill(
                tmp,
                "zh",
                "---\nname: Zh\ndescription: 系統性研究一個對象。只在使用者明講橫縱分析時啟動。\n---\n\nReplaces: x.\n",
            )
            self.assertNotIn("no trigger conditions", self._messages(path))

    def test_ratchet_fails_on_description_source_downgrade(self):
        with tempfile.TemporaryDirectory() as tmp:
            good = write_skill(
                tmp + "/before",
                "alpha",
                "---\nname: Alpha\ndescription: Sort invoices. Use when the user asks to sort invoices.\n---\n\nReplaces: x.\n",
            )
            skills = [skill_audit.parse_skill(good)]
            baseline = skill_audit.build_baseline(skills, skill_audit.audit(skills))
            # The regression: frontmatter description removed, body
            # paragraph takes over. Counts alone used to stay equal.
            worse_path = write_skill(
                tmp + "/after",
                "alpha",
                "# Alpha\n\nSort invoices by date and amount.\n\nReplaces: x.\n",
            )
            worse = [skill_audit.parse_skill(worse_path)]
            violations, _ = skill_audit.compare_ratchet(
                baseline, worse, skill_audit.audit(worse)
            )
            self.assertTrue(
                any("description source downgraded" in v for v in violations)
            )
            self.assertTrue(any("warnings increased" in v for v in violations))

    def test_skill_yaml_imperative_description_not_flagged_for_trigger(self):
        # skill.yaml descriptions are platform capability summaries
        # ("Read, write and revise documents..."), matched
        # semantically; the trigger contract applies to frontmatter.
        # The source-downgrade ratchet still guards skill.yaml.
        with tempfile.TemporaryDirectory() as tmp:
            path = write_skill(
                tmp, "yamlonly", "# Yaml Only\n\nBody paragraph here.\n\nReplaces: x.\n"
            )
            (path.parent / "skill.yaml").write_text(
                "name: yamlonly\ndescription: Read and revise documents and spreadsheets.\n",
                encoding="utf-8",
            )
            messages = self._messages(path)
            self.assertNotIn("no trigger conditions", messages)
            self.assertNotIn("fell back to body", messages)

    def test_old_baseline_without_source_skips_source_check(self):
        with tempfile.TemporaryDirectory() as tmp:
            good = write_skill(
                tmp + "/before",
                "alpha",
                "---\nname: Alpha\ndescription: Sort invoices. Use when the user asks to sort invoices.\n---\n\nReplaces: x.\n",
            )
            skills = [skill_audit.parse_skill(good)]
            baseline = skill_audit.build_baseline(skills, skill_audit.audit(skills))
            del baseline["skills"]["alpha"]["description_source"]
            same = [skill_audit.parse_skill(good)]
            violations, _ = skill_audit.compare_ratchet(
                baseline, same, skill_audit.audit(same)
            )
            self.assertEqual(violations, [])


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
