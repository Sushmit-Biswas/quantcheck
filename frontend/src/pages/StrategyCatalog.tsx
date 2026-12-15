import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Code2, Play, Plus, Search } from 'lucide-react';
import { apiClient } from '../api/client';
import { StrategyUploadModal } from '../components/StrategyUploadModal';
import type { StrategyOut } from '../types/audit';

interface StrategyCatalogProps {
  onAuditStrategy: (strategyId: string) => void;
}

const TYPE_STYLES: Record<string, string> = {
  builtin_clean: 'border-emerald-500/40 bg-emerald-500/15 text-emerald-400',
  builtin_leaky: 'border-rose-500/40 bg-rose-500/15 text-rose-400',
  builtin_flawed: 'border-amber-500/40 bg-amber-500/15 text-amber-400',
  custom: 'border-cyan-500/40 bg-cyan-500/15 text-cyan-400',
};

export const StrategyCatalog: React.FC<StrategyCatalogProps> = ({ onAuditStrategy }) => {
  const [strategies, setStrategies] = useState<StrategyOut[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [typeFilter, setTypeFilter] = useState<string>('ALL');
  const [search, setSearch] = useState<string>('');
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);
  const [modalOpen, setModalOpen] = useState<boolean>(false);

  const loadStrategies = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await apiClient.listStrategies();
      setStrategies(data);
      if (data.length > 0) {
        setSelectedId((prev) => prev ?? data[0].id);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load strategies.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadStrategies();
  }, [loadStrategies]);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return strategies
      .filter((s) => (typeFilter === 'ALL' ? true : s.strategy_type === typeFilter))
      .filter((s) => {
        if (!q) return true;
        return (
          s.name.toLowerCase().includes(q) || s.description.toLowerCase().includes(q)
        );
      });
  }, [strategies, typeFilter, search]);

  const selectedStrategy =
    strategies.find((s) => s.id === selectedId) ?? filtered[0] ?? null;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-800 bg-[#111827] p-4">
        <div>
          <h2 className="text-base font-semibold text-slate-100">Strategy Catalog</h2>
          <p className="text-xs text-slate-400">
            Browse built-in clean, AST-leaky, and statistically flawed strategies or register custom
            Python modules.
          </p>
        </div>
        <button
          type="button"
          onClick={() => setModalOpen(true)}
          className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-emerald-500"
        >
          <Plus className="h-3.5 w-3.5" />
          Create Strategy
        </button>
      </div>

      {error && (
        <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-4 py-2.5 text-xs text-rose-300">
          {error}
        </div>
      )}

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        {/* Strategy List */}
        <div className="rounded-xl border border-slate-800 bg-[#111827] p-4 space-y-3 lg:col-span-5">
          <div className="flex flex-wrap gap-2">
            <div className="relative flex-1 min-w-[160px]">
              <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-500" />
              <input
                type="text"
                placeholder="Search strategies..."
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                className="w-full rounded-md border border-slate-700 bg-[#0B1120] py-1.5 pl-8 pr-3 text-xs text-slate-200 focus:border-emerald-500 focus:outline-none"
              />
            </div>
            <select
              aria-label="Filter strategies by type"
              value={typeFilter}
              onChange={(e) => setTypeFilter(e.target.value)}
              className="rounded-md border border-slate-700 bg-[#0B1120] px-2.5 py-1.5 text-xs text-slate-200 focus:border-emerald-500 focus:outline-none"
            >
              <option value="ALL">All Types ({strategies.length})</option>
              <option value="builtin_clean">Clean</option>
              <option value="builtin_leaky">AST Leaky</option>
              <option value="builtin_flawed">Statistically Flawed</option>
              <option value="custom">Custom</option>
            </select>
          </div>

          {loading ? (
            <div className="py-12 text-center text-xs text-slate-400">Loading strategies...</div>
          ) : filtered.length === 0 ? (
            <div className="rounded-lg border border-dashed border-slate-800 p-6 text-center text-xs text-slate-500">
              No strategies found.
            </div>
          ) : (
            <div className="max-h-[540px] space-y-2 overflow-y-auto pr-1">
              {filtered.map((s) => (
                <button
                  key={s.id}
                  type="button"
                  onClick={() => setSelectedId(s.id)}
                  className={`w-full rounded-lg border p-3 text-left transition ${
                    selectedStrategy?.id === s.id
                      ? 'border-emerald-500/50 bg-emerald-500/10'
                      : 'border-slate-800 bg-[#0B1120] hover:border-slate-700'
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono text-xs font-semibold text-slate-100">
                      {s.name}
                    </span>
                    <span
                      className={`rounded border px-1.5 py-0.5 font-mono text-[10px] ${
                        TYPE_STYLES[s.strategy_type] ??
                        'border-slate-700 bg-slate-800 text-slate-300'
                      }`}
                    >
                      {s.strategy_type}
                    </span>
                  </div>
                  <p className="mt-1 line-clamp-2 text-xs text-slate-400">
                    {s.description || 'No description provided.'}
                  </p>
                </button>
              ))}
            </div>
          )}
        </div>

        {/* Code Inspector */}
        <div className="rounded-xl border border-slate-800 bg-[#111827] p-4 lg:col-span-7">
          {!selectedStrategy ? (
            <div className="flex h-80 items-center justify-center text-xs text-slate-500">
              Select a strategy to inspect its Python source code.
            </div>
          ) : (
            <div className="space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 pb-3">
                <div>
                  <div className="flex items-center gap-2">
                    <Code2 className="h-4 w-4 text-emerald-400" />
                    <h3 className="font-mono text-sm font-bold text-slate-100">
                      {selectedStrategy.name}
                    </h3>
                  </div>
                  <div className="mt-0.5 font-mono text-[11px] text-slate-400">
                    SHA-256: {selectedStrategy.code_sha256.slice(0, 16)}...
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => onAuditStrategy(selectedStrategy.id)}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-emerald-500"
                >
                  <Play className="h-3.5 w-3.5" />
                  Audit in Workspace
                </button>
              </div>

              {selectedStrategy.description && (
                <p className="text-xs text-slate-300">{selectedStrategy.description}</p>
              )}

              <div>
                <div className="mb-1 text-[11px] font-medium uppercase tracking-wider text-slate-400">
                  Python Source Code
                </div>
                <pre className="max-h-[420px] overflow-auto rounded-lg border border-slate-800 bg-[#060913] p-4 font-mono text-xs leading-relaxed text-emerald-300">
                  <code>{selectedStrategy.code}</code>
                </pre>
              </div>

              <div>
                <div className="mb-1 text-[11px] font-medium uppercase tracking-wider text-slate-400">
                  Default Parameters
                </div>
                <pre className="overflow-auto rounded-lg border border-slate-800 bg-[#060913] p-3 font-mono text-xs text-slate-300">
                  {JSON.stringify(selectedStrategy.default_params ?? {}, null, 2)}
                </pre>
              </div>
            </div>
          )}
        </div>
      </div>

      <StrategyUploadModal
        isOpen={modalOpen}
        initialTab="strategy"
        onClose={() => setModalOpen(false)}
        onStrategyCreated={(created) => {
          setStrategies((prev) => [created, ...prev]);
          setSelectedId(created.id);
        }}
      />
    </div>
  );
};
