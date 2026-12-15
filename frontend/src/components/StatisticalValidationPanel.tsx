import React, { useMemo } from 'react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { Activity, AlertOctagon, CheckCircle2, Gauge, Shuffle } from 'lucide-react';
import type {
  DsrSummary,
  McptSummary,
  SurvivorshipSummary,
  WfoSummary,
} from '../types/audit';
import { fmtNumber, fmtPercent, fmtSignedPercent } from '../utils/format';

interface StatisticalValidationPanelProps {
  wfoSummary: WfoSummary | null;
  mcptSummary: McptSummary;
  dsrSummary: DsrSummary;
  survivorshipSummary: SurvivorshipSummary;
}

export const StatisticalValidationPanel: React.FC<StatisticalValidationPanelProps> = ({
  wfoSummary,
  mcptSummary,
  dsrSummary,
  survivorshipSummary,
}) => {
  const mcptBins = useMemo(() => {
    const { bin_edges, counts } = mcptSummary.histogram;
    if (!counts || counts.length === 0) return [];
    return counts.map((count, i) => {
      const left = bin_edges[i] ?? 0;
      const right = bin_edges[i + 1] ?? left;
      const mid = (left + right) / 2;
      return {
        binLabel: mid.toFixed(2),
        range: `[${left.toFixed(2)}, ${right.toFixed(2)})`,
        count,
      };
    });
  }, [mcptSummary.histogram]);

  const dsrPct =
    typeof dsrSummary.dsr === 'number' && Number.isFinite(dsrSummary.dsr)
      ? Math.max(0, Math.min(100, dsrSummary.dsr * 100))
      : null;

  const dsrBadgeStyle =
    dsrSummary.verdict === 'PASS'
      ? 'border-emerald-500/40 bg-emerald-500/15 text-emerald-400'
      : dsrSummary.verdict === 'BORDERLINE'
      ? 'border-amber-500/40 bg-amber-500/15 text-amber-400'
      : dsrSummary.verdict === 'FAIL'
      ? 'border-rose-500/40 bg-rose-500/15 text-rose-400'
      : 'border-slate-700 bg-slate-800 text-slate-300';

  const mcptPass = mcptSummary.p_value <= 0.05;

  return (
    <div className="space-y-4">
      {/* Row 1: Survivorship + DSR Gauge */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        {/* Survivorship Bias Panel */}
        <div className="rounded-xl border border-slate-800 bg-[#111827] p-4 space-y-3">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <AlertOctagon
                className={`h-4 w-4 ${
                  survivorshipSummary.warning_triggered ? 'text-rose-400' : 'text-emerald-400'
                }`}
              />
              <h3 className="text-sm font-semibold text-slate-100">
                Point-in-Time Survivorship Audit
              </h3>
            </div>
            <span
              className={`rounded border px-2 py-0.5 font-mono text-[11px] font-semibold ${
                survivorshipSummary.warning_triggered
                  ? 'border-rose-500/40 bg-rose-500/15 text-rose-400'
                  : 'border-emerald-500/40 bg-emerald-500/15 text-emerald-400'
              }`}
            >
              {survivorshipSummary.warning_triggered ? 'BIAS DETECTED' : 'PIT CLEAN'}
            </span>
          </div>

          <div className="grid grid-cols-2 gap-3 text-xs tabular-nums sm:grid-cols-3">
            <div className="rounded-lg border border-slate-800 bg-[#0B1120] p-2.5">
              <div className="text-slate-400">Delisted Assets</div>
              <div className="mt-0.5 font-mono text-base font-semibold text-slate-100">
                {survivorshipSummary.delisted_assets_in_dataset}
              </div>
            </div>
            <div className="rounded-lg border border-slate-800 bg-[#0B1120] p-2.5">
              <div className="text-slate-400">Forced Liquidations</div>
              <div
                className={`mt-0.5 font-mono text-base font-semibold ${
                  survivorshipSummary.forced_liquidations > 0
                    ? 'text-amber-400'
                    : 'text-slate-100'
                }`}
              >
                {survivorshipSummary.forced_liquidations}
              </div>
            </div>
            <div className="rounded-lg border border-slate-800 bg-[#0B1120] p-2.5 col-span-2 sm:col-span-1">
              <div className="text-slate-400">CAGR Inflation</div>
              <div
                className={`mt-0.5 font-mono text-base font-semibold ${
                  (survivorshipSummary.survivorship_cagr_inflation ?? 0) > 0.02
                    ? 'text-rose-400'
                    : 'text-slate-100'
                }`}
              >
                {fmtSignedPercent(survivorshipSummary.survivorship_cagr_inflation)}
              </div>
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-800 pt-2.5 text-xs tabular-nums">
            <div>
              <span className="text-slate-400">Survivor-Only CAGR: </span>
              <span className="font-mono font-semibold text-amber-400">
                {fmtSignedPercent(survivorshipSummary.survivor_only_cagr)}
              </span>
            </div>
            <div>
              <span className="text-slate-400">Full PIT CAGR: </span>
              <span className="font-mono font-semibold text-emerald-400">
                {fmtSignedPercent(survivorshipSummary.pit_cagr)}
              </span>
            </div>
          </div>
        </div>

        {/* Deflated Sharpe Ratio (DSR) Gauge */}
        <div className="rounded-xl border border-slate-800 bg-[#111827] p-4 space-y-3">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Gauge className="h-4 w-4 text-cyan-400" />
              <h3 className="text-sm font-semibold text-slate-100">
                Deflated Sharpe Ratio (Bailey &amp; López de Prado)
              </h3>
            </div>
            <span className={`rounded border px-2 py-0.5 font-mono text-[11px] font-semibold ${dsrBadgeStyle}`}>
              {dsrSummary.verdict}
            </span>
          </div>

          {/* Gauge bar */}
          <div className="space-y-1.5">
            <div className="flex items-baseline justify-between tabular-nums">
              <span className="text-xs text-slate-400">DSR Confidence (Pass ≥ 95.0%)</span>
              <span className="font-mono text-lg font-bold text-slate-100">
                {dsrPct !== null ? `${dsrPct.toFixed(2)}%` : 'N/A'}
              </span>
            </div>
            <div className="relative h-3 w-full overflow-hidden rounded-full bg-slate-800">
              <div
                className={`h-full transition-all ${
                  dsrPct === null
                    ? 'bg-slate-600'
                    : dsrPct >= 95
                    ? 'bg-emerald-500'
                    : dsrPct >= 80
                    ? 'bg-amber-500'
                    : 'bg-rose-500'
                }`}
                style={{ width: `${dsrPct ?? 0}%` }}
              />
              <div
                className="absolute top-0 bottom-0 w-0.5 bg-slate-200/70"
                style={{ left: '95%' }}
                title="95% Pass Threshold"
              />
            </div>
          </div>

          <div className="grid grid-cols-2 gap-2 text-xs tabular-nums sm:grid-cols-4">
            <div className="rounded bg-[#0B1120] p-2 border border-slate-800">
              <div className="text-slate-400">SR (Ann.)</div>
              <div className="font-mono font-semibold text-slate-100">
                {fmtNumber(dsrSummary.sr_annualized, 3)}
              </div>
            </div>
            <div className="rounded bg-[#0B1120] p-2 border border-slate-800">
              <div className="text-slate-400">SR* Hurdle</div>
              <div className="font-mono font-semibold text-amber-400">
                {fmtNumber(dsrSummary.sr_star_annualized, 3)}
              </div>
            </div>
            <div className="rounded bg-[#0B1120] p-2 border border-slate-800">
              <div className="text-slate-400">Trials (N / N_eff)</div>
              <div className="font-mono font-semibold text-slate-100">
                {dsrSummary.n_trials} / {fmtNumber(dsrSummary.n_eff, 1)}
              </div>
            </div>
            <div className="rounded bg-[#0B1120] p-2 border border-slate-800">
              <div className="text-slate-400">Skew / Kurt</div>
              <div className="font-mono font-semibold text-slate-100">
                {fmtNumber(dsrSummary.skewness, 2)} / {fmtNumber(dsrSummary.pearson_kurtosis, 2)}
              </div>
            </div>
          </div>
        </div>
      </div>

      {/* Row 2: Masters' MCPT Null Histogram + WFO & PBO */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        {/* MCPT Histogram */}
        <div className="rounded-xl border border-slate-800 bg-[#111827] p-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Shuffle className="h-4 w-4 text-emerald-400" />
              <div>
                <h3 className="text-sm font-semibold text-slate-100">
                  Timothy Masters&apos; MCPT Null Distribution
                </h3>
                <p className="text-xs text-slate-400 tabular-nums">
                  Phipson-Smyth (k+1)/(M+1) over {mcptSummary.n_permutations} OHLC permutations
                </p>
              </div>
            </div>
            <span
              className={`inline-flex items-center gap-1 rounded border px-2 py-0.5 font-mono text-[11px] font-semibold tabular-nums ${
                mcptPass
                  ? 'border-emerald-500/40 bg-emerald-500/15 text-emerald-400'
                  : 'border-rose-500/40 bg-rose-500/15 text-rose-400'
              }`}
            >
              {mcptPass && <CheckCircle2 className="h-3 w-3" />}
              p = {mcptSummary.p_value.toFixed(4)}
            </span>
          </div>

          <div className="grid grid-cols-4 gap-2 text-xs tabular-nums">
            <div className="rounded border border-slate-800 bg-[#0B1120] p-2">
              <div className="text-slate-400">Observed</div>
              <div className="font-mono font-semibold text-emerald-400">
                {fmtNumber(mcptSummary.observed_stat, 3)}
              </div>
            </div>
            <div className="rounded border border-slate-800 bg-[#0B1120] p-2">
              <div className="text-slate-400">Null Mean</div>
              <div className="font-mono font-semibold text-slate-200">
                {fmtNumber(mcptSummary.null_mean, 3)}
              </div>
            </div>
            <div className="rounded border border-slate-800 bg-[#0B1120] p-2">
              <div className="text-slate-400">Z-Score</div>
              <div className="font-mono font-semibold text-cyan-400">
                {fmtNumber(mcptSummary.z_score, 2)}
              </div>
            </div>
            <div className="rounded border border-slate-800 bg-[#0B1120] p-2">
              <div className="text-slate-400">p95 / p99</div>
              <div className="font-mono font-semibold text-amber-400">
                {fmtNumber(mcptSummary.quantiles.p95, 2)} / {fmtNumber(mcptSummary.quantiles.p99, 2)}
              </div>
            </div>
          </div>

          {mcptBins.length === 0 ? (
            <div className="flex h-44 items-center justify-center rounded-lg border border-dashed border-slate-800 text-xs text-slate-500">
              No MCPT permutation histogram bins available.
            </div>
          ) : (
            <div className="h-48 w-full">
              <ResponsiveContainer width="100%" height="100%" minWidth={220} minHeight={180}>
                <BarChart data={mcptBins}>
                  <CartesianGrid stroke="#1F2937" strokeDasharray="3 3" />
                  <XAxis dataKey="binLabel" tick={{ fill: '#94A3B8', fontSize: 10 }} stroke="#334155" />
                  <YAxis tick={{ fill: '#94A3B8', fontSize: 11 }} stroke="#334155" />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: '#0B1120',
                      borderColor: '#334155',
                      fontSize: '12px',
                    }}
                    formatter={(val: number) => [val, 'Permutations']}
                  />
                  <Bar dataKey="count" fill="#06B6D4" radius={[2, 2, 0, 0]} isAnimationActive={false} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </div>

        {/* WFO + PBO Panel */}
        <div className="rounded-xl border border-slate-800 bg-[#111827] p-4 space-y-3">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Activity className="h-4 w-4 text-amber-400" />
              <h3 className="text-sm font-semibold text-slate-100">
                Walk-Forward Optimization &amp; PBO
              </h3>
            </div>
            {wfoSummary && (
              <span className="rounded border border-slate-700 bg-slate-800 px-2 py-0.5 font-mono text-[11px] uppercase text-slate-300">
                {wfoSummary.mode} · {wfoSummary.n_folds} Folds
              </span>
            )}
          </div>

          {wfoSummary === null ? (
            <div className="flex h-52 items-center justify-center rounded-lg border border-dashed border-slate-800 p-4 text-center text-xs text-slate-400">
              Walk-Forward Optimization was disabled for this audit run (`run_wfo = false`).
            </div>
          ) : (
            <>
              <div className="grid grid-cols-2 gap-2 text-xs tabular-nums sm:grid-cols-4">
                <div className="rounded border border-slate-800 bg-[#0B1120] p-2">
                  <div className="text-slate-400">IS Avg Sharpe</div>
                  <div className="font-mono font-semibold text-amber-400">
                    {fmtNumber(wfoSummary.is_avg_sharpe, 2)}
                  </div>
                </div>
                <div className="rounded border border-slate-800 bg-[#0B1120] p-2">
                  <div className="text-slate-400">OOS Sharpe</div>
                  <div className="font-mono font-semibold text-emerald-400">
                    {fmtNumber(wfoSummary.oos_sharpe, 2)}
                  </div>
                </div>
                <div className="rounded border border-slate-800 bg-[#0B1120] p-2">
                  <div className="text-slate-400">WFE (Ret)</div>
                  <div
                    className={`font-mono font-semibold ${
                      wfoSummary.wfe_ret !== null &&
                      (wfoSummary.wfe_ret < 0.5 || wfoSummary.wfe_ret > 1.2)
                        ? 'text-amber-400'
                        : 'text-emerald-400'
                    }`}
                  >
                    {fmtNumber(wfoSummary.wfe_ret, 2)}
                  </div>
                </div>
                <div className="rounded border border-slate-800 bg-[#0B1120] p-2">
                  <div className="text-slate-400">CPCV PBO</div>
                  <div
                    className={`font-mono font-semibold ${
                      wfoSummary.pbo !== null && wfoSummary.pbo > 0.5
                        ? 'text-rose-400'
                        : 'text-emerald-400'
                    }`}
                  >
                    {fmtPercent(wfoSummary.pbo, 1)}
                  </div>
                </div>
              </div>

              {wfoSummary.folds.length === 0 ? (
                <div className="rounded border border-dashed border-slate-800 p-4 text-center text-xs text-slate-500">
                  No individual fold breakdown returned.
                </div>
              ) : (
                <div className="max-h-52 overflow-y-auto overflow-x-auto">
                  <table className="w-full text-left text-xs tabular-nums">
                    <thead className="sticky top-0 bg-[#111827] border-b border-slate-800 text-slate-400">
                      <tr>
                        <th className="py-1.5 font-medium">Fold</th>
                        <th className="py-1.5 font-medium">OOS Window</th>
                        <th className="py-1.5 font-medium">IS SR</th>
                        <th className="py-1.5 font-medium">OOS SR</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-800/70 font-mono">
                      {wfoSummary.folds.map((fold) => (
                        <tr key={fold.fold_index}>
                          <td className="py-1.5 text-slate-300">#{fold.fold_index + 1}</td>
                          <td className="py-1.5 text-slate-400">
                            {fold.oos_start.slice(0, 10)} → {fold.oos_end.slice(0, 10)}
                          </td>
                          <td className="py-1.5 text-amber-400">{fmtNumber(fold.is_sharpe, 2)}</td>
                          <td
                            className={`py-1.5 ${
                              (fold.oos_sharpe ?? 0) >= 0 ? 'text-emerald-400' : 'text-rose-400'
                            }`}
                          >
                            {fmtNumber(fold.oos_sharpe, 2)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  );
};
