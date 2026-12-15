"""Static AST & intra-procedural def-use taint analyzer for QuantCheck strategies."""

from __future__ import annotations

import ast
from dataclasses import dataclass, field
from typing import Any

FORBIDDEN_IMPORTS: frozenset[str] = frozenset(
    {
        "os",
        "sys",
        "subprocess",
        "socket",
        "pathlib",
        "shutil",
        "requests",
        "urllib",
        "http",
        "ctypes",
        "importlib",
        "pickle",
    }
)

FORBIDDEN_BUILTINS: frozenset[str] = frozenset(
    {"eval", "exec", "compile", "open", "__import__"}
)

SKLEARN_TRANSFORMERS: frozenset[str] = frozenset(
    {
        "StandardScaler",
        "MinMaxScaler",
        "RobustScaler",
        "MaxAbsScaler",
        "SimpleImputer",
        "KNNImputer",
        "PCA",
        "QuantileTransformer",
        "OrdinalEncoder",
        "OneHotEncoder",
        "PowerTransformer",
    }
)

GLOBAL_REDUCTION_METHODS: frozenset[str] = frozenset(
    {"mean", "std", "var", "min", "max", "median", "quantile", "rank"}
)

NUMPY_REDUCTION_FUNCS: frozenset[str] = frozenset(
    {"mean", "std", "var", "min", "max", "median", "quantile", "nanmean", "nanstd"}
)

WINDOWED_BUILDERS: frozenset[str] = frozenset({"rolling", "expanding", "ewm"})

TARGET_VAR_NAMES: frozenset[str] = frozenset(
    {
        "target",
        "y",
        "label",
        "labels",
        "fwd_return",
        "fwd_ret",
        "forward_return",
        "y_train",
        "y_test",
        "y_tr",
        "y_val",
    }
)

FEATURE_OR_SIGNAL_NAMES: frozenset[str] = frozenset(
    {
        "x",
        "x_train",
        "x_test",
        "features",
        "feature",
        "feats",
        "signal",
        "signals",
        "sig",
        "weights",
        "weight",
        "w",
        "pos",
        "position",
        "positions",
        "out",
        "result",
        "ret",
    }
)

TRAIN_VAR_NAMES: frozenset[str] = frozenset(
    {
        "x_train",
        "x_tr",
        "df_train",
        "train_df",
        "train_x",
        "y_train",
        "y_tr",
        "train",
    }
)

CV_CALL_NAMES: frozenset[str] = frozenset(
    {"cross_val_score", "cross_validate", "GridSearchCV", "RandomizedSearchCV"}
)

CV_SPLITTER_NAMES: frozenset[str] = frozenset(
    {"TimeSeriesSplit", "PurgedKFold", "KFold", "StratifiedKFold", "GroupKFold"}
)

_SENTINEL = object()


@dataclass(frozen=True)
class TaintSource:
    """Provenance record for a tainted expression/variable."""

    rule_id: str
    severity: str
    line: int
    col: int
    snippet: str
    message: str
    remediation: str
    is_label_only_candidate: bool = False
    is_target_taint: bool = False


@dataclass
class ASTAnalysisResult:
    """Full static analysis result returned by analyze_strategy_ast."""

    findings: list[dict[str, Any]] = field(default_factory=list)
    is_safe_for_sandbox: bool = True
    has_critical_or_high: bool = False
    syntax_error: str | None = None


def _get_snippet(lines: list[str], line: int | None) -> str | None:
    if line is None or line < 1 or line > len(lines):
        return None
    return lines[line - 1].strip()


def _is_target_name(name: str) -> bool:
    low = name.lower()
    if low in TARGET_VAR_NAMES:
        return True
    if low.startswith(("y_", "label_", "fwd_ret")):
        return True
    if low.endswith(("_target", "_label", "_fwd_ret", "_fwd_return")):
        return True
    return False


def _is_feature_or_signal_name(name: str) -> bool:
    low = name.lower()
    if low in FEATURE_OR_SIGNAL_NAMES:
        return True
    if low.startswith(("feat", "sig", "weight", "pos", "x_")):
        return True
    return False


def _is_train_name(name: str) -> bool:
    low = name.lower()
    return low in TRAIN_VAR_NAMES or "train" in low or low.endswith("_tr")


def _extract_subscript_key(node: ast.Subscript) -> str | None:
    """Return canonical symbol key for `df['col']` or simple `name`."""
    if isinstance(node.value, ast.Name):
        base = node.value.id
        sl = node.slice
        if isinstance(sl, ast.Constant) and isinstance(sl.value, str):
            return f"{base}[{sl.value!r}]"
    return None


def _extract_subscript_col_name(node: ast.Subscript) -> str | None:
    sl = node.slice
    if isinstance(sl, ast.Constant) and isinstance(sl.value, str):
        return sl.value
    return None


def _eval_const(node: ast.AST, const_env: dict[str, Any]) -> Any:
    """Evaluate simple intra-procedural constant expressions, or return _SENTINEL."""
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.Name):
        return const_env.get(node.id, _SENTINEL)
    if isinstance(node, ast.UnaryOp):
        val = _eval_const(node.operand, const_env)
        if val is _SENTINEL:
            return _SENTINEL
        if isinstance(node.op, ast.USub) and isinstance(val, (int, float)) and not isinstance(val, bool):
            return -val
        if isinstance(node.op, ast.UAdd) and isinstance(val, (int, float)) and not isinstance(val, bool):
            return +val
        if isinstance(node.op, ast.Not):
            return not bool(val)
        return _SENTINEL
    if isinstance(node, ast.BinOp):
        left = _eval_const(node.left, const_env)
        right = _eval_const(node.right, const_env)
        if left is _SENTINEL or right is _SENTINEL:
            return _SENTINEL
        if not (isinstance(left, (int, float)) and isinstance(right, (int, float))):
            if isinstance(node.op, ast.Add) and isinstance(left, str) and isinstance(right, str):
                return left + right
            return _SENTINEL
        if isinstance(left, bool) or isinstance(right, bool):
            return _SENTINEL
        try:
            if isinstance(node.op, ast.Add):
                return left + right
            if isinstance(node.op, ast.Sub):
                return left - right
            if isinstance(node.op, ast.Mult):
                return left * right
            if isinstance(node.op, ast.Div) and right != 0:
                return left / right
            if isinstance(node.op, ast.FloorDiv) and right != 0:
                return left // right
        except Exception:
            return _SENTINEL
    return _SENTINEL


