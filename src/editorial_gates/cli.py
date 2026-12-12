"""Command-line interface for editorial-gates."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Sequence

from editorial_gates import __version__
from editorial_gates.analyzer import analyze_text
from editorial_gates.config import GatesConfig
from editorial_gates.formatters import (
    format_gates_table,
    format_json,
    format_markdown,
    format_terminal,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="editorial-gates",
        description=(
            "Deterministic anti-slop, sentence-rhythm, citation, and front-door packaging linter "
            "for drafts, blog posts, LinkedIn posts, and YouTube titles."
        ),
    )
    parser.add_argument("-V", "--version", action="version", version=f"editorial-gates {__version__}")
    parser.add_argument("--list-gates", action="store_true", help="Print all built-in quality gates and exit.")

    sub = parser.add_subparsers(dest="command")

    # init
    p_init = sub.add_parser("init", help="Create a starter gates.json config file.")
    p_init.add_argument("--output", type=Path, default=Path("gates.json"), help="Config destination path.")
    p_init.add_argument("--force", action="store_true", help="Overwrite existing config.")

    # check
    p_chk = sub.add_parser("check", help="Run editorial quality gates on a Markdown/text file or --title.")
    p_chk.add_argument("file", nargs="?", default=None, help="Markdown/text draft path, or '-' to read stdin (omit when auditing --title only).")
    p_chk.add_argument(
        "--channel",
        choices=("blog", "article", "linkedin", "youtube", "shorts", "tiktok", "email", "docs"),
        default="blog",
        help="Target channel rules (default: blog).",
    )
    p_chk.add_argument("--title", default="", help="Optional headline/title to audit with Front-Door Packaging rules.")
    p_chk.add_argument("-c", "--config", type=Path, default=None, help="Path to gates.json configuration file.")
    p_chk.add_argument("--ignore", default="", help="Comma-separated gate IDs to ignore (e.g. EG005,EG007).")
    p_chk.add_argument("--owned-domain", action="append", default=[], help="Owned domain requiring UTMs on social/email links (repeatable).")
    p_chk.add_argument("-f", "--format", choices=("terminal", "markdown", "md", "json"), default="terminal")
    p_chk.add_argument("-o", "--output", type=Path, default=None, help="Write report to a file instead of stdout.")
    p_chk.add_argument("--strict", action="store_true", help="Exit non-zero on warnings as well as errors.")
    p_chk.add_argument("--no-color", action="store_true", help="Disable ANSI colors.")

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.list_gates:
        print(format_gates_table())
        return 0

    if args.command is None:
        parser.print_help()
        return 0

    if args.command == "init":
        out_path: Path = args.output
        if out_path.exists() and not args.force:
            print(f"editorial-gates: {out_path} already exists (use --force to overwrite).", file=sys.stderr)
            return 1
        cfg = GatesConfig()
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(cfg.to_template_dict(), indent=2) + "\n", encoding="utf-8")
        print(f"Created starter config -> {out_path}")
        return 0

    # command == "check"
    file_arg: str | None = args.file
    file_path = Path(file_arg) if (file_arg is not None and file_arg != "-") else None
    search_dir = file_path.parent if file_path is not None else Path.cwd()
    try:
        config = GatesConfig.load(config_path=args.config, search_dir=search_dir)
    except ValueError as exc:
        print(f"editorial-gates: error: {exc}", file=sys.stderr)
        return 2

    if args.ignore:
        for g in args.ignore.split(","):
            cleaned = g.strip().upper()
            if cleaned:
                config.ignore_gates.add(cleaned)
    for dom in args.owned_domain:
        cleaned_dom = dom.strip().lower()
        if cleaned_dom and cleaned_dom not in config.owned_domains:
            config.owned_domains.append(cleaned_dom)

    if file_path is not None:
        if not file_path.is_file():
            print(f"editorial-gates: error: file not found: {file_path}", file=sys.stderr)
            return 2
        raw_text = file_path.read_text(encoding="utf-8", errors="replace")
        source_label = str(file_path)
    elif file_arg == "-":
        raw_text = sys.stdin.read()
        source_label = "<stdin>"
    elif args.title:
        raw_text = ""
        source_label = "<title>"
    else:
        raw_text = sys.stdin.read()
        source_label = "<stdin>"

    report = analyze_text(
        raw_text,
        source=source_label,
        channel=args.channel,
        title=args.title,
        config=config,
    )

    if args.format == "json":
        rendered = format_json(report)
    elif args.format in ("markdown", "md"):
        rendered = format_markdown(report)
    else:
        rendered = format_terminal(report, no_color=args.no_color)

    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered + "\n", encoding="utf-8")
    else:
        try:
            print(rendered)
        except UnicodeEncodeError:
            enc = sys.stdout.encoding or "ascii"
            print(rendered.encode(enc, errors="replace").decode(enc))

    if report.error_count > 0:
        return 1
    if args.strict and report.warning_count > 0:
        return 1
    return 0
