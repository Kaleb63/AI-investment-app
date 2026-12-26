import { useState, type ReactNode } from 'react';
import { Link } from 'react-router';
import { useQuery } from '@tanstack/react-query';
import { ArrowUpRight, RefreshCw } from 'lucide-react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import {
  getPerformance,
  type DecisionFilter,
  type OutcomeStats,
  type ResearchPerformance,
} from '../api/research';
import {
  Badge,
  Empty,
  ErrorState,
  LibraryAccess,
  Loading,
  PageHeader,
  Panel,
} from '../components/common/UI';
import { useSession } from '../context/Session';
import { label, number, percent } from '../utils/format';
import { demoPerformance } from './researchDemo';
import './ResearchPage.css';

function excess(value: number | null) {
  if (value == null) return 'N/A';
  return `${value > 0 ? '+' : ''}${number(value, 2)} pp`;
}

function Highlights({ stats }: { stats: OutcomeStats }) {
  return (
    <div className="stat-grid">
      <div className="stat-card">
        <span>Average stock return</span>
        <strong className="accent">{percent(stats.avg_return)}</strong>
        <small>{number(stats.completed)} completed observations</small>
      </div>
      <div className="stat-card">
        <span>Average SPY return</span>
        <strong>{percent(stats.avg_benchmark)}</strong>
        <small>Same entry and exit dates</small>
      </div>
      <div className="stat-card">
        <span>Average excess return</span>
        <strong>{excess(stats.avg_excess)}</strong>
        <small>Stock minus SPY in percentage points</small>
      </div>
      <div className="stat-card">
        <span>Win rate</span>
        <strong>{percent(stats.win_rate)}</strong>
        <small>Share that beat SPY</small>
      </div>
    </div>
  );
}

/** Grouped bars keep score bands discrete. The table also exposes exact values and counts. */
function ScoreChart({ data }: { data: ResearchPerformance }) {
  const { overall, by_score } = data;
  const awaiting = overall.pending + overall.retry > 0;
  return (
    <Panel
      title="Returns by score"
      subtitle="Average return over 21 trading sessions"
      actions={
        overall.completed > 0 && (
          <div className="performance-legend">
            <span>Stocks</span>
            <span>SPY</span>
          </div>
        )
      }
    >
      {overall.completed === 0 ? (
        <Empty
          title="No completed outcomes"
          text={
            awaiting
              ? 'Results appear once the 21-session window closes and both adjusted prices are available. Check individual dates in Research history.'
              : 'This selection has no measured returns. Check the other screen results or run a new screen.'
          }
          action={
            <Link className="text-link" to="/history">
              Research history <ArrowUpRight size={14} />
            </Link>
          }
        />
      ) : (
        <div className="performance-chart">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart
              data={by_score}
              title="Average stock and SPY returns by score band"
              barGap={3}
            >
              <CartesianGrid vertical={false} stroke="#203248" />
              <XAxis
                dataKey="band"
                tick={{ fontSize: 10, fill: '#a9bcd1' }}
                interval={0}
                tickMargin={10}
                tickLine={false}
                axisLine={false}
              />
              <YAxis
                width={48}
                tickFormatter={percent}
                tick={{ fontSize: 10, fill: '#91a8c1' }}
                tickLine={false}
                axisLine={false}
              />
              <ReferenceLine y={0} stroke="#526983" />
              <Tooltip
                cursor={{ fill: '#85a6d011' }}
                labelFormatter={(band) => {
                  const row = by_score.find((item) => item.band === band);
                  return `${band} · ${number(row?.completed)} completed`;
                }}
                formatter={(value) => percent(Number(value))}
                contentStyle={{
                  background: '#101e30',
                  border: '1px solid #284057',
                  borderRadius: 8,
                  fontSize: 12,
                }}
              />
              <Bar
                dataKey="avg_return"
                name="Stocks"
                fill="#51dced"
                maxBarSize={36}
                isAnimationActive={false}
              />
              <Bar
                dataKey="avg_benchmark"
                name="SPY"
                fill="#8e9fca"
                maxBarSize={36}
                isAnimationActive={false}
              />
            </BarChart>
          </ResponsiveContainer>
        </div>
      )}
    </Panel>
  );
}

function Coverage({ data }: { data: ResearchPerformance }) {
  const { overall, total, insufficient_data, errors } = data;
  return (
    <Panel title="Observation status" subtitle="Selected screen results">
      <dl className="performance-coverage">
        <div>
          <dt>Completed</dt>
          <dd>{number(overall.completed)}</dd>
        </div>
        <div>
          <dt>Pending</dt>
          <dd>{number(overall.pending)}</dd>
        </div>
        <div>
          <dt>Retry needed</dt>
          <dd>{number(overall.retry)}</dd>
        </div>
        <div>
          <dt>Unavailable</dt>
          <dd>{number(overall.unavailable)}</dd>
        </div>
      </dl>
      <p className="performance-excluded">
        Across all {number(total)} saved observations, {number(insufficient_data)} had insufficient
        data and {number(errors)} failed during screening. Both groups are excluded.
      </p>
      {overall.completed > 0 && (
        <p className="performance-caution">
          <strong>
            {number(overall.overlapping)} of {number(overall.completed)}
          </strong>{' '}
          completed observations share trading days with another result. Small samples and
          overlapping periods limit what you can conclude.
        </p>
      )}
    </Panel>
  );
}