def _contains_var(node: ast.AST, var_names: set[str]) -> bool:
    for sub in ast.walk(node):
        if isinstance(sub, ast.Name) and sub.id in var_names:
            return True
    return False


def _eval_index_offset(
    node: ast.AST,
    loop_vars: set[str],
    const_env: dict[str, Any],
) -> tuple[bool, int | float | None]:
    """Check if `node` is `loop_var + offset` (or `loop_var - offset` or `loop_var`).

    Returns (references_loop_var, constant_offset_if_known).
    """
    if isinstance(node, ast.Name) and node.id in loop_vars:
        return True, 0
    if isinstance(node, ast.BinOp):
        if isinstance(node.op, ast.Add):
            l_ref, l_off = _eval_index_offset(node.left, loop_vars, const_env)
            r_val = _eval_const(node.right, const_env)
            if l_ref and l_off is not None and isinstance(r_val, (int, float)) and not isinstance(r_val, bool):
                return True, l_off + r_val
            r_ref, r_off = _eval_index_offset(node.right, loop_vars, const_env)
            l_val = _eval_const(node.left, const_env)
            if r_ref and r_off is not None and isinstance(l_val, (int, float)) and not isinstance(l_val, bool):
                return True, r_off + l_val
            if l_ref or r_ref:
                return True, None
        elif isinstance(node.op, ast.Sub):
            l_ref, l_off = _eval_index_offset(node.left, loop_vars, const_env)
            r_val = _eval_const(node.right, const_env)
            if l_ref and l_off is not None and isinstance(r_val, (int, float)) and not isinstance(r_val, bool):
                return True, l_off - r_val
            if l_ref:
                return True, None
    if _contains_var(node, loop_vars):
        return True, None
    return False, None


