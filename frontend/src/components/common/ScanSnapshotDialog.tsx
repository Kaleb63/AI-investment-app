import { useLayoutEffect, useRef, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { ChevronDown, X } from 'lucide-react';
import { api } from '../../api/services';
import type { ResearchOutcome, ScanObservation, ScanSnapshot } from '../../types/api';
import { criteriaFields, currency, label, number, percent } from '../../utils/format';
import { MetricsGrid } from './ScoreViews';
import { Badge, ErrorState, Loading } from './UI';
import './scanSnapshot.css';

const statuses = ['matched', 'rejected', 'insufficient_data', 'error'] as const;
const batchSize = 50;

/** Render the saved instant in local time so same-day scans are distinguishable. */
export function scanDate(value: string) {
  const instant = new Date(value);
  return Number.isNaN(instant.getTime())
    ? 'N/A'
    : instant.toLocaleString('en-US', { dateStyle: 'medium', timeStyle: 'medium' });
}

function rule(key: string) {
  const definition = criteriaFields.find(([field]) => field === key);
  return { name: definition?.[1] ?? label(key), unit: definition?.[2] ?? '' };
}

/** Expand only the requested evidence. Missing values stay distinct from zero. */
function Observation({ item, outcome }: { item: ScanObservation; outcome?: ResearchOutcome }) {
  const [open, setOpen] = useState(false);
  const { ticker, score, metrics, status } = item;
  const tone = status === 'matched' ? 'green' : status === 'rejected' ? 'muted' : 'amber';
  return (
    <details onToggle={(event) => setOpen(event.currentTarget.open)}>
      <summary>
        <strong>{ticker}</strong>
        <Badge tone={tone}>{label(status)}</Badge>
        <span>
          Score <b>{number(score?.overall_score)}</b>
        </span>
        <span>
          Coverage <b>{percent(score?.data_coverage)}</b>
        </span>
        <ChevronDown size={16} aria-hidden />
        {outcome && (
          <span className="snapshot-outcome">
            {outcome.status === 'completed' ? (
              <>
                <b>
                  {outcome.direction && label(outcome.direction)} {percent(outcome.stock_return)}
                </b>
                <span>SPY {percent(outcome.benchmark_return)}</span>
                <span>
                  Excess{' '}
                  {outcome.excess_return == null ? 'N/A' : `${number(outcome.excess_return, 2)} pp`}
                </span>
              </>
            ) : (
              <>
                {outcome.status === 'retry' ? 'Retry needed' : label(outcome.status)} ·{' '}
                {outcome.exit_date}
              </>
            )}
          </span>
        )}
      </summary>
      {open && (
        <div className="snapshot-evidence">
          {outcome && (
            <>
              <h3>
                21 sessions · {outcome.entry_date} → {outcome.exit_date}
              </h3>
              {outcome.reason && <p>{outcome.reason}</p>}
              {outcome.status === 'completed' && (
                <p>
                  Adjusted closes · {ticker} {currency(outcome.entry_price)} →{' '}
                  {currency(outcome.exit_price)} · SPY {currency(outcome.benchmark_entry_price)} →{' '}
                  {currency(outcome.benchmark_exit_price)}
                </p>
              )}
              <p>
                {[outcome.data_source, outcome.evaluation_version].filter(Boolean).join(' · ')}
              </p>
            </>
          )}
          {item.reason && <p>{item.reason}</p>}
          {item.failed_criteria.map((failure) => {
            const { name, unit } = rule(failure.criterion);
            return (
              <p key={failure.criterion} className="snapshot-failure">
                {name} was {failure.actual_value}
                {unit}. Required {failure.comparison === 'less_than_or_equal' ? '≤' : '≥'}{' '}
                {failure.required_value}
                {unit}
              </p>
            );
          })}
          {item.unevaluated_criteria.map((missing) => (
            <p key={missing.criterion}>
              {rule(missing.criterion).name} could not be evaluated. {label(missing.reason)}.
            </p>
          ))}
          {item.passed_criteria.length > 0 && (
            <p>Passed · {item.passed_criteria.map((key) => rule(key).name).join(', ')}</p>
          )}
          {score && (
            <>
              <h3>Category scores · {label(score.signal)}</h3>
              <div className="criteria-chips">
                {Object.entries(score.categories).map(([key, value]) => (
                  <span key={key}>
                    {label(key)} <strong>{number(value, 2)}</strong>
                  </span>
                ))}
              </div>
              <ul className="list-disc pl-4">
                {score.reasons.map((reason) => (
                  <li key={reason}>{reason}</li>
                ))}
              </ul>
            </>
          )}
          {metrics && score && (
            <>
              <h3>Financial metrics at scan time</h3>
              <MetricsGrid analysis={{ ticker, metrics, score }} />
            </>
          )}
        </div>
      )}
    </details>
  );
}

/** Filter the saved rows locally. Limit initial rendering on large universe scans. */
function SnapshotResults({ scan, userId }: { scan: ScanSnapshot; userId: string }) {
  const eligible = scan.observations.some(
    (item) => item.status === 'matched' || item.status === 'rejected',
  );
  const outcomes = useQuery({
    queryKey: ['scan-outcomes', userId, scan.scan_id],
    enabled: eligible,
    gcTime: 0,
    refetchOnMount: 'always',
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
    retry: false,
    queryFn: async ({ signal }) => {
      // Skip requests cancelled during React's development-only remount.
      await Promise.resolve();
      signal.throwIfAborted();
      try {
        return { rows: await api.scanOutcomes(scan.scan_id, true, signal), stale: false };
      } catch (error) {
        if (signal.aborted) throw error;
        return { rows: await api.scanOutcomes(scan.scan_id, false, signal), stale: true };
      }
    },
    select: indexOutcomes,
  });
  const [search, setSearch] = useState('');
  const [result, setResult] = useState('');
  const [limit, setLimit] = useState(batchSize);
  const tickerQuery = search.trim().toUpperCase();
  const matches = scan.observations.filter(
    (item) => (!result || item.status === result) && item.ticker.includes(tickerQuery),
  );
  const criteria = Object.entries(scan.criteria).filter(([, value]) => value != null);
  return (
    <div className="snapshot-body">
      <p className="muted">
        {scan.source === 'ai_screen' ? 'AI search' : 'Screener'} · {scanDate(scan.created_at)}
      </p>
      <h3>
        Model weights <code>{scan.model_version}</code>
      </h3>
      <div className="criteria-chips">
        {Object.entries(scan.weights).map(([key, weight]) => (
          <span key={key}>
            {label(key)} <strong>{weight}%</strong>
          </span>
        ))}
      </div>
      <h3>Screen criteria</h3>
      {criteria.length ? (
        <div className="criteria-chips">
          {criteria.map(([key, value]) => (
            <span key={key}>
              {rule(key).name}{' '}
              <strong>
                {value}
                {rule(key).unit}
              </strong>
            </span>
          ))}
        </div>
      ) : (
        <p className="muted">No filters applied</p>
      )}
      {eligible && (
        <section className="snapshot-performance">
          <div>
            <h3>21-session performance</h3>
            <button
              className="text-button"
              disabled={outcomes.isFetching}
              onClick={() => outcomes.refetch()}
            >
              {outcomes.isFetching ? 'Checking outcomes…' : 'Refresh outcomes'}
            </button>
          </div>
          <p className="muted">
            Matched and rejected stocks from the next session’s close. Excess shows the difference
            from SPY in percentage points.
          </p>
          {(outcomes.isError || outcomes.data?.stale) && (
            <p role="alert">
              Refresh failed.{' '}
              {outcomes.data ? 'Showing saved outcomes only.' : 'Outcomes could not be loaded.'}
            </p>
          )}
        </section>
      )}
      <div className="snapshot-filters">
        <label>
          Find ticker
          <input
            type="search"
            placeholder="Search this scan"
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setLimit(batchSize);
            }}
          />
        </label>
        <label>
          Result
          <select
            value={result}
            onChange={(e) => {
              setResult(e.target.value);
              setLimit(batchSize);
            }}
          >
            <option value="">All results</option>
            {statuses.map((status) => (
              <option key={status} value={status}>
                {label(status)}
              </option>
            ))}
          </select>
        </label>
      </div>
      <p className="muted mb-3" role="status">
        {matches.length
          ? `Showing ${Math.min(limit, matches.length)} of ${matches.length} results`
          : 'No tickers match these filters.'}
      </p>
      {matches.slice(0, limit).map((item) => (
        <Observation
          key={item.ticker}
          item={item}
          outcome={outcomes.data?.byTicker.get(item.ticker)}
        />
      ))}
      {limit < matches.length && (
        <button className="button secondary mt-4" onClick={() => setLimit(limit + batchSize)}>
          Show more results
        </button>
      )}
    </div>
  );
}

