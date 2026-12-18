from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Category = Literal["financial_health", "valuation", "business_quality", "risk"]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, frozen=True)


class InvestmentWeights(StrictModel):
    financial_health: Decimal = Field(default=Decimal(40), ge=0, le=100)
    valuation: Decimal = Field(default=Decimal(30), ge=0, le=100)
    business_quality: Decimal = Field(default=Decimal(20), ge=0, le=100)
    risk: Decimal = Field(default=Decimal(10), ge=0, le=100)

    @model_validator(mode="after")
    def total(self):
        """Require the investment category weights to add up to exactly 100."""
        if sum(self.model_dump().values()) != 100:
            raise ValueError("Investment category weights must total 100")
        return self


class ExpectedMetric(StrictModel):
    key: str = Field(min_length=1)
    category: Category
    weight: Decimal = Field(gt=0)
    mandatory: bool = False


class InvestmentScoringModel(StrictModel):
    version: str = Field(min_length=1)
    weights: InvestmentWeights = Field(default_factory=InvestmentWeights)
    metrics: list[ExpectedMetric] = Field(min_length=1)

    @model_validator(mode="after")
    def expected_metrics(self):
        """Require unique metric keys and at least one metric per weighted category."""
        if len({metric.key for metric in self.metrics}) != len(self.metrics):
            raise ValueError("Expected metric keys must be unique")
        for category, weight in self.weights.model_dump().items():
            if weight > 0 and not any(metric.category == category for metric in self.metrics):
                raise ValueError(f"Expected metrics required for {category}")
        return self


class ScoredMetric(StrictModel):
    score: Decimal | None = Field(default=None, ge=0, le=100)
    status: Literal["available", "missing", "stale", "invalid"]

    @model_validator(mode="after")
    def available_score(self):
        """Require a numeric score when a metric is available. Zero is a valid score."""
        if self.status == "available" and self.score is None:
            raise ValueError("Available metrics require a score")
        return self


class InvestmentScore(StrictModel):
    model_version: str
    investment_score: Decimal | None
    data_coverage: Decimal
    eligible: bool
    blocking_reasons: list[str]
