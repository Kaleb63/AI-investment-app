from decimal import Decimal

from backend.schemas.auto_investing import FinancialInputs, FinancialRule, FinancialScreenResult

RULES = (
    ("current_ratio", ["current_assets", "current_liabilities"], "Current ratio > 1"),
    ("operating_margin", ["operating_income", "revenue"], "Operating margin > 0.15"),
    ("positive_fcf", ["operating_cash_flow", "capital_expenditure"], "Free cash flow > 0"),
    (
        "fcf_growth",
        [
            "operating_cash_flow",
            "capital_expenditure",
            "prior_operating_cash_flow",
            "prior_capital_expenditure",
        ],
        "Annual FCF growth > 0 with positive prior FCF",
    ),
    (
        "dividend_coverage",
        ["operating_cash_flow", "capital_expenditure", "dividends"],
        "Free cash flow >= reported cash dividends",
    ),
)


def screen_financials(financials: FinancialInputs) -> FinancialScreenResult:
    """Check annual figures against all five rules and explain each result.

    A failed rule takes priority over invalid, stale or missing data in the
    overall result. Passing every rule advances the stock to research only.
    """
    rules = []
    for key, names, requirement in RULES:
        facts = [getattr(financials, name) for name in names]
        unavailable = next(
            (
                status
                for status in ("invalid", "stale", "missing")
                if any(fact.status == status for fact in facts)
            ),
            None,
        )
        rule = FinancialRule(
            key=key,
            inputs=names,
            requirement=requirement,
            status=unavailable or "invalid",
            reason="Required facts unavailable",
        )
        if unavailable:
            rule.reason = "; ".join(
                f"{name}: {fact.reason or fact.status}"
                for name, fact in zip(names, facts, strict=True)
                if fact.status != "available"
            )
        elif any(fact.value is None for fact in facts):
            rule.reason = "Available fact has no value"
        else:
            values = [fact.value for fact in facts]
            value = None
            passed = False
            if key in {"current_ratio", "operating_margin"}:
                if values[1] <= 0 or (key == "current_ratio" and values[0] < 0):
                    rule.reason = "Ratio requires a positive denominator and valid assets"
                else:
                    value = values[0] / values[1]
                    passed = value > (Decimal(1) if key == "current_ratio" else Decimal("0.15"))
            elif any(values[index] < 0 for index in ([1, 3] if key == "fcf_growth" else [1])):
                rule.reason = "Capital expenditure must be a nonnegative cash payment"
            else:
                fcf = values[0] - values[1]
                if key == "positive_fcf":
                    value, passed = fcf, fcf > 0
                elif key == "fcf_growth":
                    prior_fcf = values[2] - values[3]
                    if prior_fcf <= 0:
                        rule.reason = "FCF percentage growth requires a positive prior-year base"
                    else:
                        value = (fcf - prior_fcf) / prior_fcf
                        passed = value > 0
                elif values[2] < 0:
                    rule.reason = "Dividends must be a nonnegative cash payment"
                else:
                    value, passed = fcf - values[2], fcf >= values[2]
            if value is not None:
                rule.value = value
                rule.status = "passed" if passed else "failed"
                rule.reason = "Requirement met" if passed else "Requirement not met"
        rules.append(rule)
    status = next(
        (
            status
            for status in ("failed", "invalid", "stale", "missing")
            if any(rule.status == status for rule in rules)
        ),
        "passed",
    )
    return FinancialScreenResult(
        ticker=financials.ticker,
        status=status,
        financials=financials,
        rules=rules,
        financial_requirements_passed=status == "passed",
        advances_to_research=status == "passed",
    )
