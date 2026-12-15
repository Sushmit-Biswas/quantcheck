import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Award, CheckCircle2, Loader2, Play, RefreshCw, ShieldAlert } from 'lucide-react';
import { ApiError, apiClient } from '../api/client';
import type { BenchmarkRunOut, BenchmarkStrategyResult } from '../types/audit';
import { fmtNumber, fmtPercent, fmtSignedPercent, fmtTimestamp } from '../utils/format';

export const BenchmarkSummary: React.FC = () => {
  const [benchmark, setBenchmark] = useState<BenchmarkRunOut | null>(null);
  const [seed, setSeed] = useState<number>(42);
  const [nPermutations, setNPermutations] = useState<number>(200);
  const [loading, setLoading] = useState<boolean>(true);
  const [launching, setLaunching] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  const pollTimerRef = useRef<number | null>(null);

  const stopPolling = useCallback(() => {
    if (pollTimerRef.current !== null) {
      window.clearTimeout(pollTimerRef.current);
      pollTimerRef.current = null;
    }
  }, []);

  const pollBenchmark = useCallback(
    async (benchmarkId: string) => {
      stopPolling();
      try {
        const res = await apiClient.getBenchmark(benchmarkId);
        setBenchmark(res);
        if (res.status === 'PENDING' || res.status === 'RUNNING') {
          pollTimerRef.current = window.setTimeout(() => {
            void pollBenchmark(benchmarkId);
          }, 1500);
        }
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Failed to poll benchmark status.');
      }
    },
    [stopPolling]
  );

  const loadLatest = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const latest = await apiClient.getLatestBenchmark();
      setBenchmark(latest);
      if (latest.status === 'PENDING' || latest.status === 'RUNNING') {
        void pollBenchmark(latest.id);
      }
    } catch (err) {
      if (err instanceof ApiError && err.status === 404) {
        setBenchmark(null);
      } else {
        setError(err instanceof Error ? err.message : 'Failed to fetch latest benchmark.');
      }
    } finally {
      setLoading(false);
    }
  }, [pollBenchmark]);

  useEffect(() => {
    void loadLatest();
    return () => stopPolling();
  }, [loadLatest, stopPolling]);

  const handleRunBenchmark = async (e: React.FormEvent) => {
    e.preventDefault();
    setLaunching(true);
    setError(null);
    try {
      const started = await apiClient.runBenchmark({
        seed,
        n_permutations: nPermutations,
      });
      setBenchmark(started);
      await pollBenchmark(started.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to launch benchmark.');
    } finally {
      setLaunching(false);
    }
  };

  const rows: BenchmarkStrategyResult[] =
    benchmark?.summary_json?.strategies ?? benchmark?.summary_json?.results ?? [];

  const isRunning = benchmark?.status === 'PENDING' || benchmark?.status === 'RUNNING';

  return (
    <div className="space-y-5">
      {/* Control Header */}
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-slate-800 bg-[#111827] p-4">
        <div>
          <h2 className="text-base font-semibold text-slate-100">
            18-Strategy Adversarial Benchmark Suite
          </h2>
          <p className="text-xs text-slate-400">
            Empirical validation across 6 clean causal, 6 AST-leaky, and 6 statistically flawed
            strategies.
          </p>
        </div>

        <form onSubmit={(e) => void handleRunBenchmark(e)} className="flex flex-wrap items-end gap-3">
          <div>
            <label className="mb-1 block text-[11px] text-slate-400">Seed</label>
            <input
              type="number"
              aria-label="Benchmark Seed"
              value={seed}
              onChange={(e) => setSeed(Number(e.target.value))}
              className="w-20 rounded-md border border-slate-700 bg-[#0B1120] px-2.5 py-1.5 font-mono text-xs text-slate-100 tabular-nums"
            />
          </div>
          <div>
            <label className="mb-1 block text-[11px] text-slate-400">MCPT Permutations</label>
            <input
              type="number"
              min="10"
              aria-label="Benchmark Permutations"
              value={nPermutations}
              onChange={(e) => setNPermutations(Number(e.target.value))}
              className="w-24 rounded-md border border-slate-700 bg-[#0B1120] px-2.5 py-1.5 font-mono text-xs text-slate-100 tabular-nums"
            />
          </div>
          <button
            type="submit"
            disabled={launching || isRunning}
            className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-4 py-1.5 text-xs font-semibold text-white hover:bg-emerald-500 disabled:opacity-50"
          >
            {launching || isRunning ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <Play className="h-3.5 w-3.5" />
            )}
            {isRunning ? 'Running Benchmark...' : 'Run 18-Strategy Benchmark'}
          </button>
          <button
            type="button"
            onClick={() => void loadLatest()}
            className="rounded-lg border border-slate-700 bg-[#0B1120] p-2 text-slate-300 hover:bg-slate-800"
            title="Refresh latest benchmark"
          >
            <RefreshCw className="h-3.5 w-3.5" />
          </button>
        </form>
      </div>

      {error && (
        <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-4 py-2.5 text-xs text-rose-300">
          {error}
        </div>
      )}

      {loading ? (
        <div className="rounded-xl border border-slate-800 bg-[#111827] p-8 text-center text-xs text-slate-400">
          Loading latest benchmark results...
        </div>
      ) : !benchmark ? (
        <div className="rounded-xl border border-dashed border-slate-800 bg-[#111827] p-10 text-center space-y-2">
          <Award className="mx-auto h-8 w-8 text-slate-500" />
          <div className="text-sm font-medium text-slate-200">No Benchmark Run Recorded Yet</div>
          <p className="text-xs text-slate-400">
            Click &ldquo;Run 18-Strategy Benchmark&rdquo; above to execute the full pinned suite.
          </p>
        </div>
      ) : (
        <div className="space-y-4">
          {isRunning && (
            <div className="flex items-center gap-3 rounded-xl border border-cyan-500/40 bg-cyan-500/10 px-4 py-3 text-xs text-cyan-200">
              <Loader2 className="h-4 w-4 animate-spin text-cyan-400" />
              <span>
                Benchmark {benchmark.status} (ID: {benchmark.id.slice(0, 8)}, seed={benchmark.seed},{' '}
                {benchmark.n_permutations} permutations)...
              </span>
            </div>
          )}

          {benchmark.status === 'FAILED' && (
            <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 p-4 text-xs text-rose-300">
              <div className="flex items-center gap-2 font-semibold">
                <ShieldAlert className="h-4 w-4" />
                Benchmark Failed
              </div>
              <p className="mt-1 font-mono">{benchmark.error_message}</p>
            </div>
          )}

          {/* KPI Summary Strip */}
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
            <div className="rounded-xl border border-slate-800 bg-[#111827] p-3.5 tabular-nums">
              <div className="text-[11px] text-slate-400">Total Strategies</div>
              <div className="mt-1 font-mono text-xl font-bold text-slate-100">
                {benchmark.total_strategies}
              </div>
            </div>
            <div className="rounded-xl border border-slate-800 bg-[#111827] p-3.5 tabular-nums">
              <div className="text-[11px] text-slate-400">Clean / Leaky / Flawed</div>
              <div className="mt-1 font-mono text-sm font-semibold text-slate-200">
                {benchmark.clean_count} / {benchmark.leaky_count} / {benchmark.flawed_count}
              </div>
            </div>
            <div className="rounded-xl border border-slate-800 bg-[#111827] p-3.5 tabular-nums">
              <div className="text-[11px] text-slate-400">True Positive Rate</div>
              <div className="mt-1 font-mono text-xl font-bold text-emerald-400">
                {fmtPercent(benchmark.true_positive_rate, 1)}
              </div>
            </div>
            <div className="rounded-xl border border-slate-800 bg-[#111827] p-3.5 tabular-nums">
              <div className="text-[11px] text-slate-400">False Positive Rate</div>
              <div
                className={`mt-1 font-mono text-xl font-bold ${
                  (benchmark.false_positive_rate ?? 0) === 0
                    ? 'text-emerald-400'
                    : 'text-rose-400'
                }`}
              >
                {fmtPercent(benchmark.false_positive_rate, 1)}
              </div>
            </div>
            <div className="rounded-xl border border-slate-800 bg-[#111827] p-3.5 tabular-nums">
              <div className="text-[11px] text-slate-400">Status</div>
              <div className="mt-1 inline-flex items-center gap-1 font-mono text-sm font-semibold text-cyan-400">
                {benchmark.status === 'COMPLETED' && <CheckCircle2 className="h-4 w-4 text-emerald-400" />}
                {benchmark.status}
              </div>
            </div>
            <div className="rounded-xl border border-slate-800 bg-[#111827] p-3.5 tabular-nums">
              <div className="text-[11px] text-slate-400">Completed At</div>
              <div className="mt-1 font-mono text-[11px] text-slate-300">
                {fmtTimestamp(benchmark.completed_at ?? benchmark.created_at)}
              </div>
            </div>
          </div>

          {/* Strategy Comparison Table */}
          {rows.length > 0 && (
            <div className="rounded-xl border border-slate-800 bg-[#111827] p-4">
              <h3 className="mb-3 text-sm font-semibold text-slate-100">
                Naive vs. Realistic Benchmark Matrix
              </h3>
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs tabular-nums">
                  <thead className="border-b border-slate-800 text-slate-400">
                    <tr>
                      <th className="py-2 font-medium">Strategy</th>
                      <th className="py-2 font-medium">Group</th>
                      <th className="py-2 font-medium">Verdict</th>
                      <th className="py-2 font-medium">Naive CAGR</th>
                      <th className="py-2 font-medium">Realistic CAGR</th>
                      <th className="py-2 font-medium">Naive SR</th>
                      <th className="py-2 font-medium">Realistic SR</th>
                      <th className="py-2 font-medium">MCPT p</th>
                      <th className="py-2 font-medium text-right">Findings</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/70 font-mono">
                    {rows.map((row) => (
                      <tr key={row.strategy_name}>
                        <td className="py-2 font-semibold text-slate-100">{row.strategy_name}</td>
                        <td className="py-2 text-slate-400">
                          {row.expected_group ?? row.strategy_type ?? '—'}
                        </td>
                        <td className="py-2">
                          <span
                            className={`rounded border px-1.5 py-0.5 text-[10px] font-semibold ${
                              row.verdict === 'PASS'
                                ? 'border-emerald-500/40 bg-emerald-500/15 text-emerald-400'
                                : row.verdict === 'WARNING'
                                ? 'border-amber-500/40 bg-amber-500/15 text-amber-400'
                                : 'border-rose-500/40 bg-rose-500/15 text-rose-400'
                            }`}
                          >
                            {row.verdict ?? '—'}
                          </span>
                        </td>
                        <td className="py-2 text-amber-400">
                          {fmtSignedPercent(row.naive_cagr)}
                        </td>
                        <td className="py-2 text-emerald-400">
                          {fmtSignedPercent(row.realistic_cagr)}
                        </td>
                        <td className="py-2 text-amber-400">
                          {fmtNumber(row.naive_sharpe, 2)}
                        </td>
                        <td className="py-2 text-emerald-400">
                          {fmtNumber(row.realistic_sharpe, 2)}
                        </td>
                        <td className="py-2 text-cyan-400">
                          {row.mcpt_p_value !== null && row.mcpt_p_value !== undefined
                            ? row.mcpt_p_value.toFixed(4)
                            : 'N/A'}
                        </td>
                        <td className="py-2 text-right text-slate-300">
                          {row.ast_findings_count ?? row.critical_or_high_findings ?? 0}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {benchmark.markdown_report && (
            <div className="rounded-xl border border-slate-800 bg-[#111827] p-4">
              <h3 className="mb-2 text-sm font-semibold text-slate-100">
                Benchmark Markdown Report
              </h3>
              <pre className="max-h-96 overflow-auto rounded-lg border border-slate-800 bg-[#060913] p-4 font-mono text-xs text-slate-200">
                {benchmark.markdown_report}
              </pre>
            </div>
          )}
        </div>
      )}
    </div>
  );
};
