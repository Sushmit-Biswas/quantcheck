"""Isolated subprocess sandbox runner for untrusted QuantCheck strategies."""

from __future__ import annotations

import builtins
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Literal

import numpy as np
import pandas as pd

from quantcheck.data.schemas import DatasetBundle
from quantcheck.engine.backtest import evaluate_strategy_weights
from quantcheck.redteam.ast_analyzer import analyze_strategy_ast

ALLOWED_MODULES: frozenset[str] = frozenset(
    {
        "__future__",
        "math",
        "statistics",
        "numpy",
        "pandas",
        "scipy",
        "sklearn",
        "typing",
        "dataclasses",
        "functools",
        "itertools",
        "collections",
        "datetime",
        "copy",
        "numbers",
    }
)


class SandboxSecurityError(PermissionError):
    """Raised when strategy code violates static AST or runtime sandbox security policy."""


class SandboxTimeoutError(TimeoutError):
    """Raised when strategy execution exceeds the configured wall-clock timeout."""


class SandboxExecutionError(RuntimeError):
    """Raised when strategy execution fails inside the sandbox."""


_WORKER_SCRIPT = r'''
import builtins
import inspect
import json
import os
import sys
from pathlib import Path

bootstrap = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
for p in reversed(bootstrap.get("sys_path", [])):
    if p and p not in sys.path:
        sys.path.insert(0, p)

if os.name == "posix":
    try:
        import resource
        mem_bytes = int(bootstrap.get("memory_limit_mb", 1024)) * 1024 * 1024
        soft, hard = resource.getrlimit(resource.RLIMIT_AS)
        if hard == resource.RLIM_INFINITY or mem_bytes <= hard:
            resource.setrlimit(resource.RLIMIT_AS, (mem_bytes, hard))
    except Exception:
        pass

import numpy as np
import pandas as pd

ALLOWED_ROOTS = set(bootstrap.get("allowed_modules", []))
FORBIDDEN_BUILTINS = {"eval", "exec", "compile", "open", "__import__"}

real_import = builtins.__import__

def safe_import(name, globals=None, locals=None, fromlist=(), level=0):
    root = name.split(".")[0]
    if level != 0 or root not in ALLOWED_ROOTS:
        raise ImportError(f"Module '{name}' is not allowed in QuantCheck sandbox.")
    return real_import(name, globals, locals, fromlist, level)

safe_builtins = {
    k: v for k, v in builtins.__dict__.items() if k not in FORBIDDEN_BUILTINS
}
safe_builtins["__import__"] = safe_import

code_str = Path(bootstrap["strategy_path"]).read_text(encoding="utf-8")
namespace = {"__builtins__": safe_builtins, "__name__": "__quantcheck_strategy__"}
compiled = compile(code_str, "<strategy>", "exec")
exec(compiled, namespace, namespace)

def resolve_callable(ns):
    if "generate_portfolio_weights" in ns and callable(ns["generate_portfolio_weights"]):
        return ns["generate_portfolio_weights"], True
    if "generate_signals" in ns and callable(ns["generate_signals"]):
        return ns["generate_signals"], False
    raise RuntimeError("Strategy must define generate_signals(df, params) or generate_portfolio_weights(panel, params).")

fn, is_portfolio = resolve_callable(namespace)

def accepts_params(callable_fn):
    try:
        sig = inspect.signature(callable_fn)
    except (TypeError, ValueError):
        return True
    plist = list(sig.parameters.values())
    if len(plist) >= 2:
        return True
    return any(p.kind == inspect.Parameter.VAR_POSITIONAL for p in plist)

def coerce_series(raw, index):
    if isinstance(raw, pd.DataFrame):
        if raw.empty:
            return pd.Series(0.0, index=index, dtype=np.float64)
        col = "weight" if "weight" in raw.columns else ("signal" if "signal" in raw.columns else raw.columns[0])
        ser = raw[col]
    elif isinstance(raw, pd.Series):
        ser = raw
    else:
        arr = np.asarray(raw, dtype=np.float64)
        if len(arr) != len(index):
            raise ValueError(f"Strategy returned array length {len(arr)}, expected {len(index)}.")
        ser = pd.Series(arr, index=index, dtype=np.float64)
    aligned = ser.reindex(index).astype(np.float64).fillna(0.0)
    vals = aligned.to_numpy(dtype=np.float64, copy=True)
    vals = np.where(np.isfinite(vals), vals, 0.0)
    vals = np.clip(vals, -1.0, 1.0)
    return pd.Series(vals, index=index, dtype=np.float64)

def evaluate_one(panel, timestamps, assets, pit_mask_df, params, survivor_only, delisted_set, weight_norm):
    elig_mask = pit_mask_df.copy()
    if survivor_only:
        for aid in delisted_set:
            if aid in elig_mask.columns:
                elig_mask[aid] = False
        work_panel = {aid: df for aid, df in panel.items() if aid not in delisted_set}
    else:
        work_panel = panel

    if is_portfolio:
        raw_df = fn(work_panel, params) if accepts_params(fn) else fn(work_panel)
        if not isinstance(raw_df, pd.DataFrame):
            raise TypeError("generate_portfolio_weights must return a pandas.DataFrame.")
        w_df = pd.DataFrame(0.0, index=timestamps, columns=assets, dtype=np.float64)
        for col in raw_df.columns:
            cstr = str(col)
            if cstr in w_df.columns:
                s = pd.to_numeric(raw_df[col], errors="coerce").reindex(timestamps).fillna(0.0)
                arr = s.to_numpy(dtype=np.float64)
                arr = np.where(np.isfinite(arr), arr, 0.0)
                w_df[cstr] = np.clip(arr, -1.0, 1.0)
        norm_mode = "none" if weight_norm == "auto" else weight_norm
    else:
        w_df = pd.DataFrame(0.0, index=timestamps, columns=assets, dtype=np.float64)
        for aid, df_a in work_panel.items():
            sig_raw = fn(df_a, params) if accepts_params(fn) else fn(df_a)
            sig_ser = coerce_series(sig_raw, pd.DatetimeIndex(df_a.index))
            w_df.loc[sig_ser.index, aid] = sig_ser.to_numpy(dtype=np.float64)
        norm_mode = "eligible_count" if weight_norm == "auto" else weight_norm

    w_df = w_df.where(elig_mask, 0.0)
    if norm_mode == "eligible_count" and len(assets) > 1:
        elig_counts = elig_mask.sum(axis=1).clip(lower=1).to_numpy(dtype=np.float64)[:, None]
        w_df = pd.DataFrame(
            w_df.to_numpy(dtype=np.float64) / elig_counts,
            index=timestamps,
            columns=assets,
            dtype=np.float64,
        )
    elif norm_mode == "gross_cap":
        gross = w_df.abs().sum(axis=1).to_numpy(dtype=np.float64)
        scale = np.where(gross > 1.0, gross, 1.0)[:, None]
        w_df = pd.DataFrame(
            w_df.to_numpy(dtype=np.float64) / scale,
            index=timestamps,
            columns=assets,
            dtype=np.float64,
        )
    return w_df

tasks = bootstrap["tasks"]
_panel_cache = {}
for task in tasks:
    cache_key = (task["ohlcv_path"], task["pit_path"])
    if cache_key in _panel_cache:
        panel, timestamps, assets, pit_df = _panel_cache[cache_key]
    else:
        raw_ohlcv = pd.read_parquet(task["ohlcv_path"])
        raw_ohlcv["timestamp"] = pd.to_datetime(raw_ohlcv["timestamp"], utc=True)
        pit_df = pd.read_parquet(task["pit_path"])
        pit_df.index = pd.to_datetime(pit_df.index, utc=True)
        timestamps = pd.DatetimeIndex(pit_df.index)
        assets = list(pit_df.columns)
        cols = ["symbol", "open", "high", "low", "close", "volume", "adv", "spread_bps", "maker_fee_bps", "taker_fee_bps"]
        panel = {}
        for aid, grp in raw_ohlcv.groupby("asset_id", sort=True):
            df_a = grp.set_index("timestamp")[cols].copy()
            df_a.index.name = "timestamp"
            panel[str(aid)] = df_a
        _panel_cache[cache_key] = (panel, timestamps, assets, pit_df)
    out_w = evaluate_one(
        panel=panel,
        timestamps=timestamps,
        assets=assets,
        pit_mask_df=pit_df,
        params=task.get("params"),
        survivor_only=bool(task.get("survivor_only", False)),
        delisted_set=set(task.get("delisted_assets", [])),
        weight_norm=task.get("weight_normalization", "auto"),
    )
    out_w.to_parquet(task["output_path"])
'''


