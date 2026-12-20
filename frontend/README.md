# Aether investment research frontend

A complete React + TypeScript research interface for the existing FastAPI project. The visual theme uses deep navy surfaces, cyan accents, fine borders, and a circular intelligence graphic inspired by the supplied reference.

## Start on Windows

For your own holdings, launch **Aether Desktop.cmd** in the parent folder.
It opens a Windows profile at **Portfolio → Overview**. Choose **Connect Robinhood**
or save a local CSV snapshot there. Personal mode keeps imported holdings separate from
the Plaid and demo portfolios. See the [personal workspace guide](../README.md#personal-windows-workspace).
The regular launcher opens the demo dashboard. Both launchers skip email and
password prompts, and old `/login` links redirect to the dashboard.

Double-click `Start-Aether.cmd` in the parent `AI-investment-app` folder. It
prepares and starts both the backend and frontend, then opens the browser. The
enclosing `aether` folder also has a `Start-Aether.cmd` shortcut on this computer.
Use `Stop-Aether.cmd` in either folder to stop services started by the launcher.
See the [project README](../README.md) for first-run requirements and logs.

From the `AI-investment-app` folder, run only the frontend after starting the
backend separately with:

```powershell
cd frontend
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\Start-Frontend.ps1
```

Open **http://127.0.0.1:3000**. You should see the Aether dashboard with a dark navy sidebar, cyan circular illustration, a clearly labeled $8,000 simulated portfolio, and four sample positions. The app starts in demo mode so no sign-in or brokerage connection is required.

With a normal Node.js installation (Node 22.12+ recommended), the standard commands are:

```powershell
npm ci
npm run dev
```

## Connect the current backend

The HTTP client defaults to `http://127.0.0.1:8000`. To change it, copy
`.env.example` to `.env.local`, edit `VITE_API_BASE_URL`, then restart Vite.
Every `VITE_` variable is public browser configuration; never put provider
credentials there.

The backend inspected for this implementation already permits `http://localhost:3000` and `http://127.0.0.1:3000` through CORS. Port 3000 is fixed so Vite cannot silently move to an unapproved origin.

The root launcher checks the backend's current route set before reusing port 8000. To start the backend separately in a visible terminal:

```powershell
cd ..
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload
```

If port 8000 is occupied by an incompatible application, stop it from its own terminal first. Follow the root README if Python dependencies or the database have not yet been initialized. Live market data requires `FINNHUB_API_KEY`; AI features require `OPENAI_API_KEY`; account connections also require Plaid credentials and encryption configuration in the root `.env`. The simulated demo portfolio needs no external provider credentials.

Check `http://127.0.0.1:8000/docs` for `/screen`, `/ai_screen`, `/demo/portfolio_analysis`, `/watchlist`, `/saved_screens`, and `/scan_history`. The local Windows API also provides `/auth/windows-session` and `/personal/holdings`. A successful health check confirms the server is reachable. Provider configuration is checked separately.

## What is implemented

- **Dashboard:** portfolio summary, real backend allocation values, holdings, research shortcuts, and recent analysis from the current browser session.
- **Stock research:** ticker search, quote, deterministic score, category weights, metrics, backend reasons, separate on-demand AI interpretation, and historical return/volatility/moving-average statistics.
- **Screener** supports optional numeric criteria, custom ticker lists or a bounded U.S. equity universe, input validation, sortable matches, rejection reasons, missing-data explanations, summary counts and saved criteria in the desktop profile.
- **AI search:** natural-language input, interpreted criteria, reusable screening results, and partial AI-explanation error handling.
- **Portfolio and holdings** open linked production accounts when available. Use **Settings** to switch between snapshots and Plaid. The connected view checks holdings on open and every 30 minutes while visible. Finnhub receives equity tickers for analysis. AI insights are optional.
- **Library** shows recently viewed stocks in this tab. Your Windows profile also provides watchlists, saved screens and scan history in live research.
- **Research history → View snapshot** opens the original screen results for your profile. Filter by outcome or ticker, then expand a company to see the evidence. Older summaries still support criteria reuse. See the [research plan](../Aether-Research-Plan.md) for future performance comparisons, portfolio simulations, relationship maps and scoring experiments.
- **Settings** lets you switch data modes, check the server, manage connections, choose a portfolio source and close your profile.
- **Shared behavior:** mobile navigation drawer, keyboard focus states, reduced-motion support, loading/empty/error states, request cancellation and timeouts, missing values as N/A, route-level code splitting, and unknown-route handling.

## Honest boundaries

- Financial scores, allocations, concentration, and screening decisions are never calculated in the browser. Display formatting, chart geometry, input validation, and sorting existing values are frontend responsibilities.
- The demo portfolio first requests the backend’s simulated portfolio. If unavailable, it displays a labeled bundled snapshot derived from the existing backend scoring and portfolio code.
- Offline stock analysis covers AAPL and MSFT. Offline screening and AI discovery are guided **stored examples**, not arbitrary local financial screening or live AI. Switch to live research to change their criteria/query.
- Demo commentary is explicitly marked illustrative, not AI generated. No successful AI request is invented.
- Cash and ETFs show “Not analyzed” rather than an equity score.
- The historical endpoint provides summary statistics, not a candle/price series. The frontend displays those real statistics without inventing a price chart.
- The backend stores stock-analysis history internally but exposes no read endpoint for it. Recent stock analysis is therefore labeled “this browser session only.” Scan history uses the existing backend endpoint.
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
| `package.json`                               | Dependencies and development, build, test, and formatting commands.                          |
| `package-lock.json`                          | Exact dependency versions for repeatable installs.                                           |
| `index.html`                                 | Browser document, page metadata, and React mounting point.                                   |
| `vite.config.ts`                             | React/Tailwind build plugins, port 3000, and a separate chart bundle.                        |
| `tsconfig.json`                              | Strict TypeScript checks and JSX/module settings.                                            |
| `.env.example`                               | Public backend URL configuration example.                                                    |
| `.gitignore`                                 | Excludes dependencies, build output, local environment settings, and test artifacts.         |
| `.prettierrc.json`                           | Consistent source formatting.                                                                |
| `Start-Frontend.ps1`                         | Windows launcher and optional `-Build` command.                                              |
| `README.md`                                  | This startup, architecture, validation, and limitations guide.                               |
| `public/favicon.svg`                         | Small Aether tab icon.                                                                       |
| `public/_redirects`                          | Single-page-app route fallback for Netlify/Cloudflare Pages.                                 |
| `vercel.json`                                | Single-page-app route fallback for Vercel.                                                   |
| `src/vite-env.d.ts`                          | Type declarations for Vite environment variables.                                            |
| `src/main.tsx`                               | Starts React and its shared providers.                                                       |
| `src/App.tsx`                                | URL routes, lazy page imports, and page reset when account/data mode changes.                |
| `src/context/Session.tsx`                    | Desktop profile, data mode, portfolio source, and recent research.                           |
| `src/context/windowsSession.ts`              | One-time launcher code exchange, tab reload and revocation.                                  |
| `src/types/api.ts`                           | TypeScript response shapes derived from backend schemas/routes.                              |
| `src/api/client.ts`                          | Shared Fetch client, readable errors, cancellation, timeout, and authorization.              |
| `src/api/services.ts`                        | Named methods for actual backend endpoints and key compatibility checks.                     |
| `src/data/demo.json`                         | Stored sample holdings, scores, and criterion results from backend code.                     |
| `src/data/demo.ts`                           | Isolates demo data and labeled offline fallback from live services.                          |
| `src/utils/format.ts`                        | Consistent currency, percentage, number, date, ticker, and criteria handling.                |
| `src/styles/index.css`                       | Tailwind import, design tokens, theme, layouts, responsive rules, and motion preferences.    |
| `src/components/layout/AppLayout.tsx`        | Shared sidebar, accessible mobile drawer, header, search, and server status.                 |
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
| `playwright.config.ts`                       | Desktop/mobile browser test configuration.                                                   |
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

The browser suite checks desktop and mobile navigation, demo fallback, research tools, the old login redirect, guest privacy, profile closure and expiry, holdings import, the library, and optional Plaid token exchange. Tests use mocked responses and never create real accounts or brokerage connections.

To check the browser workspace, open the dashboard, visit AAPL from Holdings, run the sample screener and try the guided AI search. Resize to a phone-sized window and open the menu. To check private access, launch **Aether Desktop.cmd**, open Watchlist, then use **Settings → Close profile** and verify the demo returns.

## Build and deploy

`npm run build` type-checks the application and produces `dist/`. Configure `VITE_API_BASE_URL` for your production backend before building. Configure that backend’s CORS with the final website origin. No site has been published by this task.

Deployment services can use `frontend` as the root directory, `npm run build` as the build command, and `dist` as the output directory. Deep links require a fallback to `index.html`; configurations for common static hosts are included.

Implementation references: [Vite setup](https://vite.dev/guide/), [Tailwind’s Vite plugin](https://tailwindcss.com/docs/installation/using-vite), [React Router](https://reactrouter.com/start/declarative/installation), [TanStack Query](https://tanstack.com/query/latest/docs/framework/react/overview), and [Plaid Link](https://plaid.com/docs/link/web/).
