"""Deterministic 7-gate editorial quality analyzer (zero LLM dependencies)."""

from __future__ import annotations

import math
import re
from collections import defaultdict
from dataclasses import dataclass
from urllib.parse import urlparse

from editorial_gates.catalog import (
    AI_ACTION_VERBS,
    AI_BUZZWORDS,
    AI_CONSTRUCTIONS,
    BANNED_CLOSERS,
    BANNED_OPENERS,
    DEFAULT_FORUM_DOMAINS,
    DEFAULT_FRONT_DOOR_JARGON,
    ENGAGEMENT_BAIT_PATTERNS,
    FILLER_TRANSITIONS,
    GATE_CATALOG,
    WEASEL_ATTRIBUTIONS,
)
from editorial_gates.config import GatesConfig
from editorial_gates.models import (
    SEVERITY_ORDER,
    Finding,
    GateMeta,
    GateReport,
    Metrics,
    RiskLevel,
)

_FENCE_RE = re.compile(r"^[ \t]*(`{3,}|~{3,})")
_HEADING_RE = re.compile(r"^\s*(#{1,6})\s+(.+?)\s*$")
_BULLET_RE = re.compile(r"^\s*(?:[-*+]|\d+\.)\s+(.*)$")
_BOLD_LEAD_BULLET_RE = re.compile(r"^\s*(?:[-*+]|\d+\.)\s+\*\*[^*]{2,60}\*\*\s*[:\u2014-]")
_URL_RE = re.compile(r"https?://[^\s)\]>\"']+")
_MD_LINK_URL_RE = re.compile(r"\[[^\]]+\]\((https?://[^)\s]+)\)")
_INLINE_CODE_RE = re.compile(r"`[^`]+`")
_PERCENT_CLAIM_RE = re.compile(r"\b\d+(?:\.\d+)?%\s+of\b|\b\d+(?:\.\d+)?x\s+(?:faster|more|better|higher|lower)\b", re.IGNORECASE)
_NAMED_STUDY_RE = re.compile(
    r"\b(?:a|an|recent)\s+(?:[A-Z][a-z]+\s+){1,3}(?:study|report|survey|whitepaper)\s+(?:showed|found|revealed|proved)\b"
)
_FIRST_PERSON_PROOF_RE = re.compile(
    r"\b(?:i\s+(?:ran|tested|measured|built|found|cut|scanned)|we\s+(?:ran|tested|measured|built|found|cut)|my\s+own|our\s+own)\b",
    re.IGNORECASE,
)
# Common pictographic/dingbat/symbol emoji ranges
_EMOJI_RE = re.compile(
    "[\U0001F300-\U0001FAFF\U00002600-\U000027BF\U0001F1E6-\U0001F1FF]"
)


@dataclass
class _Paragraph:
    index: int
    start_line: int
    text: str
    is_bullet_block: bool


def _normalize(text: str) -> str:
    if text.startswith("\ufeff"):
        text = text[1:]
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _strip_frontmatter_and_fences_preserve_lines(raw: str) -> tuple[str, list[str]]:
    """Blank out YAML frontmatter and fenced code blocks while preserving exact line numbers."""
    lines = _normalize(raw).split("\n")
    out = list(lines)

    # Blank leading YAML frontmatter if present
    if lines and lines[0].strip() == "---":
        for i in range(1, len(lines)):
            if lines[i].strip() in ("---", "..."):
                for k in range(0, i + 1):
                    out[k] = ""
                break

    # Blank fenced code blocks
    in_fence = False
    fence_char = ""
    fence_len = 0
    for i, line in enumerate(out):
        m = _FENCE_RE.match(line)
        if not in_fence:
            if m:
                marker = m.group(1)
                in_fence = True
                fence_char = marker[0]
                fence_len = len(marker)
                out[i] = ""
        else:
            out[i] = ""
            if m:
                marker = m.group(1)
                if marker[0] == fence_char and len(marker) >= fence_len and line.strip() == marker:
                    in_fence = False
                    fence_char = ""
                    fence_len = 0

    return "\n".join(out), out


def _mask_allowlist(text: str, allowlist: list[str]) -> str:
    masked = text
    for phrase in allowlist:
        if phrase:
            masked = re.sub(re.escape(phrase), " " * len(phrase), masked, flags=re.IGNORECASE)
    return masked


