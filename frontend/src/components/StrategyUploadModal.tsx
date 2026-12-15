import React, { useState } from 'react';
import { Code2, Database, Upload, X } from 'lucide-react';
import { apiClient } from '../api/client';
import type { AssetClass, DatasetOut, StrategyOut } from '../types/audit';

interface StrategyUploadModalProps {
  isOpen: boolean;
  initialTab?: 'strategy' | 'dataset';
  onClose: () => void;
  onStrategyCreated?: (strategy: StrategyOut) => void;
  onDatasetUploaded?: (dataset: DatasetOut) => void;
}

const DEFAULT_STRATEGY_CODE = `import pandas as pd

def generate_signals(df: pd.DataFrame, params: dict | None = None) -> pd.Series:
    params = params or {}
    fast = int(params.get("fast_window", 10))
    slow = int(params.get("slow_window", 40))
    sma_fast = df["close"].rolling(fast).mean()
    sma_slow = df["close"].rolling(slow).mean()
    signal = (sma_fast > sma_slow).astype(float)
    return signal.fillna(0.0)
`;

export const StrategyUploadModal: React.FC<StrategyUploadModalProps> = ({
  isOpen,
  initialTab = 'strategy',
  onClose,
  onStrategyCreated,
  onDatasetUploaded,
}) => {
  const [activeTab, setActiveTab] = useState<'strategy' | 'dataset'>(initialTab);

  // Strategy form state
  const [strategyName, setStrategyName] = useState('');
  const [strategyDesc, setStrategyDesc] = useState('');
  const [strategyCode, setStrategyCode] = useState(DEFAULT_STRATEGY_CODE);
  const [strategyParamsText, setStrategyParamsText] = useState(
    '{\n  "fast_window": 10,\n  "slow_window": 40\n}'
  );

  // Dataset form state
  const [datasetName, setDatasetName] = useState('');
  const [assetClass, setAssetClass] = useState<AssetClass>('equities');
  const [ohlcvFile, setOhlcvFile] = useState<File | null>(null);
  const [universeFile, setUniverseFile] = useState<File | null>(null);

  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (!isOpen) return null;

  const handleStrategySubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);

    if (!strategyName.trim()) {
      setError('Strategy name is required.');
      return;
    }

    let parsedParams: Record<string, unknown> = {};
    try {
      const parsed = JSON.parse(strategyParamsText || '{}') as unknown;
      if (typeof parsed !== 'object' || parsed === null || Array.isArray(parsed)) {
        throw new Error('Default parameters must be a JSON object.');
      }
      parsedParams = parsed as Record<string, unknown>;
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Invalid JSON in default parameters.');
      return;
    }

    setSubmitting(true);
    try {
      const created = await apiClient.createStrategy({
        name: strategyName.trim(),
        description: strategyDesc.trim(),
        code: strategyCode,
        default_params: parsedParams,
      });
      onStrategyCreated?.(created);
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save strategy.');
    } finally {
      setSubmitting(false);
    }
  };

  const handleDatasetSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);

    if (!datasetName.trim()) {
      setError('Dataset name is required.');
      return;
    }
    if (!ohlcvFile) {
      setError('Please select an OHLCV CSV file to upload.');
      return;
    }

    setSubmitting(true);
    try {
      const uploaded = await apiClient.uploadDataset({
        name: datasetName.trim(),
        assetClass,
        file: ohlcvFile,
        universeFile,
      });
      onDatasetUploaded?.(uploaded);
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to upload CSV dataset.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="Upload Strategy or Dataset"
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm"
    >
      <div className="w-full max-w-3xl rounded-xl border border-slate-700 bg-[#111827] shadow-2xl">
        <div className="flex items-center justify-between border-b border-slate-800 px-5 py-3.5">
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => {
                setActiveTab('strategy');
                setError(null);
              }}
              className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-medium transition ${
                activeTab === 'strategy'
                  ? 'bg-emerald-500/15 text-emerald-400 border border-emerald-500/40'
                  : 'text-slate-400 hover:text-slate-200'
              }`}
            >
              <Code2 className="h-3.5 w-3.5" />
              New Strategy Code
            </button>
            <button
              type="button"
              onClick={() => {
                setActiveTab('dataset');
                setError(null);
              }}
              className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-medium transition ${
                activeTab === 'dataset'
                  ? 'bg-cyan-500/15 text-cyan-400 border border-cyan-500/40'
                  : 'text-slate-400 hover:text-slate-200'
              }`}
            >
              <Database className="h-3.5 w-3.5" />
              Upload OHLCV CSV
            </button>
          </div>
          <button
            type="button"
            aria-label="Close modal"
            onClick={onClose}
            className="rounded p-1 text-slate-400 hover:bg-slate-800 hover:text-slate-100"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="p-5">
          {error && (
            <div className="mb-4 rounded-md border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">
              {error}
            </div>
          )}

          {activeTab === 'strategy' ? (
            <form onSubmit={(e) => void handleStrategySubmit(e)} className="space-y-4">
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <div>
                  <label className="mb-1 block text-xs font-medium text-slate-300">
                    Strategy Name
                  </label>
                  <input
                    type="text"
                    required
                    placeholder="e.g. my_momentum_v1"
                    value={strategyName}
                    onChange={(e) => setStrategyName(e.target.value)}
                    className="w-full rounded-md border border-slate-700 bg-[#0B1120] px-3 py-1.5 text-xs text-slate-100 focus:border-emerald-500 focus:outline-none"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-medium text-slate-300">
                    Description
                  </label>
                  <input
                    type="text"
                    placeholder="Short strategy hypothesis..."
                    value={strategyDesc}
                    onChange={(e) => setStrategyDesc(e.target.value)}
                    className="w-full rounded-md border border-slate-700 bg-[#0B1120] px-3 py-1.5 text-xs text-slate-100 focus:border-emerald-500 focus:outline-none"
                  />
                </div>
              </div>

              <div>
                <label className="mb-1 block text-xs font-medium text-slate-300">
                  Python Strategy Source (`generate_signals(df, params)`)
                </label>
                <textarea
                  rows={10}
                  value={strategyCode}
                  onChange={(e) => setStrategyCode(e.target.value)}
                  spellCheck={false}
                  className="w-full rounded-md border border-slate-700 bg-[#060913] p-3 font-mono text-xs text-emerald-300 focus:border-emerald-500 focus:outline-none"
                />
              </div>

              <div>
                <label className="mb-1 block text-xs font-medium text-slate-300">
                  Default Parameters (JSON)
                </label>
                <textarea
                  rows={3}
                  value={strategyParamsText}
                  onChange={(e) => setStrategyParamsText(e.target.value)}
                  spellCheck={false}
                  className="w-full rounded-md border border-slate-700 bg-[#060913] p-2.5 font-mono text-xs text-slate-200 focus:border-emerald-500 focus:outline-none"
                />
              </div>

              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={onClose}
                  className="rounded-md border border-slate-700 px-3 py-1.5 text-xs text-slate-300 hover:bg-slate-800"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={submitting}
                  className="inline-flex items-center gap-1.5 rounded-md bg-emerald-600 px-4 py-1.5 text-xs font-semibold text-white hover:bg-emerald-500 disabled:opacity-50"
                >
                  <Upload className="h-3.5 w-3.5" />
                  {submitting ? 'Saving...' : 'Save Strategy'}
                </button>
              </div>
            </form>
          ) : (
            <form onSubmit={(e) => void handleDatasetSubmit(e)} className="space-y-4">
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <div>
                  <label className="mb-1 block text-xs font-medium text-slate-300">
                    Dataset Name
                  </label>
                  <input
                    type="text"
                    required
                    placeholder="e.g. sp500_custom_pit"
                    value={datasetName}
                    onChange={(e) => setDatasetName(e.target.value)}
                    className="w-full rounded-md border border-slate-700 bg-[#0B1120] px-3 py-1.5 text-xs text-slate-100 focus:border-cyan-500 focus:outline-none"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-medium text-slate-300">
                    Asset Class
                  </label>
                  <select
                    value={assetClass}
                    onChange={(e) => setAssetClass(e.target.value as AssetClass)}
                    className="w-full rounded-md border border-slate-700 bg-[#0B1120] px-3 py-1.5 text-xs text-slate-100 focus:border-cyan-500 focus:outline-none"
                  >
                    <option value="equities">Equities (252 trading days/yr)</option>
                    <option value="crypto">Crypto 24/7 (365 days/yr)</option>
                  </select>
                </div>
              </div>

              <div className="rounded-lg border border-slate-800 bg-[#0B1120] p-3 text-xs text-slate-400">
                Required OHLCV CSV columns:{' '}
                <code className="text-cyan-300">
                  timestamp, asset_id, symbol, open, high, low, close, volume, adv, spread_bps
                </code>
              </div>

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <div>
                  <label className="mb-1 block text-xs font-medium text-slate-300">
                    OHLCV CSV File (Required)
                  </label>
                  <input
                    type="file"
                    accept=".csv,text/csv"
                    onChange={(e) => setOhlcvFile(e.target.files?.[0] ?? null)}
                    className="w-full rounded-md border border-slate-700 bg-[#0B1120] p-2 text-xs text-slate-300 file:mr-2 file:rounded file:border-0 file:bg-slate-800 file:px-2.5 file:py-1 file:text-xs file:text-slate-200"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-medium text-slate-300">
                    PIT Universe CSV (Optional)
                  </label>
                  <input
                    type="file"
                    accept=".csv,text/csv"
                    onChange={(e) => setUniverseFile(e.target.files?.[0] ?? null)}
                    className="w-full rounded-md border border-slate-700 bg-[#0B1120] p-2 text-xs text-slate-300 file:mr-2 file:rounded file:border-0 file:bg-slate-800 file:px-2.5 file:py-1 file:text-xs file:text-slate-200"
                  />
                </div>
              </div>

              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={onClose}
                  className="rounded-md border border-slate-700 px-3 py-1.5 text-xs text-slate-300 hover:bg-slate-800"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={submitting}
                  className="inline-flex items-center gap-1.5 rounded-md bg-cyan-600 px-4 py-1.5 text-xs font-semibold text-white hover:bg-cyan-500 disabled:opacity-50"
                >
                  <Upload className="h-3.5 w-3.5" />
                  {submitting ? 'Uploading...' : 'Upload Dataset'}
                </button>
              </div>
            </form>
          )}
        </div>
      </div>
    </div>
  );
};