class _StrategyASTVisitor(ast.NodeVisitor):
    """Intra-procedural AST + def-use taint analyzer."""

    def __init__(self, source: str) -> None:
        self.lines = source.splitlines()
        self.findings: list[dict[str, Any]] = []
        self._seen_finding_keys: set[tuple[str, int, int]] = set()
        self.unsafe_sandbox = False

        # Module-level environments
        self.module_aliases: dict[str, str] = {}
        self.const_env: dict[str, Any] = {}
        self.taint_env: dict[str, list[TaintSource]] = {}
        self.windowed_vars: set[str] = set()
        self.causal_slice_vars: set[str] = set()
        self.transformer_vars: set[str] = set()
        self.pipeline_vars: set[str] = set()
        self.train_slice_vars: set[str] = set()
        self.resample_left_vars: set[str] = set()

        self.loop_vars_stack: list[set[str]] = []
        self.in_cv_loop_depth: int = 0
        self.split_seen: bool = False

        # Deferred negative-shift / target taint tracking per function
        self._neg_shift_sources: list[TaintSource] = []
        self._neg_shift_flows_to_non_target: set[tuple[int, int]] = set()
        self._neg_shift_flows_to_target: set[tuple[int, int]] = set()

    def _add_finding(
        self,
        rule_id: str,
        severity: str,
        line: int,
        col: int,
        message: str,
        remediation: str,
    ) -> None:
        key = (rule_id, int(line), int(col))
        if key in self._seen_finding_keys:
            return
        self._seen_finding_keys.add(key)
        self.findings.append(
            {
                "category": "AST",
                "rule_id": rule_id,
                "severity": severity,
                "line": int(line),
                "col": int(col),
                "snippet": _get_snippet(self.lines, line),
                "message": message,
                "remediation": remediation,
            }
        )

    def _active_loop_vars(self) -> set[str]:
        out: set[str] = set()
        for s in self.loop_vars_stack:
            out.update(s)
        return out

    def _is_train_slice_expr(self, node: ast.AST) -> bool:
        if isinstance(node, ast.Name):
            return node.id in self.train_slice_vars or _is_train_name(node.id)
        if isinstance(node, ast.Subscript):
            # e.g. X.iloc[:split] or df[:split] or df[col].iloc[:split]
            sl = node.slice
            if isinstance(sl, ast.Tuple) and sl.elts:
                sl = sl.elts[0]
            if isinstance(sl, ast.Slice) and sl.lower is None and sl.upper is not None:
                return True
            if isinstance(node.value, ast.Attribute) and node.value.attr in {"iloc", "loc"}:
                if self._is_train_slice_expr(node.value.value):
                    return True
                if isinstance(sl, ast.Slice) and sl.lower is None and sl.upper is not None:
                    return True
            return self._is_train_slice_expr(node.value)
        if isinstance(node, ast.Attribute):
            return self._is_train_slice_expr(node.value)
        return False

    def _is_causal_window_expr(self, node: ast.AST) -> bool:
        """Return True if node is `.rolling(...)`, `.expanding(...)`, `.ewm(...)`, or var holding one."""
        if isinstance(node, ast.Name):
            return node.id in self.windowed_vars
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            if node.func.attr in WINDOWED_BUILDERS:
                return True
            return self._is_causal_window_expr(node.func.value)
        if isinstance(node, ast.Subscript):
            return self._is_causal_window_expr(node.value)
        if isinstance(node, ast.Attribute):
            return self._is_causal_window_expr(node.value)
        return False

    def _is_causal_loop_slice_expr(self, node: ast.AST) -> bool:
        """Return True if node is a causal slice `[...:i+1]` or `[...:i]` inside a bar loop, or var holding one."""
        if isinstance(node, ast.Name) and node.id in self.causal_slice_vars:
            return True
        loop_vars = self._active_loop_vars()
        if not loop_vars or not isinstance(node, ast.Subscript):
            return False
        sl = node.slice
        if isinstance(sl, ast.Tuple) and sl.elts:
            sl = sl.elts[0]
        if isinstance(sl, ast.Slice) and sl.upper is not None:
            refs, off = _eval_index_offset(sl.upper, loop_vars, self.const_env)
            if refs and off is not None and off <= 1:
                return True
        return False

    def _get_kwarg(self, call: ast.Call, name: str) -> ast.AST | None:
        for kw in call.keywords:
            if kw.arg == name:
                return kw.value
        return None

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            top = alias.name.split(".")[0]
            local_name = alias.asname or top
            self.module_aliases[local_name] = alias.name
            if top in FORBIDDEN_IMPORTS:
                self.unsafe_sandbox = True
                self._add_finding(
                    rule_id="LEAKAGE_TARGET_OR_UNSAFE_SANDBOX",
                    severity="CRITICAL",
                    line=node.lineno,
                    col=node.col_offset,
                    message=f"Forbidden module import '{alias.name}' blocked by sandbox policy.",
                    remediation="Remove system/network/IO imports; use numpy, pandas, scipy, or sklearn.",
                )

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        if node.module:
            top = node.module.split(".")[0]
            if top in FORBIDDEN_IMPORTS:
                self.unsafe_sandbox = True
                self._add_finding(
                    rule_id="LEAKAGE_TARGET_OR_UNSAFE_SANDBOX",
                    severity="CRITICAL",
                    line=node.lineno,
                    col=node.col_offset,
                    message=f"Forbidden import from '{node.module}' blocked by sandbox policy.",
                    remediation="Remove system/network/IO imports; use numpy, pandas, scipy, or sklearn.",
                )
            for alias in node.names:
                local_name = alias.asname or alias.name
                self.module_aliases[local_name] = f"{node.module}.{alias.name}"

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        # Save outer scopes (module-level) and run intra-procedural scope
        saved_const = dict(self.const_env)
        saved_taint = {k: list(v) for k, v in self.taint_env.items()}
        saved_win = set(self.windowed_vars)
        saved_cslice = set(self.causal_slice_vars)
        saved_trans = set(self.transformer_vars)
        saved_pipe = set(self.pipeline_vars)
        saved_train = set(self.train_slice_vars)
        saved_resamp = set(self.resample_left_vars)
        saved_split = self.split_seen
        saved_neg_src = list(self._neg_shift_sources)
        saved_non_tgt = set(self._neg_shift_flows_to_non_target)
        saved_tgt = set(self._neg_shift_flows_to_target)

        self._neg_shift_sources = []
        self._neg_shift_flows_to_non_target = set()
        self._neg_shift_flows_to_target = set()

        for stmt in node.body:
            self.visit(stmt)

        # Finalize deferred negative shifts for this function
        for src in self._neg_shift_sources:
            src_key = (src.line, src.col)
            if src_key in self._neg_shift_flows_to_non_target or src_key not in self._neg_shift_flows_to_target:
                self._add_finding(
                    rule_id="LOOKAHEAD_NEGATIVE_SHIFT",
                    severity="CRITICAL",
                    line=src.line,
                    col=src.col,
                    message=src.message,
                    remediation=src.remediation,
                )
            else:
                self._add_finding(
                    rule_id="LABEL_ONLY_FUTURE_SHIFT",
                    severity="INFO",
                    line=src.line,
                    col=src.col,
                    message=(
                        "Negative shift detected exclusively in target/label construction; "
                        "verify this label is never passed into features or signals."
                    ),
                    remediation="Keep supervised labels isolated from feature matrices and prediction outputs.",
                )

        # Restore outer scope
        self.const_env = saved_const
        self.taint_env = saved_taint
        self.windowed_vars = saved_win
        self.causal_slice_vars = saved_cslice
        self.transformer_vars = saved_trans
        self.pipeline_vars = saved_pipe
        self.train_slice_vars = saved_train
        self.resample_left_vars = saved_resamp
        self.split_seen = saved_split
        self._neg_shift_sources = saved_neg_src
        self._neg_shift_flows_to_non_target = saved_non_tgt
        self._neg_shift_flows_to_target = saved_tgt

    visit_AsyncFunctionDef = visit_FunctionDef

    def _collect_expr_taints(self, node: ast.AST) -> list[TaintSource]:
        """Analyze expression node, record direct violations, and return propagated taints."""
        taints: list[TaintSource] = []

        if isinstance(node, ast.Name):
            taints.extend(self.taint_env.get(node.id, []))
            if _is_target_name(node.id):
                taints.append(
                    TaintSource(
                        rule_id="LEAKAGE_TARGET_OR_UNSAFE_SANDBOX",
                        severity="CRITICAL",
                        line=node.lineno,
                        col=node.col_offset,
                        snippet="",
                        message=f"Target variable '{node.id}' referenced in expression.",
                        remediation="Do not pass target/label variables into features or signals.",
                        is_target_taint=True,
                    )
                )
            return taints

        if isinstance(node, ast.Subscript):
            key = _extract_subscript_key(node)
            if key and key in self.taint_env:
                taints.extend(self.taint_env[key])
            col_name = _extract_subscript_col_name(node)
            if col_name and _is_target_name(col_name):
                taints.append(
                    TaintSource(
                        rule_id="LEAKAGE_TARGET_OR_UNSAFE_SANDBOX",
                        severity="CRITICAL",
                        line=node.lineno,
                        col=node.col_offset,
                        snippet="",
                        message=f"Target column '{col_name}' referenced in expression.",
                        remediation="Exclude forward target columns from feature matrices and signals.",
                        is_target_taint=True,
                    )
                )
            taints.extend(self._collect_expr_taints(node.value))
            taints.extend(self._collect_expr_taints(node.slice))
            self._check_future_subscript(node)
            return taints

        if isinstance(node, ast.Call):
            return self._analyze_call(node)

        for child in ast.iter_child_nodes(node):
            taints.extend(self._collect_expr_taints(child))
        return taints

    def _check_future_subscript(self, node: ast.Subscript) -> None:
        loop_vars = self._active_loop_vars()
        if not loop_vars:
            return

        # Identify iloc/loc/iat/at or array[idx]
        target_expr = node.value
        is_indexer = isinstance(target_expr, ast.Attribute) and target_expr.attr in {
            "iloc",
            "loc",
            "iat",
            "at",
        }
        sl = node.slice
        # Do not flag string column selection df["close"]
        if not is_indexer and isinstance(sl, ast.Constant) and isinstance(sl.value, str):
            return

        # Extract row index part if Tuple (e.g. df.iloc[i + 1, 0])
        row_slice = sl.elts[0] if isinstance(sl, ast.Tuple) and sl.elts else sl

        # 1. Negative index like iloc[-1] or arr[-1] inside a bar loop
        neg_val = _eval_const(row_slice, self.const_env)
        if isinstance(neg_val, (int, float)) and not isinstance(neg_val, bool) and neg_val < 0:
            self._add_finding(
                rule_id="LOOKAHEAD_FUTURE_INDEX",
                severity="CRITICAL",
                line=node.lineno,
                col=node.col_offset,
                message=f"Negative index [{neg_val}] inside bar loop accesses end-of-series future bar.",
                remediation="Use causal loop index [i] or backward offset [i - k] with k >= 0.",
            )
            return

        # 2. Slice inside loop: iloc[i:], loc[t+...:], or iloc[a : i + k] where k > 1
        if isinstance(row_slice, ast.Slice):
            if row_slice.lower is not None and row_slice.upper is None:
                if _contains_var(row_slice.lower, loop_vars):
                    self._add_finding(
                        rule_id="LOOKAHEAD_FUTURE_INDEX",
                        severity="CRITICAL",
                        line=node.lineno,
                        col=node.col_offset,
                        message="Unbounded future slice [i:] inside bar loop leaks future bars.",
                        remediation="Bound slice upper endpoint causally at [:i + 1].",
                    )
                    return
            if row_slice.upper is not None:
                refs, off = _eval_index_offset(row_slice.upper, loop_vars, self.const_env)
                if refs and (off is None or off > 1):
                    self._add_finding(
                        rule_id="LOOKAHEAD_FUTURE_INDEX",
                        severity="CRITICAL",
                        line=node.lineno,
                        col=node.col_offset,
                        message="Slice upper bound exceeds current bar index i + 1 inside bar loop.",
                        remediation="Use causal slice upper bound <= i + 1 (e.g., iloc[max(0, i-w):i+1]).",
                    )
                    return
            return

        # 3. Direct future index: i + k where k > 0
        refs, off = _eval_index_offset(row_slice, loop_vars, self.const_env)
        if refs and off is not None and off > 0:
            self._add_finding(
                rule_id="LOOKAHEAD_FUTURE_INDEX",
                severity="CRITICAL",
                line=node.lineno,
                col=node.col_offset,
                message=f"Future bar subscript [idx + {off}] inside bar loop introduces lookahead.",
                remediation="Reference only current bar [idx] or past bars [idx - k] with k >= 0.",
            )

    def _analyze_call(self, node: ast.Call) -> list[TaintSource]:
        taints: list[TaintSource] = []

        # Special handling for supervised `.fit(X, y)` / `cross_val_score(est, X, y)` so target `y`
        # passed into estimator fitting is not flagged as leaking out of `.fit()`/`.score()`.
        is_estimator_fit = (
            isinstance(node.func, ast.Attribute)
            and node.func.attr in {"fit", "partial_fit", "score"}
        )
        is_cv_eval = isinstance(node.func, ast.Name) and node.func.id in CV_CALL_NAMES

        # Collect taints from receiver and arguments
        for idx, arg in enumerate(node.args):
            if is_estimator_fit and idx >= 1:
                continue
            if is_cv_eval and idx >= 2:
                continue
            taints.extend(self._collect_expr_taints(arg))
        for kw in node.keywords:
            if (is_estimator_fit or is_cv_eval) and kw.arg == "y":
                continue
            taints.extend(self._collect_expr_taints(kw.value))
        if isinstance(node.func, ast.Attribute):
            taints.extend(self._collect_expr_taints(node.func.value))

        # 1. Forbidden builtin calls
        if isinstance(node.func, ast.Name):
            fname = node.func.id
            if fname in FORBIDDEN_BUILTINS:
                self.unsafe_sandbox = True
                self._add_finding(
                    rule_id="LEAKAGE_TARGET_OR_UNSAFE_SANDBOX",
                    severity="CRITICAL",
                    line=node.lineno,
                    col=node.col_offset,
                    message=f"Forbidden builtin call '{fname}()' blocked by sandbox policy.",
                    remediation="Remove dynamic code execution or filesystem I/O calls.",
                )
            if fname == "train_test_split":
                self.split_seen = True
                return []
            if fname in CV_CALL_NAMES:
                # Cross-validation functions accept (estimator, X, y); y is legitimate target input.
                # Only propagate non-target taints (e.g. if X itself was tainted with target/global stats).
                x_taints: list[TaintSource] = []
                if len(node.args) >= 2:
                    x_taints.extend(self._collect_expr_taints(node.args[1]))
                return [ts for ts in x_taints if not ts.is_target_taint or (
                    isinstance(node.args[1], ast.Name) and node.args[1].id in self.taint_env
                )]

            # np.mean / np.std / stats.zscore style via direct imported name
            resolved = self.module_aliases.get(fname, fname)
            base_fn = resolved.split(".")[-1]
            if base_fn in {"zscore"} or (resolved.startswith("numpy.") and base_fn in NUMPY_REDUCTION_FUNCS):
                self._check_numpy_or_scipy_reduction(node, base_fn, taints)
            return taints

        if not isinstance(node.func, ast.Attribute):
            return taints

        attr = node.func.attr
        recv = node.func.value

        # Forbidden builtins via builtins.eval etc.
        if isinstance(recv, ast.Name) and recv.id == "builtins" and attr in FORBIDDEN_BUILTINS:
            self.unsafe_sandbox = True
            self._add_finding(
                rule_id="LEAKAGE_TARGET_OR_UNSAFE_SANDBOX",
                severity="CRITICAL",
                line=node.lineno,
                col=node.col_offset,
                message=f"Forbidden call 'builtins.{attr}()' blocked by sandbox policy.",
                remediation="Remove dynamic code execution or filesystem I/O calls.",
            )

        # 2. LOOKAHEAD_NEGATIVE_SHIFT: .shift(periods)
        if attr == "shift":
            arg_node = node.args[0] if node.args else self._get_kwarg(node, "periods")
            if arg_node is not None:
                val = _eval_const(arg_node, self.const_env)
                if isinstance(val, (int, float)) and not isinstance(val, bool) and val < 0:
                    src = TaintSource(
                        rule_id="LOOKAHEAD_NEGATIVE_SHIFT",
                        severity="CRITICAL",
                        line=node.lineno,
                        col=node.col_offset,
                        snippet="",
                        message=f"Negative .shift({val}) pulls future bars into current bar t.",
                        remediation="Use causal lag .shift(k) with k >= 0 (or restrict negative shift strictly to target y).",
                        is_label_only_candidate=True,
                    )
                    self._neg_shift_sources.append(src)
                    taints.append(src)
            return taints

        # 3. LOOKAHEAD_CENTERED_OR_BFILL
        if attr == "rolling":
            center_node = self._get_kwarg(node, "center")
            if center_node is None and len(node.args) >= 4:
                center_node = node.args[3]
            if center_node is not None:
                cval = _eval_const(center_node, self.const_env)
                if cval is True:
                    self._add_finding(
                        rule_id="LOOKAHEAD_CENTERED_OR_BFILL",
                        severity="HIGH",
                        line=node.lineno,
                        col=node.col_offset,
                        message=".rolling(..., center=True) uses future observations [t+1..t+k].",
                        remediation="Remove center=True (use trailing .rolling(w) or .ewm(...)).",
                    )
                    taints.append(
                        TaintSource(
                            rule_id="LOOKAHEAD_CENTERED_OR_BFILL",
                            severity="HIGH",
                            line=node.lineno,
                            col=node.col_offset,
                            snippet="",
                            message="Centered rolling window taint.",
                            remediation="Use causal trailing rolling window.",
                        )
                    )
            return taints

        if attr in {"bfill", "backfill"}:
            self._add_finding(
                rule_id="LOOKAHEAD_CENTERED_OR_BFILL",
                severity="HIGH",
                line=node.lineno,
                col=node.col_offset,
                message=f".{attr}() propagates future non-null values backward in time.",
                remediation="Use causal forward-fill .ffill() instead of backward fill.",
            )
            taints.append(
                TaintSource(
                    rule_id="LOOKAHEAD_CENTERED_OR_BFILL",
                    severity="HIGH",
                    line=node.lineno,
                    col=node.col_offset,
                    snippet="",
                    message="Backward fill taint.",
                    remediation="Use .ffill().",
                )
            )
            return taints

        if attr == "fillna":
            method_node = self._get_kwarg(node, "method")
            if method_node is not None:
                mval = _eval_const(method_node, self.const_env)
                if isinstance(mval, str) and mval.lower() in {"bfill", "backfill"}:
                    self._add_finding(
                        rule_id="LOOKAHEAD_CENTERED_OR_BFILL",
                        severity="HIGH",
                        line=node.lineno,
                        col=node.col_offset,
                        message=f".fillna(method={mval!r}) leaks future values backward.",
                        remediation="Use .ffill() or constant causal fillna(0.0).",
                    )
                    taints.append(
                        TaintSource(
                            rule_id="LOOKAHEAD_CENTERED_OR_BFILL",
                            severity="HIGH",
                            line=node.lineno,
                            col=node.col_offset,
                            snippet="",
                            message="Backward fillna taint.",
                            remediation="Use .ffill().",
                        )
                    )
            return taints

        if attr == "resample":
            label_node = self._get_kwarg(node, "label")
            if label_node is not None and _eval_const(label_node, self.const_env) == "left":
                taints.append(
                    TaintSource(
                        rule_id="LOOKAHEAD_CENTERED_OR_BFILL",
                        severity="HIGH",
                        line=node.lineno,
                        col=node.col_offset,
                        snippet="",
                        message="Left-labeled .resample(..., label='left') aligns future period aggregate to period start.",
                        remediation="Use label='right', closed='right' and shift(1) before merging onto finer bars.",
                    )
                )
            return taints

        if attr in {"reindex", "merge", "merge_asof", "join"}:
            # Flag if a left-labeled resampled series is merged/reindexed onto finer bars
            recv_taints = self.taint_env.get(recv.id, []) if isinstance(recv, ast.Name) else []
            all_check = taints + recv_taints
            for ts in all_check:
                if "resample" in ts.message.lower():
                    self._add_finding(
                        rule_id="LOOKAHEAD_CENTERED_OR_BFILL",
                        severity="HIGH",
                        line=node.lineno,
                        col=node.col_offset,
                        message=ts.message,
                        remediation=ts.remediation,
                    )

        # 4. LEAKAGE_PRESPLIT_FIT: sklearn .fit / .fit_transform
        if attr in {"fit", "fit_transform"}:
            is_transformer = False
            if isinstance(recv, ast.Name) and (
                recv.id in self.transformer_vars or recv.id in self.pipeline_vars
            ):
                is_transformer = True
            elif isinstance(recv, ast.Call):
                if isinstance(recv.func, ast.Name) and recv.func.id in (
                    SKLEARN_TRANSFORMERS | {"Pipeline"}
                ):
                    is_transformer = True
                elif isinstance(recv.func, ast.Attribute) and recv.func.attr in (
                    SKLEARN_TRANSFORMERS | {"Pipeline"}
                ):
                    is_transformer = True

            if is_transformer:
                first_arg = node.args[0] if node.args else self._get_kwarg(node, "X")
                is_train_arg = first_arg is not None and self._is_train_slice_expr(first_arg)
                if not is_train_arg and self.in_cv_loop_depth == 0:
                    self._add_finding(
                        rule_id="LEAKAGE_PRESPLIT_FIT",
                        severity="CRITICAL",
                        line=node.lineno,
                        col=node.col_offset,
                        message=(
                            f".{attr}() fitted on unsplit/full dataset leaks future distribution "
                            "statistics into earlier observations."
                        ),
                        remediation=(
                            "Fit scalers/imputers strictly on X_train after train_test_split "
                            "or inside a walk-forward/PurgedKFold loop."
                        ),
                    )
                elif not is_train_arg and self.in_cv_loop_depth > 0:
                    # Inside a loop, only allow if argument is clearly a fold train slice
                    # (e.g., X.iloc[train_idx] or X_tr). If it's literally full `X` or `df`, flag!
                    if isinstance(first_arg, ast.Name) and not _is_train_name(first_arg.id) and first_arg.id not in self.train_slice_vars:
                        self._add_finding(
                            rule_id="LEAKAGE_PRESPLIT_FIT",
                            severity="CRITICAL",
                            line=node.lineno,
                            col=node.col_offset,
                            message=(
                                f".{attr}({first_arg.id}) called on full matrix inside loop instead of fold training slice."
                            ),
                            remediation="Slice X_train = X.iloc[train_idx] before calling fit/fit_transform.",
                        )
            return taints

        # 5. LEAKAGE_GLOBAL_STATS: numpy/scipy module calls vs DataFrame/Series reductions
        if isinstance(recv, ast.Name):
            resolved_mod = self.module_aliases.get(recv.id, recv.id)
            if resolved_mod in {"numpy", "np"} and attr in NUMPY_REDUCTION_FUNCS:
                self._check_numpy_or_scipy_reduction(node, attr, taints)
                return taints
            if resolved_mod in {"scipy.stats", "stats"} and attr == "zscore":
                self._check_numpy_or_scipy_reduction(node, attr, taints)
                return taints
        elif isinstance(recv, ast.Attribute) and recv.attr == "stats" and attr == "zscore":
            self._check_numpy_or_scipy_reduction(node, attr, taints)
            return taints

        if attr in GLOBAL_REDUCTION_METHODS:
            # Exempt causal rolling/expanding/ewm chains
            if self._is_causal_window_expr(recv):
                return taints
            # Exempt cross-sectional axis=1 at same bar t
            axis_node = self._get_kwarg(node, "axis")
            if axis_node is not None and _eval_const(axis_node, self.const_env) == 1:
                return taints
            # Exempt explicit training-split slices
            if self._is_train_slice_expr(recv):
                return taints
            # Exempt causal loop slices like df["close"].iloc[:i+1].mean()
            if self._is_causal_loop_slice_expr(recv):
                return taints
            # Exempt scalar/small non-series receivers when clearly an integer/list literal
            if isinstance(recv, (ast.List, ast.Tuple, ast.Set)):
                return taints

            taints.append(
                TaintSource(
                    rule_id="LEAKAGE_GLOBAL_STATS",
                    severity="HIGH",
                    line=node.lineno,
                    col=node.col_offset,
                    snippet="",
                    message=(
                        f"Full-series reduction .{attr}() computes global sample statistics across "
                        "future bars."
                    ),
                    remediation=(
                        "Use causal .rolling(w) / .expanding() / .ewm(), cross-sectional axis=1, "
                        "or compute strictly on training split."
                    ),
                )
            )
            return taints

        return taints

    def _check_numpy_or_scipy_reduction(
        self,
        node: ast.Call,
        func_name: str,
        taints: list[TaintSource],
    ) -> None:
        axis_node = self._get_kwarg(node, "axis")
        if axis_node is not None and _eval_const(axis_node, self.const_env) == 1:
            return
        if node.args:
            first_arg = node.args[0]
            if self._is_train_slice_expr(first_arg) or self._is_causal_loop_slice_expr(first_arg):
                return
            if isinstance(first_arg, (ast.List, ast.Tuple)):
                return
        taints.append(
            TaintSource(
                rule_id="LEAKAGE_GLOBAL_STATS",
                severity="HIGH",
                line=node.lineno,
                col=node.col_offset,
                snippet="",
                message=(
                    f"Global full-series statistic '{func_name}()' uses future observations "
                    "across the sample."
                ),
                remediation=(
                    "Use causal expanding/rolling statistics or compute strictly inside training fold."
                ),
            )
        )

    def _record_sink_taints(self, target_name: str | None, taints: list[TaintSource], line: int, col: int, is_return: bool = False) -> None:
        if not taints:
            return

        is_tgt_sink = (target_name is not None and _is_target_name(target_name)) and not is_return
        is_feat_or_sig_sink = is_return or (
            target_name is not None and _is_feature_or_signal_name(target_name)
        )

        for ts in taints:
            if ts.rule_id == "LOOKAHEAD_NEGATIVE_SHIFT":
                key = (ts.line, ts.col)
                if is_tgt_sink:
                    self._neg_shift_flows_to_target.add(key)
                else:
                    # Non-target variable, feature, signal, or return statement
                    if is_feat_or_sig_sink or target_name is None:
                        self._neg_shift_flows_to_non_target.add(key)
                continue

            if ts.is_target_taint:
                if is_feat_or_sig_sink:
                    self._add_finding(
                        rule_id="LEAKAGE_TARGET_OR_UNSAFE_SANDBOX",
                        severity="CRITICAL",
                        line=line,
                        col=col,
                        message=(
                            f"Target/label variable leaks into "
                            f"{'return value' if is_return else repr(target_name)}."
                        ),
                        remediation="Ensure target/label columns never enter feature matrices or signal outputs.",
                    )
                continue

            if ts.rule_id == "LEAKAGE_GLOBAL_STATS":
                # Emit when global stat flows to return or feature/signal/weight variable
                if is_feat_or_sig_sink or target_name is None:
                    self._add_finding(
                        rule_id="LEAKAGE_GLOBAL_STATS",
                        severity="HIGH",
                        line=ts.line,
                        col=ts.col,
                        message=ts.message,
                        remediation=ts.remediation,
                    )

    def _assign_target(self, target: ast.AST, rhs: ast.AST, line: int, col: int) -> None:
        taints = self._collect_expr_taints(rhs)

        # Constant propagation
        cval = _eval_const(rhs, self.const_env)

        # Track windowed builders, transformers, train slices
        is_window_builder = self._is_causal_window_expr(rhs)
        is_causal_slice = self._is_causal_loop_slice_expr(rhs)
        is_train_slice = self._is_train_slice_expr(rhs)
        is_transformer_ctor = False
        is_pipeline_ctor = False
        if isinstance(rhs, ast.Call):
            cname = (
                rhs.func.id
                if isinstance(rhs.func, ast.Name)
                else (rhs.func.attr if isinstance(rhs.func, ast.Attribute) else None)
            )
            if cname in SKLEARN_TRANSFORMERS:
                is_transformer_ctor = True
            elif cname == "Pipeline":
                is_pipeline_ctor = True

        # Handle tuple unpacking (e.g. X_train, X_test, y_train, y_test = train_test_split(...))
        if isinstance(target, (ast.Tuple, ast.List)):
            for elt in target.elts:
                if isinstance(elt, ast.Name):
                    if _is_train_name(elt.id) or self.split_seen:
                        if _is_train_name(elt.id):
                            self.train_slice_vars.add(elt.id)
                    if taints:
                        self.taint_env[elt.id] = list(taints)
                        self._record_sink_taints(elt.id, taints, line, col)
            return

        if isinstance(target, ast.Name):
            vname = target.id
            if cval is not _SENTINEL:
                self.const_env[vname] = cval
            else:
                self.const_env.pop(vname, None)

            if is_window_builder:
                self.windowed_vars.add(vname)
            else:
                self.windowed_vars.discard(vname)

            if is_causal_slice:
                self.causal_slice_vars.add(vname)
            else:
                self.causal_slice_vars.discard(vname)

            if is_transformer_ctor:
                self.transformer_vars.add(vname)
            if is_pipeline_ctor:
                self.pipeline_vars.add(vname)
            if is_train_slice or _is_train_name(vname):
                self.train_slice_vars.add(vname)

            if taints:
                self.taint_env[vname] = list(taints)
                self._record_sink_taints(vname, taints, line, col)
            else:
                self.taint_env.pop(vname, None)
            return

        if isinstance(target, ast.Subscript):
            key = _extract_subscript_key(target)
            col_name = _extract_subscript_col_name(target)
            if key and taints:
                self.taint_env[key] = list(taints)
            if col_name:
                self._record_sink_taints(col_name, taints, line, col)
            elif isinstance(target.value, ast.Name):
                self._record_sink_taints(target.value.id, taints, line, col)

    def visit_Assign(self, node: ast.Assign) -> None:
        # Check if RHS is train_test_split first
        if isinstance(node.value, ast.Call) and isinstance(node.value.func, ast.Name):
            if node.value.func.id == "train_test_split":
                self.split_seen = True
        for tgt in node.targets:
            self._assign_target(tgt, node.value, node.lineno, node.col_offset)

    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        if node.value is not None:
            self._assign_target(node.target, node.value, node.lineno, node.col_offset)

    def visit_AugAssign(self, node: ast.AugAssign) -> None:
        taints = self._collect_expr_taints(node.value)
        if isinstance(node.target, ast.Name):
            vname = node.target.id
            existing = self.taint_env.get(vname, [])
            combined = existing + taints
            if combined:
                self.taint_env[vname] = combined
                self._record_sink_taints(vname, combined, node.lineno, node.col_offset)

    def visit_Return(self, node: ast.Return) -> None:
        if node.value is None:
            return
        taints = self._collect_expr_taints(node.value)
        self._record_sink_taints(None, taints, node.lineno, node.col_offset, is_return=True)

    def visit_Expr(self, node: ast.Expr) -> None:
        taints = self._collect_expr_taints(node.value)
        # Flag global stats or negative shifts that happen in uncaptured top-level call expressions
        for ts in taints:
            if ts.rule_id == "LOOKAHEAD_NEGATIVE_SHIFT":
                self._neg_shift_flows_to_non_target.add((ts.line, ts.col))
            elif ts.rule_id == "LEAKAGE_GLOBAL_STATS":
                self._add_finding(
                    rule_id="LEAKAGE_GLOBAL_STATS",
                    severity="HIGH",
                    line=ts.line,
                    col=ts.col,
                    message=ts.message,
                    remediation=ts.remediation,
                )

    def visit_If(self, node: ast.If) -> None:
        taints = self._collect_expr_taints(node.test)
        for ts in taints:
            if ts.rule_id == "LOOKAHEAD_NEGATIVE_SHIFT":
                self._neg_shift_flows_to_non_target.add((ts.line, ts.col))
            elif ts.rule_id == "LEAKAGE_GLOBAL_STATS":
                self._add_finding(
                    rule_id="LEAKAGE_GLOBAL_STATS",
                    severity="HIGH",
                    line=ts.line,
                    col=ts.col,
                    message=ts.message,
                    remediation=ts.remediation,
                )
        for stmt in node.body:
            self.visit(stmt)
        for stmt in node.orelse:
            self.visit(stmt)

    def visit_Subscript(self, node: ast.Subscript) -> None:
        self._collect_expr_taints(node)

    def visit_Call(self, node: ast.Call) -> None:
        self._collect_expr_taints(node)

    def visit_For(self, node: ast.For) -> None:
        # Visit iter expression before entering loop body
        self._collect_expr_taints(node.iter)

        # Detect CV / WFO fold loops
        is_cv_loop = False
        iter_node = node.iter
        if isinstance(iter_node, ast.Call):
            if isinstance(iter_node.func, ast.Attribute) and iter_node.func.attr == "split":
                is_cv_loop = True
            elif isinstance(iter_node.func, ast.Name) and iter_node.func.id in (
                {"range", "enumerate"} | CV_SPLITTER_NAMES
            ):
                if iter_node.func.id in CV_SPLITTER_NAMES:
                    is_cv_loop = True
                elif iter_node.func.id == "range" and len(iter_node.args) >= 2:
                    # Walk-forward range(min_train, len(df), step)
                    is_cv_loop = True

        # Extract loop variables
        lvars: set[str] = set()
        if isinstance(node.target, ast.Name):
            lvars.add(node.target.id)
        elif isinstance(node.target, (ast.Tuple, ast.List)):
            for elt in node.target.elts:
                if isinstance(elt, ast.Name):
                    lvars.add(elt.id)

        # Also check if loop target has train_idx / tr_idx -> mark train_slice_vars
        for lv in lvars:
            if "train" in lv.lower() or lv.lower() in {"tr_idx", "train_idx"}:
                self.train_slice_vars.add(lv)

        # Distinguish bar-index loop (for i in range(len(df))) vs CV loop
        is_bar_index_loop = False
        if isinstance(iter_node, ast.Call) and isinstance(iter_node.func, ast.Name):
            if iter_node.func.id in {"range", "enumerate"}:
                is_bar_index_loop = True
        if is_bar_index_loop:
            self.loop_vars_stack.append(lvars)
        if is_cv_loop:
            self.in_cv_loop_depth += 1

        for stmt in node.body:
            self.visit(stmt)
        for stmt in node.orelse:
            self.visit(stmt)

        if is_cv_loop:
            self.in_cv_loop_depth -= 1
        if is_bar_index_loop:
            self.loop_vars_stack.pop()

    def visit_While(self, node: ast.While) -> None:
        self._collect_expr_taints(node.test)
        # Collect variables compared in test as potential loop indices
        lvars: set[str] = set()
        for sub in ast.walk(node.test):
            if isinstance(sub, ast.Name) and sub.id not in self.const_env:
                lvars.add(sub.id)
        self.loop_vars_stack.append(lvars)
        for stmt in node.body:
            self.visit(stmt)
        for stmt in node.orelse:
            self.visit(stmt)
        self.loop_vars_stack.pop()

    def finalize_module(self) -> None:
        """Finalize any module-level negative shift taints (outside functions)."""
        for src in self._neg_shift_sources:
            src_key = (src.line, src.col)
            if src_key in self._neg_shift_flows_to_non_target or src_key not in self._neg_shift_flows_to_target:
                self._add_finding(
                    rule_id="LOOKAHEAD_NEGATIVE_SHIFT",
                    severity="CRITICAL",
                    line=src.line,
                    col=src.col,
                    message=src.message,
                    remediation=src.remediation,
                )
            else:
                self._add_finding(
                    rule_id="LABEL_ONLY_FUTURE_SHIFT",
                    severity="INFO",
                    line=src.line,
                    col=src.col,
                    message=(
                        "Negative shift detected exclusively in target/label construction; "
                        "verify this label is never passed into features or signals."
                    ),
                    remediation="Keep supervised labels isolated from feature matrices and prediction outputs.",
                )


