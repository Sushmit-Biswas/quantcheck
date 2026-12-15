# Agent Workflow: `local-check`

Run all offline repository, Second Brain, backend, and frontend verification checks before wrapping up a milestone or commit.

## Steps

1. **Second Brain & ADR integrity (always active)**:
   - Run `python scripts/validate_brain.py`.
   - Confirm 0 broken `[[wikilinks]]`, 0 broken local Markdown links, valid frontmatter across all `brain/` notes, and valid `brain/` citations in every ADR under `docs/adr/`.
2. **Secret hygiene scan**:
   - Verify no `.env`, API keys, DB credentials, or private tokens exist in tracked or fixture files (`git status` / `.gitignore` check).
3. **Backend checks (once backend code exists)**:
   - Run `pytest` (unit, statistical edge-case, AST-leakage, and API integration tests).
   - Run `ruff check .` (and `mypy` / `pyright` if configured).
4. **Frontend checks (once frontend code exists)**:
   - Run `npm run lint`, `npm test`, and `npm run build` in `frontend/`.
5. **Docker smoke check (once compose is configured)**:
   - Verify `docker compose config` validates cleanly.

## Rules
- Never fabricate test results or skip reporting failed checks.
- Report exact command exit codes and counts.
- If a check target does not exist yet (e.g., backend/frontend during R1 research), mark it `PENDING IMPLEMENTATION` rather than running or faking it.
