from datetime import date, timedelta

import pytest

from backend.services.research_performance import summarize

ENTRY = date(2025, 4, 21)
EXIT = date(2025, 5, 20)


def observation(**changes):
    return {
        "ticker": "AAPL",
        "decision": "matched",
        "model_version": "v1",
        "weights": {"valuation": 60, "growth": 40},
        "overall_score": 86,
        "entry_date": ENTRY,
        "exit_date": EXIT,
        "status": "completed",
        "stock_return": 10,
        "benchmark_return": 3,
        "excess_return": 7,
        **changes,
    }


def test_empty_archive_keeps_groups_but_does_not_invent_returns():
    result = summarize([])
    assert result["total"] == 0
    assert result["by_model"] == []
    assert [row["decision"] for row in result["by_decision"]] == ["matched", "rejected"]
    assert len(result["by_score"]) == 5
    for group in [result["overall"], *result["by_score"], *result["by_decision"]]:
        assert group["completed"] == group["overlapping"] == 0
        assert group["avg_return"] is group["avg_benchmark"] is None
        assert group["avg_excess"] is group["win_rate"] is None


def test_one_vote_per_scan_ticker_and_only_strict_outperformance_wins():
    rows = [
        observation(),
        observation(stock_return=3, excess_return=0),
        observation(decision="rejected", ticker="B", stock_return=-1, excess_return=-4),
        observation(status=None),
        observation(status="pending"),
        observation(status="retry"),
        observation(status="unavailable"),
        observation(decision="insufficient_data"),
        observation(decision="error"),
    ]
    result = summarize(iter(rows))
    assert result["total"] == 9
    assert result["insufficient_data"] == result["errors"] == 1
    assert result["overall"] == {
        "completed": 3,
        "pending": 2,
        "retry": 1,
        "unavailable": 1,
        "avg_return": 4,
        "avg_benchmark": 3,
        "avg_excess": 1,
        "win_rate": pytest.approx(100 / 3),
        "overlapping": 3,
    }
    assert result["by_score"][1] == {"band": "80–89", **result["overall"]}
    matched, rejected = result["by_decision"]
    assert matched["avg_return"] == 6.5
    assert matched["avg_excess"] == 3.5
    assert matched["win_rate"] == 50
    assert rejected["win_rate"] == rejected["overlapping"] == 0

    selected = summarize(rows, decision="rejected")
    assert selected["total"] == 9
    assert selected["insufficient_data"] == selected["errors"] == 1
    assert selected["by_decision"] == [rejected]
    assert selected["by_model"][0]["completed"] == 1
    assert selected["by_score"][1]["avg_excess"] == selected["overall"]["avg_excess"] == -4


def test_score_thresholds_preserve_fractional_and_unscored_results():
    scores = [100, 90, 89.9, 80, 79.9, 70, 69.9, 60, 59.9, 0, None, -1, 101, float("nan"), False]
    result = summarize(observation(overall_score=score) for score in scores)
    assert [(row["band"], row["completed"]) for row in result["by_score"]] == [
        ("90–100", 2),
        ("80–89", 2),
        ("70–79", 2),
        ("60–69", 2),
        ("Below 60", 2),
        ("Unscored", 5),
    ]


def test_models_are_grouped_by_version_and_weight_values_in_any_input_order():
    rows = [
        observation(model_version="v2"),
        observation(),
        observation(weights={"growth": 40.0, "valuation": 60.0}),
        observation(weights={"valuation": 20, "growth": 80}, status="retry"),
    ]
    result = summarize(rows)
    assert result == summarize(reversed(rows))
    assert [
        (row["model_version"], row["weights"]["growth"], row["completed"], row["overlapping"])
        for row in result["by_model"]
    ] == [("v1", 40, 2, 2), ("v1", 80, 0, 0), ("v2", 40, 1, 0)]
    assert result["by_model"][1]["retry"] == 1
    assert result["by_model"][1]["win_rate"] is None


def test_overlaps_count_each_affected_observation_only_once_per_group():
    # The long first window overlaps two disjoint windows. The last only touches it.
    rows = [
        observation(),
        observation(entry_date=ENTRY + timedelta(days=2), exit_date=ENTRY + timedelta(days=4)),
        observation(entry_date=ENTRY + timedelta(days=8), exit_date=ENTRY + timedelta(days=15)),
        observation(entry_date=EXIT, exit_date=EXIT + timedelta(days=30)),
        observation(status="retry", entry_date=EXIT, exit_date=EXIT + timedelta(days=30)),
    ]
    assert summarize(reversed(rows))["overall"]["overlapping"] == 3


@pytest.mark.parametrize(
    "invalid",
    [
        {"stock_return": None},
        {"benchmark_return": float("nan")},
        {"excess_return": float("inf")},
        {"excess_return": False},
        {"entry_date": None},
        {"exit_date": ENTRY},
        {"exit_date": ENTRY - timedelta(days=1)},
    ],
)
def test_bad_measurements_do_not_distort_valid_results_or_count_as_zero(invalid):
    result = summarize([observation(), observation(**invalid)])["overall"]
    assert result["completed"] == result["unavailable"] == 1
    assert result["avg_return"] == 10
    assert result["avg_excess"] == 7
    assert result["win_rate"] == 100
    assert result["overlapping"] == 0
