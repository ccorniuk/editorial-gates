"""Deterministic 7-gate editorial quality analyzer (zero LLM dependencies)."""

from __future__ import annotations

import math
import re
from collections import defaultdict
from dataclasses import dataclass
from urllib.parse import parse_qs, urlparse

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
    MILD_TRANSITIONS,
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
    Severity,
)

_FENCE_RE = re.compile(r"^[ \t]*(`{3,}|~{3,})")
_YAML_KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_-]*\s*:")
_HEADING_RE = re.compile(r"^\s*(#{1,6})\s+(.+?)\s*$")
_HR_RE = re.compile(r"^(?:[-*_]\s*){3,}$")
_BULLET_RE = re.compile(r"^\s*(?:[-*+]|\d+\.)\s+(.*)$")
_BOLD_LEAD_BULLET_RE = re.compile(
    r"^\s*(?:>\s*)*(?:[-*+]|\d+\.)\s+\*\*[^*]{2,60}(?:[:\u2014-]\*\*|\*\*\s*[:\u2014-])"
)
_BLOCKQUOTE_PREFIX_RE = re.compile(r"^(?:\s*>\s*)+")
_REF_LINK_DEF_RE = re.compile(r"^[ \t]{0,3}\[([^\]]+)\]:\s*(\S+)")
_REF_LINK_USE_RE = re.compile(r"\[([^\]]+)\]\[([^\]]*)\]")
_URL_RE = re.compile(r"https?://[^\s)\]>\"']+")
_MD_LINK_URL_RE = re.compile(r"\[[^\]]+\]\((https?://[^)\s]+)\)")
_MD_IMAGE_RE = re.compile(r"!\[[^\]]*\]\([^)]+\)")
_INLINE_CODE_RE = re.compile(r"(?<!`)(`+)(?!`)(.+?)(?<!`)\1(?!`)")
_URL_TRAILING_STRIP = ".,;:)!?*_`~"
_PERCENT_CLAIM_RE = re.compile(
    r"\b(?!(?:0|100)(?:\.0+)?%\s+of\b)\d+(?:\.\d+)?%\s+of\b"
    r"(?!\s+(?:the\s+)?(?:container|width|height|viewport|screen|page|frame|box|column|row|grid|canvas|image|window)\b)"
    r"|\b\d+(?:\.\d+)?x\s+(?:faster|more|better|higher|lower)\b",
    re.IGNORECASE,
)
_NAMED_STUDY_RE = re.compile(
    r"\b(?:a|an|recent)\s+(?:[A-Z][A-Za-z0-9&-]*\s+){1,3}(?:study|report|survey|whitepaper)\s+(?:showed|found|revealed|proved)\b"
)
_FIRST_PERSON_PROOF_RE = re.compile(
    r"\b(?:i|we)\s+(?:ran|tested|measured|built|found|cut|scanned|reduced|saved|observed|benchmarked)\b"
    r"|\b(?:my|our)\s+own\b",
    re.IGNORECASE,
)
_ABBREV_RE = re.compile(
    r"\b(?:e\.g|i\.e|vs|etc|Dr|Mr|Ms|Mrs|Sr|Jr|Prof|St|Inc|Ltd|Co|Fig|No|"
    r"Jan|Feb|Mar|Apr|Aug|Sep|Sept|Oct|Nov|Dec|U\.S|U\.K|U\.N|E\.U|"
    r"Ph\.D|B\.A|M\.A|M\.S|a\.m|p\.m)\.",
    re.IGNORECASE,
)
_INITIAL_RE = re.compile(r"\b([A-Z])\.(?=\s+[A-Z])")
_SENTENCE_SPLIT_RE = re.compile(r"(?:(?<=[.!?][\"')\]][\"')\]])|(?<=[.!?][\"')\]])|(?<=[.!?]))\s+")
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


@dataclass
class _CandidateMatch:
    start: int
    end: int
    priority: int
    gate_id: str
    severity: Severity
    message: str
    line: int
    paragraph: int
    matched_text: str
    suggestion: str
    count_as_ai_tell: bool


def _normalize(text: str) -> str:
    if text.startswith("\ufeff"):
        text = text[1:]
    return (
        text.replace("\r\n", "\n")
        .replace("\r", "\n")
        .replace("\u2018", "'")
        .replace("\u2019", "'")
        .replace("\u201c", '"')
        .replace("\u201d", '"')
    )


