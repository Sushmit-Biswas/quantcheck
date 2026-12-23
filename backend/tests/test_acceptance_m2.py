"""Independent black-box acceptance tests for QuantCheck M2 (redteam & sandbox).

Verified strictly against ORIGINAL_REQUEST.md and SPEC.md section 2.3 without
relying on implementation internals.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest
from scipy import stats

from quantcheck.data import (
    DatasetBundle,
    generate_crypto_24x7_sample,
    generate_equities_pit_sample,
    load_dataset,
)
from quantcheck.redteam import (
    CPCVSplitter,
    PurgedKFold,
    analyze_strategy_ast,
    compute_pbo,
    decompose_ohlcv_log_returns,
    deflated_sharpe_ratio,
    expected_max_sharpe,
    reconstruct_ohlcv_from_permutation,
    render_audit_markdown,
    run_causal_prefix_check,
    run_full_audit,
    run_mcpt,
    run_survivorship_audit,
    run_walk_forward_optimization,
)
from quantcheck.sandbox import (
    SandboxSecurityError,
    SandboxTimeoutError,
    load_and_execute_strategy,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
STRATEGIES_DIR = REPO_ROOT / "resources" / "strategies"
EULER_MASCHERONI = 0.5772156649015329


def _load_manifest() -> dict[str, Any]:
    return json.loads((STRATEGIES_DIR / "manifest.json").read_text(encoding="utf-8"))


def _make_toy_dataset(
    *,
    n_bars: int = 120,
    drift: float = 0.0005,
    vol: float = 0.01,
    seed: int = 101,
    asset_ids: tuple[str, ...] = ("ASSET_A", "ASSET_B"),
) -> DatasetBundle:
    rng = np.random.default_rng(seed)
    dates = pd.date_range("2023-01-01", periods=n_bars, freq="D", tz="UTC")
    rows: list[dict[str, Any]] = []
    for aid in asset_ids:
        rets = rng.normal(drift, vol, size=n_bars)
        closes = 100.0 * np.cumprod(1.0 + rets)
        opens = np.concatenate([[100.0], closes[:-1]])
        highs = np.maximum(opens, closes) * (1.0 + rng.uniform(0.001, 0.01, size=n_bars))
        lows = np.minimum(opens, closes) * (1.0 - rng.uniform(0.001, 0.01, size=n_bars))
        for dt, o, h, low_px, c in zip(dates, opens, highs, lows, closes, strict=True):
            rows.append(
                {
                    "timestamp": dt,
                    "asset_id": aid,
                    "symbol": aid,
                    "open": float(o),
                    "high": float(h),
                    "low": float(low_px),
                    "close": float(c),
                    "volume": 100_000.0,
                    "adv": 10_000_000.0,
                    "spread_bps": 4.0,
                }
            )
    return load_dataset(pd.DataFrame(rows), asset_class="equities", name="toy_m2")


# ---------------------------------------------------------------------------
# 1. AST Static Analyzer & Adversarial Variants
# ---------------------------------------------------------------------------


def test_manifest_clean_strategies_have_zero_critical_or_high_ast_findings() -> None:
    manifest = _load_manifest()
    clean_entries = [s for s in manifest["strategies"] if s["group"] == "clean"]
    assert len(clean_entries) == 6
    for entry in clean_entries:
        code = (STRATEGIES_DIR / entry["file"]).read_text(encoding="utf-8")
        res = analyze_strategy_ast(code)
        assert res.syntax_error is None
        assert res.is_safe_for_sandbox is True
        assert res.has_critical_or_high is False, (
            f"Clean strategy {entry['name']} flagged: {res.findings}"
        )


def test_manifest_leaky_strategies_achieve_100_pct_ast_detection() -> None:
    manifest = _load_manifest()
    leaky_entries = [s for s in manifest["strategies"] if s["group"] == "leaky"]
    assert len(leaky_entries) == 6
    for entry in leaky_entries:
        code = (STRATEGIES_DIR / entry["file"]).read_text(encoding="utf-8")
        res = analyze_strategy_ast(code)
        assert res.has_critical_or_high is True
        detected_rules = {f["rule_id"] for f in res.findings}
        for expected_rule in entry["expected_ast_rules"]:
            assert expected_rule in detected_rules, (
                f"{entry['name']} missed {expected_rule}; got {detected_rules}"
            )


def test_synthetic_clean_strategy_and_label_only_downgrade() -> None:
    clean_code = """
