import type { DecisionFilter, OutcomeStats, ResearchPerformance } from '../api/research';

/** Fixed illustrative summaries. All measurements in this sample have overlapping dates. */
function sample(
  completed: number,
  stock: number,
  spy: number,
  wins: number,
  pending: number,
  retry = 0,
  unavailable = 0,
): OutcomeStats {
  return {
    completed,
    overlapping: completed,
    avg_return: stock,
    avg_benchmark: spy,
    avg_excess: stock - spy,
    win_rate: (100 * wins) / completed,
    pending,
    retry,
    unavailable,
  };
}

const matched = sample(50, 2.4, 1, 29, 3, 1, 1);
const rejected = sample(50, 0.8, 1, 23, 8, 1, 2);
const bands = ['90–100', '80–89', '70–79', '60–69', 'Below 60'];
const weights = {
  growth: 25,
  profitability: 25,
  valuation: 20,
  financial_health: 15,
  momentum: 15,
};
const fixtures = {
  all: {
    overall: sample(100, 1.6, 1, 52, 11, 2, 3),
    scores: [
      sample(20, 4.2, 1.1, 15, 1, 1),
      sample(20, 1.9, 0.9, 11, 3, 1),
      sample(20, 3, 1.5, 12, 4),
      sample(20, 0.5, 0.5, 9, 2, 0, 1),
      sample(20, -1.6, 1, 5, 1, 0, 2),
    ],
    models: [sample(50, 1.5, 0.9, 25, 6, 2, 1), sample(50, 1.7, 1.1, 27, 5, 0, 2)],
  },
  matched: {
    overall: matched,
    scores: [
      sample(10, 5.2, 1.1, 8, 0, 1),
      sample(10, 2.4, 0.9, 6, 1),
      sample(10, 4.5, 1.5, 7, 2),
      sample(10, 1.2, 0.5, 5, 0),
      sample(10, -1.3, 1, 3, 0, 0, 1),
    ],
    models: [sample(25, 2.8, 0.9, 15, 2, 1), sample(25, 2, 1.1, 14, 1, 0, 1)],
  },
  rejected: {
    overall: rejected,
    scores: [
      sample(10, 3.2, 1.1, 7, 1),
      sample(10, 1.4, 0.9, 5, 2, 1),
      sample(10, 1.5, 1.5, 5, 2),
      sample(10, -0.2, 0.5, 4, 2, 0, 1),
      sample(10, -1.9, 1, 2, 1, 0, 1),
    ],
    models: [sample(25, 0.2, 0.9, 10, 4, 1, 1), sample(25, 1.4, 1.1, 13, 4, 0, 1)],
  },
};

export function demoPerformance(filter: DecisionFilter): ResearchPerformance {
  const { overall, scores, models } = fixtures[filter];
  const decisions = ['matched', 'rejected'] as const;
  return {
    total: 121,
    insufficient_data: 4,
    errors: 1,
    overall,
    by_score: scores.map((row, index) => ({ ...row, band: bands[index] })),
    by_decision: decisions
      .filter((decision) => filter === 'all' || decision === filter)
      .map((decision) => ({ ...fixtures[decision].overall, decision })),
    by_model: [
      { ...models[0], model_version: 'demo-v1', weights },
      { ...models[1], model_version: 'demo-v2', weights: { ...weights, growth: 20, momentum: 20 } },
    ],
  };
}