def _strip_frontmatter_and_fences_preserve_lines(raw: str) -> tuple[str, list[str]]:
    """Blank out YAML frontmatter and fenced code blocks while preserving exact line numbers."""
    lines = _normalize(raw).split("\n")
    out = list(lines)

    # Blank leading YAML frontmatter only if closing delimiter exists and block contains a key: line
    if lines and lines[0].strip() == "---":
        for i in range(1, len(lines)):
            if lines[i].strip() in ("---", "..."):
                has_yaml_key = any(_YAML_KEY_RE.match(lines[k].strip()) for k in range(1, i))
                if has_yaml_key:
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
                rest = line[m.end() :]
                # Reject inline backtick spans starting at column 0 (e.g. ```code```)
                if marker[0] == "`" and "`" in rest:
                    continue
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


def _strip_inline_code(text: str) -> str:
    return _INLINE_CODE_RE.sub(" code ", text)


def _strip_markdown_noise(text: str) -> str:
    # Remove multi-backtick inline code spans, images, markdown links (keep label), bare URLs, emphasis
    s = _strip_inline_code(text)
    s = _MD_IMAGE_RE.sub(" ", s)
    s = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", s)
    s = _REF_LINK_USE_RE.sub(r"\1", s)
    s = _URL_RE.sub(" ", s)
    s = re.sub(r"[*_~]+", "", s)
    return s


def _term_pattern(term: str) -> str:
    """Build regex matching `term` with conditional word boundaries for non-word chars (e.g. C++, .NET, #1)."""
    esc = re.escape(term)
    left = r"\b" if term and (term[0].isalnum() or term[0] == "_") else r"(?<!\w)"
    right = r"\b" if term and (term[-1].isalnum() or term[-1] == "_") else r"(?!\w)"
    return f"{left}{esc}{right}"


def _extract_title_and_paragraphs(clean_lines: list[str]) -> tuple[str, list[_Paragraph], dict[str, str]]:
    """Extract first Markdown H1 title, separated paragraphs/bullet items, and reference link defs."""
    h1_title = ""
    paragraphs: list[_Paragraph] = []
    ref_links: dict[str, str] = {}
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
        # Strip leading blockquote markers before checking HR, headings, ref-links, and bullets
        content = _BLOCKQUOTE_PREFIX_RE.sub("", line)
        stripped = content.strip()
        if not stripped or stripped.startswith("|") or _HR_RE.match(stripped):
            _flush()
            continue

        rm = _REF_LINK_DEF_RE.match(content)
        if rm:
            _flush()
            ref_key = rm.group(1).strip().lower()
            ref_url = rm.group(2).strip().strip("<>")
            ref_links[ref_key] = ref_url
            continue

        hm = _HEADING_RE.match(content)
        if hm:
            _flush()
            if hm.group(1) == "#" and not h1_title:
                h1_title = hm.group(2).strip()
            continue

        bm = _BULLET_RE.match(content)
        if bm:
            # Keep every bullet item separated with its prefix stripped
            _flush()
            item_text = bm.group(1).strip()
            if item_text:
                paragraphs.append(
                    _Paragraph(
                        index=len(paragraphs) + 1,
                        start_line=idx,
                        text=item_text,
                        is_bullet_block=True,
                    )
                )
            continue

        if buf_lines and buf_is_bullet:
            _flush()

        if not buf_lines:
            buf_start = idx
            buf_is_bullet = False
        buf_lines.append(stripped)

    _flush()
    return h1_title, paragraphs, ref_links


def _protect_abbreviations(text: str) -> str:
    protected = _ABBREV_RE.sub(lambda m: m.group(0).replace(".", "<DOT>"), text)
    protected = _INITIAL_RE.sub(r"\1<DOT>", protected)
    protected = re.sub(r"(\d)\.(\d)", r"\1<DOT>\2", protected)
    return protected


def _split_raw_sentences(text: str) -> list[str]:
    stripped = text.strip()
    if not stripped:
        return []
    protected = _protect_abbreviations(stripped)
    raw_parts = _SENTENCE_SPLIT_RE.split(protected)
    return [p.replace("<DOT>", ".").strip() for p in raw_parts if p.strip()]


