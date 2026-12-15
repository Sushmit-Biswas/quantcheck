---
title: Second Brain method (PARA + solo agent workflows)
type: resource
author: Sushmit
created: 2026-12-14
tags: [second-brain, para, obsidian, workflow]
sources:
  - citation: "Tiago Forte PARA Method & QuantCheck Solo SDLC"
    accessed: 2026-12-14
---

# Second Brain method (PARA + solo agent workflows)

How the QuantCheck `brain/` Obsidian vault is organized and maintained for solo AI-assisted engineering.

## PARA: organize by actionability

| Folder | Holds | Moves when |
| --- | --- | --- |
| `inbox/` | New, unsorted captures written by `brain-ingest`. | `brain-refine` files it into PARA. |
| `projects/` | Active milestone deliverables and sprint reviews. | Milestone ends -> `archive/`. |
| `areas/` | Ongoing logs (`ai-sessions/`), checklists, recurring standards. | No longer active -> `archive/`. |
| `resources/` | Distilled quantitative domain research and method guides. | Superseded -> `archive/`. |
| `archive/` | Inactive or superseded material kept for history. | — |

`index.md` is the vault entry point and links to active notes across PARA. `log.md` records one append-only line per vault update.

## Solo agent workflows (`agents/`)

1. **`agents/brain-ingest.md`**: Captures a new paper, textbook chapter, or technical reference into `brain/inbox/` using `_templates/research-note.md`.
2. **`agents/brain-refine.md`**: Promotes refined notes from `inbox/` to `resources/` or `areas/`, adds bidirectional `[[wikilinks]]`, and updates `index.md`.
3. **`agents/brain-query.md`**: Answers architecture, formula, and requirement questions from `brain/` and `docs/` with explicit citations and uncertainty flags.
4. **`agents/red-team-audit.md`**: Audits strategy engines, validators, and backtest reports against all known bias and statistical failure modes.
5. **`agents/local-check.md`**: Runs offline validation (`python scripts/validate_brain.py`, tests, linters, builds).

## Vault conventions

- **Stable YAML frontmatter**: Every note requires `title`, `type`, `author`, `created` (`YYYY-MM-DD`), and `tags` (YAML list). Validated by `python scripts/validate_brain.py`.
- **Wikilinks everywhere**: Connect related research notes with `[[wikilinks]]` and avoid orphaned notes.
- **Distilled, not copied**: Express formulas, assumptions, and failure modes in own words with exact author/year citations and explicit `UNVERIFIED` tags if anything was not directly verified.
- **ADR traceability**: Every Architecture Decision Record under `docs/adr/` must cite at least one `brain/` note.

## Tools

- **Obsidian**: Open `brain/` directly as a local Obsidian vault; inspect Graph View for disconnected nodes.
- **Validator**: Run `python scripts/validate_brain.py` before committing or finishing a milestone.

## Related
- [[index]]
- [[log]]
