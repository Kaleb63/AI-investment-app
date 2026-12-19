import { Link } from 'react-router';
import { useQuery } from '@tanstack/react-query';
import { RefreshCw } from 'lucide-react';
import { Cell, Pie, PieChart, ResponsiveContainer, Tooltip } from 'recharts';
import { useSession } from '../../context/Session';
import { getPortfolio } from '../../data/demo';
import type { Holding, Portfolio } from '../../types/api';
import { currency, label, number, percent } from '../../utils/format';
import { Badge, Empty, Panel } from './UI';
const colors = ['#42d8ed', '#548cf5', '#a48ae8', '#79a5b8', '#4d7089'];

/** Share the dashboard cache. Poll only while a connected view is open and visible. */
export function usePortfolioQuery() {
  const { demo, user, portfolioSource } = useSession();
  const connected = portfolioSource === 'connected';
  const result = useQuery({
    queryKey: ['portfolio', portfolioSource, user?.id],
    queryFn: ({ signal }) => getPortfolio(demo, signal),
    enabled: demo || connected,
    refetchInterval: connected ? 30 * 60 * 1000 : false,
    refetchIntervalInBackground: false,
    refetchOnWindowFocus: connected,
  });
  const portfolio = result.data?.portfolio;
  const partial = Boolean(portfolio?.failed_connections || portfolio?.unpriced_positions);
  return { result, portfolio, partial };
}

/** Show when Aether checked Plaid. Brokerage prices and quantities may be older. */
export function PlaidStatus({ result }: Pick<ReturnType<typeof usePortfolioQuery>, 'result'>) {
  const { user, portfolioSource } = useSession();
  if (portfolioSource !== 'connected' || !result.isSuccess) return null;
  const { failed_connections: failed = 0, unpriced_positions: unpriced = 0 } =
    result.data.portfolio;
  const checked = new Date(result.dataUpdatedAt);
  return (
    <div className="mb-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="small muted">
          {user?.plaid_environment === 'sandbox' ? (
            <Badge tone="amber">Plaid sandbox · simulated holdings</Badge>
          ) : (
            <Badge>Read-only · Plaid</Badge>
          )}{' '}
          Last checked with Plaid{' '}
          <time dateTime={checked.toISOString()}>
            {checked.toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })}
          </time>
          <p className="mt-1">Plaid usually updates holdings overnight on market days.</p>
        </div>
        <button
          className="button secondary"
          disabled={result.isFetching}
          onClick={() => result.refetch()}
        >
          <RefreshCw size={14} className={result.isFetching ? 'spin' : undefined} />
          {result.isFetching ? 'Checking Plaid…' : 'Refresh holdings'}
        </button>
      </div>
      {(failed > 0 || unpriced > 0) && (
        <div className="notice" role="alert">
          <Badge tone="amber">Partial portfolio</Badge>{' '}
          {failed > 0 && `${failed} ${failed === 1 ? 'connection' : 'connections'} unavailable. `}
          {unpriced > 0 &&
            `${unpriced} ${unpriced === 1 ? 'position has' : 'positions have'} no value reported. `}
          Totals and allocations cover only available, priced holdings.
        </div>
      )}
    </div>
  );
}

/** Offer simulated holdings when live research is open without a Windows profile. */
export function PortfolioAccess() {
  const { setDemo } = useSession();
  return (
    <Panel>
      <Empty
        title="Open your personal portfolio"
        text="Double-click Aether Desktop.cmd to view or import holdings with your Windows profile."
        action={
          <button className="button secondary" onClick={() => setDemo(true)}>
            Try demo portfolio
          </button>
        }
      />
    </Panel>
  );
}

/**
 * Plot the supplied asset or sector percentages. Sector shares use the whole
 * portfolio, so they can total less than 100%. Only bar widths are clamped.
 */
