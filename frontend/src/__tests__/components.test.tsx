import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { CostAttributionPanel } from '../components/CostAttributionPanel';
import { DrawdownChart } from '../components/DrawdownChart';
import { EquityCurveChart } from '../components/EquityCurveChart';
import { FindingsPanel } from '../components/FindingsPanel';
import { ReportViewer } from '../components/ReportViewer';
import { StatisticalValidationPanel } from '../components/StatisticalValidationPanel';
import {
  mockAuditReport,
  mockCompletedAuditDetail,
  mockNullableAuditReport,
} from './fixtures';

describe('QuantCheck Dashboard Components', () => {
  it('renders EquityCurveChart and DrawdownChart with valid and empty curves', () => {
    const { rerender } = render(
      <EquityCurveChart
        data={mockAuditReport.equity_curve}
        initialCapital={100000}
        naiveCagr={mockAuditReport.naive_metrics.cagr}
        realisticCagr={mockAuditReport.realistic_metrics.cagr}
      />
    );
    expect(screen.getByText(/Naive vs\. Realistic Equity Curve/i)).toBeInTheDocument();
    expect(screen.getByText(/Naive CAGR: \+24\.50%/i)).toBeInTheDocument();

    rerender(<EquityCurveChart data={[]} />);
    expect(screen.getByText(/No equity curve observations available/i)).toBeInTheDocument();

    render(
      <DrawdownChart
        data={mockAuditReport.equity_curve}
        naiveMaxDd={mockAuditReport.naive_metrics.max_drawdown}
        realisticMaxDd={mockAuditReport.realistic_metrics.max_drawdown}
      />
    );
    expect(screen.getByText(/Underwater Drawdown Profile/i)).toBeInTheDocument();
  });

  it('filters FindingsPanel by category, severity, and search query', () => {
    render(<FindingsPanel findings={mockAuditReport.findings} />);

    expect(screen.getByText('LOOKAHEAD_NEGATIVE_SHIFT')).toBeInTheDocument();
    expect(screen.getByText('DYNAMIC_CAUSAL_PREFIX_VIOLATION')).toBeInTheDocument();

    const categorySelect = screen.getByLabelText('Filter findings by category');
    fireEvent.change(categorySelect, { target: { value: 'AST' } });

    expect(screen.getByText('LOOKAHEAD_NEGATIVE_SHIFT')).toBeInTheDocument();
    expect(screen.queryByText('DYNAMIC_CAUSAL_PREFIX_VIOLATION')).not.toBeInTheDocument();

    const searchInput = screen.getByLabelText('Search findings');
    fireEvent.change(searchInput, { target: { value: 'nonexistent_rule' } });
    expect(screen.getByText(/No findings match the current filter criteria/i)).toBeInTheDocument();
  });

  it('renders zero-findings clean state without errors', () => {
    render(<FindingsPanel findings={[]} />);
    expect(screen.getByText(/Zero Red-Team Findings Detected/i)).toBeInTheDocument();
  });

  it('handles all nullable metrics (sharpe, calmar, dsr, wfo_summary) cleanly without NaN', () => {
    const { container } = render(
      <div>
        <StatisticalValidationPanel
          wfoSummary={mockNullableAuditReport.wfo_summary}
          mcptSummary={mockNullableAuditReport.mcpt_summary}
          dsrSummary={mockNullableAuditReport.dsr_summary}
          survivorshipSummary={mockNullableAuditReport.survivorship_summary}
        />
        <CostAttributionPanel
          costAttribution={mockNullableAuditReport.cost_attribution}
          stressSweep={mockNullableAuditReport.cost_stress_sweep}
          capacityCurve={mockNullableAuditReport.aum_capacity_curve}
          capacityCeilingAum={mockNullableAuditReport.capacity_ceiling_aum}
          initialCapital={100000}
        />
      </div>
    );

    expect(
      screen.getByText(/Walk-Forward Optimization was disabled for this audit run/i)
    ).toBeInTheDocument();
    expect(screen.getByText('INSUFFICIENT_DATA')).toBeInTheDocument();
    expect(screen.getByText(/Above Max Sweep \/ Unviable/i)).toBeInTheDocument();
    expect(container.textContent).not.toContain('NaN');
  });

  it('switches ReportViewer preview mode and invokes report export endpoint', async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      blob: async () => new Blob(['{"schema_version":"1.0.0"}'], { type: 'application/json' }),
    });
    vi.stubGlobal('fetch', fetchMock);
    const clickSpy = vi
      .spyOn(HTMLAnchorElement.prototype, 'click')
      .mockImplementation(() => {});

    render(<ReportViewer audit={mockCompletedAuditDetail} />);
    expect(screen.getByText(/# QuantCheck Audit Report/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /AuditReport JSON/i }));
    expect(screen.getByText(/"schema_version": "1.0.0"/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /Export JSON/i }));
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith('/api/audits/audit-001/report?format=json');
    });

    fireEvent.click(screen.getByRole('button', { name: /Graduate to PaperTrade/i }));
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith('/api/audits/audit-001/graduation-bundle');
    });

    clickSpy.mockRestore();
    vi.unstubAllGlobals();
  });
});