def analyze_strategy_ast(code: str) -> ASTAnalysisResult:
    """Parse Python strategy code strictly via ast.parse() and run taint/lookahead checks."""
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        line = exc.lineno or 1
        col = exc.offset or 0
        lines = code.splitlines()
        return ASTAnalysisResult(
            findings=[
                {
                    "category": "AST",
                    "rule_id": "AST_SYNTAX_ERROR",
                    "severity": "CRITICAL",
                    "line": int(line),
                    "col": int(col),
                    "snippet": _get_snippet(lines, line),
                    "message": f"Python syntax error: {exc.msg}",
                    "remediation": "Fix Python syntax errors before running strategy audit.",
                }
            ],
            is_safe_for_sandbox=False,
            has_critical_or_high=True,
            syntax_error=f"Line {line}: {exc.msg}",
        )

    visitor = _StrategyASTVisitor(code)
    visitor.visit(tree)
    visitor.finalize_module()

    has_crit_high = any(f["severity"] in {"CRITICAL", "HIGH"} for f in visitor.findings)
    return ASTAnalysisResult(
        findings=visitor.findings,
        is_safe_for_sandbox=not visitor.unsafe_sandbox,
        has_critical_or_high=has_crit_high,
        syntax_error=None,
    )


def analyze_ast_findings(code: str) -> list[dict[str, Any]]:
    """Convenience wrapper returning just the list of AST finding dicts."""
    return analyze_strategy_ast(code).findings
