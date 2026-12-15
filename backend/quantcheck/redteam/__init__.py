"""QuantCheck red-team static/dynamic analyzers, statistical validators, and report builder."""

from quantcheck.redteam.ast_analyzer import (
    ASTAnalysisResult,
    TaintSource,
    analyze_ast_findings,
    analyze_strategy_ast,
)
from quantcheck.redteam.causal import build_future_perturbed_dataset, run_causal_prefix_check
from quantcheck.redteam.dsr import (
    compute_effective_trials,
    deflated_sharpe_ratio,
    expected_max_sharpe,
    probabilistic_sharpe_ratio,
)
from quantcheck.redteam.mcpt import (
    decompose_ohlcv_log_returns,
    permute_dataset_bundle,
    reconstruct_ohlcv_from_permutation,
    run_mcpt,
)
from quantcheck.redteam.overfitting import compute_pbo
from quantcheck.redteam.report import render_audit_markdown, run_full_audit, sanitize_json
from quantcheck.redteam.survivorship import run_survivorship_audit
from quantcheck.redteam.wfo import (
    CPCVSplitter,
    PurgedFoldDiagnostics,
    PurgedKFold,
    run_walk_forward_optimization,
)

__all__ = [
    "ASTAnalysisResult",
    "CPCVSplitter",
    "PurgedFoldDiagnostics",
    "PurgedKFold",
    "TaintSource",
    "analyze_ast_findings",
    "analyze_strategy_ast",
    "build_future_perturbed_dataset",
    "compute_effective_trials",
    "compute_pbo",
    "decompose_ohlcv_log_returns",
    "deflated_sharpe_ratio",
    "expected_max_sharpe",
    "permute_dataset_bundle",
    "probabilistic_sharpe_ratio",
    "reconstruct_ohlcv_from_permutation",
    "render_audit_markdown",
    "run_causal_prefix_check",
    "run_full_audit",
    "run_mcpt",
    "run_survivorship_audit",
    "run_walk_forward_optimization",
    "sanitize_json",
]
