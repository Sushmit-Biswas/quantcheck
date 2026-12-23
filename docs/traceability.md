# QuantCheck Requirement-to-Artifact Traceability Matrix

Bi-directional traceability linking Requirements (**R1–R5** & **FR/NFR**), Architecture Decisions (**ADR-0001..0005**), Second Brain Domain Notes (`brain/resources/*.md`), Implementation Modules (`backend/`, `frontend/`), and Automated Verification Suites.

---

## 1. End-to-End Traceability Matrix

| Req ID | SRS Reference | ADR | Brain Research Note | Implementation Module(s) | Verification Test(s) |
| --- | --- | --- | --- | --- | --- |
| **R1** | NFR-1, NFR-4 | [ADR-0001](adr/0001-layered-architecture-and-provider-isolation.md) | [second-brain-method.md](../brain/resources/second-brain-method.md) | `brain/`, `agents/`, `scripts/validate_brain.py`, `docs/`, `../papertrade/` | `python scripts/validate_brain.py` |
| **R2** | FR-1.1..1.3, FR-2.1..2.4, NFR-2 | [ADR-0002](adr/0002-cost-impact-model-and-pit-delisting.md) | [transaction-costs-spread-slippage-impact.md](../brain/resources/transaction-costs-spread-slippage-impact.md), [performance-and-risk-metrics.md](../brain/resources/performance-and-risk-metrics.md), [survivorship-and-selection-bias.md](../brain/resources/survivorship-and-selection-bias.md) | `quantcheck/data/{schemas,loader,synthetic}.py`, `quantcheck/engine/{cost_impact,metrics,backtest}.py`, `resources/datasets/` | `test_m1_data.py`, `test_m1_cost_metrics.py`, `test_m1_backtest.py`, `test_acceptance_m1.py` |
| **R3** | FR-3.1..3.3 | [ADR-0003](adr/0003-ast-taint-and-causal-prefix-detection.md) | [lookahead-bias-and-data-leakage.md](../brain/resources/lookahead-bias-and-data-leakage.md) | `quantcheck/redteam/ast_analyzer.py`, `quantcheck/redteam/causal.py` | `test_m2_ast_sandbox.py`, `test_acceptance_m2.py` |
| **R3** | FR-3.4, FR-3.5 | [ADR-0004](adr/0004-statistical-validation-wfo-mcpt-dsr.md) | [walk-forward-and-purged-validation.md](../brain/resources/walk-forward-and-purged-validation.md), [monte-carlo-permutation-testing.md](../brain/resources/monte-carlo-permutation-testing.md), [deflated-sharpe-ratio.md](../brain/resources/deflated-sharpe-ratio.md), [survivorship-and-selection-bias.md](../brain/resources/survivorship-and-selection-bias.md) | `quantcheck/redteam/{survivorship,wfo,overfitting,mcpt,dsr,report}.py` | `test_m2_validators.py`, `test_m2_report_strategies.py`, `test_acceptance_m2.py` |
| **R3 / R4** | FR-4.1, NFR-3 | [ADR-0005](adr/0005-restricted-subprocess-sandbox.md) | [lookahead-bias-and-data-leakage.md](../brain/resources/lookahead-bias-and-data-leakage.md) | `quantcheck/sandbox/runner.py` | `test_m2_ast_sandbox.py`, `test_acceptance_m2.py` |
| **R4** | FR-4.2, NFR-2, NFR-3 | [ADR-0001](adr/0001-layered-architecture-and-provider-isolation.md) | [second-brain-method.md](../brain/resources/second-brain-method.md) | `quantcheck/config.py`, `quantcheck/db/{models,session,seed}.py`, `backend/alembic/`, `quantcheck/api/{schemas,routes,worker}.py`, `backend/main.py`, `docker-compose.yml`, `Dockerfile.*`, `docker/nginx.conf`, `.github/workflows/ci.yml` | `test_m3_api_db.py`, `test_acceptance_m3.py`, `test_migrations.py`, `test_config.py`, `test_graduation_bundle.py`, PG16 CI & Docker Compose E2E |
| **R4** | FR-4.3 | [ADR-0001](adr/0001-layered-architecture-and-provider-isolation.md) | — | `frontend/src/{api,types,components,pages}/*` | `frontend/src/__tests__/components.test.tsx`, `frontend/src/__tests__/auditFlow.test.tsx` |
| **R5** | FR-1.3, FR-3.5, NFR-1 | [ADR-0002](adr/0002-cost-impact-model-and-pit-delisting.md), [ADR-0003](adr/0003-ast-taint-and-causal-prefix-detection.md), [ADR-0004](adr/0004-statistical-validation-wfo-mcpt-dsr.md) | All 7 domain notes in `brain/resources/` | `resources/strategies/*.py`, `resources/strategies/manifest.json`, `resources/reference/`, `quantcheck/benchmark/{runner,report_builder}.py`, `docs/research-report.md`, `resources/reports/` | `test_m3_benchmark.py`, `test_acceptance_m2.py`, `test_pass_reference.py`, `python -m quantcheck.benchmark.runner` |

