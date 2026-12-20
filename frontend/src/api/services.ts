import { ApiError, request } from './client';
import type {
  AIScreenResult,
  Analysis,
  Connection,
  Criteria,
  Historical,
  Portfolio,
  Quote,
  SavedScreen,
  ScanHistory,
  ScanSnapshot,
  ResearchOutcome,
  ScreenResult,
  Universe,
  User,
  WatchlistEntry,
} from '../types/api';
/** Encode a ticker as one URL segment. The caller handles validation and case. */
const symbol = (ticker: string) => encodeURIComponent(ticker);
/** Return the original response or raise ApiError with code incompatible_api if validation fails. */
function requireContract<T>(value: T, valid: boolean): T {
  if (!valid)
    throw new ApiError(
      'This server is running an older or incompatible API. Restart FastAPI from the current project source and try again.',
      200,
      'incompatible_api',
    );
  return value;
}
export const api = {
  /** Wait up to five seconds for the API's welcome message. This checks reachability only. */
  health: (signal?: AbortSignal) => request<{ message: string }>('/', { signal, timeout: 5000 }),
  /** Fetch a ticker's metrics and score. The server records the analysis in its history. */
  analysis: async (ticker: string, signal?: AbortSignal) => {
    const data = await request<Analysis>(`/analysis/${symbol(ticker)}`, { signal });
    return requireContract(
      data,
      Boolean(
        data.metrics &&
        data.score &&
        data.score.categories &&
        data.score.weights &&
        Array.isArray(data.score.reasons),
      ),
    );
  },
  /** Return the ticker's price and the quote fields supplied by the market data provider. */
  quote: (ticker: string, signal?: AbortSignal) =>
    request<Quote>(`/stock/${symbol(ticker)}`, { signal }),
  /** Request the ticker's analysis with an AI explanation. Allow up to 90 seconds. */
  explanation: (ticker: string) =>
    request<Analysis & { ai_explanation: string }>(`/ai_analysis/${symbol(ticker)}`, {
      timeout: 90000,
    }),
  /** Fetch price history statistics. Periods with too few observations can have null values. */
  historical: (ticker: string, signal?: AbortSignal) =>
    request<Historical>(`/historical/${symbol(ticker)}`, { signal }),
  /** Return one page of US equities matching a ticker or name, ordered by ticker. */
  universe: (limit = 100, search = '', offset = 0, signal?: AbortSignal) =>
    request<Universe>(
      `/stock_universe?asset_type=equity&limit=${limit}&offset=${offset}&search=${encodeURIComponent(search)}`,
      { signal },
    ),
  /** Screen a nonempty ticker list. Results separate matches, rejections and unavailable data. */
  screen: (tickers: string[], criteria: Criteria) =>
    request<ScreenResult>('/screen', {
      method: 'POST',
      body: { tickers, ...criteria },
      timeout: 180000,
    }),
  /**
   * Turn a query into criteria and screen the supplied tickers or a limited set of US equities.
   * The response keeps matches even when individual explanations fail.
   */
  aiScreen: (query: string, tickers?: string[], universe_limit = 100) =>
    request<AIScreenResult>('/ai_screen', {
      method: 'POST',
      body: { query, ...(tickers ? { tickers } : {}), universe_limit, include_explanations: true },
      timeout: 240000,
    }),
  /**
   * Fetch a simulated portfolio or the signed-in user's connected holdings.
   * Require holdings and allocations. A null total means no positions could be valued.
   */
  portfolio: async (demo: boolean, includeAi = false, signal?: AbortSignal) => {
    const data = await request<Portfolio>(
      `${demo ? '/demo' : ''}/portfolio_analysis?include_ai=${includeAi}`,
      { signal, timeout: includeAi ? 90000 : demo ? 30000 : 60000 },
    );
    return requireContract(
      data,
      Boolean(
        Array.isArray(data.holdings) &&
        data.asset_type_allocation &&
        data.sector_allocation &&
        (typeof data.total_value === 'number' || data.total_value === null),
      ),
    );
  },
  /** Return the profile for the current bearer token. */
  me: () => request<User>('/auth/me'),
  /** List the current profile's watchlist entries, newest first. */
  watchlist: (signal?: AbortSignal) => request<WatchlistEntry[]>('/watchlist', { signal }),
  /** Save one ticker after a quote check. Duplicate entries fail with HTTP 409. */
  addWatchlist: (ticker: string) =>
    request<WatchlistEntry>('/watchlist', { method: 'POST', body: { ticker } }),
  /** Remove the user's entry by ticker. A missing entry fails with HTTP 404. */
  removeWatchlist: (ticker: string) =>
    request<void>(`/watchlist/${symbol(ticker)}`, { method: 'DELETE' }),
  /** Screen all saved tickers with default criteria. An empty watchlist raises an error. */
  analyzeWatchlist: () => request<ScreenResult>('/watchlist/analysis', { timeout: 180000 }),
  /** List the user's saved criteria, newest first. */
  savedScreens: (signal?: AbortSignal) => request<SavedScreen[]>('/saved_screens', { signal }),
  /** Save a named set of thresholds for reuse. The ticker list and results stay separate. */
  saveScreen: (name: string, criteria: Criteria) =>
    request<SavedScreen>('/saved_screens', { method: 'POST', body: { name, criteria } }),
  /** Delete the user's saved screen by ID. A missing screen fails with HTTP 404. */
  deleteScreen: (id: string) =>
    request<void>(`/saved_screens/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  /** Return up to 100 of the user's most recent scan summaries. */
  history: (signal?: AbortSignal) => request<ScanHistory[]>('/scan_history', { signal }),
  /** Evaluate due rows for the profile's scan or read prior outcomes without evaluation. */
  scanOutcomes: (id: string, evaluate: boolean, signal?: AbortSignal) =>
    request<ResearchOutcome[]>(`/scan_history/${encodeURIComponent(id)}/outcomes`, {
      method: evaluate ? 'POST' : 'GET',
      signal,
      timeout: 90000,
    }),
  /** Read this profile's saved scan. A legacy or unavailable snapshot returns 404. */
  scanSnapshot: (id: string, signal?: AbortSignal) =>
    request<ScanSnapshot>(`/scan_history/${encodeURIComponent(id)}`, { signal }),
  /** List the user's saved Plaid connections, including ones in an error state. */
  connections: (signal?: AbortSignal) => request<Connection[]>('/plaid/connections', { signal }),
  /** Robinhood setup requires production availability and a list of matching institution IDs. */
  linkToken: (robinhood = false) =>
    request<{ link_token: string; institution_ids?: string[] }>(
      robinhood ? '/create_link_token?robinhood=true' : '/create_link_token',
      { method: 'POST', redirect: 'error' },
    ),
  /** Exchange a public token on the server and return the saved connection's metadata. */
  exchangeToken: (public_token: string, institution_id?: string, institution_name?: string) =>
    request<Connection>('/exchange_public_token', {
      method: 'POST',
      redirect: 'error',
      body: { public_token, institution_id, institution_name },
    }),
  /** Revoke access at Plaid and remove the signed-in user's saved connection. */
  disconnectPlaid: (id: string) =>
    request<void>(`/plaid/connections/${encodeURIComponent(id)}?revoke=true`, {
      method: 'DELETE',
      redirect: 'error',
    }),
};