def _split_sentences(prose_text: str) -> list[str]:
    cleaned = _strip_markdown_noise(prose_text)
    raw_parts = _split_raw_sentences(cleaned)
    return [p for p in raw_parts if p and re.search(r"[A-Za-z0-9]", p)]


def _sentence_has_link(raw_sent: str, ref_links: dict[str, str]) -> bool:
    if _MD_LINK_URL_RE.search(raw_sent) or _URL_RE.search(raw_sent):
        return True
    for rm in _REF_LINK_USE_RE.finditer(raw_sent):
        ref_key = (rm.group(2) or rm.group(1)).strip().lower()
        target = ref_links.get(ref_key, "")
        if target.startswith(("http://", "https://")):
            return True
    return False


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
    _, clean_lines = _strip_frontmatter_and_fences_preserve_lines(raw_text)
    detected_h1, paragraphs, ref_links = _extract_title_and_paragraphs(clean_lines)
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
        all_verbs[_term_pattern(phrase)] = repl

    # Scan each paragraph for EG001, EG002, EG003, EG004 with longest-match-first span dedup
    total_paras = len(paragraphs)
    for para in paragraphs:
        masked = _mask_allowlist(_strip_markdown_noise(para.text), cfg.brand_allowlist)
        candidates: list[_CandidateMatch] = []

        # EG001: AI Action Verbs & Era Markers
        for pat, replacement in all_verbs.items():
            m = re.search(pat, masked, flags=re.IGNORECASE)
            if m:
                candidates.append(
                    _CandidateMatch(
                        start=m.start(),
                        end=m.end(),
                        priority=1,
                        gate_id="EG001",
                        severity="warning",
                        message=f"AI vocabulary marker '{m.group(0)}' in paragraph {para.index}.",
                        line=para.start_line,
                        paragraph=para.index,
                        matched_text=m.group(0),
                        suggestion=f"Replace with: {replacement}.",
                        count_as_ai_tell=True,
                    )
                )

        # EG002: Vague Buzzwords & Inflated Significance
        for pat, replacement in AI_BUZZWORDS.items():
            m = re.search(pat, masked, flags=re.IGNORECASE)
            if m:
                candidates.append(
                    _CandidateMatch(
                        start=m.start(),
                        end=m.end(),
                        priority=2,
                        gate_id="EG002",
                        severity="warning",
                        message=f"Vague hype/inflated phrase '{m.group(0)}' in paragraph {para.index}.",
                        line=para.start_line,
                        paragraph=para.index,
                        matched_text=m.group(0),
                        suggestion=f"Replace with specifics: {replacement}.",
                        count_as_ai_tell=True,
                    )
                )

        # EG003: Structural Watermarks & Academic Filler Transitions
        for label, pat, advice in AI_CONSTRUCTIONS:
            m = re.search(pat, masked, flags=re.IGNORECASE)
            if m:
                candidates.append(
                    _CandidateMatch(
                        start=m.start(),
                        end=m.end(),
                        priority=0,
                        gate_id="EG003",
                        severity="warning",
                        message=f"{label} detected in paragraph {para.index}: '{m.group(0).strip()}'.",
                        line=para.start_line,
                        paragraph=para.index,
                        matched_text=m.group(0).strip(),
                        suggestion=advice,
                        count_as_ai_tell=True,
                    )
                )

        for pat, repl in FILLER_TRANSITIONS.items():
            m = re.search(pat, masked, flags=re.IGNORECASE)
            if m:
                is_mild = pat in MILD_TRANSITIONS
                candidates.append(
                    _CandidateMatch(
                        start=m.start(),
                        end=m.end(),
                        priority=3,
                        gate_id="EG003",
                        severity="warning",
                        message=f"Filler transition '{m.group(0)}' in paragraph {para.index}.",
                        line=para.start_line,
                        paragraph=para.index,
                        matched_text=m.group(0),
                        suggestion=f"Replace with: {repl}.",
                        count_as_ai_tell=not is_mild,
                    )
                )

        # EG003: Banned Openers (first paragraph) and Banned Closers (last paragraph)
        if para.index == 1:
            stripped_lead = len(masked) - len(masked.lstrip())
            first_masked = masked.lstrip()
            for opat, advice in BANNED_OPENERS:
                m = re.search(opat, first_masked, flags=re.IGNORECASE)
                if m:
                    candidates.append(
                        _CandidateMatch(
                            start=stripped_lead + m.start(),
                            end=stripped_lead + m.end(),
                            priority=0,
                            gate_id="EG003",
                            severity="error",
                            message=f"Banned AI opener '{m.group(0)}' in opening paragraph.",
                            line=para.start_line,
                            paragraph=para.index,
                            matched_text=m.group(0),
                            suggestion=advice,
                            count_as_ai_tell=True,
                        )
                    )

        if para.index == total_paras:
            for cpat, advice in BANNED_CLOSERS:
                m = re.search(cpat, masked, flags=re.IGNORECASE)
                if m:
                    candidates.append(
                        _CandidateMatch(
                            start=m.start(),
                            end=m.end(),
                            priority=0,
                            gate_id="EG003",
                            severity="warning",
                            message=f"Banned summary closer '{m.group(0)}' in final paragraph.",
                            line=para.start_line,
                            paragraph=para.index,
                            matched_text=m.group(0),
                            suggestion=advice,
                            count_as_ai_tell=True,
                        )
                    )

        # EG004: Weasel attribution & uncited false precision
        para_has_first_person = bool(_FIRST_PERSON_PROOF_RE.search(_strip_inline_code(para.text)))
        raw_sentences = _split_raw_sentences(para.text)
        search_cursor = 0
        for sent in raw_sentences:
            has_link = _sentence_has_link(sent, ref_links)
            sent_clean_masked = _mask_allowlist(_strip_markdown_noise(sent), cfg.brand_allowlist)
            sent_no_code_masked = _mask_allowlist(_strip_inline_code(sent), cfg.brand_allowlist)

            # Locate sentence slice in paragraph `masked` so EG004 participates in span dedup
            s_pos = masked.find(sent_clean_masked, search_cursor) if sent_clean_masked else -1
            if s_pos >= 0:
                s_end = s_pos + len(sent_clean_masked)
                search_cursor = s_end
            else:
                s_pos = search_cursor
                s_end = len(masked)

            if not has_link:
                for wpat in WEASEL_ATTRIBUTIONS:
                    wm = re.search(wpat, sent_no_code_masked, flags=re.IGNORECASE)
                    if wm:
                        # Map match span inside `masked` sentence slice
                        mm = re.search(wpat, masked[s_pos:s_end], flags=re.IGNORECASE)
                        if mm:
                            m_start = s_pos + mm.start()
                            m_end = s_pos + mm.end()
                        else:
                            m_start = s_pos + wm.start()
                            m_end = s_pos + wm.end()
                        candidates.append(
                            _CandidateMatch(
                                start=m_start,
                                end=m_end,
                                priority=4,
                                gate_id="EG004",
                                severity="error",
                                message=f"Weasel attribution '{wm.group(0)}' with no named/linked source in paragraph {para.index}.",
                                line=para.start_line,
                                paragraph=para.index,
                                matched_text=wm.group(0),
                                suggestion="Name the specific source and link it inline in this sentence, or cut the claim.",
                                count_as_ai_tell=True,
                            )
                        )

                if ch in ("blog", "article", "web") and not para_has_first_person:
                    pm = _PERCENT_CLAIM_RE.search(sent_no_code_masked) or _NAMED_STUDY_RE.search(sent_no_code_masked)
                    if pm:
                        mm = _PERCENT_CLAIM_RE.search(masked[s_pos:s_end]) or _NAMED_STUDY_RE.search(masked[s_pos:s_end])
                        if mm:
                            m_start = s_pos + mm.start()
                            m_end = s_pos + mm.end()
                        else:
                            m_start = s_pos + pm.start()
                            m_end = s_pos + pm.end()
                        candidates.append(
                            _CandidateMatch(
                                start=m_start,
                                end=m_end,
                                priority=4,
                                gate_id="EG004",
                                severity="error",
                                message=f"Uncited precision/study claim '{pm.group(0)}' in paragraph {para.index}.",
                                line=para.start_line,
                                paragraph=para.index,
                                matched_text=pm.group(0),
                                suggestion="Verify the number and add an inline markdown link `[source](https://...)` in the same sentence, or cut it.",
                                count_as_ai_tell=True,
                            )
                        )

        # Prefer longest match first to prevent overlapping double-counting
        candidates.sort(key=lambda c: (-(c.end - c.start), c.priority, c.start))
        used_spans: list[tuple[int, int]] = []
        for cand in candidates:
            if any(cand.start < ue and cand.end > us for us, ue in used_spans):
                continue
            if cfg.is_ignored(cand.gate_id):
                continue
            used_spans.append((cand.start, cand.end))
            _emit(
                Finding(
                    gate_id=cand.gate_id,
                    severity=cand.severity,
                    message=cand.message,
                    line=cand.line,
                    paragraph=cand.paragraph,
                    matched_text=cand.matched_text,
                    suggestion=cand.suggestion,
                ),
                count_as_ai_tell=cand.count_as_ai_tell,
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
    rhythm_candidates: list[tuple[_Paragraph, list[int]]] = []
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
            for i in range(len(lens) - cfg.uniform_sentence_run + 1):
                window = lens[i : i + cfg.uniform_sentence_run]
                if max(window) - min(window) <= cfg.uniform_sentence_spread and min(window) >= 8:
                    rhythm_candidates.append((para, window))
                    break

    # Compute rhythm statistics before emitting uniform-rhythm findings
    sent_lengths = [len(s.split()) for s in all_sentences]
    if sent_lengths:
        avg_sent = sum(sent_lengths) / len(sent_lengths)
        variance = sum((x - avg_sent) ** 2 for x in sent_lengths) / len(sent_lengths)
        std_dev = math.sqrt(variance)
    else:
        avg_sent = 0.0
        std_dev = 0.0

    # Downgrade single-paragraph uniform rhythm findings to info unless overall doc burstiness is also low
    low_doc_burstiness = len(all_sentences) >= 8 and std_dev < 5.5
    rhythm_severity: Severity = "warning" if low_doc_burstiness else "info"
    for para, window in rhythm_candidates:
        _emit(
            Finding(
                gate_id="EG005",
                severity=rhythm_severity,
                message=(
                    f"Monotonous sentence rhythm in paragraph {para.index} "
                    f"({cfg.uniform_sentence_run} consecutive sentences of lengths {window})."
                ),
                line=para.start_line,
                paragraph=para.index,
                suggestion="Mix short 5-word punches with longer explanations to restore human burstiness.",
            )
        )

    # Bold-first bullet list run check (reset on blank lines, fences, headings, and non-bold lines)
    bold_run = 0
    bold_run_start = 1
    for line_no, line in enumerate(clean_lines, start=1):
        if _BOLD_LEAD_BULLET_RE.match(line):
            if bold_run == 0:
                bold_run_start = line_no
            bold_run += 1
        else:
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
    body_prose_masked = _mask_allowlist(body_prose, cfg.brand_allowlist)
    total_words = len(body_prose.split())
    em_dashes = body_prose_masked.count("\u2014")
    emojis = len(_EMOJI_RE.findall(body_prose_masked))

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
    effective_title_masked = _mask_allowlist(effective_title, cfg.brand_allowlist)
    if effective_title and ch in ("youtube", "shorts", "tiktok", "linkedin", "social"):
        found_jargon: list[str] = []
        for term in jargon_terms:
            if re.search(_term_pattern(term), effective_title_masked, flags=re.IGNORECASE):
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
        if cfg.flag_question_hooks:
            hook_sents = _split_sentences(paragraphs[0].text)
            first_hook_sent = hook_sents[0] if hook_sents else hook_text
            if first_hook_sent.rstrip().endswith("?"):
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
        m = re.search(eb_pat, body_prose_masked, flags=re.IGNORECASE)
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
    # Plus opt-in strict LinkedIn rules (no URLs/bare domains, no first-comment link drops).
    if ch == "linkedin" and cfg.linkedin_disallow_first_comment:
        li_first_comment_re = re.compile(
            r"(?:\bfirst\s+comment\b|\blink(?:s)?\s+in\s+(?:the\s+)?comment|\bin\s+the\s+comments?\s+below\b|##\s*First\s+Comment)",
            flags=re.IGNORECASE,
        )
        seen_fc_lines: set[int] = set()
        for line_no, line in enumerate(clean_lines, start=1):
            line_no_code = _strip_inline_code(line)
            m_fc = li_first_comment_re.search(line_no_code)
            if m_fc and line_no not in seen_fc_lines:
                seen_fc_lines.add(line_no)
                _emit(
                    Finding(
                        gate_id="EG006",
                        severity="error",
                        message=f"LinkedIn first-comment link drop phrasing detected: '{m_fc.group(0)}'.",
                        line=line_no,
                        matched_text=m_fc.group(0),
                        suggestion="Remove all 'first comment' / comment-link references from LinkedIn posts. Keep links on Blog, X Reply, or YouTube Description.",
                    )
                )

    li_bare_domain_re: re.Pattern[str] | None = None
    if ch == "linkedin" and cfg.linkedin_disallow_urls:
        bare_parts = [
            r"github\.com/[^\s)\]>\"'`]+",
            r"youtu\.be/[^\s)\]>\"'`]+",
            r"youtube\.com/[^\s)\]>\"'`]+",
            r"bit\.ly/[^\s)\]>\"'`]+",
        ]
        for dom in cfg.owned_domains:
            bare_parts.append(re.escape(dom) + r"(?:/[^\s)\]>\"'`]*)?")
        li_bare_domain_re = re.compile(
            r"(?<![A-Za-z0-9_.-])(?:" + "|".join(bare_parts) + r")",
            flags=re.IGNORECASE,
        )

    seen_urls: set[str] = set()
    seen_bare_domains: set[str] = set()
    for line_no, line in enumerate(clean_lines, start=1):
        line_no_code = _strip_inline_code(line)
        full_url_spans: list[tuple[int, int]] = []
        for um in _URL_RE.finditer(line_no_code):
            full_url_spans.append(um.span())
            raw_url = um.group(0).rstrip(_URL_TRAILING_STRIP)
            if not raw_url or raw_url in seen_urls:
                continue
            seen_urls.add(raw_url)
            parsed = urlparse(raw_url)
            host = (parsed.hostname or "").lower()

            if ch == "linkedin" and cfg.linkedin_disallow_urls:
                _emit(
                    Finding(
                        gate_id="EG007",
                        severity="error",
                        message=f"URL `{raw_url}` is not allowed in LinkedIn posts.",
                        line=line_no,
                        matched_text=raw_url,
                        suggestion="Remove all URLs from LinkedIn native posts. Keep links in Blog, X Reply, or YouTube Description.",
                    )
                )
                continue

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
                    qs = {k.lower(): vs for k, vs in parse_qs(parsed.query or "", keep_blank_values=False).items()}
                    has_utm_source = any(v.strip() for v in qs.get("utm_source", []))
                    if not has_utm_source:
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

        if li_bare_domain_re is not None:
            for bm in li_bare_domain_re.finditer(line_no_code):
                bstart, bend = bm.span()
                if any(bstart >= us and bend <= ue for us, ue in full_url_spans):
                    continue
                bare = bm.group(0).rstrip(_URL_TRAILING_STRIP)
                key = bare.lower()
                if not bare or key in seen_bare_domains:
                    continue
                seen_bare_domains.add(key)
                _emit(
                    Finding(
                        gate_id="EG007",
                        severity="error",
                        message=f"URL/domain `{bare}` is not allowed in LinkedIn posts.",
                        line=line_no,
                        matched_text=bare,
                        suggestion="Remove all URLs and bare domain links from LinkedIn native posts. Keep links in Blog, X Reply, or YouTube Description.",
                    )
                )

    # AI Detection Risk Rating normalized by document length
    total_ai_tells = sum(len(v) for v in para_tells.values())
    if total_words <= 350:
        if cluster_count > 0 or total_ai_tells >= 5:
            ai_risk: RiskLevel = "HIGH"
        elif total_ai_tells >= 2:
            ai_risk = "MEDIUM"
        else:
            ai_risk = "LOW"
    else:
        tells_per_500 = total_ai_tells / (total_words / 500.0)
        if cluster_count > 0 or (total_ai_tells >= 6 and tells_per_500 >= 4.0):
            ai_risk = "HIGH"
        elif total_ai_tells >= 3 and tells_per_500 >= 2.0:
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