---

## 2. AST & Red-Team Rule Traceability

| Rule ID | Category | Implementation | Primary Test(s) |
| --- | --- | --- | --- |
| `LOOKAHEAD_NEGATIVE_SHIFT` | `AST` | `ast_analyzer.py` | `test_ast_all_six_rules_and_clean_exemptions`, `leaky_neg_shift`, `leaky_aliased_shift` |
| `LOOKAHEAD_FUTURE_INDEX` | `AST` | `ast_analyzer.py` | `test_ast_all_six_rules_and_clean_exemptions`, `leaky_future_iloc` |
| `LOOKAHEAD_CENTERED_OR_BFILL` | `AST` | `ast_analyzer.py` | `test_ast_all_six_rules_and_clean_exemptions`, `leaky_centered_rolling`, `leaky_bfill_global` |
| `LEAKAGE_PRESPLIT_FIT` | `AST` | `ast_analyzer.py` | `test_ast_all_six_rules_and_clean_exemptions`, `leaky_presplit_scaler` |
| `LEAKAGE_GLOBAL_STATS` | `AST` | `ast_analyzer.py` | `test_ast_all_six_rules_and_clean_exemptions`, `leaky_bfill_global` |
| `LEAKAGE_TARGET_OR_UNSAFE_SANDBOX` | `AST` | `ast_analyzer.py`, `sandbox/runner.py` | `test_sandbox_blocks_forbidden_imports_and_calls_pre_spawn` |
| `DYNAMIC_CAUSAL_PREFIX_VIOLATION` | `CAUSAL` | `causal.py` | `test_dynamic_causal_prefix_invariance_on_clean_and_leaky` |
| `SURVIVORSHIP_BIAS_INFLATION` / `FORCED_DELISTING_EXPOSURE` | `SURVIVORSHIP` | `survivorship.py` | `test_survivorship_audit_pit_vs_survivor_only_and_zero_delisting_warning`, `flaw_survivorship_dip` |
| `WFO_LOW_EFFICIENCY` / `HIGH_PBO_OVERFITTING` / `LO_AUTOCORRELATION_INFLATION` | `OVERFITTING` | `wfo.py`, `overfitting.py`, `report.py` | `test_wfo_and_cpcv_pbo_overfitting`, `flaw_overfit_grid`, `flaw_autocorr_smoothed` |
| `MCPT_INSIGNIFICANT_EDGE` | `MCPT` | `mcpt.py` | `test_masters_mcpt_candle_geometry_drift_and_null_pvalue`, `flaw_zero_edge_noise` |
| `DSR_FAILED_MULTIPLE_TESTING` / `DSR_BORDERLINE_MULTIPLE_TESTING` | `DSR` | `dsr.py` | `test_dsr_exact_formula_pearson_kurtosis_and_edge_cases` |
| `LIQUIDITY_CONSTRAINTS_TRIGGERED` / `LOW_AUM_CAPACITY_CEILING` / `COST_DRAG_ERASES_ALPHA` | `LIQUIDITY` | `cost_impact.py`, `report.py` | `test_m1_backtest.py`, `flaw_high_turnover_cost`, `flaw_illiquid_altcoin` |
