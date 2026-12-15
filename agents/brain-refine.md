# Agent Workflow: `brain-refine`

Organize `brain/inbox/` notes into their permanent PARA locations, strengthen cross-links, and verify vault integrity.

## Steps
1. **Review `brain/inbox/`**: Inspect pending notes for completeness—valid frontmatter, explicit mathematical formulations, edge cases, and clear implementation implications.
2. **File into PARA**:
   - Domain theory, formulas, and engineering references -> `brain/resources/<slug>.md` (update `status: refined`).
   - Active milestone plans/reviews -> `brain/projects/`.
   - Ongoing checklists or `ai-session` notes -> `brain/areas/`.
   - Superseded material -> `brain/archive/`.
3. **Deduplicate & cross-link**: Merge overlapping notes without losing citations; add bidirectional `[[wikilinks]]` between related notes so no active note is orphaned.
4. **Update `brain/index.md` & `brain/log.md`**: Move the entry from **Inbox** to its PARA section in `brain/index.md` and append a `brain-refine` line to `brain/log.md`.
5. **Validate**: Run `python scripts/validate_brain.py` and confirm zero errors.

## Rules
- Never delete source citations, dates, or edge-case caveats just to shorten a note.
- Do not promote unverified assumptions into confirmed architecture decisions (use ADRs in `docs/adr/` for approved choices).
