import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  Activity,
  AlertCircle,
  CheckCircle2,
  Clock,
  Cpu,
  Database,
  Loader2,
  Play,
  Plus,
  RefreshCw,
  ShieldAlert,
  Upload,
} from 'lucide-react';
import { apiClient } from '../api/client';
import { CostAttributionPanel } from '../components/CostAttributionPanel';
import { DrawdownChart } from '../components/DrawdownChart';
import { EquityCurveChart } from '../components/EquityCurveChart';
import { FindingsPanel } from '../components/FindingsPanel';
import { ReportViewer } from '../components/ReportViewer';
import { StatisticalValidationPanel } from '../components/StatisticalValidationPanel';
import { StrategyUploadModal } from '../components/StrategyUploadModal';
import type {
  AuditCreate,
  AuditRunDetail,
  AuditRunSummary,
  AuditVerdict,
  CostPreset,
  DatasetOut,
  OrderType,
  StrategyOut,
  WfoMode,
} from '../types/audit';
import {
  fmtNumber,
  fmtPercent,
  fmtSignedPercent,
  fmtTimestamp,
} from '../utils/format';

interface AuditWorkspaceProps {
  preselectedStrategyId?: string | null;
  pollIntervalMs?: number;
}

type ResultTab = 'curves' | 'findings' | 'costs' | 'stats' | 'report';

const VERDICT_BADGE: Record<AuditVerdict, string> = {
  PASS: 'border-emerald-500/40 bg-emerald-500/15 text-emerald-400',
  WARNING: 'border-amber-500/40 bg-amber-500/15 text-amber-400',
  FAIL: 'border-rose-500/40 bg-rose-500/15 text-rose-400',
};

