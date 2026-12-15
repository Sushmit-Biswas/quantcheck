"""QuantCheck backtest, cost/impact, and performance/risk metrics engine."""

from quantcheck.engine.backtest import (
    BacktestResult,
    compare_naive_vs_realistic,
    evaluate_strategy_weights,
    run_backtest,
)
from quantcheck.engine.cost_impact import (
    COST_PRESETS,
    DEFAULT_AUM_TIERS,
    DEFAULT_STRESS_MULTIPLIERS,
    CostPreset,
    TradeCostBreakdown,
    compute_bar_volatility,
    compute_trade_cost,
    resolve_preset,
    run_aum_capacity_curve,
    run_cost_stress_sweep,
)
from quantcheck.engine.metrics import (
    compute_equity_and_drawdown,
    compute_lo_sharpe,
    compute_metrics,
)

__all__ = [
    "BacktestResult",
    "COST_PRESETS",
    "CostPreset",
    "DEFAULT_AUM_TIERS",
    "DEFAULT_STRESS_MULTIPLIERS",
    "TradeCostBreakdown",
    "compare_naive_vs_realistic",
    "compute_bar_volatility",
    "compute_equity_and_drawdown",
    "compute_lo_sharpe",
    "compute_metrics",
    "compute_trade_cost",
    "evaluate_strategy_weights",
    "resolve_preset",
    "run_aum_capacity_curve",
    "run_backtest",
    "run_cost_stress_sweep",
]
