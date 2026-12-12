"""Data models for editorial-gates."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

Severity = Literal["error", "warning", "info"]
RiskLevel = Literal["LOW", "MEDIUM", "HIGH"]

SEVERITY_ORDER: dict[Severity, int] = {
    "error": 0,
    "warning": 1,
    "info": 2,
}


@dataclass(frozen=True)
class GateMeta:
    """Metadata describing an editorial quality gate."""

    gate_id: str
    default_severity: Severity
    category: str
    title: str


@dataclass
class Finding:
    """A single editorial quality-gate finding."""

    gate_id: str
    severity: Severity
    message: str
    line: int | None = None
    paragraph: int | None = None
    matched_text: str | None = None
    suggestion: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "gate_id": self.gate_id,
            "severity": self.severity,
            "message": self.message,
            "line": self.line,
            "paragraph": self.paragraph,
            "matched_text": self.matched_text,
            "suggestion": self.suggestion,
        }


@dataclass
class Metrics:
    """Quantitative prose rhythm and density metrics."""

    word_count: int
    reading_time_min: float
    paragraph_count: int
    sentence_count: int
    avg_sentence_words: float
    sentence_std_dev: float
    em_dash_count: int
    emoji_count: int
    cluster_paragraphs: int
    editorial_score: int
    ai_risk: RiskLevel

    def to_dict(self) -> dict[str, Any]:
        return {
            "word_count": self.word_count,
            "reading_time_min": round(self.reading_time_min, 1),
            "paragraph_count": self.paragraph_count,
            "sentence_count": self.sentence_count,
            "avg_sentence_words": round(self.avg_sentence_words, 1),
            "sentence_std_dev": round(self.sentence_std_dev, 1),
            "em_dash_count": self.em_dash_count,
            "emoji_count": self.emoji_count,
            "cluster_paragraphs": self.cluster_paragraphs,
            "editorial_score": self.editorial_score,
            "ai_risk": self.ai_risk,
        }


@dataclass
class GateReport:
    """Complete audit result for a draft or title."""

    source: str
    channel: str
    title: str
    metrics: Metrics
    findings: list[Finding] = field(default_factory=list)

    @property
    def error_count(self) -> int:
        return sum(1 for f in self.findings if f.severity == "error")

    @property
    def warning_count(self) -> int:
        return sum(1 for f in self.findings if f.severity == "warning")

    @property
    def info_count(self) -> int:
        return sum(1 for f in self.findings if f.severity == "info")

    @property
    def passed(self) -> bool:
        return self.error_count == 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "channel": self.channel,
            "title": self.title,
            "passed": self.passed,
            "summary": {
                "errors": self.error_count,
                "warnings": self.warning_count,
                "info": self.info_count,
            },
            "metrics": self.metrics.to_dict(),
            "findings": [f.to_dict() for f in self.findings],
        }
