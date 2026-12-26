/** Null marks an unavailable number. Zero is a reported value. */
export type Nullable = number | null;

/** Growth, margin and return fields use percentages directly. A value of 12 means 12%. */
export interface Metrics {
  ticker: string;
  pe_ratio: Nullable;
  eps: Nullable;
  revenue_growth: Nullable;
  eps_growth: Nullable;
  profit_margin: Nullable;
  return_on_equity: Nullable;
  current_ratio: Nullable;
  beta: Nullable;
  '52_week_return': Nullable;
}

/** The research score comes from the backend. It carries no investment eligibility decision. */
export interface EquityScore {
  /** A score out of 100, or null when no category with positive weight can be scored. */
  overall_score: Nullable;
  signal: string;
  /** Percentage of the configured weight covered by scored categories. */
  data_coverage: number;
  categories: Record<string, Nullable>;
  /** Original percentage weights, including categories with no score. */
  weights: Record<string, number>;
  reasons: string[];
}
export interface Analysis {
  ticker: string;
  metrics: Metrics;
  score: EquityScore;
}

/** The displayed price comes from quote.c. The daily change is an amount in d and a percent in dp. */
export interface Quote {
  ticker: string;
  price: number;
  quote: {
    c: number;
    d: Nullable;
    dp: Nullable;
    h: Nullable;
    l: Nullable;
    o: Nullable;
    pc: Nullable;
    t: number;
  };
}

/** ISO calendar date and daily close, ordered oldest to newest. */
export interface PricePoint {
  date: string;
  close: number;
}

/** Returns and volatility are percentages. Moving averages use price units. */
export interface Historical {
  ticker: string;
  start_date: string;
  end_date: string;
  observations: number;
  latest_close: number;
  prices?: PricePoint[];
  returns: Record<string, Nullable>;
  annualized_volatility: Nullable;
  moving_averages: Record<string, Nullable>;
  note: string;
}

/** An omitted or null threshold leaves that filter off. A supplied zero still applies. */
export interface Criteria {
  min_score?: number | null;
  max_pe_ratio?: number | null;
  min_revenue_growth?: number | null;
  min_eps_growth?: number | null;
  min_profit_margin?: number | null;
  min_return_on_equity?: number | null;
  min_current_ratio?: number | null;
}
export interface Match extends Analysis {
  passed_criteria: string[];
  ai_explanation?: string | null;
}

/** At least one rule failed. Other rules may also lack enough data to evaluate. */
export interface Rejected extends Match {
  failed_criteria: {
    criterion: string;
    comparison: string;
    required_value: number;
    actual_value: number;
  }[];
  unevaluated_criteria: { criterion: string; required_value: number; reason: string }[];
}

/** A live scan includes timings and one outcome per unique ticker. */
export interface ScreenResult {
  scan_id?: string | null;
  criteria: Criteria;
  summary: {
    total_requested: number;
    successfully_analyzed: number;
    matched: number;
    rejected: number;
    unavailable: number;
    errored: number;
  };
  performance: {
    duration_seconds: number;
    stocks_attempted: number;
    stocks_successfully_analyzed: number;
    stocks_failed: number;
    average_processing_seconds: number;
    successful_stocks_per_second: number;
    failure_percentage: number;
    cache_hits: number;
    cache_misses: number;
  };
  matching_stocks: Match[];
  rejected_stocks: Rejected[];
  /** Includes both missing data and errors. The summary counts them separately. */
  unavailable_stocks: {
    ticker: string;
    status: string;
    reason: string;
    missing_criteria: { criterion: string; reason: string }[];
  }[];
}

/** Explanation errors are keyed by ticker and leave the screening results intact. */
export interface AIScreenResult {
  query: string;
  interpreted_criteria: Criteria;
  number_of_stocks_searched: number;
  results: ScreenResult;
  explanation_errors: Record<string, string>;
}

/** A holding can contribute to portfolio value and weight even when it has no equity score. */
export interface Holding {
  ticker: string | null;
  name: string | null;
  type: string;
  shares: Nullable;
  price: Nullable;
  value: Nullable;
  weight: Nullable;
  sector?: string | null;
  analysis?: { metrics?: Metrics; score?: EquityScore; status?: string; reason?: string } | null;
}

/** Position weights, concentration shares and allocations are percentages of portfolio value. */
export interface Portfolio {
  simulated: boolean;
  total_value: Nullable;
  /** A connected portfolio can be missing whole accounts or individual values. */
  failed_connections?: number;
  unpriced_positions?: number;
  position_count: number;
  largest_position: { ticker: string | null; name: string | null; weight: number } | null;
  top_3_concentration: Nullable;
  top_5_concentration: Nullable;
  /** Sum of squared percentage weights. One 100% holding gives an index of 10,000. */
  concentration_hhi: Nullable;
  effective_position_count: Nullable;
  asset_type_allocation: Record<string, number>;
  sector_allocation: Record<string, number>;
  largest_sector: { sector: string; weight: number } | null;
  holdings: Holding[];
  /** Null when commentary was skipped or unavailable. The calculated figures remain usable. */
  ai_explanation: string | null;
}
export interface User {
  id: string;
  email: string;
  created_at: string;
  /** The desktop launcher only selects connected mode for a saved production link. */
  plaid_environment?: 'sandbox' | 'production';
  plaid_connected?: boolean;
  plaid_robinhood_connected?: boolean;
}
export interface WatchlistEntry {
  id: string;
  ticker: string;
  created_at: string;
}
export interface SavedScreen {
  id: string;
  name: string;
  criteria: Criteria;
  created_at: string;
}
export interface ScanHistory {
  id: string;
  has_snapshot?: boolean;
  criteria: Criteria;
  stocks_analyzed: number;
  matches: number;
  failures: number;
  duration_seconds: number;
  created_at: string;
}
/** Partial evidence can exist even when a required rule couldn't be evaluated. */
export interface ScanObservation {
  ticker: string;
  status: 'matched' | 'rejected' | 'insufficient_data' | 'error';
  metrics: Metrics | null;
  score: EquityScore | null;
  passed_criteria: string[];
  failed_criteria: Rejected['failed_criteria'];
  unevaluated_criteria: Rejected['unevaluated_criteria'];
  reason: string | null;
}
/** Percentage-point returns for the same two US sessions. Only completed rows have prices. */
export interface ResearchOutcome {
  ticker: string;
  status: 'pending' | 'retry' | 'completed' | 'unavailable';
  entry_date: string;
  exit_date: string;
  entry_price: number | null;
  exit_price: number | null;
  benchmark_entry_price: number | null;
  benchmark_exit_price: number | null;
  stock_return: number | null;
  benchmark_return: number | null;
  excess_return: number | null;
  direction: 'up' | 'down' | 'flat' | null;
  reason: string | null;
  evaluated_at: string | null;
  data_source: string | null;
  benchmark: 'SPY';
  horizon_sessions: 21;
  evaluation_version: string;
}

/** Original research inputs and outcomes, in normalized request order. */
export interface ScanSnapshot {
  scan_id: string;
  created_at: string;
  source: 'screen' | 'ai_screen';
  model_version: string;
  weights: EquityScore['weights'];
  criteria: Criteria;
  summary: ScreenResult['summary'];
  observations: ScanObservation[];
}
export interface Connection {
  id: string;
  item_id: string;
  institution_id: string | null;
  institution_name: string | null;
  connection_status: string;
}

/** The total counts all matching symbols before the server applies the offset and page limit. */
export interface Universe {
  source: string;
  total_available: number;
  offset: number;
  limit: number;
  symbols: { ticker: string; name: string; asset_type: string; exchange: string }[];
}
