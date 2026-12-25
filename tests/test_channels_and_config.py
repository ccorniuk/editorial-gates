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

    def test_linkedin_disallow_urls_and_first_comment(self) -> None:
        cfg = GatesConfig(
            owned_domains=["mybrand.example"],
            linkedin_disallow_urls=True,
            linkedin_disallow_first_comment=True,
        )
        bad_post = (
            "I shipped a kill switch for two coding agents.\n\n"
            "Read more at https://mybrand.example/kill-switch, visit mybrand.example, or check github.com/acme/repo.\n\n"
            "Full write-up is in the first comment below.\n"
        )
        rep = analyze_text(bad_post, channel="linkedin", config=cfg)
        errors = [f for f in rep.findings if f.severity == "error"]
        self.assertTrue(any(f.gate_id == "EG007" and "https://mybrand.example/kill-switch" in f.message for f in errors))
        self.assertTrue(any(f.gate_id == "EG007" and "URL/domain `mybrand.example`" in f.message for f in errors))
        self.assertTrue(any(f.gate_id == "EG007" and "github.com/acme/repo" in f.message for f in errors))
        self.assertTrue(any(f.gate_id == "EG006" and "first comment" in f.message.lower() for f in errors))
        self.assertFalse(any("missing UTM" in f.message for f in rep.findings))

        clean_post = (
            "I shipped a kill switch for two coding agents.\n\n"
            "One guard file outside the repo stops both runs the moment I drop the flag.\n\n"
            "How are you stopping runaway loops?\n\n"
            "#AIAgents #Automation\n"
        )
        clean_rep = analyze_text(clean_post, channel="linkedin", config=cfg)
        self.assertEqual([f for f in clean_rep.findings if f.severity == "error"], [])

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

    def test_eg007_inline_code_trailing_punct_owned_normalization_and_empty_utm(self) -> None:
        draft = (
            "Ignore `https://reddit.com/r/ignored` in code.\n"
            "Bad forum: https://www.reddit.com/r/python/comments/1/x!.\n"
            "Empty UTM: https://mybrand.example/post?utm_source=\n"
            "Valid UTM: https://www.mybrand.example/ok?utm_source=linkedin\n"
        )
        cfg = GatesConfig(owned_domains=["https://www.mybrand.example/"])
        self.assertEqual(cfg.owned_domains, ["mybrand.example"])
        rep = analyze_text(draft, channel="linkedin", config=cfg)
        eg007 = [f for f in rep.findings if f.gate_id == "EG007"]
        matched = {f.matched_text for f in eg007}
        self.assertEqual(
            matched,
            {
                "https://www.reddit.com/r/python/comments/1/x",
                "https://mybrand.example/post?utm_source=",
            },
        )

    def test_non_word_char_boundaries_allowlist_masking_and_first_sentence_question_hook(self) -> None:
        cfg = GatesConfig(
            extra_banned_phrases={"C++": "modern compiled languages"},
            extra_front_door_jargon=[".NET", "#1"],
            brand_allowlist=["Follow me for more", "\u2014"],
            flag_question_hooks=True,
        )
        rep = analyze_text(
            "Why do deploys break? Here is what we fixed.\n\n"
            "We moved off C++ and kept it simple.\n\n"
            "Follow me for more \u2014 actually ignored.\n",
            channel="linkedin",
            title="The #1 Fix for .NET Apps",
            config=cfg,
        )
        self.assertTrue(any(f.gate_id == "EG001" and f.matched_text == "C++" for f in rep.findings))
        self.assertTrue(any(f.gate_id == "EG006" and ".NET" in f.message and "#1" in f.message for f in rep.findings))
        self.assertTrue(any(f.gate_id == "EG006" and "question hook" in f.message for f in rep.findings))
        self.assertFalse(any(f.gate_id == "EG006" and "Engagement-bait" in f.message for f in rep.findings))

    def test_config_upward_discovery_utf8_sig_missing_explicit_and_bounds(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            posts = root / "content" / "posts"
            posts.mkdir(parents=True)
            cfg_path = root / "gates.json"
            cfg_path.write_text(
                json.dumps({"owned_domains": ["https://www.example.org/"], "uniform_sentence_run": 6}),
                encoding="utf-8-sig",
            )
            loaded = GatesConfig.load(search_dir=posts)
            self.assertEqual(loaded.owned_domains, ["example.org"])
            self.assertEqual(loaded.uniform_sentence_run, 6)

            with self.assertRaises(ValueError):
                GatesConfig.load(config_path=root / "does-not-exist.json")

            with self.assertRaises(ValueError):
                GatesConfig().apply_dict({"uniform_sentence_run": 1})

            with self.assertRaises(ValueError):
                GatesConfig().apply_dict({"cluster_threshold": 0})


if __name__ == "__main__":
    unittest.main()
