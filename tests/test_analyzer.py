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
        # 5 consecutive sentences of identical length (11 words each) with low doc burstiness
        monotone = (
            "The new workflow handles every incoming file without manual intervention today. "
            "The local script scans every folder inside your repository directory quickly. "
            "The final report prints every warning straight into your terminal window. "
            "The build system checks every draft before publishing any new article. "
            "The whole pipeline runs locally without needing any external cloud service. "
            "The quiet command flags every repeated phrase inside each short paragraph. "
            "The simple linter saves every writer from shipping robotic draft cadence. "
            "The clean output lists every suggested edit beside the exact line.\n"
        )
        report = analyze_text(monotone, source="rhythm.md", channel="blog")
        rhythm = [f for f in report.findings if f.gate_id == "EG005" and "Monotonous" in f.message]
        self.assertEqual(len(rhythm), 1)
        self.assertEqual(rhythm[0].severity, "warning")

    def test_isolated_uniform_paragraph_downgraded_to_info_when_doc_is_varied(self) -> None:
        varied = (
            "Wait. It broke. Here is the story in two sentences before I show the full fix that took us all afternoon to ship cleanly.\n\n"
            "The new workflow handles every incoming file without manual intervention today. "
            "The local script scans every folder inside your repository directory quickly. "
            "The final report prints every warning straight into your terminal window. "
            "The build system checks every draft before publishing any new article. "
            "The whole pipeline runs locally without needing any external cloud service.\n\n"
            "Done. Shipped. Once we deleted three dead modules and simplified the loader, test runtime dropped under half a second and nobody missed the old abstraction layer.\n"
        )
        report = analyze_text(varied, source="varied.md", channel="blog")
        rhythm = [f for f in report.findings if f.gate_id == "EG005" and "Monotonous" in f.message]
        self.assertEqual(len(rhythm), 1)
        self.assertEqual(rhythm[0].severity, "info")

    def test_mild_transitions_emit_style_warning_but_do_not_inflate_ai_risk(self) -> None:
        prose = (
            "We rebuilt our backup script last Tuesday so it verifies checksums on every archive. "
            "In order to keep recovery fast, we store the latest snapshot locally and mirror older ones overnight. "
            "Moreover, we rotate keys every month. Furthermore, we prune stale logs on Sunday. "
            "Additionally, we alert only after two missed runs. In terms of speed, restore takes thirty seconds.\n"
        )
        report = analyze_text(prose, source="transitions.md", channel="blog")
        eg003 = [f for f in report.findings if f.gate_id == "EG003"]
        self.assertGreaterEqual(len(eg003), 5)
        self.assertEqual(report.metrics.ai_risk, "LOW")
        self.assertEqual(report.metrics.cluster_paragraphs, 0)

    def test_smart_quotes_and_apostrophes_do_not_bypass_eg003(self) -> None:
        draft = "It\u2019s not just a tool, it\u2019s a complete workflow reset.\n"
        report = analyze_text(draft, source="smart.md", channel="blog")
        eg003 = [f for f in report.findings if f.gate_id == "EG003"]
        self.assertTrue(any("Negative parallelism" in f.message for f in eg003))

    def test_overlapping_catalog_phrases_count_once_longest_match_first(self) -> None:
        cases = [
            ("This release stands as a testament to our team.", "EG002", "stands as a testament to"),
            ("Automated testing plays a pivotal role in quality.", "EG002", "plays a pivotal role in"),
            ("While some argue for speed, we prefer safety.", "EG003", "While some argue"),
        ]
        for text, expected_gate, expected_match in cases:
            report = analyze_text(text, source="overlap.md", channel="blog")
            matches = [(f.gate_id, f.matched_text) for f in report.findings if f.gate_id in ("EG001", "EG002", "EG003", "EG004")]
            self.assertEqual(len(matches), 1, f"Expected single non-overlapping match for {text!r}, got {matches}")
            self.assertEqual(matches[0][0], expected_gate)
            self.assertEqual(matches[0][1].lower(), expected_match.lower())

    def test_bullet_items_stay_separated_no_cross_bullet_cluster(self) -> None:
        draft = (
            "- First point briefly mentions delve.\n"
            "- Second point briefly mentions leverage.\n"
            "- Third point briefly mentions unlock.\n"
        )
        report = analyze_text(draft, source="bullets.md", channel="blog")
        self.assertEqual(report.metrics.cluster_paragraphs, 0)
        self.assertEqual(report.metrics.paragraph_count, 3)

    def test_inline_triple_backtick_and_non_yaml_hr_do_not_swallow_document(self) -> None:
        draft = (
            "---\n\n"
            "```inline``` is fine in Markdown.\n\n"
            "We must leverage cutting-edge seamless solutions.\n\n"
            "---\n"
        )
        report = analyze_text(draft, source="fence.md", channel="blog")
        self.assertGreater(report.metrics.word_count, 5)
        self.assertTrue(any(f.gate_id == "EG001" and f.matched_text == "leverage" for f in report.findings))

    def test_reference_style_links_and_eg004_exclusions(self) -> None:
        draft = (
            "According to [the report][rep], 42% of teams switched tools. "
            "A recent MIT study showed similar gains, so see [MIT notes](https://example.org/mit).\n\n"
            "Meanwhile 100% of our files use 50% of the container width, and 0% of them failed.\n\n"
            "We saved 35% of build time when we benchmarked the new runner. Earlier runs took ten minutes.\n\n"
            "In code we ignore `42% of rows` and `studies show` inside inline snippets.\n\n"
            "[rep]: https://example.org/report\n"
        )
        report = analyze_text(draft, source="eg004.md", channel="blog")
        eg004 = [f for f in report.findings if f.gate_id == "EG004"]
        self.assertEqual(eg004, [], f"Unexpected EG004 findings: {eg004}")
        # Reference def line should not be counted as a paragraph
        self.assertEqual(report.metrics.paragraph_count, 4)

    def test_bold_lead_bullet_colon_inside_and_blank_line_reset(self) -> None:
        # 4 consecutive with colon inside ** -> flagged
        bad = (
            "- **Speed:** Fast.\n"
            "- **Quality:** Clean.\n"
            "- **Scale:** Huge.\n"
            "- **Trust:** High.\n"
        )
        rep_bad = analyze_text(bad, source="bold_bad.md", channel="blog")
        self.assertTrue(any("Bold" in f.message for f in rep_bad.findings))

        # 2 + blank line + 2 -> reset, NOT flagged
        ok = (
            "- **Speed:** Fast.\n"
            "- **Quality:** Clean.\n\n"
            "- **Scale:** Huge.\n"
            "- **Trust:** High.\n"
        )
        rep_ok = analyze_text(ok, source="bold_ok.md", channel="blog")
        self.assertFalse(any("Bold" in f.message for f in rep_ok.findings))

    def test_named_study_acronym_and_spaced_hr_and_blockquote_parsing(self) -> None:
        draft = (
            "> # Quoted Title\n\n"
            "> - First item\n"
            "> - Second item\n\n"
            "- - -\n\n"
            "A recent OpenAI report revealed huge gains across coding tasks.\n"
        )
        report = analyze_text(draft, source="bq.md", channel="blog")
        self.assertEqual(report.title, "Quoted Title")
        self.assertEqual(report.metrics.paragraph_count, 3)
        self.assertTrue(any(f.gate_id == "EG004" and "OpenAI" in f.message for f in report.findings))

    def test_multi_backtick_inline_code_images_and_one_word_sentences(self) -> None:
        draft = (
            "Wait. Done. See ![leverage delve](https://example.org/pic.png) and `` leverage `delve` `` today.\n"
        )
        report = analyze_text(draft, source="noise.md", channel="blog")
        self.assertEqual(report.findings, [])
        self.assertEqual(report.metrics.sentence_count, 3)

    def test_ai_risk_length_normalization_short_vs_long(self) -> None:
        # Short copy (<= 350 words): 2 tells -> MEDIUM
        short = "We should leverage this tool to unlock faster scripts.\n"
        rep_short = analyze_text(short, source="short.md", channel="linkedin")
        self.assertEqual(rep_short.metrics.ai_risk, "MEDIUM")

        # Long copy (> 350 words): 3 isolated tells across ~600 words (~2.5/500w) -> MEDIUM
        filler_para = (
            "We tested our backup routine on Friday and verified every archive matched its checksum. "
            "Nobody wanted a complicated scheduler when a plain cron entry works reliably for years. "
            "Keeping the process simple lets anyone on the team debug failures in five minutes. "
            "Good logs explain what broke, when it broke, and which file needs attention next."
        )
        long_parts = [filler_para] * 8
        long_parts[0] = "We should leverage this plain script. " + filler_para
        long_parts[3] = "We want to unlock older logs. " + filler_para
        long_parts[6] = "This keeps the workflow seamless. " + filler_para
        rep_long = analyze_text("\n\n".join(long_parts), source="long.md", channel="blog")
        self.assertGreater(rep_long.metrics.word_count, 350)
        self.assertEqual(rep_long.metrics.ai_risk, "MEDIUM")

    def test_inline_citation_satisfies_eg004(self) -> None:
        cited = (
            "According to [the 2026 benchmark](https://example.org/bench), 42% of teams run two or more coding agents.\n"
        )
        report = analyze_text(cited, source="cited.md", channel="blog")
        eg004 = [f for f in report.findings if f.gate_id == "EG004"]
        self.assertEqual(eg004, [])


if __name__ == "__main__":
    unittest.main()
