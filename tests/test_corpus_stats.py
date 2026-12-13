import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import corpus_stats


class CorpusStatsTest(unittest.TestCase):
    def test_text_bearing_excludes_empty(self):
        self.assertTrue(corpus_stats.is_text_bearing("hello"))
        self.assertFalse(corpus_stats.is_text_bearing(""))
        self.assertFalse(corpus_stats.is_text_bearing("   \n  "))

    def test_length_buckets(self):
        self.assertEqual(corpus_stats.length_bucket("one"), "1 line")
        self.assertEqual(corpus_stats.length_bucket("a\nb"), "2-3 lines")
        self.assertEqual(corpus_stats.length_bucket("\n".join(["x"] * 12)), "11+ lines")

    def test_ending_buckets(self):
        self.assertEqual(corpus_stats.ending_bucket("wait..."), "trails off (...)")
        self.assertEqual(corpus_stats.ending_bucket("really?"), "question")
        self.assertEqual(corpus_stats.ending_bucket("done."), "period")
        self.assertEqual(corpus_stats.ending_bucket("no mark"), "no closing mark")

    def test_term_stats_uses_denominator(self):
        posts = ["really good", "really bad", "plain"]
        rows = corpus_stats.term_stats(posts, ["really", "missing"])
        self.assertEqual(rows[0][1], 2)
        self.assertAlmostEqual(rows[0][3], 66.7, places=1)
        self.assertEqual(rows[1][1], 0)

    def test_load_text_and_jsonl(self):
        with tempfile.TemporaryDirectory() as tmp:
            txt = Path(tmp) / "p.txt"
            txt.write_text("first post\n---\nsecond post\n", encoding="utf-8")
            self.assertEqual(len(corpus_stats.load_posts(txt)), 2)
            jsonl = Path(tmp) / "p.jsonl"
            jsonl.write_text('{"text": "a"}\n{"text": "b"}\n', encoding="utf-8")
            self.assertEqual(corpus_stats.load_posts(jsonl), ["a", "b"])

    def test_render_reports_denominator_and_absence_note(self):
        report = corpus_stats.render(["one post...", ""], ["one", "ghost"])
        self.assertIn("Text-bearing posts: 1", report)
        self.assertIn("does not prove", report)


if __name__ == "__main__":
    unittest.main()
