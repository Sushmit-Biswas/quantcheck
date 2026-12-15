import React, { useMemo } from 'react';
import {
  Area,
  AreaChart,
  CartesianGrid,
  Legend,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import type { EquityCurvePoint } from '../types/audit';
import { fmtDateShort, fmtPercent } from '../utils/format';

interface DrawdownChartProps {
  data: EquityCurvePoint[];
  naiveMaxDd?: number | null;
  realisticMaxDd?: number | null;
}

interface DrawdownChartRow {
  timestamp: string;
  naivePct: number;
  realisticPct: number;
}

interface DrawdownTooltipProps {
  active?: boolean;
  payload?: Array<{
    payload?: DrawdownChartRow;
  }>;
  label?: string;
}

const DrawdownTooltip: React.FC<DrawdownTooltipProps> = ({ active, payload, label }) => {
  if (!active || !payload || payload.length === 0) return null;
  const row = payload[0]?.payload;
  if (!row) return null;

  return (
    <div className="rounded-lg border border-slate-700 bg-[#0B1120]/95 p-3 text-xs shadow-xl">
      <div className="mb-1.5 font-mono text-[11px] text-slate-400">
        {fmtDateShort(label ?? row.timestamp)}
      </div>
      <div className="space-y-1 tabular-nums">
        <div className="flex items-center justify-between gap-4">
          <span className="text-amber-400">Naive Drawdown</span>
          <span className="font-mono font-semibold text-slate-100">
            {row.naivePct.toFixed(2)}%
          </span>
        </div>
        <div className="flex items-center justify-between gap-4">
          <span className="text-rose-400">Realistic Drawdown</span>
          <span className="font-mono font-semibold text-slate-100">
            {row.realisticPct.toFixed(2)}%
          </span>
        </div>
      </div>
    </div>
  );
};

export const DrawdownChart: React.FC<DrawdownChartProps> = ({
  data,
  naiveMaxDd,
  realisticMaxDd,
}) => {
  const chartData = useMemo<DrawdownChartRow[]>(
    () =>
      data.map((pt) => ({
        timestamp: pt.timestamp,
        naivePct: Number.isFinite(pt.naive_drawdown) ? pt.naive_drawdown * 100 : 0,
        realisticPct: Number.isFinite(pt.realistic_drawdown) ? pt.realistic_drawdown * 100 : 0,
      })),
    [data]
  );

  return (
    <div className="rounded-xl border border-slate-800 bg-[#111827] p-4">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="text-sm font-semibold tracking-tight text-slate-100">
            Underwater Drawdown Profile
          </h3>
          <p className="text-xs text-slate-400">
            Peak-to-trough percentage drawdowns under naive vs. realistic execution
          </p>
        </div>
        <div className="flex items-center gap-3 text-xs tabular-nums">
          <span className="rounded bg-amber-500/10 px-2 py-0.5 font-mono text-amber-400 border border-amber-500/20">
            Naive MDD: {fmtPercent(naiveMaxDd)}
          </span>
          <span className="rounded bg-rose-500/10 px-2 py-0.5 font-mono text-rose-400 border border-rose-500/20">
            Realistic MDD: {fmtPercent(realisticMaxDd)}
          </span>
        </div>
      </div>

      {chartData.length === 0 ? (
        <div className="flex h-64 items-center justify-center rounded-lg border border-dashed border-slate-800 text-xs text-slate-500">
          No drawdown observations available.
        </div>
      ) : (
        <div className="h-72 w-full">
          <ResponsiveContainer width="100%" height="100%" minWidth={240} minHeight={220}>
            <AreaChart data={chartData} margin={{ top: 8, right: 12, left: 4, bottom: 4 }}>
              <defs>
                <linearGradient id="naiveDdGrad" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%" stopColor="#F59E0B" stopOpacity={0.28} />
                  <stop offset="95%" stopColor="#F59E0B" stopOpacity={0.02} />
                </linearGradient>
                <linearGradient id="realDdGrad" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%" stopColor="#EF4444" stopOpacity={0.35} />
                  <stop offset="95%" stopColor="#EF4444" stopOpacity={0.04} />
                </linearGradient>
              </defs>
              <CartesianGrid stroke="#1F2937" strokeDasharray="3 3" />
              <XAxis
                dataKey="timestamp"
                tickFormatter={(v: string) => fmtDateShort(v)}
                tick={{ fill: '#94A3B8', fontSize: 11 }}
                stroke="#334155"
                minTickGap={36}
              />
              <YAxis
                tickFormatter={(v: number) => `${v.toFixed(0)}%`}
                tick={{ fill: '#94A3B8', fontSize: 11 }}
                stroke="#334155"
                width={54}
                domain={['auto', 0]}
              />
              <Tooltip content={<DrawdownTooltip />} />
              <Legend wrapperStyle={{ fontSize: '12px', paddingTop: '8px' }} />
              <ReferenceLine y={0} stroke="#475569" />
              <Area
                type="monotone"
                dataKey="naivePct"
                name="Naive Drawdown (%)"
                stroke="#F59E0B"
                strokeWidth={1.6}
                fill="url(#naiveDdGrad)"
                isAnimationActive={false}
              />
              <Area
                type="monotone"
                dataKey="realisticPct"
                name="Realistic Drawdown (%)"
                stroke="#EF4444"
                strokeWidth={2}
                fill="url(#realDdGrad)"
                isAnimationActive={false}
              />
            </AreaChart>
          </ResponsiveContainer>
        </div>
      )}
    </div>
  );
};