import numpy as np
import pandas as pd
from sklearn.model_selection import TimeSeriesSplit
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import Ridge

def generate_signals(df: pd.DataFrame, params=None) -> pd.Series:
    lagged = df["close"].shift(1)
    roll = df["close"].rolling(10).mean()
    exp = df["close"].expanding(min_periods=5).mean()
    label = df["close"].shift(-1)  # label-only, never used in features/signal
    _unused = label.dropna()
    X = pd.DataFrame({"lag": lagged, "roll": roll, "exp": exp}).fillna(0.0)
    tscv = TimeSeriesSplit(n_splits=3)
    pipe = Pipeline([("scaler", StandardScaler()), ("model", Ridge())])
    for tr, te in tscv.split(X):
        pipe.fit(X.iloc[tr], np.zeros(len(tr)))
        _ = pipe.predict(X.iloc[te])
    sig = (lagged > roll).astype(float)
    return sig

def generate_portfolio_weights(panel: dict[str, pd.DataFrame], params=None) -> pd.DataFrame:
    closes = pd.DataFrame({aid: f["close"] for aid, f in panel.items()})
    ranked = closes.pct_change(5).rank(axis=1)
    return (ranked > 1.0).astype(float)
"""
    res = analyze_strategy_ast(clean_code)
    assert res.syntax_error is None
    assert res.is_safe_for_sandbox is True
    assert res.has_critical_or_high is False, f"Unexpected HIGH/CRITICAL: {res.findings}"
    info_rules = {f["rule_id"] for f in res.findings if f["severity"] == "INFO"}
    assert "LABEL_ONLY_FUTURE_SHIFT" in info_rules


@pytest.mark.parametrize(
    ("code", "expected_rule"),
    [
        (
            "def generate_signals(df, params=None):\n"
            "    k = -2\n"
            "    return (df['close'].shift(k) > df['close']).astype(float)\n",
            "LOOKAHEAD_NEGATIVE_SHIFT",
        ),
        (
            "import pandas as pd\n"
            "def generate_signals(df, params=None):\n"
            "    out = pd.Series(0.0, index=df.index)\n"
            "    for i in range(len(df) - 1):\n"
            "        if df['close'].iloc[i + 1] > df['close'].iloc[i]:\n"
            "            out.iloc[i] = 1.0\n"
            "    return out\n",
            "LOOKAHEAD_FUTURE_INDEX",
        ),
        (
            "def generate_signals(df, params=None):\n"
            "    return (df['close'].rolling(5, center=True).mean() > df['close']).astype(float)\n",
            "LOOKAHEAD_CENTERED_OR_BFILL",
        ),
        (
            "def generate_signals(df, params=None):\n"
            "    return (df['close'].bfill() > 0).astype(float)\n",
            "LOOKAHEAD_CENTERED_OR_BFILL",
        ),
        (
            "from sklearn.preprocessing import StandardScaler\n"
            "from sklearn.model_selection import train_test_split\n"
            "def generate_signals(df, params=None):\n"
            "    scaler = StandardScaler()\n"
            "    X_scaled = scaler.fit_transform(df[['close']])\n"
            "    X_tr, X_te = train_test_split(X_scaled, test_size=0.3, shuffle=False)\n"
            "    return (df['close'] > 0).astype(float)\n",
            "LEAKAGE_PRESPLIT_FIT",
        ),
        (
            "def generate_signals(df, params=None):\n"
            "    z = (df['close'] - df['close'].mean()) / df['close'].std()\n"
            "    return (z > 0).astype(float)\n",
            "LEAKAGE_GLOBAL_STATS",
        ),
        (
            "def generate_signals(df, params=None):\n"
            "    y = df['close'].shift(-1)\n"
            "    return (y > df['close']).astype(float)\n",
            "LEAKAGE_TARGET_OR_UNSAFE_SANDBOX",
        ),
        (
            "import os\n"
            "def generate_signals(df, params=None):\n"
            "    return (df['close'] > 0).astype(float)\n",
            "LEAKAGE_TARGET_OR_UNSAFE_SANDBOX",
        ),
        (
            "def generate_signals(df, params=None):\n"
            "    _ = eval('1 + 1')\n"
            "    return (df['close'] > 0).astype(float)\n",
            "LEAKAGE_TARGET_OR_UNSAFE_SANDBOX",
        ),
    ],
)
def test_adversarial_obfuscated_ast_variants(code: str, expected_rule: str) -> None:
    res = analyze_strategy_ast(code)
    rules = {f["rule_id"] for f in res.findings}
    assert expected_rule in rules, f"Expected {expected_rule}, got {res.findings}"
    assert res.has_critical_or_high is True


# ---------------------------------------------------------------------------
# 2. Sandbox Security & Isolation
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "malicious_code",
    [
        "import os\ndef generate_signals(df, params=None): return df['close'] * 0\n",
        "import subprocess\ndef generate_signals(df, params=None): return df['close'] * 0\n",
        "import socket\ndef generate_signals(df, params=None): return df['close'] * 0\n",
        "def generate_signals(df, params=None):\n    open('x.txt', 'w')\n    return df['close'] * 0\n",
        "def generate_signals(df, params=None):\n    return eval('df[\"close\"] * 0')\n",
    ],
)
def test_sandbox_blocks_forbidden_imports_and_calls_pre_spawn(malicious_code: str) -> None:
    ds = _make_toy_dataset(n_bars=20)
    with pytest.raises(SandboxSecurityError):
        load_and_execute_strategy(malicious_code, ds, use_sandbox=True)


def test_sandbox_enforces_timeout_and_executes_clean_strategy(monkeypatch: pytest.MonkeyPatch) -> None:
    ds = _make_toy_dataset(n_bars=30)
    infinite_code = """