function indexOutcomes({ rows, stale }: { rows: ResearchOutcome[]; stale: boolean }) {
  return { stale, byTicker: new Map(rows.map((row) => [row.ticker, row])) };
}

/** Read one private snapshot on demand. Native dialog focus returns to the invoking button. */
export function ScanSnapshotDialog({
  userId,
  scanId,
  dismiss,
}: {
  userId: string;
  scanId: string;
  dismiss: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  useLayoutEffect(() => {
    const element = dialog.current!;
    element.showModal();
    return () => element.close();
  }, []);
  const snapshot = useQuery({
    queryKey: ['scan-snapshot', userId, scanId],
    queryFn: ({ signal }) => api.scanSnapshot(scanId, signal),
  });
  return (
    <dialog
      ref={dialog}
      aria-labelledby="snapshot-title"
      className="scan-snapshot"
      onCancel={dismiss}
    >
      <div className="snapshot-heading">
        <h2 id="snapshot-title">Scan snapshot</h2>
        <button className="icon-button" aria-label="Close snapshot" onClick={dismiss}>
          <X size={18} />
        </button>
      </div>
      {snapshot.isPending ? (
        <Loading text="Loading saved evidence…" />
      ) : snapshot.isError ? (
        <ErrorState error={snapshot.error} retry={() => snapshot.refetch()} />
      ) : (
        <SnapshotResults scan={snapshot.data} userId={userId} />
      )}
    </dialog>
  );
}
