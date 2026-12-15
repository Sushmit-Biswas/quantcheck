# Agent Workflow: `brain-ingest`

Capture a new paper, textbook section, technical specification, or quantitative concept into `brain/inbox/` as a distilled research note.

## Inputs
- **Source**: Citation (author, year, title), URL, or local file path.
- **Topic slug**: Kebab-case filename (e.g., `triple-barrier-labeling`).
- **Scope / Requirement IDs**: Relevant milestone or requirement tags (e.g., `R2-WFO`, `R3-MCPT`).

## Steps
1. **Check for duplicates**: Search `brain/` for the slug, citation, and key terms. If an existing note already covers the topic, update that note instead of creating a duplicate.
2. **Read & verify**: Read the source carefully. Mark any formulas, constants, or claims not directly verified from a primary source with `UNVERIFIED` rather than guessing.
3. **Create note in `brain/inbox/<slug>.md`**: Copy structure from `brain/_templates/research-note.md` and populate:
   - `title`, `type: research`, `author: Sushmit`, `created: YYYY-MM-DD`, `tags`, `status: inbox`
   - `sources` with citation/URL and `accessed` date
   - `requirements` list
   - Exact mathematical formulas (LaTeX), edge cases, failure modes, and QuantCheck implementation implications.
4. **Link & index**: Add `[[wikilinks]]` to related notes in `brain/resources/` and list the new note under **Inbox** in `brain/index.md`.
5. **Log & validate**: Append one entry to `brain/log.md` and run `python scripts/validate_brain.py`.

## Rules
- Never store secrets, API keys, or proprietary third-party data in notes.
- Distil in your own words; do not paste large copyrighted blocks verbatim.
- Leave filing from `inbox/` into `resources/` or `areas/` to `brain-refine`.
