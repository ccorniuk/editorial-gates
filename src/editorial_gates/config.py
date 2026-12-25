"""Configuration loader and defaults for editorial-gates."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlparse


def normalize_domain(raw: str) -> str:
    """Normalize a domain entry by stripping scheme, leading 'www.', path, and trailing slashes."""
    val = raw.strip().lower()
    if not val:
        return ""
    candidate = val if val.startswith(("http://", "https://")) else f"https://{val}"
    parsed = urlparse(candidate)
    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if host.startswith("www."):
        host = host[4:]
    return host


def _discover_gates_json(search_dir: Path | None) -> Path | None:
    """Walk upward from search_dir (falling back to cwd) to find the nearest gates.json."""
    roots: list[Path] = []
    if search_dir is not None:
        base = search_dir.resolve()
        if base.is_file():
            base = base.parent
        roots.append(base)
    cwd = Path.cwd().resolve()
    if cwd not in roots:
        roots.append(cwd)

    for root in roots:
        for directory in (root, *root.parents):
            candidate = directory / "gates.json"
            if candidate.is_file():
                return candidate
    return None


@dataclass
class GatesConfig:
    """Configurable thresholds, allowlists, and domain rules."""

    # Paragraph cluster threshold: N+ distinct AI tells in one paragraph triggers a rewrite error
    cluster_threshold: int = 3

    # Rhythm & formatting thresholds
    uniform_sentence_run: int = 5
    uniform_sentence_spread: int = 3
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
    linkedin_disallow_urls: bool = False
    linkedin_disallow_first_comment: bool = False

    # Custom dictionaries & allowlists
    brand_allowlist: list[str] = field(default_factory=list)
    extra_banned_phrases: dict[str, str] = field(default_factory=dict)
    extra_front_door_jargon: list[str] = field(default_factory=list)
    owned_domains: list[str] = field(default_factory=list)
    disallow_forum_links: bool = True
    ignore_gates: set[str] = field(default_factory=set)

    def __post_init__(self) -> None:
        normalized: list[str] = []
        for item in self.owned_domains:
            dom = normalize_domain(str(item))
            if dom and dom not in normalized:
                normalized.append(dom)
        self.owned_domains = normalized

    @classmethod
    def load(cls, config_path: Path | None = None, search_dir: Path | None = None) -> "GatesConfig":
        cfg = cls()
        if config_path is not None:
            if not config_path.is_file():
                raise ValueError(f"Config file not found: {config_path}")
            candidate: Path | None = config_path
        else:
            candidate = _discover_gates_json(search_dir)

        if candidate is None:
            return cfg

        try:
            raw = json.loads(candidate.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError(f"Failed to parse config {candidate}: {exc}") from exc
        if not isinstance(raw, dict):
            raise ValueError(f"Config file {candidate} must contain a JSON object.")

        cfg.apply_dict(raw)
        return cfg

    def apply_dict(self, data: dict[str, Any]) -> None:
        int_min_bounds: dict[str, int] = {
            "cluster_threshold": 1,
            "uniform_sentence_run": 2,
            "uniform_sentence_spread": 0,
            "max_bold_bullet_run": 2,
            "max_em_dashes_short": 0,
            "max_paragraph_words": 10,
            "youtube_ideal_title_chars": 1,
            "youtube_max_title_chars": 1,
            "linkedin_fold_chars": 1,
        }
        float_min_bounds: dict[str, float] = {
            "max_em_dashes_per_250_words": 0.0,
        }
        bool_fields = {
            "allow_emojis",
            "flag_question_hooks",
            "disallow_forum_links",
            "linkedin_disallow_urls",
            "linkedin_disallow_first_comment",
        }

        for k, v in data.items():
            if k in int_min_bounds and isinstance(v, int) and not isinstance(v, bool):
                min_val = int_min_bounds[k]
                if v < min_val:
                    raise ValueError(f"Invalid config value for '{k}': {v} (must be >= {min_val}).")
                setattr(self, k, v)
            elif k in float_min_bounds and isinstance(v, (int, float)) and not isinstance(v, bool):
                fval = float(v)
                min_fval = float_min_bounds[k]
                if fval < min_fval:
                    raise ValueError(f"Invalid config value for '{k}': {v} (must be >= {min_fval}).")
                setattr(self, k, fval)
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
                for item in v:
                    dom = normalize_domain(str(item))
                    if dom and dom not in self.owned_domains:
                        self.owned_domains.append(dom)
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
            "linkedin_disallow_urls": self.linkedin_disallow_urls,
            "linkedin_disallow_first_comment": self.linkedin_disallow_first_comment,
            "brand_allowlist": [],
            "extra_banned_phrases": {},
            "extra_front_door_jargon": [],
            "owned_domains": [],
            "disallow_forum_links": self.disallow_forum_links,
            "ignore_gates": [],
        }