export function Allocation({
  portfolio,
  sectors = false,
}: {
  portfolio: Portfolio;
  sectors?: boolean;
}) {
  const entries = Object.entries(
    sectors ? portfolio.sector_allocation : portfolio.asset_type_allocation,
  ).map(([name, value]) => ({ name: label(name), value }));
  if (!entries.length)
    return (
      <Empty
        title="No allocation data"
        text="Allocation will appear when holdings are available."
      />
    );
  if (sectors)
    return (
      <div className="sector-list">
        {entries.map((entry) => (
          <div key={entry.name}>
            <div>
              <span>{entry.name}</span>
              <strong>{percent(entry.value)}</strong>
            </div>
            <div className="meter">
              <span style={{ width: `${Math.min(Math.max(entry.value, 0), 100)}%` }} />
            </div>
          </div>
        ))}
        <p className="small muted">
          Equity sectors as a percentage of total portfolio value. ETF and cash exposure are
          excluded from this sector breakdown.
        </p>
      </div>
    );
  return (
    <div className="allocation">
      <div className="donut">
        <ResponsiveContainer width="100%" height="100%">
          <PieChart>
            <Pie
              data={entries}
              dataKey="value"
              nameKey="name"
              innerRadius="72%"
              outerRadius="94%"
              paddingAngle={5}
              stroke="none"
              isAnimationActive={false}
            >
              {entries.map((entry, i) => (
                <Cell key={entry.name} fill={colors[i % colors.length]} />
              ))}
            </Pie>
            <Tooltip
              formatter={(value) => percent(Number(value))}
              contentStyle={{
                background: '#101e30',
                border: '1px solid #284057',
                borderRadius: 8,
                color: '#e4f2fb',
              }}
            />
          </PieChart>
        </ResponsiveContainer>
        <div className="donut-center">
          <strong>{sectors ? entries.length : portfolio.position_count}</strong>
          <span>{sectors ? 'SECTORS' : 'POSITIONS'}</span>
        </div>
      </div>
      <div className="allocation-legend">
        {entries.map((entry, i) => (
          <div key={entry.name}>
            <span>
              <i style={{ background: colors[i % colors.length] }} />
              {entry.name}
            </span>
            <strong>{percent(entry.value)}</strong>
          </div>
        ))}
      </div>
      {sectors && (
        <p className="small muted">
          Equity sectors as a percentage of total portfolio value. ETF exposure is not broken down.
        </p>
      )}
    </div>
  );
}

/**
 * Keep holdings in the supplied order. Equities with a score object show its
 * value or N/A. Other rows show "Not analyzed". Compact mode hides columns only.
 */
export function HoldingsTable({
  holdings,
  compact = false,
}: {
  holdings: Holding[];
  compact?: boolean;
}) {
  if (!holdings.length)
    return (
      <Empty
        title="No holdings yet"
        text="No positions were reported. Check the selected accounts and try refreshing later."
      />
    );
  return (
    <div className="table-scroll">
      <table>
        <thead>
          <tr>
            <th>Asset</th>
            {!compact && (
              <>
                <th>Type</th>
                <th className="numeric">Shares</th>
                <th className="numeric">Price</th>
              </>
            )}
            <th className="numeric">Value</th>
            <th className="numeric">Weight</th>
            <th className="numeric">Score</th>
          </tr>
        </thead>
        <tbody>
          {holdings.map((item, index) => (
            <tr key={`${item.ticker}-${index}`}>
              <td>
                <div className="asset-cell">
                  <span className={`ticker-avatar ticker-${index % 4}`}>
                    {(item.ticker || (item.type === 'cash' ? '$' : '—')).slice(0, 1)}
                  </span>
                  <div>
                    {item.ticker && item.type === 'equity' ? (
                      <Link
                        className="ticker-link"
                        to={`/stocks/${encodeURIComponent(item.ticker)}`}
                      >
                        {item.ticker}
                      </Link>
                    ) : (
                      <strong>
                        {item.ticker || (item.type === 'cash' ? 'Cash' : 'No ticker')}
                      </strong>
                    )}
                    <small>{item.name || 'Name unavailable'}</small>
                  </div>
                </div>
              </td>
              {!compact && (
                <>
                  <td>
                    <Badge tone="muted">{label(item.type)}</Badge>
                  </td>
                  <td className="numeric">{number(item.shares, 12)}</td>
                  <td className="numeric">{currency(item.price)}</td>
                </>
              )}
              <td className="numeric">{currency(item.value)}</td>
              <td className="numeric">{percent(item.weight)}</td>
              <td className="numeric">
                {item.type === 'equity' && item.analysis?.score ? (
                  <Badge>{number(item.analysis.score.overall_score)}</Badge>
                ) : (
                  <span className="muted small" title={item.analysis?.reason}>
                    Not analyzed
                  </span>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
