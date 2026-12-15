"""Benchmark JSON and Markdown research-report builders for the 18-strategy QuantCheck suite."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from quantcheck.redteam.report import sanitize_json


def _fmt_pct(val: float | None, digits: int = 2) -> str:
    if val is None:
        return "N/A"
    return f"{val * 100:.{digits}f}%"


def _fmt_signed_pct(val: float | None, digits: int = 2) -> str:
    if val is None:
        return "N/A"
    sign = "+" if val >= 0 else ""
    return f"{sign}{val * 100:.{digits}f}%"


def _fmt_num(val: float | None, digits: int = 2) -> str:
    if val is None:
        return "N/A"
    return f"{val:.{digits}f}"


def _fmt_currency(val: float | None) -> str:
    if val is None:
        return ">$100M"
    return f"${val:,.0f}"


def build_benchmark_json(benchmark_result: dict[str, Any]) -> dict[str, Any]:
    """Return strictly JSON-safe summary payload matching BenchmarkSummaryJson."""
    return sanitize_json(benchmark_result)


def build_benchmark_markdown(benchmark_result: dict[str, Any]) -> str:
    """Render reproducible empirical research report Markdown from benchmark results."""
    seed = benchmark_result.get("seed", 42)
    n_perm = benchmark_result.get("n_permutations", 200)
    total = benchmark_result.get("total_strategies", 0)
    clean_count = benchmark_result.get("clean_count", 0)
    leaky_count = benchmark_result.get("leaky_count", 0)
    flawed_count = benchmark_result.get("flawed_count", 0)
    tpr = benchmark_result.get("true_positive_rate")
    fpr = benchmark_result.get("false_positive_rate")
    flawed_rate = benchmark_result.get("flawed_detection_rate")
    generated_at = benchmark_result.get("generated_at", "")
    rows: list[dict[str, Any]] = benchmark_result.get("strategies", [])

    lines: list[str] = [
        "# QuantCheck Empirical Research Report: 18-Strategy Adversarial Benchmark",
        "",
        "## 1. Executive Summary",
        "",
        f"- **Generated At**: `{generated_at}`",
        f"- **RNG Seed**: `{seed}` | **MCPT Permutations**: `{n_perm}`",
        f"- **Benchmark Corpus**: `{total}` strategies (`{clean_count}` clean causal, `{leaky_count}` AST-leaky, `{flawed_count}` statistically/structurally flawed)",
        f"- **AST True Positive Rate (Leaky 6/6)**: **{_fmt_pct(tpr, 1)}**",
        f"- **AST False Positive Rate (Clean 6/6)**: **{_fmt_pct(fpr, 1)}**",
        f"- **Structural / Statistical Flaw Detection Rate (Flawed 6/6)**: **{_fmt_pct(flawed_rate, 1)}**",
        "",
        "QuantCheck audits every strategy under two contrasting regimes:",
        "1. **Naive Regime**: same-bar close execution (`delay=0`), zero transaction costs, and survivor-only universe filtering (`is_delisted == False`).",
        "2. **Realistic Regime**: next-bar open execution (`delay=1`), full Point-in-Time (PIT) universe masks with forced delisting liquidations (`delisting_return`), and a 4-component cost/market-impact model (maker/taker fees, half-spread, volatility slippage, and Almgren-Chriss square-root impact with 5% ADV participation caps).",
        "",
        "## 2. Full 18-Strategy Empirical Matrix",
        "",
        "| Strategy | Group | Dataset | Verdict | Naive CAGR | Realistic CAGR | CAGR Drag | Naive SR | Realistic SR | Lo (2002) SR | MCPT p | DSR | AST Rules / Findings |",
        "| --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
    ]

    for row in rows:
        rules = row.get("ast_rule_ids") or []
        other_rules = [r for r in (row.get("all_rule_ids") or []) if r not in rules]
        rule_summary = ", ".join(rules) if rules else (", ".join(other_rules[:3]) if other_rules else "None")
        p_val = row.get("mcpt_p_value")
        p_str = f"{p_val:.4f}" if p_val is not None else "N/A"
        lines.append(
            f"| `{row['strategy_name']}` | `{row.get('expected_group', '')}` | "
            f"`{row.get('dataset_name', '')}` | **{row.get('verdict', '')}** | "
            f"{_fmt_signed_pct(row.get('naive_cagr'))} | {_fmt_signed_pct(row.get('realistic_cagr'))} | "
            f"{_fmt_signed_pct(row.get('cagr_delta'))} | {_fmt_num(row.get('naive_sharpe'))} | "
            f"{_fmt_num(row.get('realistic_sharpe'))} | {_fmt_num(row.get('realistic_sharpe_lo'))} | "
            f"{p_str} | {_fmt_num(row.get('dsr'), 3)} | `{rule_summary}` |"
        )

    lines.extend(
        [
            "",
            "## 3. Group-Level Diagnostics",
            "",
            "### 3.1 Clean Causal Strategies (Zero False Positives Target)",
            "",
            "| Strategy | AST Critical/High | Causal Violations | Cost Drag ($) | Capacity Ceiling | WFO WFE | Verdict |",
            "| --- | ---: | ---: | ---: | ---: | ---: | --- |",
        ]
    )
    for row in [r for r in rows if r.get("expected_group") == "clean"]:
        lines.append(
            f"| `{row['strategy_name']}` | {row.get('ast_findings_count', 0)} | "
            f"{row.get('causal_findings_count', 0)} | ${_fmt_num(row.get('total_cost'), 2)} | "
            f"{_fmt_currency(row.get('capacity_ceiling_aum'))} | {_fmt_num(row.get('wfo_wfe_ret'))} | "
            f"**{row.get('verdict', '')}** |"
        )

    lines.extend(
        [
            "",
            "### 3.2 AST-Detectable Lookahead & Leakage Strategies (100% Recall Target)",
            "",
            "| Strategy | Expected AST Rule(s) | Detected AST Rule(s) | Dynamic Causal Violation | Detected |",
            "| --- | --- | --- | --- | --- |",
        ]
    )
    for row in [r for r in rows if r.get("expected_group") == "leaky"]:
        exp_str = ", ".join(row.get("expected_ast_rules") or []) or "—"
        det_str = ", ".join(row.get("ast_rule_ids") or []) or "None"
        causal_yes = "Yes" if (row.get("causal_findings_count") or 0) > 0 else "No"
        det_yes = "YES" if row.get("detected") else "NO"
        lines.append(
            f"| `{row['strategy_name']}` | `{exp_str}` | `{det_str}` | {causal_yes} | **{det_yes}** |"
        )

    lines.extend(
        [
            "",
            "### 3.3 Structural & Statistical Flaw Strategies",
            "",
            "| Strategy | Dataset | Forced Liquidations | Survivorship Inflation | Cost Drag ($) | PBO | MCPT p | Key Triggered Rules |",
            "| --- | --- | ---: | ---: | ---: | ---: | ---: | --- |",
        ]
    )
    for row in [r for r in rows if r.get("expected_group") == "flawed"]:
        rules_str = ", ".join(row.get("all_rule_ids") or []) or "None"
        p_val = row.get("mcpt_p_value")
        p_str = f"{p_val:.4f}" if p_val is not None else "N/A"
        lines.append(
            f"| `{row['strategy_name']}` | `{row.get('dataset_name', '')}` | "
            f"{row.get('forced_liquidations', 0)} | {_fmt_signed_pct(row.get('survivorship_cagr_inflation'))} | "
            f"${_fmt_num(row.get('total_cost'), 2)} | {_fmt_pct(row.get('wfo_pbo'))} | "
            f"{p_str} | `{rules_str}` |"
        )

    lines.extend(
        [
            "",
            "## 4. Reproducibility",
            "",
            "```bash",
            "cd backend",
            f"python -m quantcheck.benchmark.runner --seed {seed} --n-permutations {n_perm} \\",
            "  --output-md ../docs/research-report.md \\",
            "  --output-json ../resources/reports/benchmark_report.json",
            "```",
        ]
    )
    return "\n".join(lines) + "\n"


def write_benchmark_outputs(
    benchmark_result: dict[str, Any],
    output_md: Path | None = None,
    output_json: Path | None = None,
) -> tuple[dict[str, Any], str]:
    """Serialize sanitized JSON and Markdown benchmark reports to disk if requested."""
    clean_json = build_benchmark_json(benchmark_result)
    markdown = build_benchmark_markdown(clean_json)

    if output_json is not None:
        output_json.parent.mkdir(parents=True, exist_ok=True)
        output_json.write_text(
            json.dumps(clean_json, indent=2, allow_nan=False) + "\n",
            encoding="utf-8",
        )
    if output_md is not None:
        output_md.parent.mkdir(parents=True, exist_ok=True)
        output_md.write_text(markdown, encoding="utf-8")

    return clean_json, markdown
