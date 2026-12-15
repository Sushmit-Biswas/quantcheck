export type AssetClass = 'equities' | 'crypto';

export type CostPreset =
  | 'auto'
  | 'equities_large_cap'
  | 'equities_small_cap'
  | 'crypto_cex_spot'
  | 'crypto_cex_perp';

export type WfoMode = 'rolling' | 'anchored';
export type OrderType = 'market' | 'limit';

export type AuditStatus = 'PENDING' | 'RUNNING' | 'COMPLETED' | 'FAILED';
export type AuditVerdict = 'PASS' | 'WARNING' | 'FAIL';

export type FindingSeverity = 'CRITICAL' | 'HIGH' | 'MEDIUM' | 'LOW' | 'INFO';
export type FindingCategory =
  | 'AST'
  | 'CAUSAL'
  | 'SURVIVORSHIP'
  | 'OVERFITTING'
  | 'MCPT'
  | 'DSR'
  | 'LIQUIDITY';

export interface HealthOut {
  status: 'ok' | 'error';
  database: 'connected' | 'error';
  version: string;
}

export interface DatasetOut {
  id: string;
  name: string;
  asset_class: AssetClass;
  annualization_factor: number;
  n_assets: number;
  n_bars: number;
  delisted_count: number;
  date_start: string;
  date_end: string;
  sha256: string;
  created_at: string;
}

export interface StrategyCreate {
  name: string;
  description?: string;
  code: string;
  default_params?: Record<string, unknown>;
}

export interface StrategyOut {
  id: string;
  name: string;
  description: string;
  code: string;
  code_sha256: string;
  strategy_type: 'custom' | 'builtin_clean' | 'builtin_leaky' | 'builtin_flawed' | string;
  default_params: Record<string, unknown>;
  created_at: string;
}

export interface AuditCreate {
  strategy_id: string;
  dataset_id: string;
  seed?: number;
  cost_preset?: CostPreset;
  cost_multiplier?: number;
  initial_capital?: number;
  n_permutations?: number;
  n_trials?: number;
  run_wfo?: boolean;
  wfo_mode?: WfoMode;
  run_causal_prefix?: boolean;
  strategy_params?: Record<string, unknown>;
  order_type?: OrderType;
  risk_free_rate?: number;
}

export interface FindingOut {
  id: string;
  category: FindingCategory | string;
  rule_id: string;
  severity: FindingSeverity;
  line: number | null;
  col: number | null;
  snippet: string | null;
  message: string;
  remediation: string;
}

export interface AuditMetadata {
  audit_id: string;
  strategy_id: string;
  strategy_name: string;
  strategy_hash: string;
  dataset_id: string;
  dataset_name: string;
  dataset_checksum: string;
  asset_class: AssetClass | string;
  annualization_factor: number;
  seed: number;
  cost_preset: string;
  cost_multiplier: number;
  initial_capital: number;
  generated_at: string;
}

export interface MetricsSummary {
  total_return: number;
  cagr: number;
  sharpe: number | null;
  sharpe_lo: number | null;
  sortino: number | null;
  max_drawdown: number;
  max_drawdown_abs: number;
  max_drawdown_duration_bars: number;
  drawdown_unrecovered: boolean;
  ulcer_index: number;
  calmar: number | null;
  turnover_one_way_daily: number;
  turnover_one_way_annual: number;
  skewness: number | null;
  pearson_kurtosis: number | null;
  n_bars: number;
  ruin: boolean;
  zero_volatility: boolean;
  no_downside_observations: boolean;
  zero_drawdown: boolean;
  low_sample_size: boolean;
  autocorrelation_inflation_flag: boolean;
}

export interface DeltaSummary {
  cagr_delta: number;
  sharpe_delta: number | null;
  max_drawdown_delta: number;
  total_return_delta: number;
}

export interface CostAttribution {
  total_fees: number;
  total_spread: number;
  total_slippage: number;
  total_impact: number;
  total_cost: number;
  gross_return: number;
  net_return: number;
  unfillable_events: number;
  participation_capped_events: number;
}

export interface CostStressPoint {
  multiplier: number;
  net_cagr: number;
  net_sharpe: number | null;
  total_cost: number;
}

export interface AumCapacityPoint {
  aum: number;
  net_cagr: number;
  net_sharpe: number | null;
  total_cost_pct: number;
}

export interface SurvivorshipSummary {
  delisted_assets_in_dataset: number;
  forced_liquidations: number;
  survivor_only_cagr: number | null;
  pit_cagr: number | null;
  survivorship_cagr_inflation: number | null;
  warning_triggered: boolean;
}

