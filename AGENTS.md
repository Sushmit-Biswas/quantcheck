# AGENTS.md

Instructions for AI coding agents and the solo developer working on **QuantCheck**. Read this file before modifying code, specs, or knowledge notes.

## Project in one paragraph

**QuantCheck** is a deterministic quantitative strategy auditing, backtesting bias-detection, and statistical validation platform built with **Python 3.12**, **FastAPI**, **PostgreSQL**, **React**, and **Docker**. It ingests strategy code, price/universe datasets, and trade histories to detect lookahead bias and data leakage (via AST & taint analysis), enforce survivorship-free point-in-time evaluation, apply realistic transaction cost / spread / slippage / square-root market-impact models, run anchored & rolling walk-forward validation, perform Timothy Masters' Monte Carlo Permutation Testing (MCPT), and compute Bailey & López de Prado's Deflated Sharpe Ratio (DSR) so strategies are red-teamed before capital or paper-arena deployment.

## Source & planning documents

| Document | Path |
| --- | --- |
| Docs overview | [docs/README.md](docs/README.md) |
| SRS / Requirements | [docs/srs/SRS.md](docs/srs/SRS.md) |
| Architecture & Design | [docs/design/architecture.md](docs/design/architecture.md) |
| Architecture Decision Records | [docs/adr/](docs/adr/) (each ADR cites ≥1 `brain/` note) |
| Testing & Verification Plan | [docs/testing.md](docs/testing.md) |
| Knowledge Vault (Second Brain) | [brain/index.md](brain/index.md) |

## Ground rules for solo AI-assisted development

1. **Follow the stage flow.** Research (`brain/`) → Specification (`docs/srs/`, `SPEC.md`) → Design & ADRs (`docs/adr/`, `docs/design/`) → Implementation → Red-team & Verification (`docs/testing.md`). Do not jump into implementation before design choices are documented.
2. **Evidence over intuition.** Mathematical formulas, statistical thresholds, and bias-detection rules must trace back to distilled notes in `brain/resources/` with explicit citations and edge-case analysis.
3. **Plan before large changes.** Outline touched files, interfaces, and verification steps before editing multiple modules. Ask the user whenever a requirement, mathematical convention, or public API choice is ambiguous.
4. **Keep it deterministic and reproducible.** Backtests, Monte Carlo permutations, and AST audit passes must support explicit random seeds, pinned data snapshots, and deterministic JSON/DB outputs.
5. **No secrets, ever.** Never commit API keys, database passwords, `.env` files, brokerage credentials, or private datasets. Keep `.env.example` placeholder-only.
6. **Untrusted strategy code is untrusted input.** User-submitted Python strategies must be parsed safely (AST inspection before execution) and executed only inside resource-bounded/sandboxed boundaries—never trust arbitrary code with host secrets or unrestricted network/filesystem access.
7. **Record significant AI work** as `ai-session` notes in `brain/areas/ai-sessions/` using `brain/_templates/ai-session.md`, and log vault changes in `brain/log.md`.

## Repository map

```text
AGENTS.md            this file (CLAUDE.md imports it via @AGENTS.md)
.gitignore           ignores venvs, node_modules, .env, pgdata, Obsidian local state
agents/              solo agent workflow definitions (brain-*, red-team-audit, local-check)
brain/               Second Brain Obsidian vault in PARA layout (see brain/index.md)
docs/
  README.md          documentation index
  adr/               Architecture Decision Records (0000-template.md + numbered ADRs)
  srs/               Software Requirements Specification
  design/            architecture, data models, API contracts
  testing.md         verification plan and test inventory
resources/
  datasets/          sample/synthetic OHLCV & universe fixtures (no proprietary/huge files)
  strategies/        reference & adversarial test strategies (clean vs leaky)
  reports/           generated audit report schemas & sample exports
scripts/
  validate_brain.py  validates brain/ frontmatter, wikilinks, markdown links, and ADR citations
```

## Verification commands

| Task | Command |
| --- | --- |
| Validate Second Brain & ADR links | `python scripts/validate_brain.py` |
| Backend tests | `pytest -v` (in `backend/`) |
| Backend lint | `ruff check .` (in `backend/`) |
| Frontend lint / tests / build | `npm run lint` / `npm test` / `npm run build` (in `frontend/`) |
| Automated CI | `.github/workflows/ci.yml` (runs all checks above on `main` pushes & PRs) |

Run `python scripts/validate_brain.py` after every change to `brain/` or `docs/adr/`.

## Second Brain workflow

- Entry point: [brain/index.md](brain/index.md). Append one line to [brain/log.md](brain/log.md) for every vault update.
- PARA layout: `inbox/` (unsorted captures), `projects/` (active milestones), `areas/` (ongoing logs, AI sessions, checklists), `resources/` (distilled domain research), `archive/` (inactive).
- Frontmatter schema: every note requires `title`, `type`, `author`, `created` (`YYYY-MM-DD`), and `tags` (list).
- Link notes using `[[wikilinks]]` and cite relevant `brain/resources/*.md` notes in every ADR under `docs/adr/`.
- Agent workflows in `agents/` (`brain-ingest.md`, `brain-refine.md`, `brain-query.md`, `red-team-audit.md`, `local-check.md`) guide research, auditing, and verification.

## Engineering conventions

- **Backend**: Python 3.12, FastAPI, Pydantic v2, PostgreSQL (SQLAlchemy/asyncpg or psycopg), NumPy/Pandas/SciPy/Polars as specified in ADRs.
- **Frontend**: React + TypeScript, clean separation of API client, chart/visualization components, and audit report views.
- **Infrastructure**: Docker & Docker Compose for reproducible local PostgreSQL + API + UI stacks.
- **Numerical discipline**: Guard against division by zero ($\sigma = 0$, $\text{ADV} = 0$, $T \le 1$), NaN/Inf propagation, timezone/session mismatches (252 equities vs 365 crypto), and floating-point drift.
