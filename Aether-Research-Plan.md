# Aether quantitative research plan

Can a screen separate companies that subsequently outperform from the ones
it rejects? Answering this requires the original evidence for **both** groups.
A score is a research signal. A screen match does not authorize an order.

## Phase 1 · Prediction accountability

### 1A · Remember each screen

**Implemented.** In Aether Desktop, run a live screen and open **Research
history → View snapshot**. Expand any ticker to see its evidence.

1. Save the original criteria, UTC time, scoring version and actual weights
   for each profile run of Screener or AI search.
2. Preserve one observation per distinct ticker in input order. Record matches,
   rejections, insufficient data and provider errors separately. Keep the inputs,
   category scores, coverage and rule outcomes available at the time.
3. Open the saved evidence from History without calling a provider or recalculating
   scores. Keep older summaries readable. Never reconstruct missing history from
   today's data.

The existing `scan_history` row owns the scan, its criteria and counts.
`research_scans` adds the model, weights and source under the same ID.
`research_observations` uses the pair of scan ID and ticker as its key.
All three writes succeed or fail together. Only the owner can load the snapshot.
Guest requests keep the existing summary-only behavior. AI prompts, explanation
text, portfolio holdings and credentials stay outside the snapshot.

The [history tests](backend/tests/test_scan_history.py) cover duplicate
tickers, real zeros, missing and invalid values, custom weights, timeouts,
two profiles, older rows and a failed write.

To follow a screen through the code, start at
[`_analyze_one`](backend/services/screening_service.py). For example, a stock
with a P/E of 32 and a maximum of 30 is rejected even if its score is high.
[`save_scan`](backend/services/scan_history_service.py) writes the score,
the observed 32 and the threshold of 30 together. Later, [the History
viewer](frontend/src/components/common/ScanSnapshotDialog.tsx) reads those
same numbers even if the company's P/E has since fallen below 30.

### 1B · Measure outcomes after 21 trading sessions

**Implemented.** For each matched or rejected ticker, compare Tiingo adjusted
closes on the next NYSE session after the scan date and 21 sessions after that.
Use the same dates for SPY. Direction reflects the stock's own return. Excess
return is the stock return minus SPY's return in percentage points.

The [evaluation service](backend/services/research_outcomes.py) keeps results
separate from the original observations. Each scan, ticker and evaluation version
has at most one result. Unmeasured rows appear as pending. Temporary failures
can be retried. Unavailable observations remain visible without invented returns.
See the [setup guide](README.md) for the price key and desktop schedule.

### 1C · Review results

**Implemented.** Open **Research → Performance** to compare saved 21-session
returns with SPY. Filter by matched or rejected stocks. The [report](frontend/src/pages/ResearchPage.tsx)
groups results by score band, screen decision and model version with its original
weights. Demo results are simulated.

The [calculation](backend/services/research_performance.py) gives each completed
scan and ticker pair equal weight. A win requires a strictly higher return than
SPY. Pending, retry and unavailable results stay visible and contribute no returns.
The overlap count includes each completed observation sharing any part of its
holding period with another in the same group, excluding a shared endpoint alone.
Repeated tickers and common exposure can limit the evidence even with many results.

## Phase 2 · Parallel portfolios

Replay the original model, experimental weights, rejected stocks, the unfiltered
eligible universe and SPY with identical starting cash, dates, costs and
rebalancing assumptions. Use only information available at each decision.
Check cash and positions against small, hand-calculated examples.

## Phase 3 · Financial knowledge graph

Record dated, sourced relationships between companies, suppliers and industries.
Trace direct and indirect exposures, handle cycles and show the evidence behind
each connection. Distinguish hypothetical shocks from measured outcomes.

## Phase 4 · Scoring experiments

Version proposed research weights separately. Compare them against the original
on unseen time periods, accounting for risk, missing data and costs. Present
the experiment and its limitations for approval before changing any weights.
Research experiments cannot authorize or execute trades.
