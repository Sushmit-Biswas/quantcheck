import React, { useMemo, useState } from 'react';
import { AlertTriangle, CheckCircle2, Filter, Search, ShieldAlert } from 'lucide-react';
import type { FindingOut, FindingSeverity } from '../types/audit';

interface FindingsPanelProps {
  findings: FindingOut[];
}

const SEVERITY_ORDER: Record<FindingSeverity, number> = {
  CRITICAL: 0,
  HIGH: 1,
  MEDIUM: 2,
  LOW: 3,
  INFO: 4,
};

const SEVERITY_STYLES: Record<FindingSeverity, string> = {
  CRITICAL: 'bg-rose-500/15 text-rose-400 border-rose-500/40',
  HIGH: 'bg-orange-500/15 text-orange-400 border-orange-500/40',
  MEDIUM: 'bg-amber-500/15 text-amber-400 border-amber-500/40',
  LOW: 'bg-sky-500/15 text-sky-400 border-sky-500/40',
  INFO: 'bg-slate-700/40 text-slate-300 border-slate-600/50',
};

const CATEGORIES = ['ALL', 'AST', 'CAUSAL', 'SURVIVORSHIP', 'OVERFITTING', 'MCPT', 'DSR', 'LIQUIDITY'];
const SEVERITIES: Array<'ALL' | FindingSeverity> = ['ALL', 'CRITICAL', 'HIGH', 'MEDIUM', 'LOW', 'INFO'];

