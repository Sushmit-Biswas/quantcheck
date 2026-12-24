import type {
  AssetClass,
  AuditCreate,
  AuditRunDetail,
  AuditRunSummary,
  BenchmarkRequest,
  BenchmarkRunOut,
  DatasetOut,
  HealthOut,
  StrategyCreate,
  StrategyOut,
} from '../types/audit';

export class ApiError extends Error {
  status: number;
  detail: string;

  constructor(status: number, detail: string) {
    super(detail);
    this.name = 'ApiError';
    this.status = status;
    this.detail = detail;
  }
}

async function requestJson<T>(input: RequestInfo | URL, init?: RequestInit): Promise<T> {
  const response = await fetch(input, {
    ...init,
    headers: {
      ...(init?.body instanceof FormData ? {} : { 'Content-Type': 'application/json' }),
      ...(init?.headers ?? {}),
    },
  });

  if (!response.ok) {
    let detail = `HTTP ${response.status} ${response.statusText}`;
    try {
      const payload = (await response.json()) as { detail?: unknown; message?: string };
      if (typeof payload.detail === 'string') {
        detail = payload.detail;
      } else if (Array.isArray(payload.detail)) {
        detail = payload.detail
          .map((item) =>
            typeof item === 'object' && item !== null && 'msg' in item
              ? String((item as { msg: unknown }).msg)
              : JSON.stringify(item)
          )
          .join('; ');
      } else if (typeof payload.message === 'string') {
        detail = payload.message;
      }
    } catch {
      const text = await response.text().catch(() => '');
      if (text) detail = text;
    }
    throw new ApiError(response.status, detail);
  }

  return (await response.json()) as T;
}

export const apiClient = {
  getHealth(): Promise<HealthOut> {
    return requestJson<HealthOut>('/api/health');
  },

  listDatasets(): Promise<DatasetOut[]> {
    return requestJson<DatasetOut[]>('/api/datasets');
  },

  async uploadDataset(params: {
    name: string;
    assetClass: AssetClass;
    file: File;
    universeFile?: File | null;
  }): Promise<DatasetOut> {
    const formData = new FormData();
    formData.append('name', params.name);
    formData.append('asset_class', params.assetClass);
    formData.append('file', params.file);
    if (params.universeFile) {
      formData.append('universe_file', params.universeFile);
    }
    return requestJson<DatasetOut>('/api/datasets', {
      method: 'POST',
      body: formData,
    });
  },

  listStrategies(): Promise<StrategyOut[]> {
    return requestJson<StrategyOut[]>('/api/strategies');
  },

  createStrategy(payload: StrategyCreate): Promise<StrategyOut> {
    return requestJson<StrategyOut>('/api/strategies', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  launchAudit(payload: AuditCreate): Promise<AuditRunSummary> {
    return requestJson<AuditRunSummary>('/api/audits', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  listAudits(limit = 50): Promise<AuditRunSummary[]> {
    return requestJson<AuditRunSummary[]>(`/api/audits?limit=${encodeURIComponent(limit)}`);
  },

  getAudit(auditId: string): Promise<AuditRunDetail> {
    return requestJson<AuditRunDetail>(`/api/audits/${encodeURIComponent(auditId)}`);
  },

  getAuditReportUrl(auditId: string, format: 'json' | 'markdown'): string {
    return `/api/audits/${encodeURIComponent(auditId)}/report?format=${format}`;
  },

  async fetchAuditReport(auditId: string, format: 'json' | 'markdown'): Promise<Blob> {
    const response = await fetch(this.getAuditReportUrl(auditId, format));
    if (!response.ok) {
      throw new ApiError(response.status, `Failed to export ${format} report (${response.status})`);
    }
    return response.blob();
  },

  getGraduationBundleUrl(auditId: string): string {
    return `/api/audits/${encodeURIComponent(auditId)}/graduation-bundle`;
  },

  async fetchGraduationBundle(auditId: string): Promise<Blob> {
    const response = await fetch(this.getGraduationBundleUrl(auditId));
    if (!response.ok) {
      throw new ApiError(
        response.status,
        `Failed to export PaperTrade graduation bundle (${response.status})`
      );
    }
    return response.blob();
  },

  runBenchmark(payload: BenchmarkRequest = {}): Promise<BenchmarkRunOut> {
    return requestJson<BenchmarkRunOut>('/api/benchmarks/run', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  getBenchmark(benchmarkId: string): Promise<BenchmarkRunOut> {
    return requestJson<BenchmarkRunOut>(`/api/benchmarks/${encodeURIComponent(benchmarkId)}`);
  },

  getLatestBenchmark(): Promise<BenchmarkRunOut> {
    return requestJson<BenchmarkRunOut>('/api/benchmarks/latest');
  },
};
