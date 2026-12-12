"""Output formatters for editorial-gates: ASCII-safe terminal, Markdown QA report, JSON."""

from __future__ import annotations

import json
import os
import sys

from editorial_gates.analyzer import list_gates
from editorial_gates.models import GateReport


def _use_color(no_color: bool) -> bool:
    if no_color or os.environ.get("NO_COLOR") is not None:
        return False
    return hasattr(sys.stdout, "isatty") and sys.stdout.isatty()


def _paint(text: str, code: str, enabled: bool) -> str:
    return f"\033[{code}m{text}\033[0m" if enabled else text


def format_terminal(report: GateReport, *, no_color: bool = False) -> str:
    color = _use_color(no_color)
    m = report.metrics
    lines: list[str] = [
        _paint("editorial-gates QA report", "1;36", color),
        "=" * 68,
        f"Source          : {report.source} (channel: {report.channel})",
    ]
    if report.title:
        lines.append(f"Title           : {report.title}")

    risk_color = "1;31" if m.ai_risk == "HIGH" else ("1;33" if m.ai_risk == "MEDIUM" else "1;32")
    verdict = _paint("PASS", "1;32", color) if report.passed else _paint("FAIL", "1;31", color)
    lines.append(
        f"Verdict         : {verdict}  |  Score: {m.editorial_score}/100  |  AI Risk: {_paint(m.ai_risk, risk_color, color)}"
    )
    lines.append(
        f"Prose Metrics   : {m.word_count} words (~{m.reading_time_min:.1f} min) | "
        f"{m.sentence_count} sentences (avg {m.avg_sentence_words:.1f}w, sd {m.sentence_std_dev:.1f}) | "
        f"em-dashes: {m.em_dash_count}"
    )
    lines.append("-" * 68)

    if not report.findings:
        lines.append(_paint("[PASS] Clean draft — zero editorial gate issues.", "1;32", color))
        return "\n".join(lines)

    for f in report.findings:
        if f.severity == "error":
            badge = _paint("[ERR ]", "1;31", color)
        elif f.severity == "warning":
            badge = _paint("[WARN]", "1;33", color)
        else:
            badge = _paint("[INFO]", "36", color)
        loc = f"line {f.line}" if f.line else (f"para {f.paragraph}" if f.paragraph else "doc")
        lines.append(f"{badge} {_paint(f.gate_id, '1', color)} ({loc}): {f.message}")
        if f.suggestion:
            lines.append(_paint(f"       -> {f.suggestion}", "2", color))

    lines.append("-" * 68)
    lines.append(
        f"Summary: {report.error_count} error(s), {report.warning_count} warning(s), {report.info_count} info"
    )
    return "\n".join(lines)


def _md_esc(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


def format_markdown(report: GateReport) -> str:
    m = report.metrics
    verdict = "PASS" if report.passed else "FAIL (Critical issues found)"
    lines = [
        "# Editorial Quality Gate Report (`editorial-gates`)",
        "",
        "| Field | Value |",
        "| :--- | :--- |",
        f"| Source | `{_md_esc(report.source)}` |",
        f"| Channel | `{report.channel}` |",
        f"| Verdict | **{verdict}** |",
        f"| Editorial Score | **{m.editorial_score} / 100** |",
        f"| AI Detection Risk | **{m.ai_risk}** (cluster paragraphs: {m.cluster_paragraphs}) |",
        f"| Rhythm | {m.word_count} words, {m.sentence_count} sentences (avg {m.avg_sentence_words:.1f} words, std dev {m.sentence_std_dev:.1f}), {m.em_dash_count} em-dashes |",
        "",
    ]
    if report.title:
        lines.insert(5, f"| Title | {_md_esc(report.title)} |")

    lines.append("## Findings")
    lines.append("")
    if not report.findings:
        lines.append("_No issues found._")
    else:
        lines.append("| Severity | Gate | Location | Issue | Fix |")
        lines.append("| :--- | :--- | :--- | :--- | :--- |")
        for f in report.findings:
            loc = f"line {f.line}" if f.line else (f"para {f.paragraph}" if f.paragraph else "doc")
            lines.append(
                f"| `{f.severity.upper()}` | `{f.gate_id}` | {loc} | "
                f"{_md_esc(f.message)} | {_md_esc(f.suggestion or '')} |"
            )
    lines.append("")
    return "\n".join(lines)


def format_json(report: GateReport) -> str:
    return json.dumps(report.to_dict(), indent=2)


def format_gates_table() -> str:
    lines = [
        "editorial-gates catalog",
        "=" * 76,
        f"{'GATE':<7} {'SEV':<8} {'CATEGORY':<12} {'DESCRIPTION'}",
        "-" * 76,
    ]
    for g in list_gates():
        lines.append(f"{g.gate_id:<7} {g.default_severity.upper():<8} {g.category:<12} {g.title}")
    return "\n".join(lines)
