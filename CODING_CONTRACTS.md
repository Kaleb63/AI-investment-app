# Aether coding contracts

A contract tells someone what they can count on when they call a function.
Start with what the function takes and returns. Add the exception, side effect
or limit a caller could easily miss.

| Area | What to explain | Example from Aether |
| --- | --- | --- |
| Business logic | Which rule decides the outcome? | [Financial screening](backend/services/financial_screening_service.py) advances a stock to research only when all five rules pass. Passing does not approve a trade. |
| API functions | Who can call it, what changes and how can it fail? | [Adding a watchlist entry](backend/routes/watchlist.py) checks the quote and saves the ticker for the signed-in user. A duplicate returns HTTP 409. |
| Scoring algorithms | What do the units, weights and missing inputs mean? | [Research scoring](backend/services/scoring_service.py) averages only the available categories by weight. With the default weights, a missing valuation alone leaves 80% coverage. |
| Data transformations | What changes and what stays intact? | [Ticker parsing](frontend/src/utils/format.ts) turns `aapl, MSFT aapl` into `["AAPL", "MSFT"]`. An invalid symbol rejects the whole list. |
| Complex helper functions | Which edge case or ordering rule matters? | [Explanation rendering](backend/services/explanation_service.py) puts required facts first. An unknown or repeated ID in the selection raises `ProviderError`. |

## Where to write one

Use a Python docstring, a short comment above a FastAPI route decorator, or
JSDoc above a TypeScript function. Keep the contract beside the code and update
both together. Skip details already clear from the function name and types.

The [frontend coding contracts](frontend/README.md#frontend-coding-contracts)
show how these five areas apply to React components, API calls and shared data types.

## Worked example

Suppose a stock scores 100 on financial health and every other category is
missing. With the default [investment weights](backend/schemas/investment.py),
financial health accounts for 40% of the model.

The [investment scoring function](backend/services/investment_scoring_service.py)
returns a **score of 100** and **coverage of 40%**. The stock is **ineligible**
because coverage is below 85%. The score tells you how the available evidence
rates. Coverage tells you how much evidence the score represents.
