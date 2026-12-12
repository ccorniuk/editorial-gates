"""Configuration loader and defaults for editorial-gates."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class GatesConfig:
    """Configurable thresholds, allowlists, and domain rules."""

    # Paragraph cluster threshold: N+ distinct AI tells in one paragraph triggers a rewrite error
    cluster_threshold: int = 3

    # Rhythm & formatting thresholds
    uniform_sentence_run: int = 3
    uniform_sentence_spread: int = 5
    max_bold_bullet_run: int = 4
    max_em_dashes_short: int = 1
    max_em_dashes_per_250_words: float = 2.0
    max_paragraph_words: int = 95
    allow_emojis: bool = False

    # Platform constraints
    youtube_ideal_title_chars: int = 70
    youtube_max_title_chars: int = 100
    linkedin_fold_chars: int = 210
    flag_question_hooks: bool = False

    # Custom dictionaries & allowlists
    brand_allowlist: list[str] = field(default_factory=list)
    extra_banned_phrases: dict[str, str] = field(default_factory=dict)
    extra_front_door_jargon: list[str] = field(default_factory=list)
    owned_domains: list[str] = field(default_factory=list)
    disallow_forum_links: bool = True
    ignore_gates: set[str] = field(default_factory=set)

    @classmethod
    def load(cls, config_path: Path | None = None, search_dir: Path | None = None) -> "GatesConfig":
        cfg = cls()
        candidate = config_path
        if candidate is None:
            base = search_dir or Path.cwd()
            default_cfg = base / "gates.json"
            if default_cfg.is_file():
                candidate = default_cfg
        if candidate is None or not candidate.is_file():
            return cfg

        try:
            raw = json.loads(candidate.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError(f"Failed to parse config {candidate}: {exc}") from exc
        if not isinstance(raw, dict):
            raise ValueError(f"Config file {candidate} must contain a JSON object.")

        cfg.apply_dict(raw)
        return cfg

    def apply_dict(self, data: dict[str, Any]) -> None:
        int_fields = {
            "cluster_threshold",
            "uniform_sentence_run",
            "uniform_sentence_spread",
            "max_bold_bullet_run",
            "max_em_dashes_short",
            "max_paragraph_words",
            "youtube_ideal_title_chars",
            "youtube_max_title_chars",
            "linkedin_fold_chars",
        }
        float_fields = {"max_em_dashes_per_250_words"}
        bool_fields = {"allow_emojis", "flag_question_hooks", "disallow_forum_links"}

        for k, v in data.items():
            if k in int_fields and isinstance(v, int) and not isinstance(v, bool):
                setattr(self, k, v)
            elif k in float_fields and isinstance(v, (int, float)) and not isinstance(v, bool):
                setattr(self, k, float(v))
            elif k in bool_fields and isinstance(v, bool):
                setattr(self, k, v)
            elif k == "brand_allowlist" and isinstance(v, list):
                self.brand_allowlist.extend(str(x).strip() for x in v if str(x).strip())
            elif k == "extra_banned_phrases" and isinstance(v, dict):
                for phrase, repl in v.items():
                    self.extra_banned_phrases[str(phrase).strip()] = str(repl).strip()
            elif k == "extra_front_door_jargon" and isinstance(v, list):
                self.extra_front_door_jargon.extend(str(x).strip() for x in v if str(x).strip())
            elif k == "owned_domains" and isinstance(v, list):
                self.owned_domains.extend(str(x).strip().lower() for x in v if str(x).strip())
            elif k == "ignore_gates" and isinstance(v, list):
                self.ignore_gates.update(str(x).strip().upper() for x in v if str(x).strip())

    def is_ignored(self, gate_id: str) -> bool:
        return gate_id.upper() in self.ignore_gates

    def to_template_dict(self) -> dict[str, Any]:
        return {
            "cluster_threshold": self.cluster_threshold,
            "uniform_sentence_run": self.uniform_sentence_run,
            "uniform_sentence_spread": self.uniform_sentence_spread,
            "max_bold_bullet_run": self.max_bold_bullet_run,
            "max_em_dashes_short": self.max_em_dashes_short,
            "max_em_dashes_per_250_words": self.max_em_dashes_per_250_words,
            "max_paragraph_words": self.max_paragraph_words,
            "allow_emojis": self.allow_emojis,
            "youtube_ideal_title_chars": self.youtube_ideal_title_chars,
            "youtube_max_title_chars": self.youtube_max_title_chars,
            "linkedin_fold_chars": self.linkedin_fold_chars,
            "flag_question_hooks": self.flag_question_hooks,
            "brand_allowlist": [],
            "extra_banned_phrases": {},
            "extra_front_door_jargon": [],
            "owned_domains": [],
            "disallow_forum_links": self.disallow_forum_links,
            "ignore_gates": [],
        }
