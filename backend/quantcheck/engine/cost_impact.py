"""Four-component transaction cost, slippage, and Almgren-Chriss market impact model."""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

import numpy as np
import pandas as pd

from quantcheck.data.schemas import AssetClass, DatasetBundle

if TYPE_CHECKING:
    from quantcheck.engine.backtest import BacktestResult


DEFAULT_STRESS_MULTIPLIERS: tuple[float, ...] = (0.0, 1.0, 2.0, 5.0)
DEFAULT_AUM_TIERS: tuple[float, ...] = (1e4, 1e5, 1e6, 1e7, 1e8)


@dataclass(frozen=True)
class CostPreset:
    """Parameterized execution friction & liquidity preset."""

    name: str
    asset_class: AssetClass
    maker_fee_bps: float
    taker_fee_bps: float
    spread_bps: float  # floor effective full spread in bps
    alpha_slip: float
    Y: float
    rho_max: float
    annualization: int
    beta_fixed_bps: float = 0.0
    f_min: float = 0.0
    f_fixed: float = 0.0
    sigma_floor: float = 1e-4


COST_PRESETS: dict[str, CostPreset] = {
    "equities_large_cap": CostPreset(
        name="equities_large_cap",
        asset_class=AssetClass.EQUITIES,
        maker_fee_bps=0.0,
        taker_fee_bps=1.0,
        spread_bps=2.0,
        alpha_slip=0.05,
        Y=0.50,
        rho_max=0.05,
        annualization=252,
    ),
    "equities_small_cap": CostPreset(
        name="equities_small_cap",
        asset_class=AssetClass.EQUITIES,
        maker_fee_bps=0.0,
        taker_fee_bps=2.0,
        spread_bps=15.0,
        alpha_slip=0.10,
        Y=0.70,
        rho_max=0.03,
        annualization=252,
    ),
    "crypto_cex_spot": CostPreset(
        name="crypto_cex_spot",
        asset_class=AssetClass.CRYPTO,
        maker_fee_bps=2.0,
        taker_fee_bps=8.0,
        spread_bps=5.0,
        alpha_slip=0.08,
        Y=0.60,
        rho_max=0.05,
        annualization=365,
    ),
    "crypto_cex_perp": CostPreset(
        name="crypto_cex_perp",
        asset_class=AssetClass.CRYPTO,
        maker_fee_bps=2.0,
        taker_fee_bps=5.0,
        spread_bps=4.0,
        alpha_slip=0.08,
        Y=0.55,
        rho_max=0.05,
        annualization=365,
    ),
}


def resolve_preset(
    asset_class: AssetClass | str,
    preset_name: str = "auto",
) -> CostPreset:
    """Resolve a CostPreset by explicit name or 'auto' from asset class."""
    ac = AssetClass(asset_class) if not isinstance(asset_class, AssetClass) else asset_class
    if preset_name == "auto" or not preset_name:
        key = "equities_large_cap" if ac == AssetClass.EQUITIES else "crypto_cex_spot"
        return COST_PRESETS[key]
    if preset_name not in COST_PRESETS:
        raise ValueError(
            f"Unknown cost preset '{preset_name}'. Valid presets: {sorted(COST_PRESETS.keys())}"
        )
    return COST_PRESETS[preset_name]


@dataclass(frozen=True)
class TradeCostBreakdown:
    """Decomposed currency costs and fill status for a single execution order."""

    requested_notional: float
    executed_notional: float
    fill_ratio: float
    fee_cost: float
    spread_cost: float
    slippage_cost: float
    impact_cost: float
    total_cost: float
    warning: str | None = None


