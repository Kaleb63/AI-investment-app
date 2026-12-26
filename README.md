# Aether AI Investment App

A Windows desktop application for investment research, built with React, WebView2 and FastAPI. It connects to
Plaid investment accounts, retrieves Finnhub market data, calculates transparent
stock and portfolio scores, supports deterministic stock screening, and uses the
OpenAI API only to translate or explain structured financial evidence.

The [quantitative research plan](Aether-Research-Plan.md) starts with recording
each screen and measuring later outcomes. Subsequent phases cover parallel
portfolios, a financial knowledge graph and scoring experiments.

## Start Aether

### Windows x64 release

If you already have research in the project database, **open Aether Desktop.cmd
once and close the window before the first packaged launch**. This imports the
default SQLite database and saves supported provider settings to your Windows
profile. Custom database locations are outside this migration.

Run `release\AetherSetup.exe` to install for the current Windows user, or open
`release\Aether.exe` directly. Both use Microsoft Edge WebView2 and include
the Python runtime and built React interface. End users do not need Python,
Node.js or a separately started server. The builds are unsigned, so Windows
may show an unknown publisher warning.

Setup creates desktop and Start menu shortcuts pointing to
`%LOCALAPPDATA%\Programs\Aether\Aether.exe`. To replace this 1.0.0 build, close
Aether and uninstall it via Windows **Settings → Apps → Installed apps** first.
Uninstall keeps research, backups and encrypted settings under
`%LOCALAPPDATA%\Aether`. The executable uses the `Desktop` profile if present,
otherwise it reuses the matching source profile when available. A fresh
installation creates `Desktop`. To configure providers on a fresh installation,
put the desired provider keys in a temporary `.env` inside the profile directory.
Open Aether, then remove the plaintext file after successful startup. Set a
provider key to an empty value there and restart to clear a saved key.

### Build the Windows release

On Windows x64 with Python 3.12, Node.js 22.12+, npm, WebView2 and the .NET
Framework 4.x compiler installed, run `powershell -ExecutionPolicy Bypass -File .\Build-Windows.ps1`.
Python 3.12 supplies the Windows Installer module used by the build.
The script stages the app, runs an isolated offline `--self-test`, checks the
installer payload and writes both executables and `SHA256SUMS.txt` to `release`.
Diagnostic logs are in `%TEMP%\aether-check-*.log`. Before distributing a build,
test install, launch, close and uninstall on a clean Windows account.

### Personal Windows workspace from source

Double-click [Aether Desktop.cmd](Aether%20Desktop.cmd). Aether opens a native
Windows window using pywebview and the Microsoft Edge WebView2 Runtime.
The existing React startup screen appears while the Windows profile opens.
Closing the window shuts down its local FastAPI server. Reopen Aether to start
a new session. The desktop window requires exclusive use of port 8000. If a
previous launcher session is running, close it with **Stop-Aether.cmd**
before opening the desktop app. Leave unrelated services alone.

FastAPI serves the desktop pages at `http://127.0.0.1:8000/app/` and the API on the same port.
No separate Aether password or brokerage credentials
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
demo workspace cannot open private snapshots.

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

Open **Research → Performance** to compare your saved outcomes with SPY by
score, screen result and model weights. **Reload summary** reads stored results
without fetching prices or re-running a screen. A win means the stock beat SPY
over the same 21 sessions. Each completed ticker counts once per scan. Check
the sample size and overlapping periods before drawing conclusions.

Under **Stock analysis**, choose **Load historical statistics & chart** to
view daily Finnhub closes when your plan supplies them. The chart uses calendar
ranges ending at the latest close. Switching between 1M, 3M, 6M and 1Y reuses
the same response. Historical statistics use trading-session counts. Demo mode
includes simulated weekly AAPL and MSFT charts and a separate sample report.

The native window opens the current Windows profile without a separate password.
The window supplies a one-use credential to FastAPI during sign-in. The credential
and access token stay in memory. Reloading replaces the previous session. The desktop server only delivers pages and assets to the native window.
Direct browser requests receive HTTP 404. The signed-out window can still use the bundled demo.
Data from existing email accounts stays separate. Use **Settings → Close profile**
to sign out and return to the demo. Close the window and reopen Aether Desktop to
start a new session after sign-out, expiry or a server restart. Personal mode
requires Windows, local development settings, SQLite and the default loopback URLs.
It saves the reviewed positions and profile ID under `%LOCALAPPDATA%\Aether`,
encrypted with Windows DPAPI and scoped to this project location. Keep the original
CSV as your backup. Moving the project or switching Windows accounts creates a
separate profile. **Remove snapshot** only removes the saved local positions.
Importing does not contact a brokerage, quote service or AI provider. Other
research tools can still use their configured providers when you use them.

### Desktop storage and recovery

The native launcher reserves port 8000 before opening the Windows profile. It
uses the existing project-specific folder under `%LOCALAPPDATA%\Aether`.
To print the exact folder, run this in PowerShell from the project root.

```powershell
.\.venv\Scripts\python.exe -c "from pathlib import Path; from backend.services.windows_profile import profile_directory; print(profile_directory(Path.cwd().resolve()))"
```

On the first desktop launch, the default project database (`investment_app.db`,
including `sqlite:///./investment_app.db`) is copied with SQLite's backup API
and checked before publication. Close older Aether sessions before migration.
The original stays in place for development. **The two copies do not synchronize.**
An explicitly configured different SQLite database or URL with query parameters
remains under your management and bypasses desktop migration and backups.