def _strip_markdown_noise(text: str) -> str:
    # Remove inline code spans and markdown link URLs (keep anchor label text)
    s = _INLINE_CODE_RE.sub(" code ", text)
    s = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", s)
    s = re.sub(r"[*_~]+", "", s)
    return s


def _extract_title_and_paragraphs(clean_lines: list[str]) -> tuple[str, list[_Paragraph]]:
    """Extract first Markdown H1 title (if present) and grouped non-heading paragraphs."""
    h1_title = ""
    paragraphs: list[_Paragraph] = []
    buf_lines: list[str] = []
    buf_start = 1
    buf_is_bullet = False

    def _flush() -> None:
        nonlocal buf_lines, buf_is_bullet
        if buf_lines:
            joined = " ".join(x.strip() for x in buf_lines if x.strip())
            if joined:
                paragraphs.append(
                    _Paragraph(
                        index=len(paragraphs) + 1,
                        start_line=buf_start,
                        text=joined,
                        is_bullet_block=buf_is_bullet,
                    )
                )
        buf_lines = []
        buf_is_bullet = False

    for idx, line in enumerate(clean_lines, start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith("|") or re.match(r"^[-*_]{3,}$", stripped):
            _flush()
            continue

        hm = _HEADING_RE.match(line)
        if hm:
            _flush()
            if hm.group(1) == "#" and not h1_title:
                h1_title = hm.group(2).strip()
            continue

        # Blockquote lines: strip leading `>`
        if stripped.startswith(">"):
            stripped = stripped.lstrip(">").strip()
            if not stripped:
                _flush()
                continue

        is_bullet = bool(_BULLET_RE.match(line))
        if buf_lines and is_bullet != buf_is_bullet:
            _flush()

        if not buf_lines:
            buf_start = idx
            buf_is_bullet = is_bullet
        buf_lines.append(stripped)

    _flush()
    return h1_title, paragraphs


def _split_sentences(prose_text: str) -> list[str]:
    cleaned = _strip_markdown_noise(prose_text)
    # Protect common abbreviations (e.g., i.e., vs., Dr., Mr., U.S.) and decimals (3.5)
    protected = re.sub(r"\b(e\.g|i\.e|vs|etc|Dr|Mr|Ms|Mrs|Sr|Jr)\.", r"\1<DOT>", cleaned, flags=re.IGNORECASE)
    protected = re.sub(r"(\d)\.(\d)", r"\1<DOT>\2", protected)
    raw_parts = re.split(r"(?<=[.!?])\s+", protected.strip())
    sentences = [p.replace("<DOT>", ".").strip() for p in raw_parts if len(p.strip().split()) >= 2]
    return sentences


def analyze_text(
    raw_text: str,
    *,
    source: str = "<stdin>",
    channel: str = "blog",
    title: str = "",
    config: GatesConfig | None = None,
) -> GateReport:
    """Run all 7 deterministic editorial quality gates on a piece of content."""
    cfg = config or GatesConfig()
    ch = channel.lower().strip()
    clean_text, clean_lines = _strip_frontmatter_and_fences_preserve_lines(raw_text)
    detected_h1, paragraphs = _extract_title_and_paragraphs(clean_lines)
    effective_title = title.strip() or detected_h1

    findings: list[Finding] = []
    # Track distinct AI-tell matches per paragraph index for the Cluster Rule
    para_tells: dict[int, list[str]] = defaultdict(list)

    def _emit(f: Finding, *, count_as_ai_tell: bool = False) -> None:
        if cfg.is_ignored(f.gate_id):
            return
        findings.append(f)
        if count_as_ai_tell and f.paragraph is not None:
            tag = (f.matched_text or f.message).lower()[:40]
            if tag not in para_tells[f.paragraph]:
                para_tells[f.paragraph].append(tag)

    # Combine built-in vocab + user extra banned phrases
    all_verbs = dict(AI_ACTION_VERBS)
    for phrase, repl in cfg.extra_banned_phrases.items():
        all_verbs[r"\b" + re.escape(phrase) + r"\b"] = repl

    # Scan each paragraph for EG001, EG002, EG003, EG004
    for para in paragraphs:
        masked = _mask_allowlist(_strip_markdown_noise(para.text), cfg.brand_allowlist)

        # EG001: AI Action Verbs & Era Markers
        for pat, replacement in all_verbs.items():
            m = re.search(pat, masked, flags=re.IGNORECASE)
            if m:
                _emit(
                    Finding(
                        gate_id="EG001",
                        severity="warning",
                        message=f"AI vocabulary marker '{m.group(0)}' in paragraph {para.index}.",
                        line=para.start_line,
                        paragraph=para.index,
                        matched_text=m.group(0),
                        suggestion=f"Replace with: {replacement}.",
                    ),
                    count_as_ai_tell=True,
                )

        # EG002: Vague Buzzwords & Inflated Significance
        for pat, replacement in AI_BUZZWORDS.items():
            m = re.search(pat, masked, flags=re.IGNORECASE)
            if m:
                _emit(
                    Finding(
                        gate_id="EG002",
                        severity="warning",
                        message=f"Vague hype/inflated phrase '{m.group(0)}' in paragraph {para.index}.",
                        line=para.start_line,
                        paragraph=para.index,
                        matched_text=m.group(0),
                        suggestion=f"Replace with specifics: {replacement}.",
                    ),
                    count_as_ai_tell=True,
                )

        # EG003: Structural Watermarks & Academic Filler Transitions
        for label, pat, advice in AI_CONSTRUCTIONS:
            m = re.search(pat, masked, flags=re.IGNORECASE)
            if m:
                _emit(
                    Finding(
                        gate_id="EG003",
                        severity="warning",
                        message=f"{label} detected in paragraph {para.index}: '{m.group(0).strip()}'.",
                        line=para.start_line,
                        paragraph=para.index,
                        matched_text=m.group(0).strip(),
                        suggestion=advice,
                    ),
                    count_as_ai_tell=True,
                )

        for pat, repl in FILLER_TRANSITIONS.items():
            m = re.search(pat, masked, flags=re.IGNORECASE)
            if m:
                _emit(
                    Finding(
                        gate_id="EG003",
                        severity="warning",
                        message=f"Filler transition '{m.group(0)}' in paragraph {para.index}.",
                        line=para.start_line,
                        paragraph=para.index,
                        matched_text=m.group(0),
                        suggestion=f"Replace with: {repl}.",
                    ),
                    count_as_ai_tell=True,
                )

        # EG004: Weasel attribution & uncited false precision
        # Keep raw para.text to check whether inline markdown link exists
        raw_sentences = re.split(r"(?<=[.!?])\s+", para.text.strip())
        for sent in raw_sentences:
            has_inline_link = bool(_MD_LINK_URL_RE.search(sent) or _URL_RE.search(sent))
            has_first_person = bool(_FIRST_PERSON_PROOF_RE.search(sent))

            for wpat in WEASEL_ATTRIBUTIONS:
                wm = re.search(wpat, sent, flags=re.IGNORECASE)
                if wm and not has_inline_link:
                    _emit(
                        Finding(
                            gate_id="EG004",
                            severity="error",
                            message=f"Weasel attribution '{wm.group(0)}' with no named/linked source in paragraph {para.index}.",
                            line=para.start_line,
                            paragraph=para.index,
                            matched_text=wm.group(0),
                            suggestion="Name the specific source and link it inline in this sentence, or cut the claim.",
                        ),
                        count_as_ai_tell=True,
                    )

            if ch in ("blog", "article", "web") and not has_inline_link and not has_first_person:
                pm = _PERCENT_CLAIM_RE.search(sent) or _NAMED_STUDY_RE.search(sent)
                if pm:
                    _emit(
                        Finding(
                            gate_id="EG004",
                            severity="error",
                            message=f"Uncited precision/study claim '{pm.group(0)}' in paragraph {para.index}.",
                            line=para.start_line,
                            paragraph=para.index,
                            matched_text=pm.group(0),
                            suggestion="Verify the number and add an inline markdown link `[source](https://...)` in the same sentence, or cut it.",
                        ),
                        count_as_ai_tell=True,
                    )

    # EG003: Banned Openers (first paragraph) and Banned Closers (last paragraph)
    if paragraphs:
        first_p = paragraphs[0]
        first_masked = _mask_allowlist(_strip_markdown_noise(first_p.text), cfg.brand_allowlist).strip()
        for opat, advice in BANNED_OPENERS:
            m = re.search(opat, first_masked, flags=re.IGNORECASE)
            if m:
                _emit(
                    Finding(
                        gate_id="EG003",
                        severity="error",
                        message=f"Banned AI opener '{m.group(0)}' in opening paragraph.",
                        line=first_p.start_line,
                        paragraph=first_p.index,
                        matched_text=m.group(0),
                        suggestion=advice,
                    ),
                    count_as_ai_tell=True,
                )

        last_p = paragraphs[-1]
        last_masked = _mask_allowlist(_strip_markdown_noise(last_p.text), cfg.brand_allowlist)
        for cpat, advice in BANNED_CLOSERS:
            m = re.search(cpat, last_masked, flags=re.IGNORECASE)
            if m:
                _emit(
                    Finding(
                        gate_id="EG003",
                        severity="warning",
                        message=f"Banned summary closer '{m.group(0)}' in final paragraph.",
                        line=last_p.start_line,
                        paragraph=last_p.index,
                        matched_text=m.group(0),
                        suggestion=advice,
                    ),
                    count_as_ai_tell=True,
                )

    # EG005: Cluster rule, sentence rhythm burstiness, bold-bullet spam, em-dashes, emojis, wall-of-text
    cluster_count = 0
    for para in paragraphs:
        tells = para_tells.get(para.index, [])
        if len(tells) >= cfg.cluster_threshold:
            cluster_count += 1
            _emit(
                Finding(
                    gate_id="EG005",
                    severity="error",
                    message=(
                        f"AI tell cluster in paragraph {para.index} ({len(tells)} distinct markers: "
                        f"{', '.join(tells[:4])})."
                    ),
                    line=para.start_line,
                    paragraph=para.index,
                    suggestion="Rewrite the entire paragraph from scratch instead of doing word-by-word swaps.",
                )
            )

    all_sentences: list[str] = []
    for para in paragraphs:
        sents = _split_sentences(para.text)
        all_sentences.extend(sents)
        if para.is_bullet_block:
            continue
        words_in_para = len(_strip_markdown_noise(para.text).split())
        if words_in_para > cfg.max_paragraph_words:
            _emit(
                Finding(
                    gate_id="EG005",
                    severity="info",
                    message=f"Dense paragraph {para.index} ({words_in_para} words; max {cfg.max_paragraph_words}).",
                    line=para.start_line,
                    paragraph=para.index,
                    suggestion="Split into two shorter paragraphs for scanability.",
                )
            )

        lens = [len(s.split()) for s in sents]
        if len(lens) >= cfg.uniform_sentence_run:
            # Check for N consecutive sentences within `uniform_sentence_spread` words of each other
            for i in range(len(lens) - cfg.uniform_sentence_run + 1):
                window = lens[i : i + cfg.uniform_sentence_run]
                if max(window) - min(window) <= cfg.uniform_sentence_spread and min(window) >= 8:
                    _emit(
                        Finding(
                            gate_id="EG005",
                            severity="warning",
                            message=(
                                f"Monotonous sentence rhythm in paragraph {para.index} "
                                f"({cfg.uniform_sentence_run} consecutive sentences of lengths {window})."
                            ),
                            line=para.start_line,
                            paragraph=para.index,
                            suggestion="Mix short 5-word punches with longer explanations to restore human burstiness.",
                        )
                    )
                    break

    # Bold-first bullet list run check
    bold_run = 0
    bold_run_start = 1
    for line_no, line in enumerate(clean_lines, start=1):
        if _BOLD_LEAD_BULLET_RE.match(line):
            if bold_run == 0:
                bold_run_start = line_no
            bold_run += 1
        elif line.strip():
            if bold_run >= cfg.max_bold_bullet_run:
                _emit(
                    Finding(
                        gate_id="EG005",
                        severity="warning",
                        message=f"Uniform '**Bold**: ...' bullet template repeated {bold_run} times in a row.",
                        line=bold_run_start,
                        suggestion="Vary bullet openings (start some with verbs or plain sentences) or convert to prose.",
                    )
                )
            bold_run = 0
    if bold_run >= cfg.max_bold_bullet_run:
        _emit(
            Finding(
                gate_id="EG005",
                severity="warning",
                message=f"Uniform '**Bold**: ...' bullet template repeated {bold_run} times in a row.",
                line=bold_run_start,
                suggestion="Vary bullet openings (start some with verbs or plain sentences) or convert to prose.",
            )
        )

    # Em-dash and emoji density across body paragraphs (excludes Markdown headings and tables)
    body_prose = _strip_markdown_noise("\n\n".join(p.text for p in paragraphs))
    total_words = len(body_prose.split())
    em_dashes = body_prose.count("\u2014")
    emojis = len(_EMOJI_RE.findall(body_prose))

    if ch in ("linkedin", "shorts", "tiktok", "social"):
        if em_dashes > cfg.max_em_dashes_short:
            _emit(
                Finding(
                    gate_id="EG005",
                    severity="warning",
                    message=f"Em-dash overuse for short {ch} copy ({em_dashes} found; max {cfg.max_em_dashes_short}).",
                    suggestion="Replace excess em-dashes with periods, commas, colons, or parentheses.",
                )
            )
    elif total_words >= 80:
        allowed_em = max(2, int(math.ceil((total_words / 250.0) * cfg.max_em_dashes_per_250_words)))
        if em_dashes > allowed_em:
            _emit(
                Finding(
                    gate_id="EG005",
                    severity="warning",
                    message=f"High em-dash density ({em_dashes} em-dashes in {total_words} words; target <= {allowed_em}).",
                    suggestion="Replace most em-dashes with periods, colons, or parentheses.",
                )
            )

    if not cfg.allow_emojis and emojis > 0:
        _emit(
            Finding(
                gate_id="EG005",
                severity="warning",
                message=f"Decorative emoji padding detected ({emojis} emoji(s) in body text).",
                suggestion="Remove decorative emojis from body copy (or set `allow_emojis: true` in gates.json).",
            )
        )

    # EG006: Front-Door Title Packaging, Platform Fold, and Engagement-Bait CTAs
    jargon_terms = list(DEFAULT_FRONT_DOOR_JARGON) + list(cfg.extra_front_door_jargon)
    if effective_title and ch in ("youtube", "shorts", "tiktok", "linkedin", "social"):
        found_jargon: list[str] = []
        for term in jargon_terms:
            if re.search(r"\b" + re.escape(term) + r"\b", effective_title, flags=re.IGNORECASE):
                if term not in found_jargon:
                    found_jargon.append(term)
        if found_jargon:
            _emit(
                Finding(
                    gate_id="EG006",
                    severity="warning",
                    message=f"Insider jargon in front-door title: {', '.join(found_jargon)} ('{effective_title}').",
                    line=1,
                    matched_text=", ".join(found_jargon),
                    suggestion="Lead the title with the concrete real-world failure, payoff, or curiosity question; move technical jargon to the description and tags.",
                )
            )

    if effective_title and ch in ("youtube", "shorts"):
        tlen = len(effective_title)
        if tlen > cfg.youtube_max_title_chars:
            _emit(
                Finding(
                    gate_id="EG006",
                    severity="error",
                    message=f"YouTube title exceeds hard limit ({tlen} chars; max {cfg.youtube_max_title_chars}).",
                    line=1,
                    suggestion=f"Cut title under {cfg.youtube_ideal_title_chars} characters so it never truncates on mobile.",
                )
            )
        elif tlen > cfg.youtube_ideal_title_chars:
            _emit(
                Finding(
                    gate_id="EG006",
                    severity="info",
                    message=f"Long YouTube title ({tlen} chars; ideal <= {cfg.youtube_ideal_title_chars} for mobile truncation).",
                    line=1,
                    suggestion=f"Tighten under {cfg.youtube_ideal_title_chars} characters.",
                )
            )

    if ch == "linkedin" and paragraphs:
        hook_text = _strip_markdown_noise(paragraphs[0].text)
        if len(hook_text) > cfg.linkedin_fold_chars:
            _emit(
                Finding(
                    gate_id="EG006",
                    severity="warning",
                    message=f"LinkedIn opening hook is {len(hook_text)} chars (exceeds ~{cfg.linkedin_fold_chars}-char mobile fold).",
                    line=paragraphs[0].start_line,
                    paragraph=1,
                    suggestion="Tighten your opening 1-2 lines so the full hook lands before 'see more'.",
                )
            )
        if cfg.flag_question_hooks and hook_text.rstrip().endswith("?"):
            _emit(
                Finding(
                    gate_id="EG006",
                    severity="warning",
                    message="LinkedIn post opens with a question hook.",
                    line=paragraphs[0].start_line,
                    paragraph=1,
                    suggestion="Open with a concrete claim, judgment call, or observed result instead of a question.",
                )
            )

    # Engagement-bait CTAs across any channel
    for eb_pat in ENGAGEMENT_BAIT_PATTERNS:
        m = re.search(eb_pat, body_prose, flags=re.IGNORECASE)
        if m:
            _emit(
                Finding(
                    gate_id="EG006",
                    severity="warning",
                    message=f"Engagement-bait CTA detected: '{m.group(0)}'.",
                    matched_text=m.group(0),
                    suggestion="Replace with a specific takeaway, resource link, or genuine discussion question.",
                )
            )

    # EG007: Owned-domain UTM compliance + no forum/community links in public copy
    seen_urls: set[str] = set()
    for line_no, line in enumerate(clean_lines, start=1):
        for um in _URL_RE.finditer(line):
            raw_url = um.group(0).rstrip(".,;:)")
            if raw_url in seen_urls:
                continue
            seen_urls.add(raw_url)
            parsed = urlparse(raw_url)
            host = (parsed.hostname or "").lower()

            if cfg.disallow_forum_links and ch != "docs":
                if any(host == fdom or host.endswith("." + fdom) for fdom in DEFAULT_FORUM_DOMAINS):
                    _emit(
                        Finding(
                            gate_id="EG007",
                            severity="warning",
                            message=f"Forum/community link `{raw_url}` found in public {ch} copy.",
                            line=line_no,
                            matched_text=raw_url,
                            suggestion="Answer the question directly and cite the original primary source (docs, study, or vendor announcement) instead of linking readers to a forum thread.",
                        )
                    )

            if cfg.owned_domains and ch in ("linkedin", "social", "email", "youtube", "shorts", "tiktok"):
                if any(host == dom or host.endswith("." + dom) for dom in cfg.owned_domains):
                    if "utm_source=" not in (parsed.query or "").lower():
                        _emit(
                            Finding(
                                gate_id="EG007",
                                severity="warning",
                                message=f"Owned-property link `{raw_url}` in {ch} copy is missing UTM parameters.",
                                line=line_no,
                                matched_text=raw_url,
                                suggestion=f"Supply a UTM-tagged URL (e.g. `?utm_source={ch}&utm_medium=organic&utm_campaign=...`) before publishing.",
                            )
                        )

    # Compute rhythm statistics & editorial score
    sent_lengths = [len(s.split()) for s in all_sentences]
    if sent_lengths:
        avg_sent = sum(sent_lengths) / len(sent_lengths)
        variance = sum((x - avg_sent) ** 2 for x in sent_lengths) / len(sent_lengths)
        std_dev = math.sqrt(variance)
    else:
        avg_sent = 0.0
        std_dev = 0.0

    # AI Detection Risk Rating
    total_ai_tells = sum(len(v) for v in para_tells.values())
    if cluster_count > 0 or total_ai_tells >= 6:
        ai_risk: RiskLevel = "HIGH"
    elif total_ai_tells >= 2:
        ai_risk = "MEDIUM"
    else:
        ai_risk = "LOW"

    # Score: start at 100, deduct 12 per error, 4 per warning, 1 per info (clamped 0..100)
    err_c = sum(1 for f in findings if f.severity == "error")
    warn_c = sum(1 for f in findings if f.severity == "warning")
    info_c = sum(1 for f in findings if f.severity == "info")
    score = max(0, min(100, 100 - (err_c * 12) - (warn_c * 4) - info_c))

    findings.sort(
        key=lambda f: (
            SEVERITY_ORDER.get(f.severity, 9),
            f.gate_id,
            f.line or 0,
            f.paragraph or 0,
        )
    )

    metrics = Metrics(
        word_count=total_words,
        reading_time_min=round(total_words / 220.0, 1) if total_words else 0.0,
        paragraph_count=len(paragraphs),
        sentence_count=len(all_sentences),
        avg_sentence_words=round(avg_sent, 1),
        sentence_std_dev=round(std_dev, 1),
        em_dash_count=em_dashes,
        emoji_count=emojis,
        cluster_paragraphs=cluster_count,
        editorial_score=score,
        ai_risk=ai_risk,
    )

    return GateReport(
        source=source,
        channel=ch,
        title=effective_title,
        metrics=metrics,
        findings=findings,
    )


def list_gates() -> list[GateMeta]:
    """Return sorted gate catalog entries."""
    return [GATE_CATALOG[k] for k in sorted(GATE_CATALOG)]
