"""Summarize saved scan decisions and their paired 21-session SPY measurements."""

from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date
from math import fsum, isfinite
from typing import Any, NamedTuple

_BANDS = ((90, "90–100"), (80, "80–89"), (70, "70–79"), (60, "60–69"), (0, "Below 60"))


def _finite(value: Any) -> bool:
    return type(value) in (float, int) and isfinite(value)


def _band(score: float | None) -> str:
    if _finite(score) and 0 <= score <= 100:
        return next(label for floor, label in _BANDS if score >= floor)
    return "Unscored"


class _Measurement(NamedTuple):
    entry: date
    exit: date
    stock: float
    benchmark: float
    excess: float


def _outcome(row: Mapping[str, Any]) -> _Measurement | str:
    status = row["status"]
    if status != "completed":
        return "pending" if status is None else status

    entry, end = row["entry_date"], row["exit_date"]
    stock, benchmark, excess = row["stock_return"], row["benchmark_return"], row["excess_return"]
    if (
        type(entry) is not date
        or type(end) is not date
        or entry >= end
        or not all(map(_finite, (stock, benchmark, excess)))
    ):
        return "unavailable"
    return _Measurement(entry, end, stock, benchmark, excess)


def _overlap_count(results: list[_Measurement]) -> int:
    """Count affected observations, not pairs. Sharing only an endpoint is harmless."""
    windows = sorted((r.entry, r.exit) for r in results)
    furthest_exit = date.min
    count = 0
    for i, (entry, end) in enumerate(windows):
        # Earlier windows can nest. Of later windows, only the next start matters.
        if entry < furthest_exit or (i + 1 < len(windows) and windows[i + 1][0] < end):
            count += 1
        furthest_exit = max(furthest_exit, end)
    return count


@dataclass
class _Sample:
    completed: list[_Measurement] = field(default_factory=list)
    pending: int = 0
    retry: int = 0
    unavailable: int = 0

    def add(self, outcome: _Measurement | str) -> None:
        if isinstance(outcome, _Measurement):
            self.completed.append(outcome)
        elif outcome == "pending":
            self.pending += 1
        elif outcome == "retry":
            self.retry += 1
        else:
            self.unavailable += 1

    def stats(self) -> dict:
        rows = self.completed
        n = len(rows)
        return {
            "completed": n,
            "pending": self.pending,
            "retry": self.retry,
            "unavailable": self.unavailable,
            "avg_return": fsum(r.stock for r in rows) / n if n else None,
            "avg_benchmark": fsum(r.benchmark for r in rows) / n if n else None,
            "avg_excess": fsum(r.excess for r in rows) / n if n else None,
            "win_rate": 100 * sum(r.excess > 0 for r in rows) / n if n else None,
            "overlapping": _overlap_count(rows),
        }


def summarize(rows: Iterable[Mapping[str, Any]], decision: str | None = None) -> dict:
    """Weight each scan/ticker equally, using only evidence saved at screen and evaluation.

    Total and both screening failure counts always describe the whole archive.
    All other groups, including their overlap counts, respect the decision filter.
    """
    total = insufficient_data = errors = 0
    overall = _Sample()
    bands = {label: _Sample() for _, label in _BANDS}
    decisions = {key: _Sample() for key in ("matched", "rejected") if decision in (None, key)}
    models = defaultdict(_Sample)
    for row in rows:
        total += 1
        result = row["decision"]
        if result == "insufficient_data":
            insufficient_data += 1
        elif result == "error":
            errors += 1
        if result not in decisions:
            continue

        band = _band(row["overall_score"])
        if band not in bands:
            bands[band] = _Sample()
        model = row["model_version"], tuple(sorted(row["weights"].items()))
        outcome = _outcome(row)
        for sample in (overall, bands[band], decisions[result], models[model]):
            sample.add(outcome)

    return {
        "total": total,
        "insufficient_data": insufficient_data,
        "errors": errors,
        "overall": overall.stats(),
        "by_score": [{"band": key, **sample.stats()} for key, sample in bands.items()],
        "by_decision": [{"decision": key, **sample.stats()} for key, sample in decisions.items()],
        "by_model": [
            {"model_version": version, "weights": dict(weights), **sample.stats()}
            for (version, weights), sample in sorted(models.items())
        ],
    }
