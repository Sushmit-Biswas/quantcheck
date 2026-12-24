import React, { useState } from 'react';
import { Code2, Download, FileText, Rocket } from 'lucide-react';
import { apiClient } from '../api/client';
import type { AuditRunDetail } from '../types/audit';

interface ReportViewerProps {
  audit: AuditRunDetail;
}

export const ReportViewer: React.FC<ReportViewerProps> = ({ audit }) => {
  const [mode, setMode] = useState<'markdown' | 'json'>('markdown');
  const [downloading, setDownloading] = useState<'json' | 'markdown' | 'bundle' | null>(null);
  const [downloadError, setDownloadError] = useState<string | null>(null);

  const handleExport = async (format: 'json' | 'markdown') => {
    setDownloading(format);
    setDownloadError(null);
    try {
      const blob = await apiClient.fetchAuditReport(audit.id, format);
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `quantcheck_audit_${audit.strategy_name}_${audit.id.slice(0, 8)}.${
        format === 'json' ? 'json' : 'md'
      }`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    } catch (err) {
      setDownloadError(err instanceof Error ? err.message : 'Report export failed');
    } finally {
      setDownloading(null);
    }
  };

  const handleExportBundle = async () => {
    setDownloading('bundle');
    setDownloadError(null);
    try {
      const blob = await apiClient.fetchGraduationBundle(audit.id);
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `papertrade_bundle_${audit.strategy_name}_${audit.id.slice(0, 8)}.json`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    } catch (err) {
      setDownloadError(err instanceof Error ? err.message : 'Graduation bundle export failed');
    } finally {
      setDownloading(null);
    }
  };

  const isPass = audit.verdict === 'PASS';

  const jsonPreview = audit.report_json
    ? JSON.stringify(audit.report_json, null, 2)
    : 'Report JSON not available yet.';
  const markdownPreview = audit.report_markdown ?? 'Report Markdown not available yet.';

  return (
    <div className="rounded-xl border border-slate-800 bg-[#111827] p-4 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setMode('markdown')}
            className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-medium transition ${
              mode === 'markdown'
                ? 'bg-emerald-500/15 text-emerald-400 border border-emerald-500/40'
                : 'bg-[#0B1120] text-slate-400 border border-slate-800 hover:text-slate-200'
            }`}
          >
            <FileText className="h-3.5 w-3.5" />
            Markdown Report
          </button>
          <button
            type="button"
            onClick={() => setMode('json')}
            className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-medium transition ${
              mode === 'json'
                ? 'bg-cyan-500/15 text-cyan-400 border border-cyan-500/40'
                : 'bg-[#0B1120] text-slate-400 border border-slate-800 hover:text-slate-200'
            }`}
          >
            <Code2 className="h-3.5 w-3.5" />
            AuditReport JSON
          </button>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={downloading !== null}
            onClick={() => void handleExport('markdown')}
            className="inline-flex items-center gap-1.5 rounded-md border border-slate-700 bg-[#0B1120] px-3 py-1.5 text-xs font-medium text-slate-200 hover:border-emerald-500/50 hover:text-emerald-300 disabled:opacity-50"
          >
            <Download className="h-3.5 w-3.5" />
            {downloading === 'markdown' ? 'Exporting...' : 'Export Markdown'}
          </button>
          <button
            type="button"
            disabled={downloading !== null}
            onClick={() => void handleExport('json')}
            className="inline-flex items-center gap-1.5 rounded-md border border-slate-700 bg-[#0B1120] px-3 py-1.5 text-xs font-medium text-slate-200 hover:border-cyan-500/50 hover:text-cyan-300 disabled:opacity-50"
          >
            <Download className="h-3.5 w-3.5" />
            {downloading === 'json' ? 'Exporting...' : 'Export JSON'}
          </button>
          <button
            type="button"
            disabled={downloading !== null || audit.status !== 'COMPLETED'}
            onClick={() => void handleExportBundle()}
            title={
              isPass
                ? 'Download PaperTrade Arena graduation bundle (AuditReport + strategy code + params)'
                : 'Export bundle (note: PaperTrade Arena rejects non-PASS reports unless overridden)'
            }
            className={`inline-flex items-center gap-1.5 rounded-md border px-3 py-1.5 text-xs font-medium transition disabled:opacity-50 ${
              isPass
                ? 'border-emerald-500/50 bg-emerald-500/15 text-emerald-300 hover:bg-emerald-500/25'
                : 'border-slate-700 bg-[#0B1120] text-slate-300 hover:border-amber-500/50 hover:text-amber-300'
            }`}
          >
            <Rocket className="h-3.5 w-3.5" />
            {downloading === 'bundle' ? 'Exporting...' : 'Graduate to PaperTrade'}
          </button>
        </div>
      </div>

      {downloadError && (
        <div className="rounded-md border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">
          {downloadError}
        </div>
      )}

      <pre className="max-h-[460px] overflow-auto rounded-lg border border-slate-800 bg-[#060913] p-4 font-mono text-xs leading-relaxed text-slate-200">
        {mode === 'markdown' ? markdownPreview : jsonPreview}
      </pre>
    </div>
  );
};
