import { useState, type FormEvent } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ArrowRight, Download, ExternalLink, FileUp, Pencil, Trash2 } from 'lucide-react';
import { Link } from 'react-router';
import { request } from '../../api/client';
import { useSession } from '../../context/Session';
import { currency, date } from '../../utils/format';
import { localDay, readCsv, validateDraft } from './holdingInputs';
import { Badge, ErrorState, Loading, Panel } from './UI';
import './personalHoldings.css';

const path = '/personal/holdings';
const header = 'Ticker,Shares,Price\r\n';
type Snapshot = {
  as_of: string;
  source: 'snapshot' | 'activity';
  holdings: { ticker: string; shares: string; price: string | null; value: string | null }[];
  total_value: string | null;
};

/** Keep unknown amounts distinct from zero, including sub-cent fractional holdings. */
function usd(amount: string | null) {
  if (amount === null) return '—';
  const value = Number(amount);
  return value > 0 && value < 0.01 ? '<$0.01' : currency(value);
}

function SnapshotStats({ data }: { data: Snapshot }) {
  const missing = data.holdings.filter((row) => row.price === null).length;
  return (
    <div className="personal-stats">
      <div>
        <span>Stock value · USD</span>
        <strong>{data.total_value === null ? 'Unavailable' : usd(data.total_value)}</strong>
        <small>{missing ? `${missing} without a price` : 'Excludes cash'}</small>
      </div>
      <div>
        <span>Positions</span>
        <strong>{data.holdings.length}</strong>
        <small>{data.source === 'activity' ? 'From activity' : 'From holdings'}</small>
      </div>
      <div>
        <span>Snapshot date</span>
        <strong>{date(`${data.as_of}T00:00:00`)}</strong>
        {data.as_of < localDay() ? (
          <Badge tone="amber">Older snapshot · verify in Robinhood</Badge>
        ) : (
          <small>Updates only on import</small>
        )}
      </div>
    </div>
  );
}

