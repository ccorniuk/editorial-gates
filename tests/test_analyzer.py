"""Unit tests for editorial-gates core analyzer (EG001 through EG007)."""

from __future__ import annotations

import unittest

from editorial_gates.analyzer import analyze_text
from editorial_gates.config import GatesConfig


class TestAnalyzer(unittest.TestCase):
    def test_clean_human_draft_passes_with_low_risk(self) -> None:
        draft = (
            "# Why I Cut My AI Instructions in Half\n\n"
            "Last Tuesday I ran a quick script across 55 local skill files. It finished in 0.2 seconds. "
            "Two files were silently broken because of a stray colon and a renamed filename.\n\n"
            "I fixed both in five minutes, deleted four stale copies, and watched our per-turn token overhead drop "
            "from 8,500 tokens to under 4,200. Check the full benchmark in [our release notes](https://example.com/notes).\n"
        )
        report = analyze_text(draft, source="clean.md", channel="blog")
        self.assertTrue(report.passed, f"Unexpected failures: {report.findings}")
        self.assertEqual(report.error_count, 0)
        self.assertEqual(report.warning_count, 0)
        self.assertEqual(report.metrics.ai_risk, "LOW")
        self.assertGreaterEqual(report.metrics.editorial_score, 95)

    def test_slop_draft_triggers_cluster_and_gates_eg001_to_eg005(self) -> None:
        slop = (
            "In today's fast-paced world, let's delve into a revolutionary game-changer that will unlock seamless results. "
            "It's not just a tool, it's a paradigm shift. Furthermore, studies show 42% of teams see a significant improvement.\n\n"
            "- **Speed**: Runs fast across every workflow.\n"
            "- **Quality**: Keeps every draft clean and sharp.\n"
            "- **Scale**: Handles huge volumes with zero effort.\n"
            "- **Trust**: Delivers consistent outcomes every single week.\n\n"
            "In conclusion, at the end of the day this stands as a testament to modern engineering.\n"
        )
        report = analyze_text(slop, source="slop.md", channel="blog")
        gate_ids = {f.gate_id for f in report.findings}
        for expected in ("EG001", "EG002", "EG003", "EG004", "EG005"):
            self.assertIn(expected, gate_ids, f"Expected {expected} in {gate_ids}")
        self.assertFalse(report.passed)
        self.assertEqual(report.metrics.ai_risk, "HIGH")
        self.assertGreaterEqual(report.metrics.cluster_paragraphs, 1)

    def test_code_blocks_and_brand_allowlist_do_not_false_positive(self) -> None:
        draft = (
            "Systems That Work. No Hype. No Buzzwords. No BS.\n\n"
            "```python\n"
            "# Inside code fence: leverage delve game-changer seamless\n"
            "print('Studies show 99% of benchmarks fail')\n"
            "```\n\n"
            "We tested our parser against 20 edge cases yesterday. Every single test passed in 140 milliseconds.\n"
        )
        cfg = GatesConfig(brand_allowlist=["Systems That Work. No Hype. No Buzzwords. No BS."])
        report = analyze_text(draft, source="code.md", channel="blog", config=cfg)
        self.assertEqual(report.error_count, 0)
        self.assertEqual(report.warning_count, 0)

    def test_monotonous_sentence_rhythm_detection(self) -> None:
        monotone = (
            "The new workflow handles every incoming file without manual intervention today. "
            "The local script scans every folder inside your repository directory quickly. "
            "The final report prints every warning straight into your terminal window.\n"
        )
        report = analyze_text(monotone, source="rhythm.md", channel="blog")
        rhythm_msgs = [f.message for f in report.findings if f.gate_id == "EG005" and "Monotonous" in f.message]
        self.assertEqual(len(rhythm_msgs), 1)

    def test_inline_citation_satisfies_eg004(self) -> None:
        cited = (
            "According to [the 2026 benchmark](https://example.org/bench), 42% of teams run two or more coding agents.\n"
        )
        report = analyze_text(cited, source="cited.md", channel="blog")
        eg004 = [f for f in report.findings if f.gate_id == "EG004"]
        self.assertEqual(eg004, [])


if __name__ == "__main__":
    unittest.main()
