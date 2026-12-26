# Aether desktop interface

Launch **Aether Desktop.cmd** in the project root. The window opens your
portfolio using the current Windows profile. Closing the profile keeps the demo
available until you exit. The interface is served exclusively to the native window.
See the [desktop guide](../README.md#personal-windows-workspace).

## Build and test

Run `npm ci` and `npm run build` in this folder to build the desktop bundle in
`dist-desktop/`. The launcher runs `Build-Desktop.ps1` automatically when needed.
Playwright uses a temporary local Vite server and mocked data for tests.
The desktop app connects to its own API on loopback port 8000.

## What is implemented

- **Dashboard:** portfolio summary, real backend allocation values, holdings, research shortcuts, and recent analysis from the current window session.
- **Stock research:** ticker search, quote, deterministic score, category weights, metrics, backend reasons, separate on-demand AI interpretation, and historical return/volatility/moving-average statistics.
- **Screener** supports optional numeric criteria, custom ticker lists or a bounded U.S. equity universe, input validation, sortable matches, rejection reasons, missing-data explanations, summary counts and saved criteria in the desktop profile.
- **AI search:** natural-language input, interpreted criteria, reusable screening results, and partial AI-explanation error handling.
- **Portfolio and holdings** open linked production accounts when available. Use **Settings** to switch between snapshots and Plaid. The connected view checks holdings on open and every 30 minutes while visible. Finnhub receives equity tickers for analysis. AI insights are optional.
- **Library** shows recently viewed stocks in this window. Your Windows profile also provides watchlists, saved screens and scan history in live research.
- **Research history → View snapshot** opens the original screen results for your profile. Filter by outcome or ticker, then expand a company to see the evidence. Older summaries still support criteria reuse. See the [research plan](../Aether-Research-Plan.md) for future performance comparisons, portfolio simulations, relationship maps and scoring experiments.
- **Settings** lets you switch data modes, check the server, manage connections, choose a portfolio source and close your profile.
- **Shared behavior:** compact window navigation drawer, keyboard focus states, reduced-motion support, loading/empty/error states, request cancellation and timeouts, missing values as N/A, route-level code splitting, and unknown-route handling.

## Honest boundaries

- Financial scores, allocations, concentration, and screening decisions are never calculated in the browser. Display formatting, chart geometry, input validation, and sorting existing values are frontend responsibilities.
- The demo portfolio first requests the backend’s simulated portfolio. If unavailable, it displays a labeled bundled snapshot derived from the existing backend scoring and portfolio code.
- Offline stock analysis covers AAPL and MSFT. Offline screening and AI discovery are guided **stored examples**, not arbitrary local financial screening or live AI. Switch to live research to change their criteria/query.
- Demo commentary is explicitly marked illustrative, not AI generated. No successful AI request is invented.
- Cash and ETFs show “Not analyzed” rather than an equity score.
- The historical endpoint provides summary statistics, not a candle/price series. The frontend displays those real statistics without inventing a price chart.
- The backend stores stock-analysis history internally but exposes no read endpoint for it. Recent stock analysis is therefore labeled “this window session only.” Scan history uses the existing backend endpoint.
- The desktop bearer token stays in memory. The tab uses a rotating code to resume the profile on reload. Changing data mode or closing the profile clears cached results. **Close profile** also revokes the session and returns to demo mode. Reopen Aether Desktop after expiry.
- **Disconnect from Plaid** revokes the Plaid Item and then deletes the local connection. If Plaid cannot confirm removal, the local record stays available for retry.
- Real provider access depends on Finnhub, OpenAI, and Plaid configuration and plan permissions. The browser tests replace those services; no real brokerage account or financial credentials were used.

## Frontend coding contracts

Keep a short JSDoc comment above a component, hook or helper when its behavior
is easy to miss. Explain what it receives, what the user sees and any data it
changes or clears. Put shared units and missing-value rules on the
[API types](src/types/api.ts).

| Area | Example from the frontend |
| --- | --- |
| Business logic | [Watchlist](src/pages/LibraryPages.tsx) clears the previous analysis after an edit succeeds. The user can then analyze the updated list. |
| API functions | [The request helper](src/api/client.ts) returns parsed JSON or `undefined` for HTTP 204. A 401 with a token signals session expiry. |
| Scoring algorithms | [The score gauge](src/components/common/ScoreViews.tsx) displays the backend's research score out of 100. A missing score reads `N/A`. A real zero reads `0`. |
| Data transformations | [The criteria parser](src/utils/format.ts) skips a blank minimum score and keeps `"0"` as the number `0`. |
| Complex helpers | [The portfolio loader](src/data/demo.ts) can use a bundled snapshot when the demo request fails. Live errors and cancellations pass back to the caller. |

See the [project coding contracts](../CODING_CONTRACTS.md) for the rules behind
the scores and screening results.

## How the components fit together

`main.tsx` mounts React and the three providers: routing, server-data caching, and the current session. `App.tsx` chooses the page for the current URL. `AppLayout.tsx` surrounds every page with the sidebar, header, demo indicator, and footer.

A page asks a service in `api/services.ts` for data. That service calls `api/client.ts`, which adds the base URL, timeout, cancellation, JSON headers, and current bearer token. FastAPI responds with its own calculated values. TanStack Query stores the response and tracks pending/error/success. The page passes data into reusable components as **props**; those components render it.

```text
User action or page load
  -> React Query query/mutation
  -> API service
  -> centralized HTTP client
  -> FastAPI and its providers
  -> typed response
  -> page state
  -> reusable display components
```

Form values stay in their page because they only affect that form. Session state lives in `SessionProvider` because navigation and multiple pages need it. Server results live in TanStack Query because multiple screens use the same portfolio/analysis data; this avoids unnecessary duplicate requests and gives private-data cache cleanup a single home. Read requests use a two-minute freshness window and do not refetch merely because the browser regains focus. Screens and AI requests run only on explicit actions.

## File map

All paths below are relative to this `frontend` folder.

| File                                         | Purpose                                                                                      |
| -------------------------------------------- | -------------------------------------------------------------------------------------------- |
| `package.json`                               | Dependencies and build, test, and formatting commands.                          |
| `package-lock.json`                          | Exact dependency versions for repeatable installs.                                           |
| `index.html`                                 | Browser document, page metadata, and React mounting point.                                   |
| `vite.config.ts`                             | React/Tailwind build plugins, port 3000, and a separate chart bundle.                        |
| `tsconfig.json`                              | Strict TypeScript checks and JSX/module settings.                                            |
| `.gitignore`                                 | Excludes dependencies, build output, local environment settings, and test artifacts.         |
| `.prettierrc.json`                           | Consistent source formatting.                                                                |
| `Build-Desktop.ps1`                         | Builds the native desktop interface.                                              |
| `README.md`                                  | This startup, architecture, validation, and limitations guide.                               |
| `public/favicon.svg`                         | Small Aether tab icon.                                                                       |
| `src/vite-env.d.ts`                          | Type declarations for Vite environment variables.                                            |
| `src/main.tsx`                               | Starts React and its shared providers.                                                       |
| `src/App.tsx`                                | URL routes, lazy page imports, and page reset when account/data mode changes.                |
| `src/context/Session.tsx`                    | Desktop profile, data mode, portfolio source, and recent research.                           |
| `src/context/windowsSession.ts`              | Native session startup, expiry, reload and revocation.                                  |
| `src/types/api.ts`                           | TypeScript response shapes derived from backend schemas/routes.                              |
| `src/api/client.ts`                          | Shared Fetch client, readable errors, cancellation, timeout, and authorization.              |
| `src/api/services.ts`                        | Named methods for actual backend endpoints and key compatibility checks.                     |
| `src/data/demo.json`                         | Stored sample holdings, scores, and criterion results from backend code.                     |
| `src/data/demo.ts`                           | Isolates demo data and labeled offline fallback from live services.                          |
| `src/utils/format.ts`                        | Consistent currency, percentage, number, date, ticker, and criteria handling.                |
| `src/styles/index.css`                       | Tailwind import, design tokens, theme, layouts, responsive rules, and motion preferences.    |
| `src/components/layout/AppLayout.tsx`        | Shared sidebar, accessible compact drawer, header, search, and server status.                 |
| `src/components/common/UI.tsx`               | Page headers, panels, badges, loading and error states, and library access instructions.     |
| `src/components/common/IntelligenceCore.tsx` | Decorative SVG rings inspired by the theme reference.                                        |
| `src/components/common/StockSearch.tsx`      | Ticker validation and navigation to the common stock detail route.                           |
| `src/components/common/PortfolioViews.tsx`   | Reusable holdings table, allocation donut, and sector bars.                                  |
| `src/components/common/ScoreViews.tsx`       | Score gauge, category weights, and financial metric cards.                                   |
| `src/components/common/ScreenResults.tsx`    | Shared criteria summary, sorting, and matched/rejected/unavailable results.                  |
| `src/components/common/ConnectPortfolio.tsx` | Plaid Link preparation, user-controlled launch, token exchange, exit/error handling.         |
| `src/pages/DashboardPage.tsx`                | Main portfolio/research overview.                                                            |
| `src/pages/StockAnalysisPage.tsx`            | Common equity detail page used by all ticker links.                                          |
| `src/pages/ScreenerPage.tsx`                 | Criteria form, universe choice, results, and saving applied criteria.                        |
| `src/pages/AISearchPage.tsx`                 | Natural-language form and transparent query-to-results flow.                                 |
| `src/pages/PortfolioPage.tsx`                | Portfolio overview and holdings routes using the same source data.                           |
| `src/pages/LibraryPages.tsx`                 | Watchlist, saved-screen, and research-history pages.                                         |
| `src/components/common/ScanSnapshotDialog.tsx` | On-demand, read-only evidence for a saved research scan.                                   |
| `src/pages/SettingsPage.tsx`                 | Session, mode, connection management, connectivity, and methodology.                         |
| `src/pages/NotFoundPage.tsx`                 | Helpful fallback for unrecognized URLs.                                                      |
| `vitest.config.ts`                           | Unit test runner configuration.                                                              |
| `src/api/client.test.ts`                     | Verifies HTTP errors, JSON, authorization, cancellation, and expiry handling.                |
| `src/api/services.test.ts`                   | Verifies older backend contracts produce actionable errors.                                  |
| `src/utils/format.test.ts`                   | Verifies missing versus zero values and valid screen/ticker inputs.                          |
| `playwright.config.ts`                       | Full and compact desktop window tests.                                                   |
| `tests/workspace.spec.ts`                    | End-to-end navigation and interaction tests with isolated API/Plaid fixtures.                |

## Validation commands

```powershell
npm test
npm run build
npx playwright install chromium
npm run test:e2e
```

Alternatively, to use installed Google Chrome for browser tests:

```powershell
$env:PLAYWRIGHT_CHANNEL = 'chrome'
npm run test:e2e
```

The browser suite checks full and compact window navigation, demo fallback, research tools, the old login redirect, guest privacy, profile closure and expiry, holdings import, the library, and optional Plaid token exchange. Tests use mocked responses and never create real accounts or brokerage connections.