function Positions({ data, onDraft }: { data: Snapshot; onDraft?: (ticker: string) => void }) {
  return (
    <>
      <SnapshotStats data={data} />
      <div className="table-scroll personal-positions">
        <table aria-label={onDraft ? 'Saved positions' : 'Preview positions'}>
          <thead>
            <tr>
              <th>Ticker</th>
              <th className="numeric">Shares</th>
              <th className="numeric">Snapshot price</th>
              <th className="numeric">Stock value</th>
              {onDraft && <th className="numeric">Manual trade</th>}
            </tr>
          </thead>
          <tbody>
            {data.holdings.map((row) => (
              <tr key={row.ticker}>
                <td>
                  <strong>{row.ticker}</strong>
                </td>
                <td className="numeric">{row.shares}</td>
                <td className="numeric">{usd(row.price)}</td>
                <td className="numeric">{usd(row.value)}</td>
                {onDraft && (
                  <td className="numeric">
                    <button
                      className="text-button"
                      aria-label={`Draft for ${row.ticker}`}
                      onClick={() => onDraft(row.ticker)}
                    >
                      Draft <Pencil size={12} />
                    </button>
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="personal-note">
        {data.source === 'activity'
          ? 'Activity shows share quantities only. Import a priced holdings CSV to see stock values.'
          : 'Snapshot prices and values are in USD. A dash means no price was provided.'}
      </p>
    </>
  );
}

/**
 * Preview without writing. Save only the exact CSV and date the user reviewed.
 * Never re-read a potentially changed file when replacing the local snapshot.
 */
function ImportHoldings({
  onSaved,
  onCancel,
}: {
  onSaved: (value: Snapshot) => void;
  onCancel?: () => void;
}) {
  const [manual, setManual] = useState(false);
  const [asOf, setAsOf] = useState(localDay);
  const [text, setText] = useState(header);
  const [file, setFile] = useState<File>();
  const [confirmed, setConfirmed] = useState(false);
  const preview = useMutation({
    gcTime: 0,
    mutationFn: async () => {
      const csv = await readCsv(manual ? text : (file ?? ''));
      const body = { csv, as_of: asOf };
      const data = await request<Snapshot>(`${path}/preview`, {
        method: 'POST',
        body,
        redirect: 'error',
      });
      return { body, data };
    },
  });
  const save = useMutation({
    gcTime: 0,
    mutationFn: async () => {
      if (!preview.data || (preview.data.data.source === 'activity' && !confirmed))
        throw new Error('Review the quantities before saving.');
      return request<Snapshot>(path, {
        method: 'POST',
        redirect: 'error',
        body: { ...preview.data.body, confirm_activity: confirmed },
      });
    },
    onSuccess: onSaved,
  });
  const snapshot = preview.data?.data;
  return (
    <Panel
      title={snapshot ? 'Review holdings' : 'Import Robinhood holdings'}
      subtitle={
        snapshot
          ? 'Check the date and quantities against Robinhood before saving.'
          : 'Save a stock snapshot on this computer. Prices change only when you update it.'
      }
      actions={snapshot ? <Badge tone="amber">Preview · unsaved</Badge> : undefined}
      className="personal-panel"
    >
      <div hidden={!!snapshot}>
        <form
          className="personal-body"
          onSubmit={(event) => {
            event.preventDefault();
            preview.mutate();
          }}
        >
          <div className="personal-toolbar">
            <div className="personal-mode">
              <button
                type="button"
                aria-pressed={!manual}
                disabled={preview.isPending}
                onClick={() => {
                  setManual(false);
                  preview.reset();
                }}
              >
                <FileUp size={14} /> Upload CSV
              </button>
              <button
                type="button"
                aria-pressed={manual}
                disabled={preview.isPending}
                onClick={() => {
                  setManual(true);
                  preview.reset();
                }}
              >
                <Pencil size={14} /> Type holdings
              </button>
            </div>
            <a
              className="text-link"
              href={`data:text/csv;charset=utf-8,${encodeURIComponent(header)}`}
              download="aether-holdings.csv"
            >
              <Download size={15} /> Download CSV template
            </a>
          </div>
          <p>
            Enter one stock per row with its ticker and shares. Price is optional. Use the USD price
            on the snapshot date or leave it blank. Up to 500 positions.
          </p>
          {!manual && (
            <details>
              <summary>Using a Robinhood account activity CSV?</summary>
              <p>
                In Robinhood, open Account → Reports and statements → Reports → Generate new report.
                Select one account and its full date range, then download the CSV.
              </p>
              <p>
                Include every stock buy and sell from zero holdings through the selected date. Trade
                prices are historical. If you have options, transfers or splits, use the holdings
                template for your current stocks and ETFs.
              </p>
            </details>
          )}
          <div className="personal-fields">
            {manual ? (
              <label className="field personal-source">
                Type or paste CSV rows, for example AAPL,2.5,185.20
                <textarea
                  required
                  rows={5}
                  spellCheck={false}
                  value={text}
                  disabled={preview.isPending}
                  onChange={(e) => setText(e.target.value)}
                />
              </label>
            ) : (
              <label className="field personal-source">
                CSV file
                <input
                  type="file"
                  accept=".csv,text/csv"
                  required
                  disabled={preview.isPending}
                  onChange={(e) => setFile(e.target.files?.[0])}
                />
              </label>
            )}
            <label className="field">
              As of
              <input
                type="date"
                required
                max={localDay()}
                disabled={preview.isPending}
                value={asOf}
                onChange={(e) => setAsOf(e.target.value)}
              />
            </label>
          </div>
          {preview.isError && <ErrorState error={preview.error} />}
          <div className="personal-actions">
            <button className="button primary" disabled={preview.isPending}>
              {preview.isPending ? 'Reading holdings…' : 'Preview holdings'}{' '}
              <ArrowRight size={15} />
            </button>
            {onCancel && (
              <button
                className="button secondary"
                type="button"
                disabled={preview.isPending}
                onClick={onCancel}
              >
                Cancel
              </button>
            )}
            <span>UTF-8 · 1 MB maximum</span>
          </div>
        </form>
      </div>
      {snapshot && (
        <>
          <Positions data={snapshot} />
          <div className="personal-body">
            {onCancel && <p>Saving replaces your previous snapshot.</p>}
            {snapshot.source === 'activity' && (
              <label className="personal-confirm">
                <input
                  type="checkbox"
                  checked={confirmed}
                  disabled={save.isPending}
                  onChange={(e) => setConfirmed(e.target.checked)}
                />
                I reviewed the quantities and confirm this is my complete stock buy and sell
                history, starting from zero holdings, with no options, transfers or splits.
              </label>
            )}
            {save.isError && <ErrorState error={save.error} />}
            <div className="personal-actions">
              <button
                className="button primary"
                disabled={save.isPending || (snapshot.source === 'activity' && !confirmed)}
                onClick={() => save.mutate()}
              >
                {save.isPending ? 'Saving…' : 'Save snapshot'}
              </button>
              <button
                className="button secondary"
                disabled={save.isPending}
                onClick={() => {
                  setConfirmed(false);
                  save.reset();
                  preview.reset();
                }}
              >
                Cancel preview
              </button>
            </div>
          </div>
        </>
      )}
    </Panel>
  );
}

/** Keep the draft in this view. Only the reviewed symbol goes into an external link. */
function TradeDraft({ initialTicker }: { initialTicker: string }) {
  const [action, setAction] = useState('Buy');
  const [ticker, setTicker] = useState(initialTicker);
  const [shares, setShares] = useState('');
  const [error, setError] = useState('');
  const [reviewed, setReviewed] = useState<ReturnType<typeof validateDraft>>();
  function review(event: FormEvent) {
    event.preventDefault();
    try {
      setError('');
      setReviewed(validateDraft(ticker, shares));
    } catch (err) {
      setError((err as Error).message);
    }
  }
  return (
    <Panel
      title="Manual trade draft"
      subtitle="Aether never places orders. This draft stays on this page."
      className="personal-panel"
    >
      {reviewed ? (
        <div className="personal-body">
          <h3>
            {action} {reviewed.shares} {reviewed.ticker} shares
          </h3>
          <p>
            Only the stock page opens. Check the symbol, current price and available shares in
            Robinhood. Enter, review and place any order there yourself.
          </p>
          <div className="personal-actions">
            <a
              className="button primary"
              target="_blank"
              rel="noopener noreferrer"
              href={`https://robinhood.com/us/en/stocks/${reviewed.ticker}/`}
            >
              Open {reviewed.ticker} on Robinhood <ExternalLink size={15} />
            </a>
            <button className="button secondary" onClick={() => setReviewed(undefined)}>
              Edit draft
            </button>
          </div>
        </div>
      ) : (
        <form className="personal-body" onSubmit={review} autoComplete="off">
          <div className="personal-fields">
            <label className="field">
              Action
              <select value={action} onChange={(e) => setAction(e.target.value)}>
                <option>Buy</option>
                <option>Sell</option>
              </select>
            </label>
            <label className="field">
              Ticker
              <input
                required
                autoFocus={!!initialTicker}
                spellCheck={false}
                placeholder="AAPL"
                value={ticker}
                onChange={(e) => setTicker(e.target.value)}
              />
            </label>
            <label className="field">
              Shares
              <input
                required
                inputMode="decimal"
                placeholder="0.25"
                maxLength={40}
                value={shares}
                onChange={(e) => setShares(e.target.value)}
              />
            </label>
            <button className="button secondary">
              Review draft <ArrowRight size={15} />
            </button>
          </div>
          {error && (
            <p role="alert" className="danger">
              {error}
            </p>
          )}
        </form>
      )}
    </Panel>
  );
}

/** Share the current user's saved snapshot across the Windows dashboard and portfolio. */
export function PersonalHoldings({ overview = false }: { overview?: boolean }) {
  const { user, portfolioSource } = useSession();
  const client = useQueryClient();
  const queryKey = ['personal-holdings', user?.id];
  const enabled = portfolioSource === 'snapshot';
  const saved = useQuery({
    queryKey,
    enabled,
    queryFn: async ({ signal }) => (await request<Snapshot | undefined>(path, { signal })) ?? null,
  });
  const [replace, setReplace] = useState(false);
  const [draft, setDraft] = useState({ ticker: '', id: 0 });
  async function update(value: Snapshot | null) {
    await client.cancelQueries({ queryKey });
    client.setQueryData(queryKey, value);
    setReplace(false);
    setDraft((previous) => ({ ticker: '', id: previous.id + 1 }));
  }
  const remove = useMutation({
    mutationFn: () => request<void>(path, { method: 'DELETE' }),
    onSuccess: () => update(null),
  });
  if (!enabled) return null;
  if (saved.isPending) return <Loading text="Loading your holdings…" />;
  if (saved.isError) return <ErrorState error={saved.error} retry={() => saved.refetch()} />;
  if (overview)
    return (
      <Panel
        title="Robinhood holdings"
        className="personal-panel"
        actions={
          <Link to="/portfolio" className="text-link">
            {saved.data ? 'View holdings' : 'Add holdings'} <ArrowRight size={15} />
          </Link>
        }
      >
        {saved.data ? (
          <SnapshotStats data={saved.data} />
        ) : (
          <p className="personal-note">
            Import a Robinhood CSV or type your positions to see a local stock snapshot.
          </p>
        )}
      </Panel>
    );
  return (
    <div className="personal-holdings">
      {saved.data && !replace ? (
        <Panel
          title="Robinhood holdings"
          className="personal-panel"
          actions={<Badge>Local snapshot</Badge>}
        >
          <Positions
            data={saved.data}
            onDraft={(ticker) => setDraft((previous) => ({ ticker, id: previous.id + 1 }))}
          />
          <div className="personal-body">
            <div className="personal-actions">
              <button
                className="button secondary"
                disabled={remove.isPending}
                onClick={() => {
                  remove.reset();
                  setReplace(true);
                }}
              >
                <FileUp size={15} /> Replace snapshot
              </button>
              <button
                className="text-button"
                disabled={remove.isPending}
                onClick={() => {
                  if (
                    window.confirm(
                      'Remove this saved snapshot from Aether? This leaves your Robinhood account unchanged.',
                    )
                  )
                    remove.mutate();
                }}
              >
                <Trash2 size={14} /> Remove snapshot
              </button>
            </div>
            {remove.isError && <ErrorState error={remove.error} />}
          </div>
        </Panel>
      ) : (
        <ImportHoldings
          onSaved={update}
          onCancel={saved.data ? () => setReplace(false) : undefined}
        />
      )}
      <TradeDraft key={draft.id} initialTicker={draft.ticker} />
    </div>
  );
}
