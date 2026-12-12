---
name: editorial-gates
description: >-
  Run deterministic anti-slop, sentence-rhythm, citation, and front-door title
  quality gates on drafts, blog posts, LinkedIn posts, emails, and YouTube
  packaging before publishing. Use when reviewing copy for AI buzzwords,
  negative parallelism, monotonous sentence lengths, uncited statistics,
  jargon-heavy titles, or missing UTM links.
---

# Editorial Gates — Deterministic Pre-Publish QA

Audit written drafts and titles with `editorial-gates` before publishing. Never auto-publish or rewrite without showing the specific gate failures first.

## Non-Negotiable Rules

- **Audit first, rewrite second:** Run `editorial-gates check` to produce objective findings, line numbers, AI Detection Risk (`LOW` / `MEDIUM` / `HIGH`), and the editorial score before proposing edits.
- **Respect paragraph clusters:** When a paragraph triggers 3+ distinct AI tells (`EG005` cluster error), rewrite the entire paragraph from scratch instead of doing word-by-word synonym swaps.
- **Never fabricate citations or UTMs:** If `EG004` flags an uncited statistic or study, ask the author to verify with an inline link or cut the claim. If `EG007` flags a missing UTM on an owned domain, ask the author for the tracked link.

## Standard Workflow

1. **Run quality gates against a draft or an entire folder of drafts:**
   ```bash
   editorial-gates check draft.md --channel blog
   editorial-gates check content/ --channel blog --strict
   ```
   Supported channels: `blog`, `article`, `linkedin`, `youtube`, `shorts`, `tiktok`, `email`, `docs`.

2. **Audit a YouTube or social title for front-door packaging:**
   ```bash
   editorial-gates check --channel youtube --title "How I Fixed Context Bleed in My MCP Harness"
   ```

3. **Generate a Markdown QA scorecard:**
   ```bash
   editorial-gates check draft.md --channel linkedin --format markdown --output review.md
   ```

4. **Strict CI gate (fail on warnings too):**
   ```bash
   editorial-gates check draft.md --channel blog --strict
   ```

## Proof of Done

- Draft exits `0` with `AI Risk: LOW` and zero `ERROR` findings (`EG004` uncited claims, `EG003` banned openers, `EG005` AI clusters).
- Front-door title leads with a concrete failure, outcome, or curiosity hook rather than insider jargon.
