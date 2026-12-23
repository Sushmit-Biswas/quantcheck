# Audit Reports (`resources/reports/`)

Reference JSON and Markdown audit report schemas and sample exports produced by QuantCheck:

- `benchmark_report.json` — reproducible 18-strategy empirical benchmark matrix (`seed=42`, `n_permutations=200`).
- `sample_audit_report.json` / `sample_audit_report.md` — full `AuditReport v1.0.0` sample export for `leaky_neg_shift` (`FAIL`).
- `sample_pass_audit_report.json` / `sample_pass_audit_report.md` — full `AuditReport v1.0.0` sample export for standalone `pass_regime_trend` (`PASS`).

No sensitive account data or live API keys may ever be stored here.