def _build_scrubbed_env() -> dict[str, str]:
    """Create a minimal environment with zero DB URLs or secrets."""
    env: dict[str, str] = {
        "PYTHONNOUSERSITE": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
        # Bound native thread pools so virtual address space stays well within RLIMIT_AS.
        "OPENBLAS_NUM_THREADS": "1",
        "OMP_NUM_THREADS": "1",
        "MKL_NUM_THREADS": "1",
        "NUMEXPR_NUM_THREADS": "1",
        "VECLIB_MAXIMUM_THREADS": "1",
        "ARROW_NUM_THREADS": "1",
        "ARROW_IO_THREADS": "1",
    }
    if os.name == "nt":
        for key in ("SYSTEMROOT", "TEMP", "TMP", "PATH", "WINDIR"):
            val = os.environ.get(key)
            if val:
                env[key] = val
    else:
        env["PATH"] = os.environ.get("PATH", "/usr/bin:/bin")
        for key in ("TMPDIR", "HOME"):
            if key == "TMPDIR" and os.environ.get("TMPDIR"):
                env["TMPDIR"] = os.environ["TMPDIR"]
    return env


def _collect_sys_path() -> list[str]:
    """Collect backend root + site-packages entries for -I isolated Python."""
    backend_root = str(Path(__file__).resolve().parents[2])
    entries: list[str] = [backend_root]
    for p in sys.path:
        if p and p not in entries:
            entries.append(p)
    return entries


