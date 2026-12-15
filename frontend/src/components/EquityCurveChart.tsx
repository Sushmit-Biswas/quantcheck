import React from 'react';
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import type { EquityCurvePoint } from '../types/audit';
import { fmtCompactCurrency, fmtCurrency, fmtDateShort, fmtSignedPercent } from '../utils/format';

interface EquityCurveChartProps {
  data: EquityCurvePoint[];
  initialCapital?: number;
  naiveCagr?: number | null;
  realisticCagr?: number | null;
}

interface CustomTooltipProps {
  active?: boolean;
  payload?: Array<{
    name?: string;
    value?: number;
    dataKey?: string;
    color?: string;
    payload?: EquityCurvePoint;
  }>;
  label?: string;
}

const EquityTooltip: React.FC<CustomTooltipProps> = ({ active, payload, label }) => {
  if (!active || !payload || payload.length === 0) return null;
  const point = payload[0]?.payload;
  if (!point) return null;

  const spread = point.naive_equity - point.realistic_equity;

  return (
    <div className="rounded-lg border border-slate-700 bg-[#0B1120]/95 p-3 text-xs shadow-xl backdrop-blur">
      <div className="mb-1.5 font-mono text-[11px] text-slate-400">
        {fmtDateShort(label ?? point.timestamp)}
      </div>
      <div className="space-y-1 tabular-nums">
        <div className="flex items-center justify-between gap-4">
          <span className="flex items-center gap-1.5 text-amber-400">
            <span className="h-2 w-2 rounded-full bg-amber-400" />
            Naive Equity
          </span>
          <span className="font-mono font-semibold text-slate-100">
            {fmtCurrency(point.naive_equity)}
          </span>
        </div>
        <div className="flex items-center justify-between gap-4">
          <span className="flex items-center gap-1.5 text-emerald-400">
            <span className="h-2 w-2 rounded-full bg-emerald-400" />
            Realistic Equity
          </span>
          <span className="font-mono font-semibold text-slate-100">
            {fmtCurrency(point.realistic_equity)}
          </span>
        </div>
        <div className="mt-1 border-t border-slate-800 pt-1 flex items-center justify-between gap-4">
          <span className="text-slate-400">Illusion Gap</span>
          <span
            className={`font-mono font-medium ${
              spread > 0 ? 'text-rose-400' : 'text-emerald-400'
            }`}
          >
            {fmtCurrency(spread)}
          </span>
        </div>
      </div>
    </div>
  );
};

export const EquityCurveChart: React.FC<EquityCurveChartProps> = ({
  data,
  initialCapital = 100000,
  naiveCagr,
  realisticCagr,
}) => {
  return (
    <div className="rounded-xl border border-slate-800 bg-[#111827] p-4">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="text-sm font-semibold tracking-tight text-slate-100">
            Naive vs. Realistic Equity Curve
          </h3>
          <p className="text-xs text-slate-400">
            Same-bar zero-cost illusion vs. t+1 PIT execution with fees, spread, slippage &amp; impact
          </p>
        </div>
        <div className="flex items-center gap-3 text-xs tabular-nums">
          <span className="rounded bg-amber-500/10 px-2 py-0.5 font-mono text-amber-400 border border-amber-500/20">
            Naive CAGR: {fmtSignedPercent(naiveCagr)}
          </span>
          <span className="rounded bg-emerald-500/10 px-2 py-0.5 font-mono text-emerald-400 border border-emerald-500/20">
            Realistic CAGR: {fmtSignedPercent(realisticCagr)}
          </span>
        </div>
      </div>

      {data.length === 0 ? (
        <div className="flex h-64 items-center justify-center rounded-lg border border-dashed border-slate-800 text-xs text-slate-500">
          No equity curve observations available.
        </div>
      ) : (
        <div className="h-72 w-full">
          <ResponsiveContainer width="100%" height="100%" minWidth={240} minHeight={220}>
            <LineChart data={data} margin={{ top: 8, right: 12, left: 4, bottom: 4 }}>
              <CartesianGrid stroke="#1F2937" strokeDasharray="3 3" />
              <XAxis
                dataKey="timestamp"
                tickFormatter={(v: string) => fmtDateShort(v)}
                tick={{ fill: '#94A3B8', fontSize: 11 }}
                stroke="#334155"
                minTickGap={36}
              />
              <YAxis
                tickFormatter={(v: number) => fmtCompactCurrency(v)}
                tick={{ fill: '#94A3B8', fontSize: 11 }}
                stroke="#334155"
                width={68}
                domain={['auto', 'auto']}
              />
              <Tooltip content={<EquityTooltip />} />
              <Legend
                wrapperStyle={{ fontSize: '12px', paddingTop: '8px' }}
              />
              <ReferenceLine
                y={initialCapital}
                stroke="#475569"
                strokeDasharray="4 4"
                label={{
                  value: 'Initial NAV',
                  position: 'insideTopLeft',
                  fill: '#64748B',
                  fontSize: 10,
                }}
              />
              <Line
                type="monotone"
                dataKey="naive_equity"
                name="Naive (0-Cost / t=0)"
                stroke="#F59E0B"
                strokeWidth={2}
                strokeDasharray="5 3"
                dot={false}
                isAnimationActive={false}
              />
              <Line
                type="monotone"
                dataKey="realistic_equity"
                name="Realistic (PIT / t+1 / Friction)"
                stroke="#10B981"
                strokeWidth={2.2}
                dot={false}
                isAnimationActive={false}
              />
            </LineChart>
          </ResponsiveContainer>
        </div>
      )}
    </div>
  );
};
