from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_serializer,
    model_validator,
)

from backend.config import settings
from backend.schemas.common import normalize_ticker

DataStatus = Literal["available", "missing", "stale", "invalid"]
RuleStatus = Literal["passed", "failed", "missing", "stale", "invalid"]
MAX_BATCH_SIZE = min(settings.auto_investing_max_batch_size, settings.max_scan_tickers)


class FinancialFact(BaseModel):
    value: Decimal | None = Field(default=None, allow_inf_nan=False)
    status: DataStatus = "missing"
    reason: str | None = None
    concept: str | None = None
    unit: str | None = None
    period_start: date | None = None
    period_end: date | None = None
    filed_date: date | None = None
    accession: str | None = None


class FinancialInputs(BaseModel):
    ticker: str
    as_of: date
    current_assets: FinancialFact = Field(default_factory=FinancialFact)
    current_liabilities: FinancialFact = Field(default_factory=FinancialFact)
    operating_income: FinancialFact = Field(default_factory=FinancialFact)
    revenue: FinancialFact = Field(default_factory=FinancialFact)
    operating_cash_flow: FinancialFact = Field(default_factory=FinancialFact)
    capital_expenditure: FinancialFact = Field(default_factory=FinancialFact)
    dividends: FinancialFact = Field(default_factory=FinancialFact)
    prior_operating_cash_flow: FinancialFact = Field(default_factory=FinancialFact)
    prior_capital_expenditure: FinancialFact = Field(default_factory=FinancialFact)


class FinancialRule(BaseModel):
    key: str
    status: RuleStatus
    value: Decimal | None = Field(default=None, allow_inf_nan=False)
    requirement: str
    reason: str
    inputs: list[str]


class FinancialScreenResult(BaseModel):
    ticker: str
    status: Literal["passed", "failed", "missing", "stale", "invalid", "provider_error"]
    financial_requirements_passed: bool = False
    advances_to_research: bool = False
    investment_eligible: Literal[False] = False
    rules: list[FinancialRule] = Field(default_factory=list)
    financials: FinancialInputs | None = None
    error_code: str | None = None
    reason: str | None = None


class AutoInvestingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tickers: list[str] | None = Field(default=None, min_length=1, max_length=MAX_BATCH_SIZE)
    limit: int = Field(default=min(10, MAX_BATCH_SIZE), ge=1, le=MAX_BATCH_SIZE, strict=True)
    offset: int = Field(default=0, ge=0, strict=True)

    @field_validator("tickers")
    @classmethod
    def normalize(cls, tickers: list[str] | None) -> list[str] | None:
        """Keep the first occurrence of each normalized symbol, or None for a paged scan."""
        if tickers is None:
            return None
        return list(dict.fromkeys(normalize_ticker(ticker) for ticker in tickers))

    @model_validator(mode="after")
    def exclusive_modes(self):
        """Reject explicit tickers combined with a user-supplied limit or offset."""
        if self.tickers is not None and {"limit", "offset"} & self.model_fields_set:
            raise ValueError("use either tickers or limit/offset, not both")
        return self

    @model_serializer
    def serialize_mode(self):
        """Save only the chosen scan inputs so the request can be validated again."""
        if self.tickers is not None:
            return {"tickers": self.tickers}
        return {"limit": self.limit, "offset": self.offset}


class AutoInvestingResponse(BaseModel):
    scan_id: str | None = None
    created_at: datetime
    model_version: Literal["financial-screen-v1"] = "financial-screen-v1"
    request: AutoInvestingRequest
    total_available: int
    processed_count: int
    next_offset: int | None = None
    duration_seconds: float
    results: list[FinancialScreenResult]
