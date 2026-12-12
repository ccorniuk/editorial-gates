# Repository Guide (`editorial-gates`)

`editorial-gates` is a zero-dependency Python 3.10+ CLI that audits drafts, titles, and social copy against deterministic anti-slop, rhythm, citation, and front-door packaging gates.

## Engineering Rules

- **Zero third-party dependencies:** Use Python standard library modules only inside `src/editorial_gates/`.
- **Preserve line numbers:** Strip YAML frontmatter and fenced code blocks without shifting line offsets so findings point to exact lines.
- **High signal, low noise:** Pair every flagged word or structural tell with a concrete replacement or rewrite instruction.

## Common Commands

- Install editable: `python -m pip install --no-deps -e .`
- Run test suite: `python -m unittest discover -s tests -v`
- Validate skills: `python -m skill_lint . --strict`

## Verification

Before committing, confirm unit tests pass and `python -m skill_lint . --strict` exits `0`.