def _validate_ast_gate(code: str) -> None:
    res = analyze_strategy_ast(code)
    if res.syntax_error is not None:
        raise SandboxSecurityError(f"Strategy syntax error: {res.syntax_error}")
    if not res.is_safe_for_sandbox:
        unsafe = [
            f"{f['rule_id']} (line {f['line']}): {f['message']}"
            for f in res.findings
            if f["rule_id"] == "LEAKAGE_TARGET_OR_UNSAFE_SANDBOX"
        ]
        detail = "; ".join(unsafe) if unsafe else "Forbidden import or builtin call."
        raise SandboxSecurityError(f"Sandbox AST security gate rejected strategy: {detail}")


def compile_strategy_module(code: str) -> Any:
    """Compile AST-validated strategy code into a namespace wrapper (for trusted built-ins)."""
    _validate_ast_gate(code)
    real_import = builtins.__import__

    def _safe_import(
        name: str,
        globals: dict[str, Any] | None = None,
        locals: dict[str, Any] | None = None,
        fromlist: tuple[str, ...] = (),
        level: int = 0,
    ) -> Any:
        root = name.split(".")[0]
        if level != 0 or root not in ALLOWED_MODULES:
            raise ImportError(f"Module '{name}' is not allowed.")
        return real_import(name, globals, locals, fromlist, level)

    safe_builtins = {
        k: v for k, v in builtins.__dict__.items() if k not in {"eval", "exec", "compile", "open", "__import__"}
    }
    safe_builtins["__import__"] = _safe_import

    namespace: dict[str, Any] = {
        "__builtins__": safe_builtins,
        "__name__": "__quantcheck_trusted_strategy__",
    }
    compiled = compile(code, "<strategy>", "exec")
    exec(compiled, namespace, namespace)

    class _StrategyModuleProxy:
        pass

    proxy = _StrategyModuleProxy()
    if "generate_portfolio_weights" in namespace and callable(namespace["generate_portfolio_weights"]):
        proxy.generate_portfolio_weights = namespace["generate_portfolio_weights"]
    elif "generate_signals" in namespace and callable(namespace["generate_signals"]):
        proxy.generate_signals = namespace["generate_signals"]
    else:
        raise SandboxExecutionError(
            "Strategy must define generate_signals(df, params) or generate_portfolio_weights(panel, params)."
        )
    return proxy


