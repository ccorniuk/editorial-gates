# editorial-gates

**A zero-dependency anti-slop, sentence-rhythm, citation, and front-door packaging linter for blog drafts, LinkedIn posts, newsletters, and YouTube titles.**

No LLM API key required. No external Python packages. Runs in milliseconds locally or in CI.

---

## Why This Exists

Asking an LLM "does this sound like AI?" produces polite, inconsistent feedback. Most AI writing tells—vocabulary crutches, negative parallelism, uniform sentence lengths, bold-first bullet spam, uncited percentages, and jargon-heavy YouTube titles—can be caught **deterministically**.

`editorial-gates` turns hard editorial standards into fast, repeatable quality gates:

- **Cluster detection (not just single-word nitpicking):** One flagged word is noise. Three or more distinct AI tells in the same paragraph triggers an `EG005` **cluster error** telling you to rewrite the whole paragraph instead of doing synonym swaps.
- **Concrete replacements on every flag:** Every flagged buzzword (`delve`, `leverage`, `game-changer`, `seamless`, `stands as a testament`) comes with a plain-English replacement.
- **Sentence rhythm & burstiness math:** Catches monotonous runs where 3+ consecutive sentences fall within 5 words of each other, uniform `**Bold**: ...` bullet lists, and excessive em-dashes.
- **Evidence & false-precision checks:** Flags weasel attributions (*"studies show"*, *"experts agree"*) and uncited statistics (*"42% of teams"*) in articles when no inline link appears in the same sentence.
- **Front-door packaging checks:** Catches insider jargon (*MCP, RevOps, RAG, agentic, orchestration, harness, context bleed*) leaking into YouTube titles or social hooks so technical terms stay in descriptions and tags where they belong.
- **Owned-domain UTM reminders:** Flags links back to your own domains in LinkedIn/email/social copy when `?utm_source=` is missing (never invents fake UTMs).

---

## Installation

Requires **Python 3.10+** (zero third-party dependencies).

```bash
pip install git+https://github.com/ccorniuk/editorial-gates.git
```

> **Windows tip:** If your Python `Scripts` folder isn't on `PATH`, run `python -m editorial_gates` instead of `editorial-gates`.

---

## Quickstart

```bash
# Audit a single blog draft or an entire folder of Markdown drafts
editorial-gates check draft.md --channel blog
editorial-gates check posts/ --channel blog --strict

# Audit a LinkedIn post (checks mobile hook fold, em-dash limit, emojis, UTMs)
editorial-gates check post.md --channel linkedin --owned-domain example.com

# Check a YouTube title for front-door jargon & mobile truncation
editorial-gates check --channel youtube --title "How I Fixed Context Bleed in My MCP Agentic Harness"

# Output a Markdown QA scorecard
editorial-gates check draft.md --channel blog --format markdown --output qa-report.md

# Strict CI mode (fail on warnings as well as errors)
editorial-gates check draft.md --channel blog --strict

# Create a customizable gates.json (brand allowlist, custom phrases, owned domains)
editorial-gates init

# List all built-in gates
editorial-gates --list-gates
```

---

## Example Output

```text
editorial-gates QA report
====================================================================
Source          : draft.md (channel: youtube)
Title           : How I Fixed Context Bleed in My MCP Agentic Harness
Verdict         : FAIL  |  Score: 44/100  |  AI Risk: HIGH
Prose Metrics   : 84 words (~0.4 min) | 5 sentences (avg 16.8w, sd 2.1) | em-dashes: 2
--------------------------------------------------------------------
[ERR ] EG003 (line 3): Banned AI opener 'In today's' in opening paragraph.
       -> Cut throat-clearing opener; open with a concrete claim or result.
[ERR ] EG004 (line 3): Weasel attribution 'Studies show' with no named/linked source in paragraph 1.
       -> Name the specific source and link it inline in this sentence, or cut the claim.
[ERR ] EG005 (line 3): AI tell cluster in paragraph 1 (4 distinct markers: delve, game-changer, in today's, studies show).
       -> Rewrite the entire paragraph from scratch instead of doing word-by-word swaps.
[WARN] EG006 (line 1): Insider jargon in front-door title: mcp, agentic, harness, context bleed
       -> Lead the title with the concrete real-world failure, payoff, or curiosity question; move technical jargon to the description and tags.
--------------------------------------------------------------------
Summary: 3 error(s), 4 warning(s), 0 info
```

---

## Built-In Quality Gates

| Gate | Severity | Category | What It Checks |
| :--- | :--- | :--- | :--- |
| `EG001` | `WARN` | Vocabulary | AI action verbs (`leverage`, `delve`, `unlock`, `foster`, `streamline`) & era markers (`tapestry`, `bolster`) |
| `EG002` | `WARN` | Buzzwords | Vague descriptors (`game-changer`, `seamless`, `robust`, `cutting-edge`) & inflated significance (`stands as a testament`) |
| `EG003` | `ERR` / `WARN` | Structure | Negative parallelism (`It's not X. It's Y.`), rhetorical Q crutches, banned openers/closers, academic filler (`furthermore`, `moreover`) |
| `EG004` | `ERR` | Evidence | Weasel attribution (`experts agree`, `studies show`) & uncited percentages/studies in blog drafts without an inline link |
| `EG005` | `ERR` / `WARN` | Rhythm | Paragraph AI clusters (3+ tells -> rewrite error), uniform sentence lengths, bold-first bullet spam, em-dash density, decorative emojis |
| `EG006` | `WARN` / `ERR` | Packaging | Front-door title jargon (`MCP`, `RAG`, `agentic`, `harness`), YouTube title limits, LinkedIn mobile fold, engagement-bait CTAs |
| `EG007` | `WARN` | Links | Links to configured `owned_domains` missing `utm_source=` in non-website copy |

---

## Using With AI Agents (Antigravity, Claude Code, Codex)

Follows the 3-layer cross-agent pattern (validated in CI with [`skill-lint`](https://github.com/ccorniuk/skill-lint)):

1. **Deterministic Core (`src/editorial_gates/`):** Runs standalone in any terminal or CI pipeline.
2. **Portable Skill (`skills/editorial-gates/SKILL.md`):** Drop into `~/.gemini/config/skills/`, `~/.claude/skills/`, `~/.codex/skills/`, or `~/.agents/skills/`.
3. **Thin Repo Adapters (`AGENTS.md`, `CLAUDE.md`):** Minimal contributor rules.

---

## Pre-Commit Hook

Gate Markdown drafts automatically on `git commit` via `.pre-commit-config.yaml`:

```yaml
repos:
  - repo: https://github.com/ccorniuk/editorial-gates
    rev: v0.2.0
    hooks:
      - id: editorial-gates
        args: ["--channel", "blog", "--strict"]
```

## Configuration (`gates.json`)

See [`gates.json.example`](./gates.json.example) to configure `brand_allowlist` (so fixed brand taglines are never flagged), `extra_banned_phrases`, `extra_front_door_jargon`, `owned_domains`, `allow_emojis`, and threshold overrides.

## License

MIT — see [LICENSE](./LICENSE).