export const AuditWorkspace: React.FC<AuditWorkspaceProps> = ({
  preselectedStrategyId,
  pollIntervalMs = 1200,
}) => {
  const [strategies, setStrategies] = useState<StrategyOut[]>([]);
  const [datasets, setDatasets] = useState<DatasetOut[]>([]);
  const [recentAudits, setRecentAudits] = useState<AuditRunSummary[]>([]);

  const [selectedStrategyId, setSelectedStrategyId] = useState<string>('');
  const [selectedDatasetId, setSelectedDatasetId] = useState<string>('');

  // Audit config parameters matching SPEC §3.2 AuditCreate
  const [seed, setSeed] = useState<number>(42);
  const [costPreset, setCostPreset] = useState<CostPreset>('auto');
  const [costMultiplier, setCostMultiplier] = useState<number>(1.0);
  const [orderType, setOrderType] = useState<OrderType>('market');
  const [initialCapital, setInitialCapital] = useState<number>(100000);
  const [nPermutations, setNPermutations] = useState<number>(200);
  const [nTrials, setNTrials] = useState<number>(1);
  const [runWfo, setRunWfo] = useState<boolean>(true);
  const [wfoMode, setWfoMode] = useState<WfoMode>('rolling');
  const [runCausalPrefix, setRunCausalPrefix] = useState<boolean>(true);
  const [riskFreeRate, setRiskFreeRate] = useState<number>(0.0);
  const [strategyParamsText, setStrategyParamsText] = useState<string>('{}');

  const [activeAudit, setActiveAudit] = useState<AuditRunDetail | null>(null);
  const [activeTab, setActiveTab] = useState<ResultTab>('curves');
  const [loadingInit, setLoadingInit] = useState<boolean>(true);
  const [launching, setLaunching] = useState<boolean>(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const [modalOpen, setModalOpen] = useState<boolean>(false);
  const [modalInitialTab, setModalInitialTab] = useState<'strategy' | 'dataset'>('strategy');

  const pollTimerRef = useRef<number | null>(null);

  const stopPolling = useCallback(() => {
    if (pollTimerRef.current !== null) {
      window.clearTimeout(pollTimerRef.current);
      pollTimerRef.current = null;
    }
  }, []);

  const loadWorkspaceData = useCallback(async () => {
    setLoadingInit(true);
    setErrorMsg(null);
    try {
      const [strats, dsets, audits] = await Promise.all([
        apiClient.listStrategies(),
        apiClient.listDatasets(),
        apiClient.listAudits(20),
      ]);
      setStrategies(strats);
      setDatasets(dsets);
      setRecentAudits(audits);

      if (strats.length > 0) {
        const chosen =
          (preselectedStrategyId && strats.find((s) => s.id === preselectedStrategyId)) || strats[0];
        setSelectedStrategyId(chosen.id);
        setStrategyParamsText(JSON.stringify(chosen.default_params ?? {}, null, 2));
      }
      if (dsets.length > 0) {
        setSelectedDatasetId((prev) => prev || dsets[0].id);
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to load workspace metadata.');
    } finally {
      setLoadingInit(false);
    }
  }, [preselectedStrategyId]);

  useEffect(() => {
    void loadWorkspaceData();
    return () => stopPolling();
  }, [loadWorkspaceData, stopPolling]);

  useEffect(() => {
    if (!preselectedStrategyId || strategies.length === 0) return;
    const match = strategies.find((s) => s.id === preselectedStrategyId);
    if (match) {
      setSelectedStrategyId(match.id);
      setStrategyParamsText(JSON.stringify(match.default_params ?? {}, null, 2));
    }
  }, [preselectedStrategyId, strategies]);

  const pollAuditDetail = useCallback(
    async (auditId: string) => {
      stopPolling();
      try {
        const detail = await apiClient.getAudit(auditId);
        setActiveAudit(detail);
        setRecentAudits((prev) => {
          const exists = prev.some((item) => item.id === detail.id);
          if (!exists) return [detail, ...prev];
          return prev.map((item) => (item.id === detail.id ? { ...item, ...detail } : item));
        });

        if (detail.status === 'PENDING' || detail.status === 'RUNNING') {
          pollTimerRef.current = window.setTimeout(() => {
            void pollAuditDetail(auditId);
          }, pollIntervalMs);
        }
      } catch (err) {
        setErrorMsg(err instanceof Error ? err.message : 'Error polling audit status.');
      }
    },
    [pollIntervalMs, stopPolling]
  );

  const handleStrategyChange = (newId: string) => {
    setSelectedStrategyId(newId);
    const strat = strategies.find((s) => s.id === newId);
    if (strat) {
      setStrategyParamsText(JSON.stringify(strat.default_params ?? {}, null, 2));
    }
  };

  const handleLaunchAudit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);

    if (!selectedStrategyId || !selectedDatasetId) {
      setErrorMsg('Please select both a strategy and a dataset.');
      return;
    }

    let parsedStrategyParams: Record<string, unknown> = {};
    try {
      const parsed = JSON.parse(strategyParamsText || '{}') as unknown;
      if (typeof parsed !== 'object' || parsed === null || Array.isArray(parsed)) {
        throw new Error('Strategy parameters must be a JSON object.');
      }
      parsedStrategyParams = parsed as Record<string, unknown>;
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Invalid strategy_params JSON.');
      return;
    }

    const payload: AuditCreate = {
      strategy_id: selectedStrategyId,
      dataset_id: selectedDatasetId,
      seed,
      cost_preset: costPreset,
      cost_multiplier: costMultiplier,
      initial_capital: initialCapital,
      n_permutations: nPermutations,
      n_trials: nTrials,
      run_wfo: runWfo,
      wfo_mode: wfoMode,
      run_causal_prefix: runCausalPrefix,
      strategy_params: parsedStrategyParams,
      order_type: orderType,
      risk_free_rate: riskFreeRate,
    };

    setLaunching(true);
    try {
      const created = await apiClient.launchAudit(payload);
      setActiveAudit({
        ...created,
        config: payload as unknown as Record<string, unknown>,
        report_json: null,
        report_markdown: null,
        findings: [],
      });
      setActiveTab('curves');
      await pollAuditDetail(created.id);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to launch audit.');
    } finally {
      setLaunching(false);
    }
  };

  const handleSelectAuditRun = (auditId: string) => {
    setErrorMsg(null);
    void pollAuditDetail(auditId);
  };

  const selectedDataset = datasets.find((d) => d.id === selectedDatasetId);
  const report = activeAudit?.report_json ?? null;
  const isPolling = activeAudit?.status === 'PENDING' || activeAudit?.status === 'RUNNING';

  return (
    <div className="space-y-6">
      {/* Top Workspace Control Grid */}
      <div className="grid grid-cols-1 gap-5 xl:grid-cols-12">
        {/* Audit Configuration Form */}
        <form
          onSubmit={(e) => void handleLaunchAudit(e)}
          className="rounded-xl border border-slate-800 bg-[#111827] p-5 space-y-4 xl:col-span-8"
        >
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 pb-3">
            <div>
              <h2 className="text-base font-semibold text-slate-100">
                Adversarial Strategy Audit Workbench
              </h2>
              <p className="text-xs text-slate-400">
                Configure execution friction, AST/causal red-teaming, WFO, MCPT, and Deflated Sharpe
                Ratio parameters.
              </p>
            </div>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => {
                  setModalInitialTab('strategy');
                  setModalOpen(true);
                }}
                className="inline-flex items-center gap-1 rounded-md border border-slate-700 bg-[#0B1120] px-2.5 py-1.5 text-xs text-slate-200 hover:border-emerald-500/50 hover:text-emerald-300"
              >
                <Plus className="h-3.5 w-3.5" />
                New Strategy
              </button>
              <button
                type="button"
                onClick={() => {
                  setModalInitialTab('dataset');
                  setModalOpen(true);
                }}
                className="inline-flex items-center gap-1 rounded-md border border-slate-700 bg-[#0B1120] px-2.5 py-1.5 text-xs text-slate-200 hover:border-cyan-500/50 hover:text-cyan-300"
              >
                <Upload className="h-3.5 w-3.5" />
                Upload CSV
              </button>
            </div>
          </div>

          {errorMsg && (
            <div className="flex items-center gap-2 rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">
              <AlertCircle className="h-4 w-4 shrink-0" />
              <span>{errorMsg}</span>
            </div>
          )}

          {/* Strategy & Dataset Selectors */}
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
            <div>
              <label
                htmlFor="audit-strategy-select"
                className="mb-1 flex items-center gap-1.5 text-xs font-medium text-slate-300"
              >
                <Cpu className="h-3.5 w-3.5 text-emerald-400" />
                Target Strategy
              </label>
              <select
                id="audit-strategy-select"
                aria-label="Target Strategy"
                disabled={loadingInit}
                value={selectedStrategyId}
                onChange={(e) => handleStrategyChange(e.target.value)}
                className="w-full rounded-md border border-slate-700 bg-[#0B1120] px-3 py-2 text-xs text-slate-100 focus:border-emerald-500 focus:outline-none"
              >
                {strategies.length === 0 && <option value="">No strategies available</option>}
                {strategies.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.name} ({s.strategy_type})
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label
                htmlFor="audit-dataset-select"
                className="mb-1 flex items-center gap-1.5 text-xs font-medium text-slate-300"
              >
                <Database className="h-3.5 w-3.5 text-cyan-400" />
                Historical Dataset (PIT)
              </label>
              <select
                id="audit-dataset-select"
                aria-label="Historical Dataset"
                disabled={loadingInit}
                value={selectedDatasetId}
                onChange={(e) => setSelectedDatasetId(e.target.value)}
                className="w-full rounded-md border border-slate-700 bg-[#0B1120] px-3 py-2 text-xs text-slate-100 focus:border-cyan-500 focus:outline-none"
              >
                {datasets.length === 0 && <option value="">No datasets available</option>}
                {datasets.map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.name} ({d.asset_class}, {d.n_assets} assets, {d.delisted_count} delisted)
                  </option>
                ))}
              </select>
              {selectedDataset && (
                <div className="mt-1 text-[11px] font-mono text-slate-400 tabular-nums">
                  {selectedDataset.date_start} → {selectedDataset.date_end} ·{' '}
                  {selectedDataset.n_bars} bars · Ann={selectedDataset.annualization_factor}
                </div>
              )}
            </div>
          </div>

          {/* Numeric & Preset Parameter Grid */}
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
            <div>
              <label className="mb-1 block text-[11px] font-medium text-slate-400">
                Cost Preset
              </label>
              <select
                aria-label="Cost Preset"
                value={costPreset}
                onChange={(e) => setCostPreset(e.target.value as CostPreset)}
                className="w-full rounded-md border border-slate-700 bg-[#0B1120] px-2.5 py-1.5 text-xs text-slate-100 focus:border-emerald-500 focus:outline-none"
              >
                <option value="auto">auto</option>
                <option value="equities_large_cap">equities_large_cap</option>
                <option value="equities_small_cap">equities_small_cap</option>
                <option value="crypto_cex_spot">crypto_cex_spot</option>
                <option value="crypto_cex_perp">crypto_cex_perp</option>
              </select>
            </div>

            <div>
              <label className="mb-1 block text-[11px] font-medium text-slate-400">
                Order Type
              </label>
              <select
                aria-label="Order Type"
                value={orderType}
                onChange={(e) => setOrderType(e.target.value as OrderType)}
                className="w-full rounded-md border border-slate-700 bg-[#0B1120] px-2.5 py-1.5 text-xs text-slate-100 focus:border-emerald-500 focus:outline-none"
              >
                <option value="market">market (taker)</option>
                <option value="limit">limit (maker)</option>
              </select>
            </div>

            <div>
              <label className="mb-1 block text-[11px] font-medium text-slate-400">
                Cost Multiplier
              </label>
              <input
                type="number"
                step="any"
                min="0"
                aria-label="Cost Multiplier"
                value={costMultiplier}
                onChange={(e) => setCostMultiplier(Number(e.target.value))}
                className="w-full rounded-md border border-slate-700 bg-[#0B1120] px-2.5 py-1.5 font-mono text-xs text-slate-100 tabular-nums focus:border-emerald-500 focus:outline-none"
              />
            </div>

            <div>
              <label className="mb-1 block text-[11px] font-medium text-slate-400">
                Initial Capital ($)
              </label>
              <input
                type="number"
                step="any"
                min="100"
                aria-label="Initial Capital"
                value={initialCapital}
                onChange={(e) => setInitialCapital(Number(e.target.value))}
                className="w-full rounded-md border border-slate-700 bg-[#0B1120] px-2.5 py-1.5 font-mono text-xs text-slate-100 tabular-nums focus:border-emerald-500 focus:outline-none"
              />
            </div>

            <div>
              <label className="mb-1 block text-[11px] font-medium text-slate-400">
                RNG Seed
              </label>
              <input
                type="number"
                aria-label="RNG Seed"
                value={seed}
                onChange={(e) => setSeed(Number(e.target.value))}
                className="w-full rounded-md border border-slate-700 bg-[#0B1120] px-2.5 py-1.5 font-mono text-xs text-slate-100 tabular-nums focus:border-emerald-500 focus:outline-none"
              />
            </div>

            <div>
              <label className="mb-1 block text-[11px] font-medium text-slate-400">
                MCPT Permutations
              </label>
              <input
                type="number"
                min="10"
                max="5000"
                aria-label="MCPT Permutations"
                value={nPermutations}
                onChange={(e) => setNPermutations(Number(e.target.value))}
                className="w-full rounded-md border border-slate-700 bg-[#0B1120] px-2.5 py-1.5 font-mono text-xs text-slate-100 tabular-nums focus:border-emerald-500 focus:outline-none"
              />
            </div>

            <div>
              <label className="mb-1 block text-[11px] font-medium text-slate-400">
                DSR Trials (N)
              </label>
              <input
                type="number"
                min="1"
                aria-label="DSR Trials"
                value={nTrials}
                onChange={(e) => setNTrials(Number(e.target.value))}
                className="w-full rounded-md border border-slate-700 bg-[#0B1120] px-2.5 py-1.5 font-mono text-xs text-slate-100 tabular-nums focus:border-emerald-500 focus:outline-none"
              />
            </div>

            <div>
              <label className="mb-1 block text-[11px] font-medium text-slate-400">
                WFO Mode
              </label>
              <select
                aria-label="WFO Mode"
                disabled={!runWfo}
                value={wfoMode}
                onChange={(e) => setWfoMode(e.target.value as WfoMode)}
                className="w-full rounded-md border border-slate-700 bg-[#0B1120] px-2.5 py-1.5 text-xs text-slate-100 disabled:opacity-50 focus:border-emerald-500 focus:outline-none"
              >
                <option value="rolling">rolling</option>
                <option value="anchored">anchored</option>
              </select>
            </div>

            <div>
              <label className="mb-1 block text-[11px] font-medium text-slate-400">
                Risk-Free Rate
              </label>
              <input
                type="number"
                step="any"
                aria-label="Risk-Free Rate"
                value={riskFreeRate}
                onChange={(e) => setRiskFreeRate(Number(e.target.value))}
                className="w-full rounded-md border border-slate-700 bg-[#0B1120] px-2.5 py-1.5 font-mono text-xs text-slate-100 tabular-nums focus:border-emerald-500 focus:outline-none"
              />
            </div>

            <div className="flex flex-col justify-end gap-1.5 pb-1">
              <label className="inline-flex items-center gap-2 text-xs text-slate-300 cursor-pointer">
                <input
                  type="checkbox"
                  checked={runWfo}
                  onChange={(e) => setRunWfo(e.target.checked)}
                  className="rounded border-slate-600 bg-[#0B1120] text-emerald-500"
                />
                Run WFO &amp; PBO
              </label>
              <label className="inline-flex items-center gap-2 text-xs text-slate-300 cursor-pointer">
                <input
                  type="checkbox"
                  checked={runCausalPrefix}
                  onChange={(e) => setRunCausalPrefix(e.target.checked)}
                  className="rounded border-slate-600 bg-[#0B1120] text-emerald-500"
                />
                Causal Prefix Test
              </label>
            </div>
          </div>

          {/* Strategy Params JSON + Submit */}
          <div className="flex flex-col gap-3 sm:flex-row sm:items-end">
            <div className="flex-1">
              <label className="mb-1 block text-[11px] font-medium text-slate-400">
                Strategy Parameters Override (JSON)
              </label>
              <textarea
                rows={2}
                aria-label="Strategy Parameters JSON"
                value={strategyParamsText}
                onChange={(e) => setStrategyParamsText(e.target.value)}
                spellCheck={false}
                className="w-full rounded-md border border-slate-700 bg-[#060913] px-3 py-1.5 font-mono text-xs text-slate-200 focus:border-emerald-500 focus:outline-none"
              />
            </div>

            <button
              type="submit"
              disabled={launching || loadingInit || !selectedStrategyId || !selectedDatasetId}
              className="inline-flex h-10 items-center justify-center gap-2 rounded-lg bg-emerald-600 px-5 text-xs font-semibold text-white shadow-lg shadow-emerald-950/50 transition hover:bg-emerald-500 disabled:cursor-not-allowed disabled:opacity-50"
            >
              {launching ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <Play className="h-4 w-4" />
              )}
              {launching ? 'Launching Audit...' : 'Run Red-Team Audit'}
            </button>
          </div>
        </form>

        {/* Recent Audits Panel */}
        <div className="rounded-xl border border-slate-800 bg-[#111827] p-4 flex flex-col xl:col-span-4">
          <div className="mb-3 flex items-center justify-between border-b border-slate-800 pb-2.5">
            <div className="flex items-center gap-2">
              <Clock className="h-4 w-4 text-slate-400" />
              <h3 className="text-sm font-semibold text-slate-100">Recent Audit Runs</h3>
            </div>
            <button
              type="button"
              onClick={() => void loadWorkspaceData()}
              className="rounded p-1 text-slate-400 hover:bg-slate-800 hover:text-slate-200"
              title="Refresh audit history"
            >
              <RefreshCw className="h-3.5 w-3.5" />
            </button>
          </div>

          {recentAudits.length === 0 ? (
            <div className="flex flex-1 items-center justify-center rounded-lg border border-dashed border-slate-800 p-6 text-center text-xs text-slate-500">
              No audit runs recorded yet. Launch a strategy audit to inspect results.
            </div>
          ) : (
            <div className="max-h-72 space-y-2 overflow-y-auto pr-1">
              {recentAudits.map((run) => {
                const isSelected = activeAudit?.id === run.id;
                return (
                  <button
                    key={run.id}
                    type="button"
                    onClick={() => handleSelectAuditRun(run.id)}
                    className={`w-full rounded-lg border p-2.5 text-left transition ${
                      isSelected
                        ? 'border-emerald-500/50 bg-emerald-500/10'
                        : 'border-slate-800 bg-[#0B1120] hover:border-slate-700'
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="truncate font-mono text-xs font-semibold text-slate-100">
                        {run.strategy_name}
                      </span>
                      {run.verdict ? (
                        <span
                          className={`rounded border px-1.5 py-0.5 font-mono text-[10px] font-semibold ${
                            VERDICT_BADGE[run.verdict]
                          }`}
                        >
                          {run.verdict}
                        </span>
                      ) : (
                        <span className="rounded border border-cyan-500/30 bg-cyan-500/10 px-1.5 py-0.5 font-mono text-[10px] text-cyan-300">
                          {run.status}
                        </span>
                      )}
                    </div>
                    <div className="mt-1 flex items-center justify-between text-[11px] text-slate-400">
                      <span className="truncate">{run.dataset_name}</span>
                      <span className="font-mono">{fmtTimestamp(run.created_at).slice(0, 16)}</span>
                    </div>
                  </button>
                );
              })}
            </div>
          )}
        </div>
      </div>

      {/* Active Audit Status / Live Polling Banner */}
      {activeAudit && isPolling && (
        <div className="flex items-center justify-between rounded-xl border border-cyan-500/40 bg-cyan-500/10 px-4 py-3 text-xs text-cyan-200">
          <div className="flex items-center gap-3">
            <Loader2 className="h-4 w-4 animate-spin text-cyan-400" />
            <div>
              <div className="font-semibold">
                Audit {activeAudit.status}: {activeAudit.strategy_name} on{' '}
                {activeAudit.dataset_name}
              </div>
              <div className="text-cyan-300/80">
                Running AST static analyzer, sandbox execution, causal prefix check, WFO/PBO, MCPT &amp;
                DSR...
              </div>
            </div>
          </div>
          <span className="font-mono text-[11px] text-cyan-300">ID: {activeAudit.id.slice(0, 8)}</span>
        </div>
      )}

      {activeAudit && activeAudit.status === 'FAILED' && (
        <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 p-4 text-xs text-rose-200">
          <div className="flex items-center gap-2 font-semibold text-rose-400">
            <ShieldAlert className="h-4 w-4" />
            Audit Execution Failed
          </div>
          <p className="mt-1 font-mono text-rose-200/90">
            {activeAudit.error_message ?? 'Unknown execution error.'}
          </p>
        </div>
      )}

      {/* Completed Audit Results Dashboard */}
      {activeAudit && activeAudit.status === 'COMPLETED' && report && (
        <div className="space-y-5">
          {/* Verdict Header */}
          <div className="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-slate-800 bg-[#111827] p-4">
            <div className="flex items-center gap-3">
              {report.verdict === 'PASS' ? (
                <CheckCircle2 className="h-7 w-7 text-emerald-400" />
              ) : report.verdict === 'WARNING' ? (
                <AlertCircle className="h-7 w-7 text-amber-400" />
              ) : (
                <ShieldAlert className="h-7 w-7 text-rose-400" />
              )}
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <h2 className="text-base font-bold text-slate-100">
                    {report.metadata.strategy_name}
                  </h2>
                  <span
                    className={`rounded border px-2 py-0.5 font-mono text-xs font-bold ${
                      VERDICT_BADGE[report.verdict]
                    }`}
                  >
                    VERDICT: {report.verdict}
                  </span>
                </div>
                <div className="mt-0.5 flex flex-wrap items-center gap-x-4 gap-y-1 font-mono text-[11px] text-slate-400">
                  <span>Dataset: {report.metadata.dataset_name}</span>
                  <span>Preset: {report.metadata.cost_preset} ({report.metadata.cost_multiplier}x)</span>
                  <span>Seed: {report.metadata.seed}</span>
                  <span>Schema: v{report.schema_version}</span>
                </div>
              </div>
            </div>

            <div className="text-right font-mono text-[11px] text-slate-400">
              <div>Strategy SHA: {report.metadata.strategy_hash.slice(0, 12)}</div>
              <div>Dataset SHA: {report.metadata.dataset_checksum.slice(0, 12)}</div>
            </div>
          </div>

          {/* Side-by-Side Comparison KPI Strip */}
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-5">
            {/* CAGR */}
            <div className="rounded-xl border border-slate-800 bg-[#111827] p-3.5 tabular-nums">
              <div className="text-[11px] uppercase tracking-wider text-slate-400">
                CAGR (Naive → Realistic)
              </div>
              <div className="mt-1.5 flex items-baseline justify-between font-mono">
                <span className="text-sm text-amber-400">
                  {fmtSignedPercent(report.naive_metrics.cagr)}
                </span>
                <span className="text-slate-500">→</span>
                <span
                  className={`text-base font-bold ${
                    report.realistic_metrics.cagr >= 0 ? 'text-emerald-400' : 'text-rose-400'
                  }`}
                >
                  {fmtSignedPercent(report.realistic_metrics.cagr)}
                </span>
              </div>
              <div className="mt-1 font-mono text-[11px] text-rose-400">
                Delta: {fmtSignedPercent(report.delta_summary.cagr_delta)}
              </div>
            </div>

            {/* Sharpe + Lo */}
            <div className="rounded-xl border border-slate-800 bg-[#111827] p-3.5 tabular-nums">
              <div className="text-[11px] uppercase tracking-wider text-slate-400">
                Sharpe (Naive → Realistic)
              </div>
              <div className="mt-1.5 flex items-baseline justify-between font-mono">
                <span className="text-sm text-amber-400">
                  {fmtNumber(report.naive_metrics.sharpe, 2)}
                </span>
                <span className="text-slate-500">→</span>
                <span className="text-base font-bold text-emerald-400">
                  {fmtNumber(report.realistic_metrics.sharpe, 2)}
                </span>
              </div>
              <div className="mt-1 font-mono text-[11px] text-slate-400">
                Lo (2002): {fmtNumber(report.realistic_metrics.sharpe_lo, 2)}
                {report.realistic_metrics.autocorrelation_inflation_flag && (
                  <span className="ml-1.5 text-amber-400">· AC Inflated</span>
                )}
              </div>
            </div>

            {/* Max Drawdown */}
            <div className="rounded-xl border border-slate-800 bg-[#111827] p-3.5 tabular-nums">
              <div className="text-[11px] uppercase tracking-wider text-slate-400">
                Max Drawdown
              </div>
              <div className="mt-1.5 flex items-baseline justify-between font-mono">
                <span className="text-sm text-amber-400">
                  {fmtPercent(report.naive_metrics.max_drawdown)}
                </span>
                <span className="text-slate-500">→</span>
                <span className="text-base font-bold text-rose-400">
                  {fmtPercent(report.realistic_metrics.max_drawdown)}
                </span>
              </div>
              <div className="mt-1 font-mono text-[11px] text-slate-400">
                Calmar: {fmtNumber(report.realistic_metrics.calmar, 2)} · Sortino:{' '}
                {fmtNumber(report.realistic_metrics.sortino, 2)}
              </div>
            </div>

            {/* Turnover & Cost Drag */}
            <div className="rounded-xl border border-slate-800 bg-[#111827] p-3.5 tabular-nums">
              <div className="text-[11px] uppercase tracking-wider text-slate-400">
                Turnover &amp; Friction
              </div>
              <div className="mt-1.5 font-mono text-base font-bold text-slate-100">
                {fmtNumber(report.realistic_metrics.turnover_one_way_annual, 1)}x / yr
              </div>
              <div className="mt-1 font-mono text-[11px] text-rose-400">
                Drag: {fmtSignedPercent(report.cost_attribution.net_return - report.cost_attribution.gross_return)}
              </div>
            </div>

            {/* MCPT & DSR */}
            <div className="rounded-xl border border-slate-800 bg-[#111827] p-3.5 tabular-nums">
              <div className="text-[11px] uppercase tracking-wider text-slate-400">
                Statistical Edge
              </div>
              <div className="mt-1.5 flex items-baseline justify-between font-mono text-sm">
                <span
                  className={
                    report.mcpt_summary.p_value <= 0.05 ? 'text-emerald-400' : 'text-rose-400'
                  }
                >
                  MCPT p={report.mcpt_summary.p_value.toFixed(3)}
                </span>
                <span className="text-cyan-400">
                  DSR {fmtPercent(report.dsr_summary.dsr, 1)}
                </span>
              </div>
              <div className="mt-1 font-mono text-[11px] text-slate-400">
                Findings: {report.findings.length} · N={report.realistic_metrics.n_bars} bars
              </div>
            </div>
          </div>

          {/* Edge-case diagnostic flags if triggered */}
          {(report.realistic_metrics.ruin ||
            report.realistic_metrics.zero_volatility ||
            report.realistic_metrics.zero_drawdown ||
            report.realistic_metrics.low_sample_size) && (
            <div className="flex flex-wrap items-center gap-2 rounded-lg border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-xs text-amber-300">
              <Activity className="h-4 w-4 text-amber-400" />
              <span className="font-semibold">Engine Diagnostic Flags:</span>
              {report.realistic_metrics.ruin && (
                <span className="rounded bg-rose-500/20 px-2 py-0.5 font-mono text-[11px] text-rose-300">
                  RUIN (NAV ≤ 0)
                </span>
              )}
              {report.realistic_metrics.zero_volatility && (
                <span className="rounded bg-slate-800 px-2 py-0.5 font-mono text-[11px]">
                  ZERO_VOLATILITY (Sharpe = N/A)
                </span>
              )}
              {report.realistic_metrics.zero_drawdown && (
                <span className="rounded bg-slate-800 px-2 py-0.5 font-mono text-[11px]">
                  ZERO_DRAWDOWN (Calmar = N/A)
                </span>
              )}
              {report.realistic_metrics.low_sample_size && (
                <span className="rounded bg-slate-800 px-2 py-0.5 font-mono text-[11px]">
                  LOW_SAMPLE_SIZE (&lt;30 bars)
                </span>
              )}
            </div>
          )}

          {/* Result Sub-Navigation Tabs */}
          <div className="flex flex-wrap gap-2 border-b border-slate-800 pb-2">
            {(
              [
                ['curves', 'Equity & Drawdown'],
                ['findings', `Red-Team Findings (${report.findings.length})`],
                ['costs', 'Costs & Capacity'],
                ['stats', 'WFO / MCPT / DSR'],
                ['report', 'Audit Report Export'],
              ] as Array<[ResultTab, string]>
            ).map(([tabKey, label]) => (
              <button
                key={tabKey}
                type="button"
                onClick={() => setActiveTab(tabKey)}
                className={`rounded-md px-3 py-1.5 text-xs font-medium transition ${
                  activeTab === tabKey
                    ? 'bg-emerald-500/15 text-emerald-400 border border-emerald-500/40'
                    : 'text-slate-400 hover:bg-slate-800/60 hover:text-slate-200 border border-transparent'
                }`}
              >
                {label}
              </button>
            ))}
          </div>

          {activeTab === 'curves' && (
            <div className="space-y-4">
              <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
                <EquityCurveChart
                  data={report.equity_curve}
                  initialCapital={report.metadata.initial_capital}
                  naiveCagr={report.naive_metrics.cagr}
                  realisticCagr={report.realistic_metrics.cagr}
                />
                <DrawdownChart
                  data={report.equity_curve}
                  naiveMaxDd={report.naive_metrics.max_drawdown}
                  realisticMaxDd={report.realistic_metrics.max_drawdown}
                />
              </div>

              {/* Full Side-by-Side Metrics Matrix */}
              <div className="rounded-xl border border-slate-800 bg-[#111827] p-4">
                <h3 className="mb-3 text-sm font-semibold text-slate-100">
                  Naive vs. Realistic Metrics Breakdown
                </h3>
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs tabular-nums">
                    <thead className="border-b border-slate-800 text-slate-400">
                      <tr>
                        <th className="py-2 font-medium">Metric</th>
                        <th className="py-2 font-medium">Naive (0-Cost / t=0)</th>
                        <th className="py-2 font-medium">Realistic (PIT / t+1 / Friction)</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-800/70 font-mono">
                      <tr>
                        <td className="py-2 font-sans text-slate-300">Total Return</td>
                        <td className="py-2 text-amber-400">
                          {fmtSignedPercent(report.naive_metrics.total_return)}
                        </td>
                        <td className="py-2 text-emerald-400">
                          {fmtSignedPercent(report.realistic_metrics.total_return)}
                        </td>
                      </tr>
                      <tr>
                        <td className="py-2 font-sans text-slate-300">CAGR</td>
                        <td className="py-2 text-amber-400">
                          {fmtSignedPercent(report.naive_metrics.cagr)}
                        </td>
                        <td className="py-2 text-emerald-400">
                          {fmtSignedPercent(report.realistic_metrics.cagr)}
                        </td>
                      </tr>
                      <tr>
                        <td className="py-2 font-sans text-slate-300">Annualized Sharpe</td>
                        <td className="py-2 text-amber-400">
                          {fmtNumber(report.naive_metrics.sharpe, 3)}
                        </td>
                        <td className="py-2 text-emerald-400">
                          {fmtNumber(report.realistic_metrics.sharpe, 3)}
                        </td>
                      </tr>
                      <tr>
                        <td className="py-2 font-sans text-slate-300">Lo (2002) Sharpe</td>
                        <td className="py-2 text-amber-400">
                          {fmtNumber(report.naive_metrics.sharpe_lo, 3)}
                        </td>
                        <td className="py-2 text-emerald-400">
                          {fmtNumber(report.realistic_metrics.sharpe_lo, 3)}
                        </td>
                      </tr>
                      <tr>
                        <td className="py-2 font-sans text-slate-300">Sortino Ratio</td>
                        <td className="py-2 text-amber-400">
                          {fmtNumber(report.naive_metrics.sortino, 3)}
                        </td>
                        <td className="py-2 text-emerald-400">
                          {fmtNumber(report.realistic_metrics.sortino, 3)}
                        </td>
                      </tr>
                      <tr>
                        <td className="py-2 font-sans text-slate-300">Max Drawdown</td>
                        <td className="py-2 text-amber-400">
                          {fmtPercent(report.naive_metrics.max_drawdown)}
                        </td>
                        <td className="py-2 text-rose-400">
                          {fmtPercent(report.realistic_metrics.max_drawdown)}
                        </td>
                      </tr>
                      <tr>
                        <td className="py-2 font-sans text-slate-300">Calmar Ratio</td>
                        <td className="py-2 text-amber-400">
                          {fmtNumber(report.naive_metrics.calmar, 3)}
                        </td>
                        <td className="py-2 text-emerald-400">
                          {fmtNumber(report.realistic_metrics.calmar, 3)}
                        </td>
                      </tr>
                      <tr>
                        <td className="py-2 font-sans text-slate-300">Ulcer Index</td>
                        <td className="py-2 text-slate-300">
                          {fmtNumber(report.naive_metrics.ulcer_index, 4)}
                        </td>
                        <td className="py-2 text-slate-300">
                          {fmtNumber(report.realistic_metrics.ulcer_index, 4)}
                        </td>
                      </tr>
                      <tr>
                        <td className="py-2 font-sans text-slate-300">Daily / Annual Turnover</td>
                        <td className="py-2 text-slate-300">
                          {fmtPercent(report.naive_metrics.turnover_one_way_daily)} /{' '}
                          {fmtNumber(report.naive_metrics.turnover_one_way_annual, 1)}x
                        </td>
                        <td className="py-2 text-slate-300">
                          {fmtPercent(report.realistic_metrics.turnover_one_way_daily)} /{' '}
                          {fmtNumber(report.realistic_metrics.turnover_one_way_annual, 1)}x
                        </td>
                      </tr>
                    </tbody>
                  </table>
                </div>
              </div>
            </div>
          )}

          {activeTab === 'findings' && <FindingsPanel findings={report.findings} />}

          {activeTab === 'costs' && (
            <CostAttributionPanel
              costAttribution={report.cost_attribution}
              stressSweep={report.cost_stress_sweep}
              capacityCurve={report.aum_capacity_curve}
              capacityCeilingAum={report.capacity_ceiling_aum}
              initialCapital={report.metadata.initial_capital}
            />
          )}

          {activeTab === 'stats' && (
            <StatisticalValidationPanel
              wfoSummary={report.wfo_summary}
              mcptSummary={report.mcpt_summary}
              dsrSummary={report.dsr_summary}
              survivorshipSummary={report.survivorship_summary}
            />
          )}

          {activeTab === 'report' && <ReportViewer audit={activeAudit} />}
        </div>
      )}

      <StrategyUploadModal
        isOpen={modalOpen}
        initialTab={modalInitialTab}
        onClose={() => setModalOpen(false)}
        onStrategyCreated={(created) => {
          setStrategies((prev) => [created, ...prev]);
          setSelectedStrategyId(created.id);
          setStrategyParamsText(JSON.stringify(created.default_params ?? {}, null, 2));
        }}
        onDatasetUploaded={(uploaded) => {
          setDatasets((prev) => [uploaded, ...prev]);
          setSelectedDatasetId(uploaded.id);
        }}
      />
    </div>
  );
};