export const FindingsPanel: React.FC<FindingsPanelProps> = ({ findings }) => {
  const [categoryFilter, setCategoryFilter] = useState<string>('ALL');
  const [severityFilter, setSeverityFilter] = useState<'ALL' | FindingSeverity>('ALL');
  const [searchQuery, setSearchQuery] = useState<string>('');

  const countsBySeverity = useMemo(() => {
    const counts: Record<FindingSeverity, number> = {
      CRITICAL: 0,
      HIGH: 0,
      MEDIUM: 0,
      LOW: 0,
      INFO: 0,
    };
    for (const f of findings) {
      counts[f.severity] = (counts[f.severity] ?? 0) + 1;
    }
    return counts;
  }, [findings]);

  const filtered = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return [...findings]
      .filter((f) => (categoryFilter === 'ALL' ? true : f.category.toUpperCase() === categoryFilter))
      .filter((f) => (severityFilter === 'ALL' ? true : f.severity === severityFilter))
      .filter((f) => {
        if (!q) return true;
        return (
          f.rule_id.toLowerCase().includes(q) ||
          f.message.toLowerCase().includes(q) ||
          f.category.toLowerCase().includes(q) ||
          (f.snippet?.toLowerCase().includes(q) ?? false)
        );
      })
      .sort((a, b) => (SEVERITY_ORDER[a.severity] ?? 9) - (SEVERITY_ORDER[b.severity] ?? 9));
  }, [findings, categoryFilter, severityFilter, searchQuery]);

  return (
    <div className="rounded-xl border border-slate-800 bg-[#111827] p-4 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <ShieldAlert className="h-4 w-4 text-rose-400" />
          <h3 className="text-sm font-semibold text-slate-100">
            Red-Team Findings ({findings.length})
          </h3>
        </div>
        <div className="flex flex-wrap items-center gap-2 text-[11px] font-mono tabular-nums">
          <span className="rounded border border-rose-500/30 bg-rose-500/10 px-2 py-0.5 text-rose-400">
            CRITICAL: {countsBySeverity.CRITICAL}
          </span>
          <span className="rounded border border-orange-500/30 bg-orange-500/10 px-2 py-0.5 text-orange-400">
            HIGH: {countsBySeverity.HIGH}
          </span>
          <span className="rounded border border-amber-500/30 bg-amber-500/10 px-2 py-0.5 text-amber-400">
            MEDIUM: {countsBySeverity.MEDIUM}
          </span>
          <span className="rounded border border-slate-700 bg-slate-800/80 px-2 py-0.5 text-slate-300">
            LOW/INFO: {countsBySeverity.LOW + countsBySeverity.INFO}
          </span>
        </div>
      </div>

      {/* Filters */}
      <div className="flex flex-wrap items-center gap-2 border-y border-slate-800 py-2.5">
        <div className="flex items-center gap-1.5 text-xs text-slate-400 mr-1">
          <Filter className="h-3.5 w-3.5" />
          <span>Filter:</span>
        </div>

        <select
          aria-label="Filter findings by category"
          value={categoryFilter}
          onChange={(e) => setCategoryFilter(e.target.value)}
          className="rounded-md border border-slate-700 bg-[#0B1120] px-2.5 py-1 text-xs text-slate-200 focus:border-emerald-500 focus:outline-none"
        >
          {CATEGORIES.map((cat) => (
            <option key={cat} value={cat}>
              Category: {cat}
            </option>
          ))}
        </select>

        <select
          aria-label="Filter findings by severity"
          value={severityFilter}
          onChange={(e) => setSeverityFilter(e.target.value as 'ALL' | FindingSeverity)}
          className="rounded-md border border-slate-700 bg-[#0B1120] px-2.5 py-1 text-xs text-slate-200 focus:border-emerald-500 focus:outline-none"
        >
          {SEVERITIES.map((sev) => (
            <option key={sev} value={sev}>
              Severity: {sev}
            </option>
          ))}
        </select>

        <div className="relative flex-1 min-w-[180px]">
          <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-500" />
          <input
            type="text"
            aria-label="Search findings"
            placeholder="Search rule_id, snippet, or message..."
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            className="w-full rounded-md border border-slate-700 bg-[#0B1120] py-1 pl-8 pr-3 text-xs text-slate-200 placeholder-slate-500 focus:border-emerald-500 focus:outline-none"
          />
        </div>
      </div>

      {/* Findings list */}
      {findings.length === 0 ? (
        <div className="flex items-center gap-3 rounded-lg border border-emerald-500/20 bg-emerald-500/5 p-4 text-xs text-emerald-300">
          <CheckCircle2 className="h-5 w-5 shrink-0 text-emerald-400" />
          <div>
            <div className="font-semibold">Zero Red-Team Findings Detected</div>
            <div className="text-emerald-400/80">
              No AST look-ahead leaks, causal prefix divergences, survivorship distortions, or
              statistical validation failures were flagged.
            </div>
          </div>
        </div>
      ) : filtered.length === 0 ? (
        <div className="rounded-lg border border-dashed border-slate-800 p-6 text-center text-xs text-slate-400">
          No findings match the current filter criteria.
        </div>
      ) : (
        <div className="space-y-3">
          {filtered.map((finding) => (
            <div
              key={finding.id}
              className="rounded-lg border border-slate-800 bg-[#0B1120] p-3.5 space-y-2"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <span
                    className={`inline-flex items-center gap-1 rounded border px-2 py-0.5 font-mono text-[11px] font-semibold ${
                      SEVERITY_STYLES[finding.severity] ?? SEVERITY_STYLES.INFO
                    }`}
                  >
                    <AlertTriangle className="h-3 w-3" />
                    {finding.severity}
                  </span>
                  <span className="rounded border border-slate-700 bg-slate-800 px-2 py-0.5 font-mono text-[11px] text-cyan-300">
                    {finding.category}
                  </span>
                  <span className="font-mono text-xs font-semibold text-slate-100">
                    {finding.rule_id}
                  </span>
                </div>

                {finding.line !== null && (
                  <span className="rounded bg-slate-800/80 px-2 py-0.5 font-mono text-[11px] text-slate-400 tabular-nums">
                    Line {finding.line}
                    {finding.col !== null ? `:${finding.col}` : ''}
                  </span>
                )}
              </div>

              <p className="text-xs leading-relaxed text-slate-200">{finding.message}</p>

              {finding.snippet && (
                <pre className="overflow-x-auto rounded border border-slate-800 bg-[#060913] p-2.5 font-mono text-[11px] text-amber-300">
                  <code>{finding.snippet}</code>
                </pre>
              )}

              <div className="rounded border border-emerald-500/20 bg-emerald-500/5 px-3 py-2 text-xs text-emerald-300">
                <span className="font-semibold text-emerald-400">Remediation: </span>
                {finding.remediation}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
};
