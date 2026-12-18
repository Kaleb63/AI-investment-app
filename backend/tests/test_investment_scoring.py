from decimal import Decimal

import pytest
from pydantic import ValidationError

from backend.schemas.investment import InvestmentScoringModel, InvestmentWeights, ScoredMetric
from backend.services.investment_scoring_service import score_investment


@pytest.fixture
def model():
    return InvestmentScoringModel(
        version="test-v1",
        metrics=[
            {"key": key, "category": category, "weight": 1, "mandatory": key == "health"}
            for key, category in [
                ("health", "financial_health"),
                ("absolute", "valuation"),
                ("relative", "valuation"),
                ("quality", "business_quality"),
                ("risk", "risk"),
            ]
        ],
    )


def evaluate(model, observations, **overrides):
    gates = dict(
        financial_requirements_passed=True,
        mandatory_risk_passed=True,
        portfolio_exposure_passed=True,
    )
    return score_investment(model, observations, **(gates | overrides))


def test_score_and_full_expected_coverage_boundaries(model):
    observations = {m.key: ScoredMetric(score=80, status="available") for m in model.metrics}
    del observations["relative"]
    result = evaluate(model, observations)
    assert result.investment_score == 80 and result.data_coverage == 85 and result.eligible
    observations["quality"] = ScoredMetric(score=Decimal("79.999"), status="available")
    assert not evaluate(model, observations).eligible
    observations.pop("risk")
    assert evaluate(model, observations).data_coverage == 75


@pytest.mark.parametrize(
    "gate",
    [
        "financial_requirements_passed",
        "mandatory_risk_passed",
        "portfolio_exposure_passed",
    ],
)
@pytest.mark.parametrize("value", [False, None, "true"])
def test_high_score_cannot_override_gates(model, gate, value):
    observations = {m.key: ScoredMetric(score=100, status="available") for m in model.metrics}
    assert not evaluate(model, observations, **{gate: value}).eligible


def test_missing_categories_normalize_score_without_inflating_coverage(model):
    result = evaluate(model, {"health": ScoredMetric(score=100, status="available")})
    assert result.investment_score == 100 and result.data_coverage == 40
    assert not result.eligible


def test_stale_mandatory_and_no_available_weight(model):
    result = evaluate(model, {"health": ScoredMetric(score=100, status="stale")})
    assert result.investment_score is None and result.data_coverage == 0
    assert "mandatory_metric:health:stale" in result.blocking_reasons


def test_unknown_metrics_rejected(model):
    with pytest.raises(ValueError, match="outside"):
        evaluate(model, {"unknown": ScoredMetric(score=100, status="available")})


@pytest.mark.parametrize("score", [-1, 101, "NaN", "Infinity", None])
def test_invalid_metric_scores(score):
    with pytest.raises(ValidationError):
        ScoredMetric(score=score, status="available")


def test_invalid_weights_and_model(model):
    with pytest.raises(ValidationError):
        InvestmentWeights(financial_health=41)
    with pytest.raises(ValidationError):
        InvestmentScoringModel(version="test", metrics=model.metrics + [model.metrics[0]])
    with pytest.raises(ValidationError):
        InvestmentScoringModel(version="test", metrics=model.metrics[:1])