| File or folder | Contents |
| --- | --- |
| `investment_app.db` | Watchlists, research history, saved screens and connections |
| `backups\aether-YYYY-MM-DD.db` | Database snapshot at first launch each day, up to seven launch dates |
| `profile.dat`, `holdings.dat` | Windows identity and optional imported holdings, protected by Windows DPAPI |
| `settings.dat` | DPAPI-protected provider credentials, application keys and research preferences |
| `logs\desktop.log` | Rotating storage diagnostics without credential values |
| `storage-v1` | Marker preventing silent reimport if the desktop database disappears |

SQLite files and daily backups are not encrypted as a whole. Plaid access tokens
remain encrypted. Backups contain database records only. Protect the entire folder
and keep a separate secure copy while Aether is closed, including the encrypted
profile, settings and optional holdings. The daily copies share the same disk.

Existing `.env` files remain unchanged and may contain plaintext secrets. While
present, the file supplies provider credentials and research preferences on each
launch. Clear a provider value there and restart to remove it from saved settings.
Without the file the native app reuses its protected settings. The signing and
Plaid encryption keys are kept stable after first import. Process environment
overrides take precedence for the current run. Keep demo and live sessions separate.

To recover a database, close Aether and preserve a separate copy of the entire
profile folder first. Move the damaged database and any associated `-wal`, `-shm`
or `-journal` files together to a separate recovery folder. Copy a known-good
daily snapshot into the profile folder as `investment_app.db`. Keep the matching
`profile.dat`, `settings.dat` and `storage-v1` in place. Reopen Aether with the same
Windows account and check the last saved scan. Changes after the snapshot will
not be in the recovered copy.

### Desktop requirements

Use Windows Python 3.12 or newer, Node.js 22.12 or newer and the WebView2
Runtime. The launcher can also find bundled Codex runtimes on this computer.
It sets up the Python environment, installs dependencies and builds the React
interface in `frontend/dist-desktop` when required. It then runs `desktop.py`
with the windowed Python interpreter. The desktop build connects to the
local FastAPI process on port 8000. No separate frontend server is needed.

Close the window for normal shutdown. **Stop-Aether.cmd** can stop a stuck
launcher session. Process records live in the ignored `.local` folder.

Demo mode uses bundled sample data. Live quotes and screening use
`FINNHUB_API_KEY`. AI search and explanations use `OPENAI_API_KEY`.
For optional Plaid connections, follow the connection instructions above.
See [frontend/README.md](frontend/README.md) for build and test commands.

This software is for research and demonstration. It is not investment advice and
does not guarantee performance. It cannot place trades.

## Architecture

```text
API client
    |
    v
FastAPI routes ---- JWT authentication ---- SQLAlchemy / SQLite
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
- Local SQLite persistence for users, Plaid items, saved screens, watchlists,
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

- Python 3.12, pywebview and Microsoft WebView2
- FastAPI and Pydantic
- httpx async client
- SQLAlchemy and Alembic
- SQLite for the desktop workspace
- Finnhub, Plaid, and OpenAI APIs
- PyJWT, Argon2 password hashing, and Fernet encryption
- pytest and Ruff

## Backend development

After the first launch, install the additional test and lint dependencies if
you need them:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
```

The native launcher stores keys in the Windows profile. Keep any local `.env`
file out of version control. To run only the API for development, close the desktop
window and use the following command. The standalone API cannot serve the desktop interface.

```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --reload
```

The local SQLite database is created automatically on startup. Use Alembic
migrations when working with a database whose schema needs an upgrade.

The standalone development API exposes interactive documentation at `http://127.0.0.1:8000/docs`. The native server disables those pages.

## Private API access

The native Windows window uses `POST /auth/native-session` to open or refresh
its profile and `POST /auth/native-session/end` to sign out. The native server
requires an active session for private data and provider requests. It rejects
the development launch code flow. The API test harness retains the older
session endpoints for compatibility tests. Password routes are disabled in
Windows personal mode.

Every database query for a private resource is scoped to the authenticated user.

## Important endpoints

| Endpoint | Purpose |
| --- | --- |
| `POST /screen` | Deterministically screen supplied tickers |
| `GET /stock_universe` | Retrieve filtered equities or ETFs |
| `POST /ai_screen` | Translate natural language, then run the deterministic screen |
| `GET /scan_history` | List up to 100 recent profile scans and whether each has a snapshot |
| `GET /scan_history/{scan_id}` | Read a profile's original screen evidence without running it again |
| `GET /research/performance` | Summarize saved 21-session results for this profile, optionally filtered by `decision=matched` or `decision=rejected` |
| `GET /analysis/{ticker}` | Score a single equity |
| `GET /historical/{ticker}` | Daily closing prices, returns, volatility and moving averages |
| `POST /create_link_token` | Start authenticated Plaid Link flow |
| `POST /create_link_token?robinhood=true` | Check US Investments coverage and start production Link for Robinhood |
| `POST /exchange_public_token` | Encrypt and persist a Plaid connection |
| `DELETE /plaid/connections/{id}?revoke=true` | Revoke the Plaid Item and remove its local token. Omitting the flag removes only the local record. |
| `GET /portfolio_analysis` | Analyze a user's connected portfolio |
| `GET /watchlist/analysis` | Analyze a user's watchlist |
| `GET /demo/portfolio_analysis` | Run a clearly marked simulated portfolio |

Profile screens return `scan_id` on a regular result and `results.scan_id` on
an AI result. The snapshot includes interpreted criteria and excludes the
prompt and generated explanations. Desktop guests use bundled examples.
The scan timestamp is when Aether recorded the results. Cached data may be
older. The performance summary excludes scans without a saved snapshot.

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

## Limitations

- Finnhub data availability, metric definitions, historical candles, and rate
  limits depend on the account plan. Unsupported data is reported as unavailable.
- The cache and request limiter reset when the desktop process exits.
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
