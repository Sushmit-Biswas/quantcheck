import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { ApiError, apiClient } from '../api/client';
import { AuditWorkspace } from '../pages/AuditWorkspace';
import { BenchmarkSummary } from '../pages/BenchmarkSummary';
import {
  mockBenchmarkRun,
  mockCompletedAuditDetail,
  mockDatasets,
  mockStrategies,
} from './fixtures';

describe('API Client & Interactive Audit / Benchmark Flows', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('throws ApiError with backend detail on non-2xx responses', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue({
        ok: false,
        status: 409,
        statusText: 'Conflict',
        json: async () => ({ detail: 'Strategy name already exists' }),
      })
    );

    await expect(
      apiClient.createStrategy({ name: 'dup', code: 'def generate_signals(df): pass' })
    ).rejects.toThrow(ApiError);
  });

  it('completes interactive audit launch -> async polling -> results rendering', async () => {
    let auditPollCount = 0;

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);

      if (url === '/api/strategies') {
        return new Response(JSON.stringify(mockStrategies), { status: 200 });
      }
      if (url === '/api/datasets') {
        return new Response(JSON.stringify(mockDatasets), { status: 200 });
      }
      if (url.startsWith('/api/audits?limit=')) {
        return new Response(JSON.stringify([]), { status: 200 });
      }
      if (url === '/api/audits' && init?.method === 'POST') {
        return new Response(
          JSON.stringify({
            id: 'audit-001',
            strategy_id: 'strat-leaky-1',
            strategy_name: 'leaky_neg_shift',
            dataset_id: 'ds-eq-1',
            dataset_name: 'equities_pit_sample',
            status: 'PENDING',
            verdict: null,
            error_message: null,
            created_at: '2026-12-14T19:00:00Z',
            started_at: null,
            completed_at: null,
          }),
          { status: 202 }
        );
      }
      if (url === '/api/audits/audit-001') {
        auditPollCount += 1;
        if (auditPollCount === 1) {
          return new Response(
            JSON.stringify({
              ...mockCompletedAuditDetail,
              status: 'RUNNING',
              verdict: null,
              report_json: null,
            }),
            { status: 200 }
          );
        }
        return new Response(JSON.stringify(mockCompletedAuditDetail), { status: 200 });
      }
      return new Response(JSON.stringify({ detail: 'Not found' }), { status: 404 });
    });

    vi.stubGlobal('fetch', fetchMock);

    render(<AuditWorkspace pollIntervalMs={50} />);

    await waitFor(() => {
      expect(screen.getByLabelText('Target Strategy')).toHaveValue('strat-leaky-1');
    });

    const submitBtn = screen.getByRole('button', { name: /Run Red-Team Audit/i });
    await waitFor(() => expect(submitBtn).toBeEnabled());
    fireEvent.click(submitBtn);

    await waitFor(
      () => {
        expect(screen.getByText(/VERDICT: FAIL/i)).toBeInTheDocument();
      },
      { timeout: 5000 }
    );

    expect(screen.getByText(/Red-Team Findings \(2\)/i)).toBeInTheDocument();
    expect(screen.getByText(/Naive vs\. Realistic Metrics Breakdown/i)).toBeInTheDocument();
  });

  it('triggers 18-strategy benchmark run and displays TPR/FPR table', async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url === '/api/benchmarks/latest') {
        return new Response(JSON.stringify({ detail: 'No benchmark yet' }), { status: 404 });
      }
      if (url === '/api/benchmarks/run' && init?.method === 'POST') {
        return new Response(
          JSON.stringify({ ...mockBenchmarkRun, status: 'PENDING' }),
          { status: 202 }
        );
      }
      if (url === '/api/benchmarks/bench-001') {
        return new Response(JSON.stringify(mockBenchmarkRun), { status: 200 });
      }
      return new Response('{}', { status: 404 });
    });

    vi.stubGlobal('fetch', fetchMock);

    render(<BenchmarkSummary />);

    await waitFor(() => {
      expect(screen.getByText(/No Benchmark Run Recorded Yet/i)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole('button', { name: /Run 18-Strategy Benchmark/i }));

    await waitFor(() => {
      expect(screen.getByText('100.0%')).toBeInTheDocument();
    });

    expect(screen.getByText('clean_sma_cross')).toBeInTheDocument();
    expect(screen.getByText('leaky_neg_shift')).toBeInTheDocument();
  });
});
