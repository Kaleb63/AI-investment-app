"""Internal score aggregation; eligibility is never permission to execute a trade."""

from decimal import Decimal

from backend.schemas.investment import InvestmentScore, InvestmentScoringModel, ScoredMetric


def score_investment(
    model: InvestmentScoringModel,
    observations: dict[str, ScoredMetric],
    *,
    financial_requirements_passed: bool | None = None,
    mandatory_risk_passed: bool | None = None,
    portfolio_exposure_passed: bool | None = None,
) -> InvestmentScore:
    """Score available metrics and list every reason the stock is ineligible.

    Split each category's weight among its expected metrics in proportion to
    their weights. Average only available scores and report their combined
    weight as coverage. Zero coverage gives no score. Unknown metric keys raise
    ValueError.

    Eligibility requires a score of at least 80, at least 85% coverage, all
    mandatory metrics available and all three checks explicitly passed.
    """
    if observations.keys() - {metric.key for metric in model.metrics}:
        raise ValueError("Observations contain metrics outside the expected model")
    category_totals = {
        category: sum(metric.weight for metric in model.metrics if metric.category == category)
        for category in model.weights.model_dump()
    }
    available_weight = Decimal(0)
    weighted_score = Decimal(0)
    blocking = []
    for metric in model.metrics:
        observation = observations.get(metric.key)
        if observation is None or observation.status != "available":
            if metric.mandatory:
                status = observation.status if observation else "missing"
                blocking.append(f"mandatory_metric:{metric.key}:{status}")
            continue
        weight = (
            getattr(model.weights, metric.category)
            * metric.weight
            / category_totals[metric.category]
        )
        available_weight += weight
        weighted_score += weight * observation.score
    score = weighted_score / available_weight if available_weight else None
    if score is None or score < 80:
        blocking.append("investment_score_below_80")
    if available_weight < 85:
        blocking.append("data_coverage_below_85")
    for gate, passed in (
        ("financial_requirements", financial_requirements_passed),
        ("mandatory_risk", mandatory_risk_passed),
        ("portfolio_exposure", portfolio_exposure_passed),
    ):
        if passed is not True:
            blocking.append(f"{gate}_not_passed")
    return InvestmentScore(
        model_version=model.version,
        investment_score=score,
        data_coverage=available_weight,
        eligible=not blocking,
        blocking_reasons=blocking,
    )
