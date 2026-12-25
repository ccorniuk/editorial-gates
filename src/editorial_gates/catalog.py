"""Built-in AI vocabulary, structural watermark, and front-door jargon catalogs."""

from __future__ import annotations

from editorial_gates.models import GateMeta

GATE_CATALOG: dict[str, GateMeta] = {
    "EG001": GateMeta("EG001", "warning", "vocabulary", "AI action verbs and era markers"),
    "EG002": GateMeta("EG002", "warning", "buzzwords", "Vague hype descriptors and inflated significance"),
    "EG003": GateMeta("EG003", "warning", "structure", "AI rhetorical watermarks, banned openers/closers, filler"),
    "EG004": GateMeta("EG004", "error", "evidence", "Weasel attribution and uncited precision claims"),
    "EG005": GateMeta("EG005", "warning", "rhythm", "Paragraph AI clusters, uniform rhythm, bold-list/em-dash tells"),
    "EG006": GateMeta("EG006", "warning", "packaging", "Front-door title jargon, hook fold, engagement-bait CTA"),
    "EG007": GateMeta("EG007", "warning", "links", "Owned-domain UTM checks and forum/community link hygiene"),
}

# EG001: High-signal AI action verbs & era markers -> concrete replacement
AI_ACTION_VERBS: dict[str, str] = {
    r"\bleverag(?:e|es|ed|ing)\b": "use, apply, or put to work",
    r"\butilis(?:e|es|ed|ing)\b": "use",
    r"\butiliz(?:e|es|ed|ing)\b": "use",
    r"\bdelv(?:e|es|ed|ing)(?:\s+into)?\b": "look at, get into, or break down",
    r"\bdive\s+into\b": "look at, or skip straight to what matters",
    r"\bunlock(?:s|ed|ing)?\b": "access, enable, or open up",
    r"\bempower(?:s|ed|ing)?\b": "let [X] do [Y]",
    r"\bfoster(?:s|ed|ing)?\b": "build, grow, or support",
    r"\belevat(?:e|es|ed|ing)\b": "improve or lift [specific metric]",
    r"\bunleash(?:es|ed|ing)?\b": "release or open up",
    r"\bgarner(?:s|ed|ing)?\b": "get, earn, or attract",
    r"\bunderscor(?:e|es|ed|ing)\b": "show, prove, or make clear",
    r"\bshowcas(?:e|es|ed|ing)\b": "show or demonstrate",
    r"\bstreamlin(?:e|es|ed|ing)\b": "cut steps or reduce [X] from [time] to [time]",
    r"\btapestry\b": "mix or combination (replace with concrete detail)",
    r"\bbolster(?:s|ed|ing)?\b": "back up or strengthen",
}

# EG002: Vague hype descriptors & inflated significance constructions
AI_BUZZWORDS: dict[str, str] = {
    r"\bcutting-edge\b": "name the specific version, year, or technique",
    r"\bgroundbreaking\b": "describe what actually changed",
    r"\btransformative\b": "state the specific before/after shift",
    r"\brevolutionary\b": "state what changed and why it matters",
    r"\bgame-?changer\b": "describe the concrete shift",
    r"\bpioneering\b": "early or first to do [X]",
    r"\bdisruptive\b": "name the old way it replaces",
    r"\bseamless(?:ly)?\b": "automatic, zero manual steps, or specific handoff",
    r"\brobust\b": "name what pressure or edge case it handles",
    r"\bholistic\b": "name the exact parts covered together",
    r"\bpivotal\b": "important or central to [X]",
    r"\bintricate\b": "detailed or complex",
    r"\bmeticulous(?:ly)?\b": "describe the specific care or check",
    r"\bvibrant\b": "replace with a specific sensory detail",
    r"\bbustling\b": "replace with a specific concrete detail",
    r"\bmultifaceted\b": "break down the actual parts",
    r"\bstate-of-the-art\b": "name the actual model or architecture",
    r"\bbest-in-class\b": "state what specific alternative it beats and how",
    r"\bnext-generation\b": "name the version or capability upgrade",
    r"\bsignificant\s+improvement\b": "use a concrete number or timeframe",
    r"\ba\s+leading\s+company\b": "name the sector and stage (e.g. 'a Series B SaaS team')",
    r"\bstands\s+as\s+a\s+testament\s+to\b": "proves or shows",
    r"\btestament\s+to\b": "proof of",
    r"\bserves\s+as\s+a\b": "is a / acts as a",
    r"\bplays\s+a\s+pivotal\s+role\s+in\b": "drives or directly affects",
    r"\bat\s+the\s+forefront\s+of\b": "leading or early on",
    r"\bpaving\s+the\s+way\s+for\b": "making [X] possible",
    r"\ba\s+gateway\s+to\b": "leads to or opens up",
    r"\bin\s+the\s+realm\s+of\b": "in [topic]",
}

