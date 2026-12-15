import React, { useEffect, useState } from 'react';
import { BarChart3, Layers, ShieldCheck, Terminal } from 'lucide-react';
import { apiClient } from './api/client';
import { AuditWorkspace } from './pages/AuditWorkspace';
import { BenchmarkSummary } from './pages/BenchmarkSummary';
import { StrategyCatalog } from './pages/StrategyCatalog';
import type { HealthOut } from './types/audit';

type PageTab = 'workspace' | 'catalog' | 'benchmark';

export const App: React.FC = () => {
  const [activePage, setActivePage] = useState<PageTab>('workspace');
  const [selectedStrategyId, setSelectedStrategyId] = useState<string | null>(null);
  const [health, setHealth] = useState<HealthOut | null>(null);

  useEffect(() => {
    let mounted = true;
    apiClient
      .getHealth()
      .then((res) => {
        if (mounted) setHealth(res);
      })
      .catch(() => {
        if (mounted) {
          setHealth({ status: 'error', database: 'error', version: '1.0.0' });
        }
      });
    return () => {
      mounted = false;
    };
  }, []);

  const handleAuditStrategyFromCatalog = (strategyId: string) => {
    setSelectedStrategyId(strategyId);
    setActivePage('workspace');
  };

  return (
    <div className="min-h-screen bg-[#0B1120] text-slate-100 flex flex-col">
      {/* Top Institutional Navigation Bar */}
      <header className="sticky top-0 z-30 border-b border-slate-800 bg-[#0B1120]/95 backdrop-blur">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-4 px-4 py-3 sm:px-6">
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg border border-emerald-500/40 bg-emerald-500/10 text-emerald-400">
              <ShieldCheck className="h-5 w-5" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <span className="font-mono text-sm font-bold tracking-tight text-slate-100">
                  QuantCheck
                </span>
                <span className="rounded border border-slate-700 bg-slate-800 px-1.5 py-0.5 font-mono text-[10px] text-slate-300">
                  RED-TEAM v1.0
                </span>
              </div>
              <p className="text-[11px] text-slate-400">
                Adversarial Backtesting &amp; Quantitative Audit Terminal
              </p>
            </div>
          </div>

          {/* Primary Tabs */}
          <nav aria-label="Primary Navigation" className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={() => setActivePage('workspace')}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium transition ${
                activePage === 'workspace'
                  ? 'bg-emerald-500/15 text-emerald-400 border border-emerald-500/40'
                  : 'text-slate-400 hover:bg-slate-800/60 hover:text-slate-100 border border-transparent'
              }`}
            >
              <Terminal className="h-3.5 w-3.5" />
              Audit Workspace
            </button>
            <button
              type="button"
              onClick={() => setActivePage('catalog')}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium transition ${
                activePage === 'catalog'
                  ? 'bg-emerald-500/15 text-emerald-400 border border-emerald-500/40'
                  : 'text-slate-400 hover:bg-slate-800/60 hover:text-slate-100 border border-transparent'
              }`}
            >
              <Layers className="h-3.5 w-3.5" />
              Strategy Catalog
            </button>
            <button
              type="button"
              onClick={() => setActivePage('benchmark')}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium transition ${
                activePage === 'benchmark'
                  ? 'bg-emerald-500/15 text-emerald-400 border border-emerald-500/40'
                  : 'text-slate-400 hover:bg-slate-800/60 hover:text-slate-100 border border-transparent'
              }`}
            >
              <BarChart3 className="h-3.5 w-3.5" />
              18-Strategy Benchmark
            </button>
          </nav>

          {/* API Health Pill */}
          <div className="flex items-center gap-2 font-mono text-[11px]">
            <span
              className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 ${
                health?.status === 'ok' && health.database === 'connected'
                  ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-400'
                  : health === null
                  ? 'border-slate-700 bg-slate-800 text-slate-400'
                  : 'border-amber-500/30 bg-amber-500/10 text-amber-400'
              }`}
            >
              <span
                className={`h-1.5 w-1.5 rounded-full ${
                  health?.status === 'ok' && health.database === 'connected'
                    ? 'bg-emerald-400'
                    : health === null
                    ? 'bg-slate-400'
                    : 'bg-amber-400'
                }`}
              />
              {health === null
                ? 'API: Checking...'
                : health.status === 'ok'
                ? `API: OK · DB: ${health.database}`
                : 'API: Offline'}
            </span>
          </div>
        </div>
      </header>

      {/* Main Content */}
      <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-6 sm:px-6">
        {activePage === 'workspace' && (
          <AuditWorkspace preselectedStrategyId={selectedStrategyId} />
        )}
        {activePage === 'catalog' && (
          <StrategyCatalog onAuditStrategy={handleAuditStrategyFromCatalog} />
        )}
        {activePage === 'benchmark' && <BenchmarkSummary />}
      </main>
    </div>
  );
};

export default App;