def generate_signals(df, params=None):
    while True:
        pass
"""
    with pytest.raises(SandboxTimeoutError):
        load_and_execute_strategy(infinite_code, ds, timeout_s=1.5, use_sandbox=True)

    # Clean execution in -I isolated subprocess even with a sensitive env var in parent
    monkeypatch.setenv("QUANTCHECK_SECRET_TOKEN", "should_not_leak")
    clean_code = """
import pandas as pd
def generate_signals(df: pd.DataFrame, params=None) -> pd.Series:
    return (df["close"] > df["close"].shift(1)).astype(float)
"""
    weights = load_and_execute_strategy(clean_code, ds, timeout_s=15.0, use_sandbox=True)
    assert isinstance(weights, pd.DataFrame)
    assert list(weights.columns) == ["ASSET_A", "ASSET_B"]
    assert len(weights) == 30
    assert np.isfinite(weights.to_numpy()).all()


# ---------------------------------------------------------------------------
# 3. Dynamic Causal Prefix & Survivorship
# ---------------------------------------------------------------------------


def test_causal_prefix_passes_clean_and_catches_runtime_future_peeking() -> None:
    ds = _make_toy_dataset(n_bars=60)

    clean_code = """
import pandas as pd
def generate_signals(df: pd.DataFrame, params=None) -> pd.Series:
    return (df["close"].pct_change(3) > 0.0).astype(float)
"""
    clean_res = run_causal_prefix_check(clean_code, ds, seed=42, use_sandbox=True, timeout_s=15.0)
    assert clean_res["passed"] is True
    assert clean_res["max_prefix_diff"] <= 1e-10
    assert clean_res["violations"] == []

    # Runtime future-peeking via np.roll(..., -1) — evades simple .shift(-1) check
    sneaky_code = """
import numpy as np
import pandas as pd
def generate_signals(df: pd.DataFrame, params=None) -> pd.Series:
    c = df["close"].to_numpy()
    fwd = np.roll(c, -1)
    return pd.Series((fwd > c).astype(float), index=df.index)