def compute_bar_volatility(
    returns: np.ndarray | pd.Series,
    window: int = 20,
    sigma_floor: float = 1e-4,
) -> np.ndarray:
    """Compute strictly causal bar volatility sigma_bar[t] from prior returns (< t).

    - t < 2 (fewer than 2 prior returns): returns sigma_floor.
    - 2 <= t < window: expanding sample std (ddof=1) of prior returns.
    - t >= window: trailing `window`-bar sample std (ddof=1) of prior returns.
    """
    arr = np.asarray(returns, dtype=np.float64)
    n = len(arr)
    out = np.full(n, float(sigma_floor), dtype=np.float64)
    if n <= 2:
        return out

    # Prior returns shifted by 1 so bar t only sees indices <= t-1
    prior = pd.Series(arr).shift(1)
    expanding_std = prior.expanding(min_periods=2).std(ddof=1).to_numpy(dtype=np.float64)
    rolling_std = prior.rolling(window=window, min_periods=2).std(ddof=1).to_numpy(dtype=np.float64)

    for t in range(2, n):
        val = expanding_std[t] if t < window else rolling_std[t]
        if np.isfinite(val) and val > sigma_floor:
            out[t] = float(val)
        else:
            out[t] = float(sigma_floor)
    return out


def compute_trade_cost(
    trade_notional: float,
    adv: float,
    spread_bps: float,
    sigma_bar: float,
    volume: float,
    preset: CostPreset,
    cost_multiplier: float = 1.0,
    order_type: str = "market",
    bar_fee_bps: float | None = None,
    enforce_liquidity_constraints: bool = True,
) -> TradeCostBreakdown:
    """Compute 4-component execution cost and participation/zero-liquidity fill guards."""
    q_req = float(abs(trade_notional))
    if not math.isfinite(q_req) or q_req <= 1e-12:
        return TradeCostBreakdown(
            requested_notional=0.0,
            executed_notional=0.0,
            fill_ratio=1.0,
            fee_cost=0.0,
            spread_cost=0.0,
            slippage_cost=0.0,
            impact_cost=0.0,
            total_cost=0.0,
            warning=None,
        )

    m = float(max(0.0, cost_multiplier))
    sigma_eff = (
        float(max(sigma_bar, preset.sigma_floor))
        if math.isfinite(sigma_bar)
        else float(preset.sigma_floor)
    )
    spread_bps_eff = (
        float(max(spread_bps, preset.spread_bps))
        if math.isfinite(spread_bps)
        else float(preset.spread_bps)
    )
    s_frac = spread_bps_eff * 1e-4

    if enforce_liquidity_constraints:
        if (
            not math.isfinite(adv)
            or not math.isfinite(volume)
            or adv <= 0.0
            or volume <= 0.0
        ):
            return TradeCostBreakdown(
                requested_notional=q_req,
                executed_notional=0.0,
                fill_ratio=0.0,
                fee_cost=0.0,
                spread_cost=0.0,
                slippage_cost=0.0,
                impact_cost=0.0,
                total_cost=0.0,
                warning="UNFILLABLE_ZERO_LIQUIDITY",
            )

        max_exec = preset.rho_max * float(adv)
        if q_req > max_exec:
            q_exec = max_exec
            warning: str | None = "PARTICIPATION_CAPPED"
        else:
            q_exec = q_req
            warning = None
    else:
        q_exec = q_req
        warning = None

    fill_ratio = min(1.0, max(0.0, q_exec / q_req)) if q_req > 0.0 else 1.0

    if m == 0.0 or q_exec <= 0.0:
        return TradeCostBreakdown(
            requested_notional=q_req,
            executed_notional=q_exec,
            fill_ratio=fill_ratio,
            fee_cost=0.0,
            spread_cost=0.0,
            slippage_cost=0.0,
            impact_cost=0.0,
            total_cost=0.0,
            warning=warning,
        )

    if bar_fee_bps is not None and math.isfinite(bar_fee_bps) and bar_fee_bps >= 0.0:
        phi = float(bar_fee_bps) * 1e-4
    else:
        default_bps = preset.maker_fee_bps if order_type == "limit" else preset.taker_fee_bps
        phi = float(default_bps) * 1e-4

    # 1. Explicit Maker/Taker Fee
    fee_cost = m * (max(preset.f_min, q_exec * phi) + preset.f_fixed)

    # 2. Half-Spread Crossing Cost
    spread_cost = m * 0.5 * s_frac * q_exec

    # 3. Volatility-Scaled Slippage
    slip_frac = m * (preset.alpha_slip * sigma_eff + preset.beta_fixed_bps * 1e-4)
    slippage_cost = slip_frac * q_exec

    # 4. Square-Root Market Impact
    if adv > 0.0 and math.isfinite(adv):
        impact_frac = m * preset.Y * sigma_eff * math.sqrt(q_exec / float(adv))
        impact_cost = q_exec * impact_frac
    else:
        impact_cost = 0.0

    total_cost = fee_cost + spread_cost + slippage_cost + impact_cost
    return TradeCostBreakdown(
        requested_notional=q_req,
        executed_notional=q_exec,
        fill_ratio=fill_ratio,
        fee_cost=float(fee_cost),
        spread_cost=float(spread_cost),
        slippage_cost=float(slippage_cost),
        impact_cost=float(impact_cost),
        total_cost=float(total_cost),
        warning=warning,
    )


