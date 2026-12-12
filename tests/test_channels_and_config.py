"""Unit tests for channel-specific packaging (EG006), UTM rules (EG007), and config loading."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from editorial_gates.analyzer import analyze_text
from editorial_gates.config import GatesConfig


class TestChannelsAndConfig(unittest.TestCase):
    def test_front_door_youtube_title_jargon_and_length(self) -> None:
        bad = analyze_text(
            "",
            channel="youtube",
            title="Fixing Context Bleed in My Multi-Agent MCP RevOps Harness Using YAML",
        )
        eg006 = [f for f in bad.findings if f.gate_id == "EG006"]
        self.assertTrue(any("Insider jargon" in f.message for f in eg006))

        good = analyze_text(
            "",
            channel="youtube",
            title="I Scanned My 55 AI Skills and Found 5 Silent Bugs (Free Tool)",
        )
        self.assertEqual([f for f in good.findings if f.gate_id == "EG006"], [])

    def test_linkedin_fold_question_hook_emojis_and_utm(self) -> None:
        post = (
            "Have you ever wondered why your marketing automation breaks every Friday afternoon when someone "
            "updates a single workflow property without telling anyone on the operations team across three "
            "different workspaces and two separate CRM instances?\n\n"
            "Read the full breakdown here: https://mybrand.example/blog/fix and https://mybrand.example/clean?utm_source=linkedin\n\n"
            "Follow me for more! \U0001F525\n"
        )
        cfg = GatesConfig(owned_domains=["mybrand.example"], flag_question_hooks=True)
        report = analyze_text(post, channel="linkedin", config=cfg)

        gate_ids = {f.gate_id for f in report.findings}
        self.assertIn("EG005", gate_ids)  # emoji padding
        self.assertIn("EG006", gate_ids)  # fold + question hook + engagement bait
        self.assertIn("EG007", gate_ids)  # missing UTM on first link only

        eg007 = [f for f in report.findings if f.gate_id == "EG007"]
        self.assertEqual(len(eg007), 1)
        self.assertIn("mybrand.example/blog/fix", eg007[0].message)

    def test_forum_link_flagged_in_public_blog_but_allowed_when_disabled(self) -> None:
        draft = "People discussed this setup in https://www.reddit.com/r/LocalLLaMA/comments/abc123/test.\n"
        rep = analyze_text(draft, channel="blog")
        self.assertTrue(any(f.gate_id == "EG007" and "Forum/community link" in f.message for f in rep.findings))

        rep_allowed = analyze_text(draft, channel="blog", config=GatesConfig(disallow_forum_links=False))
        self.assertFalse(any(f.gate_id == "EG007" for f in rep_allowed.findings))

    def test_config_file_loading(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "gates.json"
            cfg_path.write_text(
                json.dumps(
                    {
                        "allow_emojis": True,
                        "owned_domains": ["acme.test"],
                        "extra_banned_phrases": {"synergy": "working together"},
                        "ignore_gates": ["EG002"],
                    }
                ),
                encoding="utf-8",
            )
            cfg = GatesConfig.load(config_path=cfg_path)
            self.assertTrue(cfg.allow_emojis)
            self.assertEqual(cfg.owned_domains, ["acme.test"])
            self.assertTrue(cfg.is_ignored("EG002"))

            rep = analyze_text("We built synergy for the team. \U0001F680", channel="blog", config=cfg)
            self.assertTrue(any(f.gate_id == "EG001" and f.matched_text == "synergy" for f in rep.findings))
            self.assertFalse(any("emoji" in f.message.lower() for f in rep.findings))


if __name__ == "__main__":
    unittest.main()