def execute_batch_in_sandbox(
    code: str,
    tasks: list[dict[str, Any]],
    timeout_s: float = 10.0,
    memory_limit_mb: int = 1024,
) -> list[pd.DataFrame]:
    """Execute one or more dataset evaluations inside a single isolated -I subprocess.

    Each item in `tasks` must contain:
        - dataset: DatasetBundle
        - params: dict | None (optional)
        - survivor_only: bool (optional, default False)
        - weight_normalization: str (optional, default 'auto')
    """
    _validate_ast_gate(code)
    if not tasks:
        return []

    with tempfile.TemporaryDirectory(prefix="qc_sandbox_") as tmpdir:
        tmp_path = Path(tmpdir)
        strategy_path = tmp_path / "strategy.py"
        worker_path = tmp_path / "worker.py"
        bootstrap_path = tmp_path / "bootstrap.json"

        strategy_path.write_text(code, encoding="utf-8")
        worker_path.write_text(_WORKER_SCRIPT, encoding="utf-8")

        task_specs: list[dict[str, Any]] = []
        expected_shapes: list[tuple[pd.DatetimeIndex, list[str]]] = []
        written_datasets: dict[int, tuple[Path, Path]] = {}

        for idx, t in enumerate(tasks):
            ds: DatasetBundle = t["dataset"]
            ds_key = id(ds)
            if ds_key in written_datasets:
                ohlcv_p, pit_p = written_datasets[ds_key]
            else:
                ohlcv_p = tmp_path / f"ohlcv_{idx}.parquet"
                pit_p = tmp_path / f"pit_{idx}.parquet"
                ds.ohlcv.to_parquet(ohlcv_p, index=False)
                ds.pit_mask.to_parquet(pit_p)
                written_datasets[ds_key] = (ohlcv_p, pit_p)
            out_p = tmp_path / f"weights_{idx}.parquet"

            expected_shapes.append((ds.timestamps, list(ds.pit_mask.columns)))
            task_specs.append(
                {
                    "ohlcv_path": str(ohlcv_p),
                    "pit_path": str(pit_p),
                    "output_path": str(out_p),
                    "params": t.get("params"),
                    "survivor_only": bool(t.get("survivor_only", False)),
                    "delisted_assets": ds.delisted_assets(),
                    "weight_normalization": t.get("weight_normalization", "auto"),
                }
            )

        bootstrap = {
            "sys_path": _collect_sys_path(),
            "allowed_modules": sorted(ALLOWED_MODULES),
            "memory_limit_mb": int(memory_limit_mb),
            "strategy_path": str(strategy_path),
            "tasks": task_specs,
        }
        bootstrap_path.write_text(json.dumps(bootstrap), encoding="utf-8")

        try:
            proc = subprocess.run(
                [sys.executable, "-I", str(worker_path), str(bootstrap_path)],
                cwd=str(tmp_path),
                env=_build_scrubbed_env(),
                capture_output=True,
                text=True,
                timeout=float(timeout_s),
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise SandboxTimeoutError(
                f"Strategy execution exceeded sandbox timeout ({timeout_s:.1f}s)."
            ) from exc

        if proc.returncode != 0:
            err_msg = (proc.stderr or proc.stdout or "").strip()
            if "not allowed in QuantCheck sandbox" in err_msg:
                raise SandboxSecurityError(err_msg)
            raise SandboxExecutionError(
                f"Sandbox subprocess failed (exit {proc.returncode}): {err_msg}"
            )

        outputs: list[pd.DataFrame] = []
        for idx, (ts_idx, cols) in enumerate(expected_shapes):
            out_p = Path(task_specs[idx]["output_path"])
            if not out_p.exists():
                raise SandboxExecutionError("Sandbox worker did not produce output weights.")
            w_df = pd.read_parquet(out_p)
            w_df.index = pd.to_datetime(w_df.index, utc=True)
            w_df = w_df.reindex(index=ts_idx, columns=cols).fillna(0.0).astype(np.float64)
            arr = w_df.to_numpy(dtype=np.float64)
            if not np.isfinite(arr).all():
                arr = np.where(np.isfinite(arr), arr, 0.0)
                w_df = pd.DataFrame(arr, index=ts_idx, columns=cols, dtype=np.float64)
            outputs.append(w_df)
        return outputs


def load_and_execute_strategy(
    code: str,
    dataset: DatasetBundle,
    params: dict[str, Any] | None = None,
    timeout_s: float = 10.0,
    survivor_only: bool = False,
    weight_normalization: Literal["auto", "eligible_count", "gross_cap", "none"] = "auto",
    memory_limit_mb: int = 1024,
    use_sandbox: bool = True,
) -> pd.DataFrame:
    """Validate AST and execute strategy (in isolated -I subprocess by default) returning aligned weights."""
    if not use_sandbox:
        proxy = compile_strategy_module(code)
        return evaluate_strategy_weights(
            strategy_fn=proxy,
            dataset=dataset,
            params=params,
            survivor_only=survivor_only,
            weight_normalization=weight_normalization,
        )

    results = execute_batch_in_sandbox(
        code=code,
        tasks=[
            {
                "dataset": dataset,
                "params": params,
                "survivor_only": survivor_only,
                "weight_normalization": weight_normalization,
            }
        ],
        timeout_s=timeout_s,
        memory_limit_mb=memory_limit_mb,
    )
    return results[0]