def run_cost_stress_sweep(
    strategy_fn: Callable[..., Any],
    dataset: DatasetBundle,
    params: dict[str, Any] | None = None,
    preset: CostPreset | str = "auto",
    initial_capital: float = 100_000.0,
    order_type: str = "market",
    risk_free_rate: float = 0.0,
    multipliers: Sequence[float] = DEFAULT_STRESS_MULTIPLIERS,
    precomputed_weights: pd.DataFrame | None = None,
) -> list[dict[str, Any]]:
    """Evaluate realistic strategy net performance across cost multipliers m in {0, 1, 2, 5}."""
    from quantcheck.engine.backtest import run_backtest

    resolved_preset = (
        resolve_preset(dataset.asset_class, preset)
        if isinstance(preset, str)
        else preset
    )

    rows: list[dict[str, Any]] = []
    for mult in multipliers:
        res: BacktestResult = run_backtest(
            strategy_fn=strategy_fn,
            dataset=dataset,
            params=params,
            mode="realistic",
            cost_preset=resolved_preset,
            cost_multiplier=float(mult),
            initial_capital=initial_capital,
            order_type=order_type,
            risk_free_rate=risk_free_rate,
            precomputed_weights=precomputed_weights,
        )
        rows.append(
            {
                "multiplier": float(mult),
                "net_cagr": float(res.metrics["cagr"]),
                "net_sharpe": res.metrics["sharpe"],
                "total_cost": float(res.cost_attribution["total_cost"]),
            }
        )
    return rows


def run_aum_capacity_curve(
    strategy_fn: Callable[..., Any],
    dataset: DatasetBundle,
    params: dict[str, Any] | None = None,
    preset: CostPreset | str = "auto",
    cost_multiplier: float = 1.0,
    order_type: str = "market",
    risk_free_rate: float = 0.0,
    aum_tiers: Sequence[float] = DEFAULT_AUM_TIERS,
    sharpe_threshold: float = 0.5,
    precomputed_weights: pd.DataFrame | None = None,
) -> dict[str, Any]:
    """Sweep initial AUM tiers {1e4..1e8} to identify the strategy's capacity ceiling."""
    from quantcheck.engine.backtest import run_backtest

    resolved_preset = (
        resolve_preset(dataset.asset_class, preset)
        if isinstance(preset, str)
        else preset
    )

    curve: list[dict[str, Any]] = []
    capacity_ceiling_aum: float | None = None

    for aum in aum_tiers:
        aum_val = float(aum)
        res: BacktestResult = run_backtest(
            strategy_fn=strategy_fn,
            dataset=dataset,
            params=params,
            mode="realistic",
            cost_preset=resolved_preset,
            cost_multiplier=cost_multiplier,
            initial_capital=aum_val,
            order_type=order_type,
            risk_free_rate=risk_free_rate,
            precomputed_weights=precomputed_weights,
        )
        net_sharpe = res.metrics["sharpe"]
        total_cost = float(res.cost_attribution["total_cost"])
        total_cost_pct = float(total_cost / aum_val) if aum_val > 0.0 else 0.0
        curve.append(
            {
                "aum": aum_val,
                "net_cagr": float(res.metrics["cagr"]),
                "net_sharpe": net_sharpe,
                "total_cost_pct": total_cost_pct,
            }
        )
        if capacity_ceiling_aum is None and net_sharpe is not None and net_sharpe < sharpe_threshold:
            capacity_ceiling_aum = aum_val

    return {
        "aum_capacity_curve": curve,
        "capacity_ceiling_aum": capacity_ceiling_aum,
    }