export interface WfoFold {
  fold_index: number;
  is_start: string;
  is_end: string;
  oos_start: string;
  oos_end: string;
  best_params: Record<string, unknown>;
  is_sharpe: number | null;
  oos_sharpe: number | null;
}

export interface WfoSummary {
  mode: WfoMode | string;
  n_folds: number;
  is_avg_cagr: number | null;
  oos_cagr: number | null;
  wfe_ret: number | null;
  is_avg_sharpe: number | null;
  oos_sharpe: number | null;
  sharpe_degradation: number | null;
  pbo: number | null;
  folds: WfoFold[];
}

export interface McptQuantiles {
  p5: number;
  p50: number;
  p95: number;
  p99: number;
}

export interface McptHistogram {
  bin_edges: number[];
  counts: number[];
}

export interface McptSummary {
  observed_stat: number;
  p_value: number;
  exceedances: number;
  n_permutations: number;
  null_mean: number;
  null_std: number;
  z_score: number | null;
  quantiles: McptQuantiles;
  histogram: McptHistogram;
}

export type DsrVerdict = 'PASS' | 'BORDERLINE' | 'FAIL' | 'INSUFFICIENT_DATA';

export interface DsrSummary {
  sr_periodic: number | null;
  sr_annualized: number | null;
  psr_zero: number | null;
  sr_star_periodic: number | null;
  sr_star_annualized: number | null;
  dsr: number | null;
  n_trials: number;
  n_eff: number | null;
  skewness: number | null;
  pearson_kurtosis: number | null;
  verdict: DsrVerdict | string;
}

export interface EquityCurvePoint {
  timestamp: string;
  naive_equity: number;
  realistic_equity: number;
  naive_drawdown: number;
  realistic_drawdown: number;
}

export interface AuditReport {
  schema_version: string;
  metadata: AuditMetadata;
  naive_metrics: MetricsSummary;
  realistic_metrics: MetricsSummary;
  delta_summary: DeltaSummary;
  cost_attribution: CostAttribution;
  cost_stress_sweep: CostStressPoint[];
  aum_capacity_curve: AumCapacityPoint[];
  capacity_ceiling_aum: number | null;
  survivorship_summary: SurvivorshipSummary;
  wfo_summary: WfoSummary | null;
  mcpt_summary: McptSummary;
  dsr_summary: DsrSummary;
  equity_curve: EquityCurvePoint[];
  findings: FindingOut[];
  verdict: AuditVerdict;
}

export interface AuditRunSummary {
  id: string;
  strategy_id: string;
  strategy_name: string;
  dataset_id: string;
  dataset_name: string;
  status: AuditStatus;
  verdict: AuditVerdict | null;
  error_message: string | null;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
}

export interface AuditRunDetail extends AuditRunSummary {
  config: Record<string, unknown>;
  report_json: AuditReport | null;
  report_markdown: string | null;
  findings: FindingOut[];
}

export interface BenchmarkRequest {
  seed?: number;
  n_permutations?: number;
}

export interface BenchmarkStrategyResult {
  strategy_name: string;
  strategy_type?: string;
  expected_group?: string;
  dataset_name?: string;
  verdict?: AuditVerdict | string;
  naive_cagr?: number | null;
  realistic_cagr?: number | null;
  naive_sharpe?: number | null;
  realistic_sharpe?: number | null;
  ast_findings_count?: number;
  critical_or_high_findings?: number;
  mcpt_p_value?: number | null;
  dsr?: number | null;
  detected?: boolean;
  false_positive?: boolean;
  [key: string]: unknown;
}

export interface BenchmarkSummaryJson {
  seed?: number;
  n_permutations?: number;
  total_strategies?: number;
  clean_count?: number;
  leaky_count?: number;
  flawed_count?: number;
  true_positive_rate?: number | null;
  false_positive_rate?: number | null;
  strategies?: BenchmarkStrategyResult[];
  results?: BenchmarkStrategyResult[];
  [key: string]: unknown;
}

export interface BenchmarkRunOut {
  id: string;
  status: AuditStatus;
  seed: number;
  n_permutations: number;
  total_strategies: number;
  clean_count: number;
  leaky_count: number;
  flawed_count: number;
  true_positive_rate: number | null;
  false_positive_rate: number | null;
  summary_json: BenchmarkSummaryJson | null;
  markdown_report: string | null;
  error_message: string | null;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
}
