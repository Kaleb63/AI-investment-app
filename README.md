# Aether AI Investment App

A React frontend and FastAPI backend for investment research. It connects to
Plaid investment accounts, retrieves Finnhub market data, calculates transparent
stock and portfolio scores, supports deterministic stock screening, and uses the
OpenAI API only to translate or explain structured financial evidence.

The [quantitative research plan](Aether-Research-Plan.md) starts with recording
each screen and measuring later outcomes. Subsequent phases cover parallel
portfolios, a financial knowledge graph and scoring experiments.

## Start Aether

### Personal Windows workspace

Double-click [Aether Desktop.cmd](Aether%20Desktop.cmd). It opens Aether in an
Edge or Chrome app window, falling back to your default browser. The same local
servers power both launchers. No separate Aether password or brokerage credentials
are needed for local holdings. Anyone using your unlocked Windows account can open
this profile. Use **Settings → Close profile** to return this window to the demo.
Lock Windows before stepping away.

#### Connect Robinhood through Plaid

1. In the backend's local `.env` file, use `PLAID_ENV=production` and fill in
   `PLAID_CLIENT_ID` and `PLAID_SECRET` with your production credentials. Keep
   `APP_ENV=development` for the desktop and preserve the launcher's existing
   `PLAID_ENCRYPTION_KEY`. Keep provider keys private. See the
   [Plaid Dashboard](https://dashboard.plaid.com/) for US Investments access and
   check [subscription billing](https://plaid.com/docs/account/billing/) before linking.
2. After changing `.env`, run **Stop-Aether.cmd** and then **Aether Desktop.cmd**.
   In **Portfolio → Overview**, choose **Connect Robinhood**. Aether checks whether
   Plaid lists Robinhood for your production app's US Investments request.
3. Choose **Continue with Plaid**, search for **Robinhood** and authorize only
   the accounts you want. Allow the sign-in popup. Sign in through Robinhood's
   authorization flow. Never enter a brokerage password or MFA code in Aether.
   Link each account once. A connection can include multiple accounts.
4. Compare the positions in **Holdings** with Robinhood. The first sync can take
   time. **Refresh holdings** reads what Plaid has available. The dashboard and
   portfolio check on open and every 30 minutes while visible in an active session.
   The displayed time is when Aether checked Plaid. [Plaid usually updates
   positions overnight on market days](https://plaid.com/docs/investments/).

Aether requests only the Investments product. It stores the encrypted Plaid
access token and connection metadata in the local database. It sends equity
tickers to Finnhub for automatic analysis. AI interpretation requires a separate
click and is unavailable for partial results. Missing position values and
explicit non-USD amounts stay unavailable. Partial totals cover priced holdings
from the connections that responded.

Linked production profiles open the connected portfolio on launch or reload.
**Settings → Use local snapshot** switches this window back to offline positions.
To revoke a link, choose **Settings → Use connected portfolio** if needed, then
**Disconnect from Plaid**. Aether [removes the Item at Plaid](https://plaid.com/docs/api/items/#itemremove)
before deleting the local connection. Your separate CSV snapshot remains intact.

#### Import a local snapshot

1. Open **Portfolio → Overview**. Choose **Upload CSV** or **Type holdings**.
2. Enter one stock or ETF per row using the following format. The third column
   is the optional USD price per share on your snapshot date.

```csv
Ticker,Shares,Price
EXAMPLE,2.5,10.00
OTHER,4,
```

3. Choose the date, preview the import and verify share quantities. **Save snapshot**
   replaces the previous snapshot. The total excludes cash and is unavailable
   if any price is missing. Prices and shares only change when you replace the snapshot.
4. For a [Robinhood activity report](https://robinhood.com/us/en/support/articles/finding-your-reports-and-statements/),
   export one account's complete history starting from zero positions. Only simple
   stock and ETF buys and sells are supported. Check the reconstructed quantities
   against Robinhood. Historical transaction prices do not value current holdings.
   For splits, transfers, options or complex history, enter current stock and ETF
   positions directly. CSV limits are 1 MiB, 10,000 rows and 500 open positions.
5. **Manual trade draft** lets you review a side, symbol and share quantity.
   The link opens only the symbol on Robinhood. Enter and verify all order details
   there yourself. Aether cannot send, prefill, authorize or execute orders.

The same profile opens your watchlist, saved screens and scan history in live
research. To view a separate Plaid portfolio, choose **Settings → Use connected
portfolio**. Without a production link, new windows open the local snapshot.

In **Live research**, run **Stock screener** or **AI search**, then open
**Research history → Previous scans → View snapshot**. Search by ticker or
filter by result. Expand a stock to inspect its original metrics, score, data
coverage and rule outcomes. **Reuse** loads the criteria for a new screen.
Older records labeled **Summary only** lack per-stock evidence. The demo and
public browser workspace cannot open private snapshots.

**21-session outcomes** appear beside matched and rejected stocks in a saved
snapshot. Add `TIINGO_API_KEY` to the backend's project-root `.env` and restart
Aether for [Tiingo end-of-day prices](https://www.tiingo.com/documentation/end-of-day).
The provider receives symbols and date ranges. Screening and original evidence
remain available without this key. Databases managed with Alembic need
`alembic upgrade head`. The default desktop launcher creates missing tables.

The starting price is the adjusted close on the first NYSE session after the
scan's New York date. Aether compares it with the adjusted close 21 sessions
later, once the exit date reaches 8 pm Eastern. SPY uses those same dates.
For example, a 3% gain against SPY's 5% is **Up** and **−2 percentage points**.
These are historical outcomes. A screen match does not forecast a price.

Desktop checks overdue scans on profile sign-in and at 8:15 pm Eastern while
the profile is active. Opening a snapshot also checks its outcomes. Choose
**Refresh outcomes** to retry or continue a large scan. Completed rows stay
fixed. Missing prices can leave a ticker unavailable, including after a ticker
change or delisting. Aether never counts missing data as a flat return.

The launcher uses a short-lived, single-use code for a dedicated local profile.
Data from existing email accounts stays separate. Access tokens stay in memory and a
rotating code in session storage lets the current tab reload while its session is
valid. Reopen the desktop launcher after expiry or a server restart. Personal mode
requires Windows, local development settings, SQLite and the default loopback URLs.
It saves the reviewed positions and profile ID under `%LOCALAPPDATA%\Aether`,
encrypted with Windows DPAPI and scoped to this project location. Keep the original
CSV as your backup. Moving the project or switching Windows accounts creates a
separate profile. **Remove snapshot** only removes the saved local positions.
Importing does not contact a brokerage, quote service or AI provider. Other
research tools can still use their configured providers when you use them.

### Regular browser workspace

On Windows, double-click **Start-Aether.cmd** in this folder. You can also run
`.\Start-Aether.cmd` from PowerShell. If you have the enclosing `aether` folder,
its **Start-Aether.cmd** works too.

The browser opens the demo dashboard directly. You can switch to live public
research without an account. Old `/login` bookmarks open the dashboard.
Use **Aether Desktop.cmd** to open your private library and portfolio.

The first launch creates the Python environment, installs backend and frontend
dependencies, and creates a local `.env` with random secret keys if one does not
exist. It then starts both services and opens **http://127.0.0.1:3000**. Later
launches reuse the installed dependencies and compatible running servers. You
need Windows Python 3.12 or newer and Node.js 22.12 or newer; on this computer,
the launcher can use the bundled Codex runtimes if those tools are not installed.

The frontend sends API requests directly to
**http://127.0.0.1:8000**; the backend permits the local frontend through CORS.
The launcher starts both services in the background, checks backend health and
the current API routes, then waits for the Aether page before reporting success.
Logs and process records are stored in the ignored `.local` folder. Running the
launcher again reuses compatible servers. It never stops a server already using
either port.

Double-click **Stop-Aether.cmd** to stop only the services started by the launcher.
You can also run `.\Stop-Aether.cmd` from PowerShell.

The demo portfolio uses the running backend without external credentials.
Live quotes, stock research, and screening require `FINNHUB_API_KEY`; AI search
and explanations require `OPENAI_API_KEY`. Optional brokerage connections in
the desktop profile require Plaid credentials and `PLAID_ENCRYPTION_KEY`. Add provider
credentials to `.env`, then restart Aether. The frontend's
`VITE_API_BASE_URL` is public configuration and must never contain credentials.
Successful connectivity does not imply that these external services are
configured. See [frontend/README.md](frontend/README.md) for the interface guide.

This software is for research and demonstration. It is not investment advice and
does not guarantee performance. It cannot place trades.

## Architecture

```text
API client
    |
    v
FastAPI routes ---- JWT authentication ---- SQLAlchemy / PostgreSQL
    |
    +---- Finnhub service ---- bounded concurrency, retries, TTL cache
    |
    +---- Scoring service ---- deterministic rules and configurable weights
    |
    +---- Plaid service ------ encrypted tokens and user-owned connections
    |
    +---- OpenAI service ----- validated criteria and evidence-only explanations
    |
    +---- Portfolio service -- allocation, sector mix, concentration, HHI
```

Business logic lives under `backend/services`, HTTP contracts under
`backend/schemas`, persistence models under `backend/models`, and API endpoints
under `backend/routes`. The process-local cache and stock-universe provider use
small interfaces so Redis or another provider can replace them later.

See [Coding contracts](CODING_CONTRACTS.md) for short examples of how to
document inputs, results, side effects and failure cases beside each function.

## Features

- Finnhub quotes, normalized metrics, company profiles, and historical prices.
- Deterministic equity scores for valuation, growth, profitability, financial
  health, and momentum.
- Configurable scoring weights that must total 100.
- Stock screening with explicit pass, failure, missing-data, and provider-error
  results.
- Finnhub-backed U.S. stock universe with equity/ETF separation, deduplication,
  ticker validation, search, and pagination.
- Concurrent scans with bounded requests, retry/backoff, failure isolation,
  timeout handling, cache metrics, and measured performance fields.
- Natural-language screens converted by AI into a strict Pydantic schema before
  deterministic evaluation.
- Evidence-only AI explanations that do not choose stocks or provide buy/sell
  instructions.
- Portfolio weights, top-three/top-five concentration, HHI, effective position
  count, asset allocation, and sector allocation.
- PostgreSQL-ready persistence for users, Plaid items, saved screens, watchlists,
  analysis history, and scan history.
- Encrypted Plaid access tokens, JWT authentication, password hashing, ownership
  checks, rate limiting, CORS restrictions, trusted hosts, and security headers.
- Watchlist CRUD and watchlist analysis.
- Historical returns, annualized volatility, and moving averages kept separate
  from the fundamental score.
- A broker interface whose order operation intentionally remains unavailable.
- A simulated demo portfolio that uses the real scoring and portfolio pipeline.

## Scoring model

Default category weights are:

| Category | Weight |
| --- | ---: |
| Valuation | 20% |
| Growth | 25% |
| Profitability | 25% |
| Financial health | 15% |
| Momentum | 15% |

Missing categories do not score zero. The weighted score is recalculated from
available categories and `data_coverage` reports the percentage of model weight
supported by available data. Every response includes category scores and textual
reasons generated by deterministic rules.

## Technology stack

- Python 3.12
- FastAPI and Pydantic
- httpx async client
- SQLAlchemy and Alembic
- PostgreSQL in production; SQLite for local development
- Finnhub, Plaid, and OpenAI APIs
- PyJWT, Argon2 password hashing, and Fernet encryption
- pytest and Ruff

## Backend development

After the first launch, install the additional test and lint dependencies if
you need them:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
```

The launcher creates `.env` with local secrets. Add provider keys there as
needed; never commit that file. If you run the API separately in a visible
terminal, use:

```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --reload
```

The local SQLite database is created automatically on startup. Use Alembic
migrations when working with a database whose schema needs an upgrade.

Open `http://127.0.0.1:8000/docs` for interactive API documentation.

## Private API access

The Windows development API with local SQLite exposes only `POST /auth/windows-session`,
`POST /auth/windows-session/end` and `GET /auth/me` for profile access. The
launcher and frontend handle these requests. Password routes are disabled and
private requests require an active desktop session.

Other API deployments retain the password flow for direct API clients.

1. Call `POST /auth/register` with an email and a password of at least 12
   characters.
2. Call `POST /auth/login`, or use the OAuth2 `POST /auth/token` form.
3. Send `Authorization: Bearer <token>` to private Plaid, portfolio, watchlist,
   saved-screen, and history endpoints.

Every database query for a private resource is scoped to the authenticated user.

## Important endpoints

| Endpoint | Purpose |
| --- | --- |
| `POST /screen` | Deterministically screen supplied tickers |
| `GET /stock_universe` | Retrieve filtered equities or ETFs |
| `POST /ai_screen` | Translate natural language, then run the deterministic screen |
| `GET /scan_history` | List up to 100 recent profile scans and whether each has a snapshot |
| `GET /scan_history/{scan_id}` | Read a profile's original screen evidence without running it again |
| `GET /analysis/{ticker}` | Score a single equity |
| `GET /historical/{ticker}` | Historical return and volatility statistics |
| `POST /create_link_token` | Start authenticated Plaid Link flow |
| `POST /create_link_token?robinhood=true` | Check US Investments coverage and start production Link for Robinhood |
| `POST /exchange_public_token` | Encrypt and persist a Plaid connection |
| `DELETE /plaid/connections/{id}?revoke=true` | Revoke the Plaid Item and remove its local token. Omitting the flag removes only the local record. |
| `GET /portfolio_analysis` | Analyze a user's connected portfolio |
| `GET /watchlist/analysis` | Analyze a user's watchlist |
| `GET /demo/portfolio_analysis` | Run a clearly marked simulated portfolio |

Profile screens return `scan_id` on a regular result and `results.scan_id` on
an AI result. The snapshot includes interpreted criteria and excludes the
prompt and generated explanations. Guest requests still save just a summary.
The scan timestamp is when Aether recorded the results. Cached data may be
older. Later performance and comparisons with SPY are planned.

The launcher creates missing SQLite tables on startup. For databases managed
by Alembic, run `alembic upgrade head` before starting the updated server.
Revision `20261219_0002` adds two tables and leaves existing scans intact.

## Tests and linting

Routine tests mock or replace external services and do not consume provider API
limits:

```powershell
python -m pytest -q
ruff check backend
```

The recorded verification run on October 17, 2026 passed **140 tests**, with
**0 failures** and **2 skipped** opt-in live OpenAI evaluations. See
[`test-results/README.md`](test-results/README.md) for the environment, coverage,
and machine-readable results. GitHub Actions now runs pytest on pushes and pull
requests and uploads a JUnit results artifact.

### Validated AI explanations

The application calculates scores before requesting an explanation. OpenAI uses
Structured Outputs to select IDs from a catalog of verified statements; it cannot
provide the displayed prose or financial figures. The server validates the
selection and renders each sentence from the original calculations. This prevents
invented values and also prevents reusing a real number for the wrong metric or
unit. The selection approach follows the
[official OpenAI Structured Outputs guide](https://developers.openai.com/api/docs/guides/structured-outputs).

Stock explanations always include the overall score, category breakdown,
configured weights, available-data coverage, and missing metrics. Portfolio
explanations include concentration, largest-position weight, allocations, and
missing information. Zero growth and returns are described as flat rather than
negative. Numerical scoring thresholds and weights are unchanged.

Malformed, duplicate, or unknown evidence IDs, extra prose or numeric claims,
refusals, and incomplete responses fail validation. `GET /ai_analysis/{ticker}`
returns HTTP 502 with `invalid_ai_explanation` for invalid output. Optional
portfolio explanations remain `null` on AI failure, while the calculated
portfolio analysis is returned. The `ai_explanation` string contract is unchanged.

The default suite uses synthetic financial fixtures and mocked OpenAI responses;
it does not measure the live model's selection quality or provider availability.
To run the two real-model grounding evaluations with your own OpenAI credentials
(this makes paid API calls):

```powershell
$env:OPENAI_API_KEY = "your-key"
$env:RUN_LIVE_OPENAI_EVAL = "1"
python -m pytest backend/tests/test_live_ai_evaluation.py -q
```

The live evaluations check that every returned paragraph belongs to the original
evidence catalog and every required disclosure is present. They fail if enabled
without an API key. Keep credentials out of source control.

## Benchmarks

The benchmark command records actual results; the repository intentionally makes
no unmeasured throughput claim.

Start small to confirm provider limits:

```powershell
python -m backend.benchmark --sizes 10 --output benchmark-results-10.json
```

Only after confirming the Finnhub plan and rate limits, run:

```powershell
python -m backend.benchmark --sizes 10 100 500 1000 --output benchmark-results.json
```

Each run records duration, attempted and successful stocks, failure percentage,
successful stocks per second, and cache hits/misses.

An actual cold-cache 10-symbol run is recorded in
`benchmarks/2026-09-21-finnhub-10.json`. It successfully analyzed 9 of 10 symbols
in 0.2821 seconds. This is one environment-specific observation, not a general
throughput promise. The 100/500/1,000-symbol runs were intentionally not started
until the Finnhub account's sustained rate limit is confirmed.

## Deployment

`Dockerfile` and `render.yaml` provide one production deployment path. Production
configuration requires:

- a managed PostgreSQL `DATABASE_URL`;
- a long random `SECRET_KEY`;
- a Fernet `PLAID_ENCRYPTION_KEY`;
- provider credentials;
- explicit `CORS_ORIGINS` and `TRUSTED_HOSTS` values.

The container applies Alembic migrations before starting Uvicorn. Set
`AUTO_CREATE_DATABASE=false` in production if desired; migrations remain the
source of truth.

## Limitations

- Finnhub data availability, metric definitions, historical candles, and rate
  limits depend on the account plan. Unsupported data is reported as unavailable.
- The initial TTL cache and request limiter are process-local. Multi-instance
  deployment should replace them with Redis-backed implementations.
- The stock universe is filtered from provider metadata; exchanges can contain
  duplicate share classes and provider classifications can change.
- Sector allocation is partial when Finnhub company profiles lack industry data.
- Plaid is configured for Sandbox by default. Production requires approved Plaid
  access and production credentials.
- Natural-language criteria and explanations require OpenAI. Deterministic stock
  and portfolio analysis remains usable when AI is unavailable.
- Historical indicators are not mixed into the fundamental scoring weights.
- No broker is configured and no live or simulated order is reported as filled.

## Screenshots

Frontend screenshots can be added here when the separate frontend is available.