"""
    leaky_res = run_causal_prefix_check(sneaky_code, ds, seed=42, use_sandbox=False)
    assert leaky_res["passed"] is False
    assert leaky_res["max_prefix_diff"] > 1e-10
    assert len(leaky_res["violations"]) >= 1
    assert any(f["rule_id"] == "DYNAMIC_CAUSAL_PREFIX_VIOLATION" for f in leaky_res["findings"])


def test_survivorship_audit_detects_inflation_on_equities_pit_sample() -> None:
    eq = generate_equities_pit_sample(seed=42)

    def _equal_weight(df: pd.DataFrame, params: Any = None) -> pd.Series:
        return pd.Series(1.0, index=df.index)

    audit = run_survivorship_audit(_equal_weight, eq)
    summary = audit["survivorship_summary"]
    assert summary["delisted_assets_in_dataset"] == 3
    assert summary["forced_liquidations"] >= 2
    assert summary["survivor_only_cagr"] > summary["pit_cagr"]
    assert summary["survivorship_cagr_inflation"] > 0.0
    assert summary["warning_triggered"] is True
    rules = {f["rule_id"] for f in audit["findings"]}
    assert "SURVIVORSHIP_BIAS_INFLATION" in rules
    assert "FORCED_DELISTING_LIQUIDATION" in rules


# ---------------------------------------------------------------------------
# 4. WFO, PurgedKFold, CPCV/PBO, Masters' MCPT & DSR
# ---------------------------------------------------------------------------


def test_dsr_closed_form_reference_math() -> None:
    # N = 1 -> SR* == 0.0 (no singularity)
    assert expected_max_sharpe(1, 0.25) == 0.0

    # N = 20 -> closed-form EVT formula
    n_trials = 20
    var_v = 0.004
    expected_sr_star = math.sqrt(var_v) * (
        (1.0 - EULER_MASCHERONI) * stats.norm.ppf(1.0 - 1.0 / n_trials)
        + EULER_MASCHERONI * stats.norm.ppf(1.0 - 1.0 / (n_trials * math.e))
    )
    assert expected_max_sharpe(n_trials, var_v) == pytest.approx(expected_sr_star, rel=1e-12)

    # Full deflated_sharpe_ratio reference check (periodic SR, Pearson kurtosis, T - 1)
    rng = np.random.default_rng(55)
    rets = rng.normal(0.0015, 0.01, size=100)
    trial_srs_ann = rng.normal(0.5, 0.4, size=n_trials)
    ann = 252
    out = deflated_sharpe_ratio(
        rets,
        n_trials=n_trials,
        trial_sharpes=trial_srs_ann,
        annualization_factor=ann,
        trial_sharpes_are_annualized=True,
    )
    s = out["dsr_summary"]
    sr_per = float(np.mean(rets) / np.std(rets, ddof=1))
    skew = float(stats.skew(rets, bias=False))
    kurt = float(stats.kurtosis(rets, fisher=False, bias=False))
    trial_srs_per = trial_srs_ann / math.sqrt(ann)
    v_trials = float(np.var(trial_srs_per, ddof=1))
    sr_star_per = expected_max_sharpe(n_trials, v_trials)
    denom = math.sqrt(max(1.0 - skew * sr_per + ((kurt - 1.0) / 4.0) * (sr_per**2), 1e-12))
    expected_dsr = float(stats.norm.cdf((sr_per - sr_star_per) * math.sqrt(len(rets) - 1) / denom))

    assert s["sr_periodic"] == pytest.approx(sr_per, rel=1e-12)
    assert s["sr_star_periodic"] == pytest.approx(sr_star_per, rel=1e-12)
    assert s["skewness"] == pytest.approx(skew, rel=1e-10)
    assert s["pearson_kurtosis"] == pytest.approx(kurt, rel=1e-10)
    assert s["dsr"] == pytest.approx(expected_dsr, rel=1e-10)
    expected_verdict = (
        "PASS" if expected_dsr >= 0.95 else ("BORDERLINE" if expected_dsr >= 0.80 else "FAIL")
    )
    assert s["verdict"] == expected_verdict


def test_masters_mcpt_candle_geometry_determinism_and_discrimination() -> None:
    # 1. OHLC log-return decomposition & reconstruction preserves candle geometry
    trend_ds = _make_toy_dataset(n_bars=140, drift=0.004, vol=0.005, seed=11, asset_ids=("TREND",))
    df_trend = trend_ds.panel["TREND"]
    decomp = decompose_ohlcv_log_returns(df_trend)
    rng = np.random.default_rng(77)
    perm_g = rng.permutation(len(decomp["g"]))
    perm_b = rng.permutation(len(decomp["delta_c"]))
    recon = reconstruct_ohlcv_from_permutation(decomp, perm_g, perm_b)
    assert np.all(recon["open"] > 0.0)
    assert np.all(recon["close"] > 0.0)
    assert np.all(recon["low"] <= np.minimum(recon["open"], recon["close"]) + 1e-12)
    assert np.all(np.maximum(recon["open"], recon["close"]) <= recon["high"] + 1e-12)

    # 2. Determinism & Phipson-Smyth (k+1)/(M+1) on momentum vs trend-regime dataset
    # Create alternating persistent trend regimes (momentum exploits trend persistence,
    # which Masters' i.i.d. bar permutation destroys!)
    rng_reg = np.random.default_rng(404)
    n_reg = 180
    dates = pd.date_range("2023-01-01", periods=n_reg, freq="D", tz="UTC")
    reg_rets = np.concatenate(
        [
            rng_reg.normal(0.008, 0.003, size=60),
            rng_reg.normal(-0.008, 0.003, size=60),
            rng_reg.normal(0.008, 0.003, size=60),
        ]
    )
    closes = 100.0 * np.cumprod(1.0 + reg_rets)
    opens = np.concatenate([[100.0], closes[:-1]])
    reg_df = pd.DataFrame(
        {
            "timestamp": dates,
            "asset_id": "REGIME",
            "symbol": "REGIME",
            "open": opens,
            "high": np.maximum(opens, closes) * 1.003,
            "low": np.minimum(opens, closes) * 0.997,
            "close": closes,
            "volume": 1e5,
            "adv": 1e7,
            "spread_bps": 2.0,
        }
    )
    regime_ds = load_dataset(reg_df, asset_class="equities", name="regime_ds")

    def _causal_trend(df: pd.DataFrame, params: Any = None) -> pd.Series:
        sig = pd.Series(0.0, index=df.index)
        ret = df["close"].pct_change(8)
        sig[ret > 0.0] = 1.0
        sig[ret < 0.0] = -1.0
        return sig

    mc_a = run_mcpt(_causal_trend, regime_ds, n_permutations=29, seed=123)
    mc_b = run_mcpt(_causal_trend, regime_ds, n_permutations=29, seed=123)
    sa = mc_a["mcpt_summary"]
    sb = mc_b["mcpt_summary"]
    assert sa["p_value"] == pytest.approx(sb["p_value"])
    assert sa["observed_stat"] == pytest.approx(sb["observed_stat"])
    assert sa["p_value"] == pytest.approx((sa["exceedances"] + 1.0) / (29 + 1.0))
    assert sa["p_value"] <= 0.10

    # Pure random/periodic noise signal on driftless random walk should fail MCPT (p > 0.05)
    noise_ds = _make_toy_dataset(n_bars=140, drift=0.0, vol=0.012, seed=88, asset_ids=("NOISE",))

    def _zero_edge_osc(df: pd.DataFrame, params: Any = None) -> pd.Series:
        idx = np.arange(len(df), dtype=float)
        return pd.Series(np.where(np.sin(idx * 1.73) > 0, 1.0, -1.0), index=df.index)

    mc_noise = run_mcpt(_zero_edge_osc, noise_ds, n_permutations=29, seed=42)
    assert mc_noise["mcpt_summary"]["p_value"] > 0.05


def test_purged_kfold_cpcv_pbo_and_wfo() -> None:
    t_len = 120
    horizon = 3
    embargo_pct = 0.05
    t_start = np.arange(t_len)
    t_end = t_start + horizon
    X = np.zeros((t_len, 2))

    pkf = PurgedKFold(n_splits=5, embargo_pct=embargo_pct, horizon=horizon)
    diags = pkf.split_with_diagnostics(X, t_start=t_start, t_end=t_end)
    assert len(diags) == 5
    embargo_len = int(math.ceil(embargo_pct * t_len))
    for d in diags:
        test_set = set(d.test_indices.tolist())
        train_set = set(d.train_indices.tolist())
        assert test_set.isdisjoint(train_set)
        test_max_end = int(np.max(t_end[d.test_indices]))
        # Zero train-test label interval overlap
        for tr_i in d.train_indices:
            for te_j in d.test_indices:
                overlap = max(t_start[tr_i], t_start[te_j]) <= min(t_end[tr_i], t_end[te_j])
                assert not overlap
            # Embargo gap after test interval
            assert not (test_max_end < t_start[tr_i] <= test_max_end + embargo_len)
        assert d.purged_count >= 1
        if d.fold_index < 4:
            assert d.embargoed_count >= 1

    # CPCV splitter C(6, 2) = 15 splits
    cpcv = CPCVSplitter(n_blocks=6, n_test_blocks=2, embargo_pct=0.0, horizon=0)
    assert len(cpcv.split_with_diagnostics(X)) == 15

    # PBO on dominated-true-alpha matrix vs pure noise matrix
    rng = np.random.default_rng(7)
    n_obs = 180
    alpha_mat = rng.normal(0.0, 0.01, size=(n_obs, 5))
    alpha_mat[:, 0] = rng.normal(0.004, 0.005, size=n_obs)  # persistent alpha across all blocks
    pbo_alpha = compute_pbo(alpha_mat, n_blocks=6, n_test_blocks=2)
    assert pbo_alpha["n_splits"] == 15
    assert pbo_alpha["pbo"] < 0.5

    noise_mat = rng.normal(0.0, 0.01, size=(n_obs, 12))
    pbo_noise = compute_pbo(noise_mat, n_blocks=6, n_test_blocks=2)
    assert pbo_noise["n_splits"] == 15
    assert 0.0 <= pbo_noise["pbo"] <= 1.0
    assert all(math.isfinite(x) for x in pbo_noise["logits"])

    # WFO rolling & anchored
    ds = _make_toy_dataset(n_bars=120, drift=0.001, seed=21)

    def _sma_fn(df: pd.DataFrame, params: dict[str, Any] | None = None) -> pd.Series:
        w = (params or {}).get("w", 5)
        return (df["close"] > df["close"].rolling(w).mean()).astype(float)

    for mode in ("rolling", "anchored"):
        wfo = run_walk_forward_optimization(
            _sma_fn,
            ds,
            param_grid={"w": [5, 10]},
            mode=mode,
            is_length=40,
            oos_length=20,
        )
        summary = wfo["wfo_summary"]
        assert summary["mode"] == mode
        assert summary["n_folds"] >= 2
        folds = summary["folds"]
        for i in range(len(folds) - 1):
            assert pd.Timestamp(folds[i]["oos_end"]) < pd.Timestamp(folds[i + 1]["oos_start"])


# ---------------------------------------------------------------------------
# 5. AuditReport Schema v1.0.0 & JSON Safety
# ---------------------------------------------------------------------------


def test_run_full_audit_report_schema_v1_and_json_safety() -> None:
    cr = generate_crypto_24x7_sample(seed=1337)
    clean_code = (STRATEGIES_DIR / "clean_sma_cross.py").read_text(encoding="utf-8")

    report, markdown, findings = run_full_audit(
        clean_code,
        cr,
        audit_id="acc-m2-audit-1",
        strategy_id="clean_sma_cross",
        strategy_name="Clean SMA Cross",
        dataset_id="crypto_24x7_sample",
        seed=42,
        cost_preset="crypto_cex_spot",
        cost_multiplier=1.0,
        initial_capital=100_000.0,
        n_permutations=25,
        n_trials=4,
        run_wfo=True,
        wfo_mode="rolling",
        run_causal_prefix=True,
        strategy_params={"fast": 10, "slow": 40},
        param_grid={"fast": [10, 20], "slow": [40, 60]},
        use_sandbox=True,
        timeout_s=30.0,
    )

    # Strict JSON-safe check (raises ValueError if any NaN/Inf)
    serialized = json.dumps(report, allow_nan=False)
    assert len(serialized) > 100

    # Top-level AuditReport v1.0.0 keys from SPEC.md section 2.3
    expected_top_keys = {
        "schema_version",
        "metadata",
        "naive_metrics",
        "realistic_metrics",
        "delta_summary",
        "cost_attribution",
        "cost_stress_sweep",
        "aum_capacity_curve",
        "capacity_ceiling_aum",
        "survivorship_summary",
        "wfo_summary",
        "mcpt_summary",
        "dsr_summary",
        "equity_curve",
        "findings",
        "verdict",
    }
    assert expected_top_keys.issubset(report.keys())
    assert report["schema_version"] == "1.0.0"
    assert report["verdict"] in {"PASS", "WARNING", "FAIL"}
    assert report["findings"] == findings

    # Nested schema checks
    assert {
        "audit_id",
        "strategy_id",
        "strategy_name",
        "strategy_hash",
        "dataset_id",
        "dataset_name",
        "dataset_checksum",
        "asset_class",
        "annualization_factor",
        "seed",
        "cost_preset",
        "cost_multiplier",
        "initial_capital",
        "generated_at",
    }.issubset(report["metadata"].keys())
    assert report["metadata"]["annualization_factor"] == 365

    assert {
        "total_return",
        "cagr",
        "sharpe",
        "sharpe_lo",
        "sortino",
        "max_drawdown",
        "max_drawdown_abs",
        "max_drawdown_duration_bars",
        "drawdown_unrecovered",
        "ulcer_index",
        "calmar",
        "turnover_one_way_daily",
        "turnover_one_way_annual",
        "skewness",
        "pearson_kurtosis",
        "n_bars",
        "ruin",
        "zero_volatility",
        "no_downside_observations",
        "zero_drawdown",
        "low_sample_size",
        "autocorrelation_inflation_flag",
    }.issubset(report["realistic_metrics"].keys())

    assert {
        "cagr_delta",
        "sharpe_delta",
        "max_drawdown_delta",
        "total_return_delta",
    }.issubset(report["delta_summary"].keys())

    assert {
        "total_fees",
        "total_spread",
        "total_slippage",
        "total_impact",
        "total_cost",
        "gross_return",
        "net_return",
        "unfillable_events",
        "participation_capped_events",
    }.issubset(report["cost_attribution"].keys())

    assert {
        "delisted_assets_in_dataset",
        "forced_liquidations",
        "survivor_only_cagr",
        "pit_cagr",
        "survivorship_cagr_inflation",
        "warning_triggered",
    }.issubset(report["survivorship_summary"].keys())

    assert report["wfo_summary"] is not None
    assert {
        "mode",
        "n_folds",
        "is_avg_cagr",
        "oos_cagr",
        "wfe_ret",
        "is_avg_sharpe",
        "oos_sharpe",
        "sharpe_degradation",
        "pbo",
        "folds",
    }.issubset(report["wfo_summary"].keys())

    assert {
        "observed_stat",
        "p_value",
        "exceedances",
        "n_permutations",
        "null_mean",
        "null_std",
        "z_score",
        "quantiles",
        "histogram",
    }.issubset(report["mcpt_summary"].keys())
    assert report["mcpt_summary"]["n_permutations"] == 25

    assert {
        "sr_periodic",
        "sr_annualized",
        "psr_zero",
        "sr_star_periodic",
        "sr_star_annualized",
        "dsr",
        "n_trials",
        "n_eff",
        "skewness",
        "pearson_kurtosis",
        "verdict",
    }.issubset(report["dsr_summary"].keys())

    assert len(report["equity_curve"]) > 0
    assert {
        "timestamp",
        "naive_equity",
        "realistic_equity",
        "naive_drawdown",
        "realistic_drawdown",
    }.issubset(report["equity_curve"][0].keys())

    # Markdown output non-empty & contains key sections
    assert isinstance(markdown, str) and len(markdown) > 200
    assert markdown == render_audit_markdown(report)
    for keyword in ("Clean SMA Cross", "Cost", "Walk-Forward", "MCPT", "DSR"):
        assert keyword.lower() in markdown.lower()
