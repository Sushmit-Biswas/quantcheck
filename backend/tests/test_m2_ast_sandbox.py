"""M2 tests for AST + def-use taint analyzer, restricted subprocess sandbox, and causal prefix check."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pandas as pd
import pytest

from quantcheck.data import generate_equities_pit_sample
from quantcheck.redteam import analyze_strategy_ast, run_causal_prefix_check
from quantcheck.sandbox import (
    SandboxSecurityError,
    SandboxTimeoutError,
    load_and_execute_strategy,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from resources.strategies.loader import load_strategy_manifest  # noqa: E402


def test_ast_all_six_rules_and_clean_exemptions() -> None:
    # 1. Label-only negative shift -> downgraded to INFO (0 CRITICAL/HIGH)
    label_only_code = """
import pandas as pd
def make_xy(df: pd.DataFrame):
    X = pd.DataFrame({"r1": df["close"].pct_change(1).fillna(0.0)})
    y = df["close"].pct_change(1).shift(-1).fillna(0.0)
    return X
"""
    res_lbl = analyze_strategy_ast(label_only_code)
    assert not res_lbl.has_critical_or_high
    assert any(f["rule_id"] == "LABEL_ONLY_FUTURE_SHIFT" and f["severity"] == "INFO" for f in res_lbl.findings)

    # 2. Target leaks into features -> CRITICAL LEAKAGE_TARGET_OR_UNSAFE_SANDBOX
    target_leak_code = """
import pandas as pd
def generate_signals(df: pd.DataFrame, params=None):
    y = df["close"].pct_change(1).shift(-1).fillna(0.0)
    features = pd.DataFrame({"leaked": y})
    return (features["leaked"] > 0).astype(float)
"""
    res_leak = analyze_strategy_ast(target_leak_code)
    assert res_leak.has_critical_or_high
    assert any(f["severity"] == "CRITICAL" for f in res_leak.findings)

    # 3. Causal loop indexing exemptions vs future indexing violations
    causal_loop_code = """
import numpy as np
import pandas as pd
def on_bar(history: pd.DataFrame):
    return float(history["close"].iloc[-1] > history["close"].iloc[0])

def generate_signals(df: pd.DataFrame, params=None):
    n = len(df)
    out = np.zeros(n)
    for i in range(5, n):
        win = df["close"].iloc[max(0, i - 5):i + 1]
        if df["close"].iloc[i] > df["close"].iloc[i - 1] and win.mean() > 0:
            out[i] = 1.0
    return pd.Series(out, index=df.index)
"""
    res_loop_ok = analyze_strategy_ast(causal_loop_code)
    assert not res_loop_ok.has_critical_or_high, f"Unexpected findings: {res_loop_ok.findings}"

    bad_loop_code = """
import numpy as np
import pandas as pd
def generate_signals(df: pd.DataFrame, params=None):
    out = np.zeros(len(df))
    for i in range(len(df)):
        tail = df["close"].iloc[i:]
        last_px = df["close"].iloc[-1]
        out[i] = float(tail.iloc[0] < last_px)
    return pd.Series(out, index=df.index)
"""
    res_loop_bad = analyze_strategy_ast(bad_loop_code)
    assert res_loop_bad.has_critical_or_high
    assert any(f["rule_id"] == "LOOKAHEAD_FUTURE_INDEX" for f in res_loop_bad.findings)

    # 4. Left-labeled resample merged onto finer bars -> HIGH LOOKAHEAD_CENTERED_OR_BFILL
    resample_code = """
import pandas as pd
def generate_signals(df: pd.DataFrame, params=None):
    wk = df["close"].resample("1W", label="left").last()
    aligned = wk.reindex(df.index, method="ffill")
    return (df["close"] > aligned).astype(float).fillna(0.0)
"""
    res_resamp = analyze_strategy_ast(resample_code)
    assert any(f["rule_id"] == "LOOKAHEAD_CENTERED_OR_BFILL" and f["severity"] == "HIGH" for f in res_resamp.findings)

    # 5. Clean rolling / expanding / ewm / ffill / axis=1 / Pipeline in CV
    clean_idioms = """
import pandas as pd
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import Ridge
from sklearn.model_selection import TimeSeriesSplit, cross_val_score

def generate_signals(df: pd.DataFrame, params=None):
    px = df["close"].ffill()
    r = px.rolling(10)
    m = r.mean()
    e = px.expanding(min_periods=5).std()
    w = px.ewm(span=10).mean()
    sig = ((m > w) & (e > 0)).astype(float)
    return sig.fillna(0.0)

def cv_score(X, y):
    pipe = Pipeline([("scaler", StandardScaler()), ("reg", Ridge())])
    return cross_val_score(pipe, X, y, cv=TimeSeriesSplit(n_splits=3))