# EG003: Structural watermarks, filler transitions, openers, closers
AI_CONSTRUCTIONS: list[tuple[str, str, str]] = [
    (
        "Negative parallelism",
        r"\bit(?:'s| is)\s+not\s+(?:just\s+)?[^.!?\n]{3,60}[.!?;,\u2014-]+\s*it(?:'s| is)\s+",
        "Lead with the real claim (Y) directly instead of 'It's not X, it's Y'.",
    ),
    (
        "'Not just X, but also Y'",
        r"\bnot\s+just\s+[^.!?\n]{2,50},\s*but\s+(?:also\s+)?",
        "State 'X and Y' plainly or pick the stronger point.",
    ),
    (
        "'Not because X, but because Y'",
        r"\bnot\s+because\s+[^.!?\n]{2,55},\s*but\s+because\s+",
        "State the actual reason directly.",
    ),
    (
        "'No X. No Y. Just Z.' cadence",
        r"\bno\s+[a-z][a-z\s-]{1,22}\.\s+no\s+[a-z][a-z\s-]{1,22}\.\s+(?:just|only)\s+",
        "Describe what is actually there specifically (add fixed brand taglines to `brand_allowlist`).",
    ),
    (
        "Rhetorical Q + answer crutch",
        r"\b(?:the\s+result|the\s+catch|the\s+takeaway|the\s+bottom\s+line|the\s+secret|so\s+what\s+does\s+this\s+mean)\?",
        "State the takeaway directly without the theatrical question setup.",
    ),
    (
        "Moral balancing reflex",
        r"\b(?:while\s+some\s+argue|there\s+are\s+pros\s+and\s+cons\s+to)\b",
        "Take a clear stance or name the concrete tradeoff.",
    ),
]

BANNED_OPENERS: list[tuple[str, str]] = [
    (r"^(?:in\s+today'?s|in\s+an\s+era\s+of|as\s+we\s+navigate)\b", "Cut throat-clearing opener; open with a concrete claim or result."),
    (r"^(?:let\s+me\s+(?:walk\s+you\s+through|explain|break\s+this\s+down)|i'?ll\s+start\s+by\s+explaining)\b", "Skip the meta-setup and start with the substance."),
    (r"^(?:in\s+this\s+(?:article|post|guide),?\s+i'?ll|throughout\s+this\s+piece)\b", "Lead with the insight instead of announcing the article."),
    (r"^(?:great\s+question|absolutely|certainly|i'?d\s+be\s+happy\s+to\s+help)\b", "Remove sycophantic chat opener."),
    (r"^(?:i\s+hope\s+this\s+email\s+finds\s+you\s+well|i\s+wanted\s+to\s+reach\s+out\s+to)\b", "Replace generic email opener with why you're writing."),
]

BANNED_CLOSERS: list[tuple[str, str]] = [
    (r"\b(?:in\s+conclusion|in\s+summary|to\s+summariz(?:e|e)|to\s+summarise|to\s+wrap\s+up)\b", "Cut summary closer; end on your strongest point."),
    (r"\b(?:at\s+the\s+end\s+of\s+the\s+day|all\s+things\s+considered)\b", "Replace cliché closer with a concrete final takeaway."),
]

FILLER_TRANSITIONS: dict[str, str] = {
    r"\bfurthermore\b": "and / plus",
    r"\bmoreover\b": "and / also",
    r"\badditionally\b": "and / plus",
    r"\bin\s+order\s+to\b": "to",
    r"\bin\s+terms\s+of\b": "for / about",
    r"\bit\s+goes\s+without\s+saying\b": "cut entirely",
    r"\bneedless\s+to\s+say\b": "cut entirely",
    r"\bas\s+previously\s+mentioned\b": "cut or name the detail directly",
    r"\bto\s+put\s+it\s+simply\b": "cut and just say it simply",
    r"\bit'?s\s+(?:worth\s+noting|important\s+to\s+note)\s+that\b": "cut throat-clearing and state the fact",
    r"\blet'?s\s+dive\s+in\b": "cut and jump straight into point 1",
    r"\bmoving\s+forward\b": "next / from here",
}

# Mild English transitions: still flagged as style suggestions, but excluded from
# AI-tell cluster counts and AI Detection Risk scoring.
MILD_TRANSITIONS: frozenset[str] = frozenset(
    {
        r"\bfurthermore\b",
        r"\bmoreover\b",
        r"\badditionally\b",
        r"\bin\s+order\s+to\b",
        r"\bin\s+terms\s+of\b",
    }
)

# EG004: Weasel attribution & uncited study markers
WEASEL_ATTRIBUTIONS: list[str] = [
    r"\bhas\s+been\s+described\s+as\b",
    r"\bis\s+widely\s+regarded\s+as\b",
    r"\bmany\s+consider\b",
    r"\bsome\s+argue\b",
    r"\bit\s+is\s+said\s+that\b",
    r"\bcritics\s+have\s+praised\b",
    r"\bexperts\s+agree\b",
    r"\bstudies\s+show\b",
    r"\bresearch\s+shows\b",
]

# EG006: Insider jargon that shrinks front-door YouTube / social seed audiences
DEFAULT_FRONT_DOOR_JARGON: list[str] = [
    "mcp",
    "revops",
    "rag",
    "agentic",
    "orchestration",
    "harness",
    "vector db",
    "vector database",
    "context bleed",
    "context window",
    "yaml",
    "frontmatter",
    "skill conflict",
    "fuzzy review",
    "prompt engineering",
    "webhook",
    "json schema",
]

ENGAGEMENT_BAIT_PATTERNS: list[str] = [
    r"\blike\s+and\s+share\s+if\s+you\s+agree\b",
    r"\bfollow\s+me\s+for\s+more\b",
    r"\bcomment\s+below\s+if\s+you\s+agree\b",
    r"\bshare\s+this\s+with\s+someone\s+who\s+needs\s+to\s+hear\s+this\b",
    r"\bsmash\s+that\s+(?:like|subscribe)\b",
]

DEFAULT_FORUM_DOMAINS: tuple[str, ...] = (
    "reddit.com",
    "old.reddit.com",
    "quora.com",
    "stackoverflow.com",
    "stackexchange.com",
    "news.ycombinator.com",
    "community.openai.com",
    "discord.gg",
    "discord.com",
)
