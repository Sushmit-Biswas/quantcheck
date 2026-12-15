import React from 'react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import type { AumCapacityPoint, CostAttribution, CostStressPoint } from '../types/audit';
import {
  fmtCompactCurrency,
  fmtCurrency,
  fmtNumber,
  fmtPercent,
  fmtSignedPercent,
} from '../utils/format';

interface CostAttributionPanelProps {
  costAttribution: CostAttribution;
  stressSweep: CostStressPoint[];
  capacityCurve: AumCapacityPoint[];
  capacityCeilingAum: number | null;
  initialCapital: number;
}

export const CostAttributionPanel: React.FC<CostAttributionPanelProps> = ({
  costAttribution,
  stressSweep,
  capacityCurve,
  capacityCeilingAum,
  initialCapital,
}) => {
  const totalCost = Math.max(costAttribution.total_cost, 0);
  const components = [
    {
      label: 'Maker / Taker Fees',
      amount: costAttribution.total_fees,
      color: 'bg-sky-500',
      text: 'text-sky-400',
    },
    {
      label: 'Half-Spread Crossing',
      amount: costAttribution.total_spread,
      color: 'bg-amber-500',
      text: 'text-amber-400',
    },
    {
      label: 'Volatility Slippage',
      amount: costAttribution.total_slippage,
      color: 'bg-orange-500',
      text: 'text-orange-400',
    },
    {
      label: 'Sqrt Market Impact',
      amount: costAttribution.total_impact,
      color: 'bg-rose-500',
      text: 'text-rose-400',
    },
  ];

  const capacityChartData = capacityCurve.map((pt) => ({
    label: fmtCompactCurrency(pt.aum),
    aum: pt.aum,
    netSharpe: pt.net_sharpe,
    netCagrPct: pt.net_cagr * 100,
    costPct: pt.total_cost_pct * 100,
  }));

  const stressChartData = stressSweep.map((pt) => ({
    label: `${pt.multiplier}x`,
    multiplier: pt.multiplier,
    netCagrPct: pt.net_cagr * 100,
    netSharpe: pt.net_sharpe,
    totalCost: pt.total_cost,
  }));

  return (
    <div className="space-y-4">
      {/* Top summary row */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        {/* 4-component decomposition */}
        <div className="rounded-xl border border-slate-800 bg-[#111827] p-4 lg:col-span-2">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="text-sm font-semibold text-slate-100">
                4-Component Execution Friction Decomposition
              </h3>
              <p className="text-xs text-slate-400">
                Capital Drag vs. Initial Capital ({fmtCurrency(initialCapital, 0)})
              </p>
            </div>
            <div className="text-right tabular-nums">
              <div className="font-mono text-base font-bold text-rose-400">
                {fmtCurrency(costAttribution.total_cost)}
              </div>
              <div className="text-[11px] text-slate-400">Total Cost Drag</div>
            </div>
          </div>

          <div className="space-y-3">
            {components.map((comp) => {
              const share = totalCost > 0 ? (comp.amount / totalCost) * 100 : 0;
              return (
                <div key={comp.label} className="space-y-1">
                  <div className="flex items-center justify-between text-xs tabular-nums">
                    <span className="text-slate-300">{comp.label}</span>
                    <span className="font-mono text-slate-200">
                      {fmtCurrency(comp.amount)}{' '}
                      <span className={`${comp.text}`}>({share.toFixed(1)}%)</span>
                    </span>
                  </div>
                  <div className="h-2 w-full overflow-hidden rounded-full bg-slate-800">
                    <div
                      className={`h-full rounded-full ${comp.color}`}
                      style={{ width: `${Math.min(100, Math.max(0, share))}%` }}
                    />
                  </div>
                </div>
              );
            })}
          </div>

          <div className="mt-4 grid grid-cols-2 gap-3 border-t border-slate-800 pt-3 text-xs tabular-nums sm:grid-cols-4">
            <div>
              <div className="text-slate-400">Gross Return</div>
              <div className="font-mono font-semibold text-amber-400">
                {fmtSignedPercent(costAttribution.gross_return)}
              </div>
            </div>
            <div>
              <div className="text-slate-400">Net Return</div>
              <div className="font-mono font-semibold text-emerald-400">
                {fmtSignedPercent(costAttribution.net_return)}
              </div>
            </div>
            <div>
              <div className="text-slate-400">Unfillable Halts</div>
              <div
                className={`font-mono font-semibold ${
                  costAttribution.unfillable_events > 0 ? 'text-rose-400' : 'text-slate-200'
                }`}
              >
                {costAttribution.unfillable_events}
              </div>
            </div>
            <div>
              <div className="text-slate-400">Participation Capped</div>
              <div
                className={`font-mono font-semibold ${
                  costAttribution.participation_capped_events > 0
                    ? 'text-amber-400'
                    : 'text-slate-200'
                }`}
              >
                {costAttribution.participation_capped_events}
              </div>
            </div>
          </div>
        </div>

        {/* Capacity ceiling card */}
        <div className="rounded-xl border border-slate-800 bg-[#111827] p-4 flex flex-col justify-between">
          <div>
            <h3 className="text-sm font-semibold text-slate-100">AUM Capacity Ceiling</h3>
            <p className="mt-0.5 text-xs text-slate-400">
              Maximum capital before square-root impact pushes Net Sharpe below 0.50
            </p>
          </div>
          <div className="my-4 rounded-lg border border-slate-800 bg-[#0B1120] p-4 text-center tabular-nums">
            <div className="text-xs uppercase tracking-wider text-slate-400">
              Estimated Capacity Ceiling
            </div>
            <div className="mt-1 font-mono text-2xl font-bold text-cyan-400">
              {capacityCeilingAum !== null
                ? fmtCompactCurrency(capacityCeilingAum)
                : 'Above Max Sweep / Unviable'}
            </div>
          </div>
          <div className="space-y-1.5 text-xs tabular-nums">
            {capacityCurve.map((pt) => (
              <div
                key={pt.aum}
                className="flex items-center justify-between rounded bg-slate-900/60 px-2.5 py-1"
              >
                <span className="font-mono text-slate-300">{fmtCompactCurrency(pt.aum)}</span>
                <span className="font-mono text-slate-400">
                  SR {fmtNumber(pt.net_sharpe, 2)}
                </span>
                <span className="font-mono text-emerald-400">
                  {fmtSignedPercent(pt.net_cagr)}
                </span>
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* Stress Sweep & Capacity Curve Charts */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <div className="rounded-xl border border-slate-800 bg-[#111827] p-4">
          <div className="mb-3 flex items-center justify-between">
            <div>
              <h4 className="text-sm font-semibold text-slate-100">
                Cost Stress-Test Sweep (0x – 5x)
              </h4>
              <p className="text-xs text-slate-400">Net CAGR sensitivity to friction multiplier</p>
            </div>
          </div>
          {stressChartData.length === 0 ? (
            <div className="flex h-48 items-center justify-center text-xs text-slate-500">
              No cost stress sweep data.
            </div>
          ) : (
            <div className="space-y-3">
              <div className="h-48 w-full">
                <ResponsiveContainer width="100%" height="100%" minWidth={220} minHeight={180}>
                  <BarChart data={stressChartData}>
                    <CartesianGrid stroke="#1F2937" strokeDasharray="3 3" />
                    <XAxis dataKey="label" tick={{ fill: '#94A3B8', fontSize: 11 }} stroke="#334155" />
                    <YAxis
                      tickFormatter={(v: number) => `${v.toFixed(0)}%`}
                      tick={{ fill: '#94A3B8', fontSize: 11 }}
                      stroke="#334155"
                    />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: '#0B1120',
                        borderColor: '#334155',
                        fontSize: '12px',
                      }}
                      formatter={(val: number) => [`${val.toFixed(2)}%`, 'Net CAGR']}
                    />
                    <ReferenceLine y={0} stroke="#475569" />
                    <Bar dataKey="netCagrPct" fill="#F59E0B" radius={[4, 4, 0, 0]} isAnimationActive={false} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs tabular-nums">
                  <thead className="border-b border-slate-800 text-slate-400">
                    <tr>
                      <th className="py-1.5 font-medium">Multiplier</th>
                      <th className="py-1.5 font-medium">Net CAGR</th>
                      <th className="py-1.5 font-medium">Net Sharpe</th>
                      <th className="py-1.5 font-medium text-right">Total Cost</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/70 font-mono">
                    {stressSweep.map((row) => (
                      <tr key={row.multiplier}>
                        <td className="py-1.5 text-slate-200">{row.multiplier.toFixed(1)}x</td>
                        <td
                          className={`py-1.5 ${
                            row.net_cagr >= 0 ? 'text-emerald-400' : 'text-rose-400'
                          }`}
                        >
                          {fmtSignedPercent(row.net_cagr)}
                        </td>
                        <td className="py-1.5 text-slate-300">{fmtNumber(row.net_sharpe, 2)}</td>
                        <td className="py-1.5 text-right text-slate-300">
                          {fmtCurrency(row.total_cost)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </div>

        <div className="rounded-xl border border-slate-800 bg-[#111827] p-4">
          <div className="mb-3">
            <h4 className="text-sm font-semibold text-slate-100">
              AUM Scaling &amp; Net Sharpe Decay
            </h4>
            <p className="text-xs text-slate-400">
              Square-root market impact impact across $10K to $100M AUM
            </p>
          </div>
          {capacityChartData.length === 0 ? (
            <div className="flex h-48 items-center justify-center text-xs text-slate-500">
              No AUM capacity curve data.
            </div>
          ) : (
            <div className="space-y-3">
              <div className="h-48 w-full">
                <ResponsiveContainer width="100%" height="100%" minWidth={220} minHeight={180}>
                  <LineChart data={capacityChartData}>
                    <CartesianGrid stroke="#1F2937" strokeDasharray="3 3" />
                    <XAxis dataKey="label" tick={{ fill: '#94A3B8', fontSize: 11 }} stroke="#334155" />
                    <YAxis tick={{ fill: '#94A3B8', fontSize: 11 }} stroke="#334155" />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: '#0B1120',
                        borderColor: '#334155',
                        fontSize: '12px',
                      }}
                    />
                    <ReferenceLine
                      y={0.5}
                      stroke="#EF4444"
                      strokeDasharray="4 4"
                      label={{ value: 'SR 0.50 Floor', fill: '#EF4444', fontSize: 10 }}
                    />
                    <Line
                      type="monotone"
                      dataKey="netSharpe"
                      name="Net Sharpe"
                      stroke="#06B6D4"
                      strokeWidth={2}
                      dot={{ r: 3 }}
                      connectNulls={false}
                      isAnimationActive={false}
                    />
                  </LineChart>
                </ResponsiveContainer>
              </div>
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs tabular-nums">
                  <thead className="border-b border-slate-800 text-slate-400">
                    <tr>
                      <th className="py-1.5 font-medium">AUM</th>
                      <th className="py-1.5 font-medium">Net CAGR</th>
                      <th className="py-1.5 font-medium">Net Sharpe</th>
                      <th className="py-1.5 font-medium text-right">Cost % NAV</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/70 font-mono">
                    {capacityCurve.map((row) => (
                      <tr key={row.aum}>
                        <td className="py-1.5 text-slate-200">{fmtCompactCurrency(row.aum)}</td>
                        <td
                          className={`py-1.5 ${
                            row.net_cagr >= 0 ? 'text-emerald-400' : 'text-rose-400'
                          }`}
                        >
                          {fmtSignedPercent(row.net_cagr)}
                        </td>
                        <td className="py-1.5 text-slate-300">{fmtNumber(row.net_sharpe, 2)}</td>
                        <td className="py-1.5 text-right text-slate-300">
                          {fmtPercent(row.total_cost_pct)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