"""
    res_idioms = analyze_strategy_ast(clean_idioms)
    assert not res_idioms.has_critical_or_high, f"False positives: {res_idioms.findings}"


def test_manifest_18_strategies_ast_tpr_and_fpr() -> None:
    fixtures = load_strategy_manifest()
    assert len(fixtures) == 18

    clean = [f for f in fixtures if f.group == "clean"]
    leaky = [f for f in fixtures if f.group == "leaky"]
    flawed = [f for f in fixtures if f.group == "flawed"]
    assert len(clean) == 6
    assert len(leaky) == 6
    assert len(flawed) == 6

    # 0 false positives (0 CRITICAL/HIGH AST findings) on all 6 clean and all 6 flawed strategies
    for strat in clean + flawed:
        res = analyze_strategy_ast(strat.code)
        assert not res.has_critical_or_high, f"False positive on {strat.name}: {res.findings}"
        assert res.is_safe_for_sandbox

    # 100% (6/6) true positive AST detection on all 6 leaky strategies with expected rules
    for strat in leaky:
        res = analyze_strategy_ast(strat.code)
        assert res.has_critical_or_high, f"Missed leak on {strat.name}"
        detected_rules = {f["rule_id"] for f in res.findings}
        for exp_rule in strat.expected_ast_rules:
            assert exp_rule in detected_rules, f"{strat.name} missing {exp_rule}, got {detected_rules}"


def test_sandbox_security_gate_and_isolated_execution() -> None:
    eq_bundle = generate_equities_pit_sample(seed=42)
    single_ohlcv = eq_bundle.ohlcv[eq_bundle.ohlcv["asset_id"] == "EQ_ALPHA"].copy()
    single_uni = eq_bundle.universe[eq_bundle.universe["asset_id"] == "EQ_ALPHA"].copy()
    from quantcheck.data import load_dataset

    single_ds = load_dataset(single_ohlcv, single_uni, asset_class="equities", name="alpha_only")

    # Forbidden imports / builtins blocked before spawning
    for bad_code in [
        "import os\ndef generate_signals(df, params=None): return df['close'] * 0",
        "from subprocess import run\ndef generate_signals(df, params=None): return df['close'] * 0",
        "import requests\ndef generate_signals(df, params=None): return df['close'] * 0",
        "def generate_signals(df, params=None):\n    eval('1+1')\n    return df['close'] * 0",
        "def generate_signals(df, params=None):\n    open('secret.txt', 'w')\n    return df['close'] * 0",
    ]:
        with pytest.raises(SandboxSecurityError):
            load_and_execute_strategy(bad_code, single_ds)

    # Timeout enforcement
    infinite_code = """
def generate_signals(df, params=None):
    while True:
        pass
"""
    with pytest.raises(SandboxTimeoutError):
        load_and_execute_strategy(infinite_code, single_ds, timeout_s=1.5)

    # Valid strategy runs cleanly in isolated -I subprocess with scrubbed env
    os.environ["QUANTCHECK_DUMMY_SECRET"] = "must_not_leak"
    try:
        fixtures = {f.name: f for f in load_strategy_manifest()}
        w_sma = load_and_execute_strategy(
            fixtures["clean_sma_cross"].code,
            single_ds,
            params=fixtures["clean_sma_cross"].default_params,
            timeout_s=15.0,
        )
        assert isinstance(w_sma, pd.DataFrame)
        assert list(w_sma.columns) == ["EQ_ALPHA"]
        assert len(w_sma) == single_ds.n_bars
        assert w_sma["EQ_ALPHA"].isin([0.0, 1.0]).all()
    finally:
        os.environ.pop("QUANTCHECK_DUMMY_SECRET", None)


def test_dynamic_causal_prefix_invariance_on_clean_and_leaky() -> None:
    eq_bundle = generate_equities_pit_sample(seed=42)
    # Use a compact 2-asset subset for fast causal prefix testing across all 12 clean+leaky strategies
    sub_assets = {"EQ_ALPHA", "EQ_BETA"}
    sub_ohlcv = eq_bundle.ohlcv[eq_bundle.ohlcv["asset_id"].isin(sub_assets)].copy()
    sub_uni = eq_bundle.universe[eq_bundle.universe["asset_id"].isin(sub_assets)].copy()
    from quantcheck.data import load_dataset

    sub_ds = load_dataset(sub_ohlcv, sub_uni, asset_class="equities", name="two_asset_sub")

    fixtures = load_strategy_manifest()
    clean = [f for f in fixtures if f.group == "clean"]
    leaky = [f for f in fixtures if f.group == "leaky"]

    for strat in clean:
        res = run_causal_prefix_check(
            strategy=strat.code,
            dataset=sub_ds,
            params=strat.default_params,
            seed=42,
            use_sandbox=False,
        )
        assert res["passed"], f"Clean strategy {strat.name} failed causal prefix: {res['violations']}"
        assert res["max_prefix_diff"] <= 1e-10

    for strat in leaky:
        res = run_causal_prefix_check(
            strategy=strat.code,
            dataset=sub_ds,
            params=strat.default_params,
            seed=42,
            use_sandbox=False,
        )
        assert not res["passed"], f"Leaky strategy {strat.name} passed causal prefix check unexpectedly!"
        assert any(f["rule_id"] == "DYNAMIC_CAUSAL_PREFIX_VIOLATION" for f in res["findings"])