function ResultRow({ row, children }: { row: OutcomeStats; children: ReactNode }) {
  return (
    <tr>
      <th scope="row">{children}</th>
      <td>{number(row.completed)}</td>
      <td>{percent(row.avg_return)}</td>
      <td>{percent(row.avg_benchmark)}</td>
      <td className={row.avg_excess ? (row.avg_excess > 0 ? 'positive' : 'negative') : ''}>
        {excess(row.avg_excess)}
      </td>
      <td>{percent(row.win_rate)}</td>
      <td>{number(row.pending)}</td>
      <td>{number(row.retry)}</td>
      <td>{number(row.unavailable)}</td>
      <td>{number(row.overlapping)}</td>
    </tr>
  );
}

function Comparisons({ data }: { data: ResearchPerformance }) {
  return (
    <Panel
      className="mt-6"
      title="Compare outcomes"
      subtitle="Only completed observations count toward returns and win rates. Each group measures overlap within its own dates."
    >
      <div
        className="table-scroll performance-comparisons"
        tabIndex={0}
        role="region"
        aria-label="Outcome comparisons"
      >
        <table aria-label="Performance by result, score and model">
          <thead>
            <tr>
              <th scope="col">Group</th>
              <th scope="col">Completed</th>
              <th scope="col">Avg. stock</th>
              <th scope="col">Avg. SPY</th>
              <th scope="col">Avg. excess</th>
              <th scope="col">Win rate</th>
              <th scope="col">Pending</th>
              <th scope="col">Retry</th>
              <th scope="col">Unavailable</th>
              <th scope="col">Overlapping</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <th colSpan={10} scope="rowgroup">
                Screen result
              </th>
            </tr>
            {data.by_decision.map((row) => (
              <ResultRow key={row.decision} row={row}>
                {label(row.decision)}
              </ResultRow>
            ))}
          </tbody>
          <tbody>
            <tr>
              <th colSpan={10} scope="rowgroup">
                Score band
              </th>
            </tr>
            {data.by_score.map((row) => (
              <ResultRow key={row.band} row={row}>
                {row.band}
              </ResultRow>
            ))}
          </tbody>
          {data.by_model.length > 0 && (
            <tbody>
              <tr>
                <th colSpan={10} scope="rowgroup">
                  Model version and saved weights
                </th>
              </tr>
              {data.by_model.map((row) => (
                <ResultRow key={row.model_version + JSON.stringify(row.weights)} row={row}>
                  {row.model_version}
                  <small>
                    {Object.entries(row.weights)
                      .map(([key, weight]) => `${label(key)} ${weight}%`)
                      .join(' · ')}
                  </small>
                </ResultRow>
              ))}
            </tbody>
          )}
        </table>
      </div>
    </Panel>
  );
}

function Report({ data }: { data: ResearchPerformance }) {
  if (data.total === 0)
    return (
      <Panel>
        <Empty
          title="No saved observations yet"
          text="Run a screen in your Windows profile to start tracking matched and rejected stocks."
          action={
            <Link className="button primary" to="/screener">
              Open screener
            </Link>
          }
        />
      </Panel>
    );
  return (
    <>
      <Highlights stats={data.overall} />
      <div className="dashboard-grid">
        <ScoreChart data={data} />
        <Coverage data={data} />
      </div>
      <Comparisons data={data} />
      <p className="data-note">
        Each ticker counts once per screen, including repeat appearances on later scans. Returns use
        adjusted closes from the next NYSE session through 21 sessions later. A tie with SPY counts
        as a completed observation with no win. Each observation has equal weight.
      </p>
    </>
  );
}

export default function ResearchPage() {
  const { user, demo } = useSession();
  const [filter, setFilter] = useState<DecisionFilter>('all');
  const live = Boolean(user) && !demo;
  const query = useQuery({
    queryKey: ['research-performance', user?.id, filter],
    enabled: live,
    queryFn: ({ signal }) => getPerformance(filter, signal),
    staleTime: 0,
    gcTime: 0,
  });
  return (
    <div className="performance-page">
      <PageHeader
        eyebrow="RESEARCH / PERFORMANCE"
        title="Screen performance"
        description="Compare screened stocks with SPY over the same 21 trading sessions."
        actions={
          demo ? (
            <Badge tone="amber">Simulated outcomes</Badge>
          ) : (
            live && (
              <Link className="text-link" to="/history">
                Research history <ArrowUpRight size={14} />
              </Link>
            )
          )
        }
      />
      {demo || live ? (
        <>
          <div className="performance-controls">
            <div role="group" aria-label="Screen result">
              {(['all', 'matched', 'rejected'] as const).map((value) => (
                <button
                  key={value}
                  aria-pressed={value === filter}
                  onClick={() => setFilter(value)}
                >
                  {value === 'all' ? 'All results' : label(value)}
                </button>
              ))}
            </div>
            {live && (
              <button
                className="text-button"
                onClick={() => query.refetch()}
                disabled={query.isFetching}
              >
                <RefreshCw size={14} className={query.isFetching ? 'spin' : ''} /> Reload summary
              </button>
            )}
          </div>
          {demo ? (
            <Report data={demoPerformance(filter)} />
          ) : query.isError ? (
            <ErrorState error={query.error} retry={() => query.refetch()} />
          ) : query.isPending ? (
            <Loading text="Reading saved outcomes." />
          ) : (
            <Report data={query.data} />
          )}
        </>
      ) : (
        <LibraryAccess feature="screen performance" />
      )}
    </div>
  );
}
