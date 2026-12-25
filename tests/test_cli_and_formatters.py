"""CLI and formatter integration tests for editorial-gates."""

from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from editorial_gates.cli import main


class TestCLIAndFormatters(unittest.TestCase):
    def test_list_gates_and_init(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = main(["--list-gates"])
        self.assertEqual(rc, 0)
        self.assertIn("EG001", buf.getvalue())
        self.assertIn("EG007", buf.getvalue())

        with tempfile.TemporaryDirectory() as tmp:
            cfg_out = Path(tmp) / "gates.json"
            buf2 = io.StringIO()
            with redirect_stdout(buf2):
                rc2 = main(["init", "--output", str(cfg_out)])
            self.assertEqual(rc2, 0)
            self.assertTrue(cfg_out.is_file())

    def test_check_json_markdown_and_strict_exit_codes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            draft = Path(tmp) / "post.md"
            draft.write_text("We can leverage this tool to make faster scripts.\n", encoding="utf-8")

            # Warning only -> exit 0 without --strict
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = main(["check", str(draft), "--channel", "blog", "--format", "json"])
            self.assertEqual(rc, 0)
            data = json.loads(buf.getvalue())
            self.assertEqual(data["summary"]["warnings"], 1)

            # With --strict -> exit 1
            md_out = Path(tmp) / "report.md"
            rc_strict = main(
                ["check", str(draft), "--channel", "blog", "--strict", "--format", "markdown", "--output", str(md_out)]
            )
            self.assertEqual(rc_strict, 1)
            md_text = md_out.read_text(encoding="utf-8")
            self.assertIn("# Editorial Quality Gate Report", md_text)
            self.assertIn("EG001", md_text)

    def test_title_only_does_not_block_on_non_tty_stdin(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = main(
                [
                    "check",
                    "--channel",
                    "youtube",
                    "--title",
                    "How I Fixed Context Bleed in My MCP Harness",
                    "--strict",
                    "--no-color",
                ]
            )
        self.assertEqual(rc, 1)
        self.assertIn("EG006", buf.getvalue())

    def test_batch_directory_scan_json_and_exit_code(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            posts = Path(tmp) / "posts"
            posts.mkdir()
            (posts / "good.md").write_text(
                "Last Friday I shipped a fix in 10 minutes. Everything passed cleanly.\n",
                encoding="utf-8",
            )
            (posts / "bad.md").write_text(
                "In today's world, studies show we must leverage cutting-edge seamless solutions.\n",
                encoding="utf-8",
            )
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = main(["check", str(posts), "--channel", "blog", "--format", "json"])
            self.assertEqual(rc, 1)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["batch_summary"]["files_checked"], 2)
            self.assertEqual(payload["batch_summary"]["passed"], 1)
            self.assertEqual(payload["batch_summary"]["failed"], 1)

    def test_cli_missing_config_returns_exit_2(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "nope.json"
            rc = main(["check", "--config", str(missing), "--title", "Hello"])
            self.assertEqual(rc, 2)

    def test_cli_auto_discovers_root_gates_json_for_nested_draft(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            posts = root / "posts"
            posts.mkdir()
            (root / "gates.json").write_text(
                json.dumps({"owned_domains": ["https://www.mybrand.test/"]}),
                encoding="utf-8-sig",
            )
            draft = posts / "draft.md"
            draft.write_text("Visit https://mybrand.test/guide today.\n", encoding="utf-8")

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = main(["check", str(draft), "--channel", "linkedin", "--format", "json"])
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertTrue(any(f["gate_id"] == "EG007" for f in payload["findings"]))


if __name__ == "__main__":
    unittest.main()
