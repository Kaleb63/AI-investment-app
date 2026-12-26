import { ApiError, request } from './client';

export type Decision = 'matched' | 'rejected';
export type DecisionFilter = 'all' | Decision;

/** Rates are already percentages. Excess is in percentage points. */
export interface OutcomeStats {
  completed: number;
  pending: number;
  retry: number;
  unavailable: number;
  overlapping: number;
  avg_return: number | null;
  avg_benchmark: number | null;
  avg_excess: number | null;
  win_rate: number | null;
}

export interface ResearchPerformance {
  /** These three counts always cover the full archive, even when filtering. */
  total: number;
  insufficient_data: number;
  errors: number;
  overall: OutcomeStats;
  by_score: (OutcomeStats & { band: string })[];
  by_decision: (OutcomeStats & { decision: Decision })[];
  by_model: (OutcomeStats & { model_version: string; weights: Record<string, number> })[];
}

/** Read saved outcomes only. Changing the filter cancels the previous request. */
export async function getPerformance(decision: DecisionFilter, signal: AbortSignal) {
  const query = decision === 'all' ? '' : `?decision=${decision}`;
  const data = await request<ResearchPerformance>(`/research/performance${query}`, { signal });
  if (
    !data.overall ||
    !Array.isArray(data.by_score) ||
    !Array.isArray(data.by_decision) ||
    !Array.isArray(data.by_model)
  ) {
    throw new ApiError('The server returned incomplete performance data.', 200, 'incompatible_api');
  }
  return data;
}
