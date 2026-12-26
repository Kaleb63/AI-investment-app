"""Aggregates of saved 21-session observations, without individual screen evidence."""

from typing import Literal

from pydantic import BaseModel, FiniteFloat, NonNegativeInt

Decision = Literal["matched", "rejected"]


class PerformanceStats(BaseModel):
    """Returns and win rate are percentages. Excess is in percentage points.

    All four metrics are null when no completed observations are available.
    Overlapping counts completed observations sharing time with another in this group.
    """

    completed: NonNegativeInt
    pending: NonNegativeInt
    retry: NonNegativeInt
    unavailable: NonNegativeInt
    overlapping: NonNegativeInt
    avg_return: FiniteFloat | None
    avg_benchmark: FiniteFloat | None
    avg_excess: FiniteFloat | None
    win_rate: FiniteFloat | None


class ScorePerformance(PerformanceStats):
    band: str


class DecisionPerformance(PerformanceStats):
    decision: Decision


class ModelPerformance(PerformanceStats):
    model_version: str
    weights: dict[str, FiniteFloat]


class ResearchPerformance(BaseModel):
    """Totals for all saved observations, followed by the selected decision's results."""

    total: NonNegativeInt
    insufficient_data: NonNegativeInt
    errors: NonNegativeInt
    overall: PerformanceStats
    by_score: list[ScorePerformance]
    by_decision: list[DecisionPerformance]
    by_model: list[ModelPerformance]
