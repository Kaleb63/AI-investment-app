"""Conservative adapter for Finnhub's annual US-GAAP financials-as-reported.

Unknown concepts, currencies, scales and ambiguous facts remain unavailable;
they must never silently become zero or a passing financial requirement.
"""

from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from backend.config import settings
from backend.errors import ProviderError
from backend.schemas.auto_investing import FinancialFact, FinancialInputs
from backend.schemas.common import normalize_ticker

CONCEPTS = {
    "current_assets": ("bs", ("AssetsCurrent",)),
    "current_liabilities": ("bs", ("LiabilitiesCurrent",)),
    "operating_income": ("ic", ("OperatingIncomeLoss",)),
    "revenue": (
        "ic",
        (
            "RevenueFromContractWithCustomerExcludingAssessedTax",
            "RevenueFromContractWithCustomerIncludingAssessedTax",
            "Revenues",
            "SalesRevenueNet",
        ),
    ),
    "operating_cash_flow": ("cf", ("NetCashProvidedByUsedInOperatingActivities",)),
    "capital_expenditure": ("cf", ("PaymentsToAcquirePropertyPlantAndEquipment",)),
    # Common-only payments do not establish total dividend coverage.
    "dividends": ("cf", ("PaymentsOfDividends",)),
}


def _date(value: Any) -> date | None:
    """Read the leading ISO date from a filing timestamp, or return None if invalid."""
    if not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def _concept(value: Any) -> str:
    """Strip a recognized US-GAAP prefix. Return an empty string for other concepts."""
    if not isinstance(value, str):
        return ""
    for prefix in ("us-gaap_", "us-gaap:"):
        if value.startswith(prefix):
            return value[len(prefix) :]
    return ""  # Company extensions are not assumed equivalent to US-GAAP.


def _fact(filing: dict, key: str, as_of: date, *, historical: bool = False) -> FinancialFact:
    """Read one supported USD amount and keep its filing details and status.

    Missing entries stay missing. Conflicting amounts or unsupported units
    are invalid. A stale amount keeps its value for inspection. Prior-year
    facts skip only the freshness check.
    """
    section, concepts = CONCEPTS[key]
    start, end, filed = (_date(filing.get(k)) for k in ("startDate", "endDate", "filedDate"))
    evidence = dict(
        period_start=start,
        period_end=end,
        filed_date=filed,
        accession=str(filing["accessNumber"]) if filing.get("accessNumber") else None,
    )
    if not start or not end or not filed or not 330 <= (end - start).days <= 380:
        return FinancialFact(**evidence, status="invalid", reason="Invalid annual reporting dates")
    if filed < end or filed > as_of or end > as_of:
        return FinancialFact(
            **evidence, status="invalid", reason="Invalid filing availability date"
        )
    report = filing.get("report")
    rows = report.get(section) if isinstance(report, dict) else None
    if not isinstance(rows, list):
        return FinancialFact(**evidence, reason=f"Missing {section} statement")
    matches = [
        row for row in rows if isinstance(row, dict) and _concept(row.get("concept")) in concepts
    ]
    if not matches:
        return FinancialFact(**evidence, reason=f"No supported {key} concept reported")

    values: list[Decimal] = []
    for row in matches:
        evidence.update(concept=str(row.get("concept")), unit=str(row.get("unit", "")))
        # Finnhub as-reported values are expected in base units. Do not guess a multiplier.
        if row.get("unit") != "USD" or row.get("scale", 0) not in (0, "0"):
            return FinancialFact(**evidence, status="invalid", reason="Unsupported unit or scale")
        if row.get("segment") or row.get("dimensions"):
            return FinancialFact(**evidence, status="invalid", reason="Segmented fact is ambiguous")
        for field, expected in (("startDate", start), ("endDate", end)):
            if field in row and _date(row[field]) != expected:
                return FinancialFact(**evidence, status="invalid", reason="Fact period mismatch")
        try:
            if isinstance(row.get("value"), bool):
                raise InvalidOperation
            value = Decimal(str(row.get("value")))
            if not value.is_finite() or abs(value) > Decimal("1e30"):
                raise InvalidOperation
        except InvalidOperation:
            return FinancialFact(**evidence, status="invalid", reason="Invalid monetary value")
        values.append(value)
    if len(set(values)) != 1:
        return FinancialFact(**evidence, status="invalid", reason="Conflicting reported facts")
    if key in {"capital_expenditure", "dividends"} and values[0] < 0:
        return FinancialFact(
            **evidence, status="invalid", reason="Cash payment concept requires a nonnegative value"
        )
    if not historical and (as_of - end).days > settings.financial_statement_max_age_days:
        return FinancialFact(
            **evidence,
            value=values[0],
            status="stale",
            reason="Annual statement exceeds the configured freshness window",
        )
    return FinancialFact(**evidence, value=values[0], status="available")


def normalize_financials(ticker: str, payload: Any, *, as_of: date) -> FinancialInputs:
    """Extract the latest annual figures and comparable prior cash flows as of a date.

    Raise ProviderError for a malformed response or a mismatched symbol.
    If no filing qualifies, return the normalized ticker with missing facts.
    """
    ticker = normalize_ticker(ticker)
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
        raise ProviderError(
            "invalid_financial_response", "Invalid financial statement response", 502
        )
    if payload.get("symbol") and payload["symbol"] != ticker:
        raise ProviderError("financial_symbol_mismatch", "Financial statement symbol mismatch", 502)
    result = FinancialInputs(ticker=ticker, as_of=as_of)
    annual = []
    for item in payload["data"]:
        if not isinstance(item, dict) or item.get("form") not in {"10-K", "10-K/A"}:
            continue
        end, filed = _date(item.get("endDate")), _date(item.get("filedDate"))
        if end and end <= as_of and (filed is None or filed <= as_of):
            annual.append(item)
    if not annual:
        return result
    annual.sort(
        key=lambda item: (
            _date(item["endDate"]),
            _date(item.get("filedDate")) or date.min,
            str(item.get("acceptedDate", "")),
        ),
        reverse=True,
    )
    current = annual[0]
    end, start = _date(current["endDate"]), _date(current.get("startDate"))
    for key in CONCEPTS:
        setattr(result, key, _fact(current, key, as_of))

    # An amended copy of the current period is not the prior year.
    previous = next(
        (item for item in annual if 330 <= (end - _date(item["endDate"])).days <= 380), None
    )
    if previous is not None:
        prior_end = _date(previous["endDate"])
        prior_start = _date(previous.get("startDate"))
        comparable = (
            start is not None
            and prior_start is not None
            and 0 < (start - prior_end).days <= 7
            and abs((end - start).days - (prior_end - prior_start).days) <= 14
        )
        for key in ("operating_cash_flow", "capital_expenditure"):
            fact = _fact(previous, key, as_of, historical=True)
            if not comparable:
                fact = fact.model_copy(
                    update={
                        "status": "invalid",
                        "reason": "Prior annual period is not comparable",
                        "value": None,
                    }
                )
            setattr(result, f"prior_{key}", fact)
    return result
