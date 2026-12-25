"""Command-line interface for editorial-gates."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Sequence

from editorial_gates import __version__
from editorial_gates.analyzer import analyze_text
from editorial_gates.config import GatesConfig, normalize_domain
from editorial_gates.formatters import (
    format_gates_table,
    format_json,
    format_markdown,
    format_terminal,
)
from editorial_gates.models import GateReport

_SKIP_DIRS = {".git", ".hg", ".svn", "node_modules", ".venv", "venv", "__pycache__", "dist", "build"}


def _expand_targets(raw_targets: list[str], extensions: set[str]) -> list[Path]:
    """Expand files and directories recursively into a sorted, deduplicated file list."""
    files: list[Path] = []
    seen: set[Path] = set()
    for raw in raw_targets:
        p = Path(raw)
        if not p.exists():
            raise FileNotFoundError(f"Path not found: {raw}")
        if p.is_file():
            res = p.resolve()
            if res not in seen:
                seen.add(res)
                files.append(p)
        elif p.is_dir():
            for dirpath, dirnames, filenames in os.walk(p):
                dirnames[:] = [d for d in sorted(dirnames) if d not in _SKIP_DIRS]
                for fname in sorted(filenames):
                    fp = Path(dirpath) / fname
                    if fp.suffix.lower() in extensions:
                        res = fp.resolve()
                        if res not in seen:
                            seen.add(res)
                            files.append(fp)
    return files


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
    p_chk = sub.add_parser("check", help="Run editorial quality gates on file(s), folder(s), stdin ('-'), or --title.")
    p_chk.add_argument(
        "files",
        nargs="*",
        default=[],
        help="File(s) or directory(ies) to scan, or '-' for stdin (omit when auditing --title only).",
    )
    p_chk.add_argument(
        "--ext",
        default=".md,.txt",
        help="Comma-separated file extensions when scanning directories (default: .md,.txt).",
    )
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
    targets: list[str] = list(args.files)
    use_stdin = (targets == ["-"]) or (not targets and not args.title)
    first_path = Path(targets[0]) if (targets and not use_stdin) else None
    search_dir = (
        first_path if (first_path is not None and first_path.is_dir())
        else (first_path.parent if first_path is not None else Path.cwd())
    )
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
        cleaned_dom = normalize_domain(dom)
        if cleaned_dom and cleaned_dom not in config.owned_domains:
            config.owned_domains.append(cleaned_dom)

    reports: list[GateReport] = []
    if use_stdin:
        raw_text = sys.stdin.read()
        reports.append(
            analyze_text(raw_text, source="<stdin>", channel=args.channel, title=args.title, config=config)
        )
    elif not targets and args.title:
        reports.append(
            analyze_text("", source="<title>", channel=args.channel, title=args.title, config=config)
        )
    else:
        exts = {
            (e.strip().lower() if e.strip().startswith(".") else "." + e.strip().lower())
            for e in args.ext.split(",")
            if e.strip()
        }
        try:
            resolved_files = _expand_targets(targets, exts)
        except FileNotFoundError as exc:
            print(f"editorial-gates: error: {exc}", file=sys.stderr)
            return 2
        if not resolved_files:
            print("editorial-gates: error: no matching files found to check.", file=sys.stderr)
            return 2
        for fp in resolved_files:
            raw_text = fp.read_text(encoding="utf-8", errors="replace")
            # Apply explicit --title only when auditing a single file
            file_title = args.title if len(resolved_files) == 1 else ""
            reports.append(
                analyze_text(raw_text, source=str(fp), channel=args.channel, title=file_title, config=config)
            )

    if len(reports) == 1:
        report = reports[0]
        if args.format == "json":
            rendered = format_json(report)
        elif args.format in ("markdown", "md"):
            rendered = format_markdown(report)
        else:
            rendered = format_terminal(report, no_color=args.no_color)
    else:
        if args.format == "json":
            total_err = sum(r.error_count for r in reports)
            total_warn = sum(r.warning_count for r in reports)
            avg_score = round(sum(r.metrics.editorial_score for r in reports) / len(reports), 1)
            rendered = json.dumps(
                {
                    "batch_summary": {
                        "files_checked": len(reports),
                        "passed": sum(1 for r in reports if r.passed),
                        "failed": sum(1 for r in reports if not r.passed),
                        "errors": total_err,
                        "warnings": total_warn,
                        "avg_score": avg_score,
                    },
                    "reports": [r.to_dict() for r in reports],
                },
                indent=2,
            )
        elif args.format in ("markdown", "md"):
            sections = [format_markdown(r) for r in reports]
            rendered = "\n---\n\n".join(sections)
        else:
            blocks = [format_terminal(r, no_color=args.no_color) for r in reports]
            total_err = sum(r.error_count for r in reports)
            total_warn = sum(r.warning_count for r in reports)
            avg_score = round(sum(r.metrics.editorial_score for r in reports) / len(reports), 1)
            blocks.append(
                "=" * 68
                + f"\nBatch Summary: {len(reports)} file(s) | avg score {avg_score}/100 | "
                f"{total_err} error(s), {total_warn} warning(s)"
            )
            rendered = "\n\n".join(blocks)

    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered + "\n", encoding="utf-8")
    else:
        try:
            print(rendered)
        except UnicodeEncodeError:
            enc = sys.stdout.encoding or "ascii"
            print(rendered.encode(enc, errors="replace").decode(enc))

    if any(r.error_count > 0 for r in reports):
        return 1
    if args.strict and any(r.warning_count > 0 for r in reports):
        return 1
    return 0
