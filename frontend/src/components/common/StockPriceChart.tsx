import { useId, useState } from 'react';
import {
  Area,
  AreaChart,
  CartesianGrid,
  ReferenceDot,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import type { PricePoint } from '../../types/api';
import { currency, percent } from '../../utils/format';
import './stockPriceChart.css';

const ranges = { '1M': 1, '3M': 3, '6M': 6, '1Y': 12 };
const fullDate = new Intl.DateTimeFormat('en-US', { dateStyle: 'medium', timeZone: 'UTC' });
const tickDate = new Intl.DateTimeFormat('en-US', {
  month: 'short',
  day: 'numeric',
  timeZone: 'UTC',
});

/** Anchor to the last available close, clamping e.g. March 31 to February 28. */
export function inRange(prices: PricePoint[], months: number) {
  if (!prices.length) return [];
  const start = new Date(prices[prices.length - 1].date);
  const day = start.getUTCDate();
  start.setUTCMonth(start.getUTCMonth() - months + 1, 0);
  start.setUTCDate(Math.min(day, start.getUTCDate()));
  const cutoff = start.toISOString().slice(0, 10);
  return prices.filter((price) => price.date >= cutoff);
}

export function StockPriceChart({
  ticker,
  prices,
  demo,
}: {
  ticker: string;
  prices: PricePoint[];
  demo: boolean;
}) {
  const fillId = useId();
  const [range, setRange] = useState<keyof typeof ranges>('1Y');
  const points = inRange(prices, ranges[range]).map(({ date, close }) => ({
    time: Date.parse(date),
    close,
  }));
  const first = points[0];
  const last = points[points.length - 1];
  if (!last) {
    return <p className="muted mb-6">Dated closing prices are unavailable for this chart.</p>;
  }
  const change = (last.close / first.close - 1) * 100;
  return (
    <section className="panel price-chart mb-6" aria-label={`${ticker} price history`}>
      <header>
        <div>
          <h2>{ticker} closing price</h2>
          <p>
            {demo ? 'Simulated weekly closes' : 'Daily closes'} · USD
            {points.length > 1 && (
              <span className={change >= 0 ? 'positive' : 'negative'}>
                {change > 0 ? '+' : ''}
                {percent(change)} over shown dates
              </span>
            )}
          </p>
        </div>
        <div role="group" aria-label="Chart time range">
          {(Object.keys(ranges) as (keyof typeof ranges)[]).map((key) => (
            <button key={key} aria-pressed={key === range} onClick={() => setRange(key)}>
              {key}
            </button>
          ))}
        </div>
      </header>
      {points.length === 1 ? (
        <p className="muted pad">
          Only one close in this range ({currency(last.close)}). Choose a longer range if available.
        </p>
      ) : (
        <div className="price-plot">
          <ResponsiveContainer width="100%" height="100%">
            <AreaChart
              data={points}
              margin={{ top: 32, right: 16, bottom: 6, left: 0 }}
              title={`${ticker} in dollars, ${currency(first.close)} to ${currency(last.close)}`}
            >
              <defs>
                <linearGradient id={fillId} x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor="#28d5d6" stopOpacity={0.32} />
                  <stop offset="100%" stopColor="#28d5d6" stopOpacity={0.04} />
                </linearGradient>
              </defs>
              <CartesianGrid vertical={false} stroke="#233548" />
              <XAxis
                dataKey="time"
                type="number"
                domain={['dataMin', 'dataMax']}
                ticks={points.map((point) => point.time)}
                tickFormatter={(time) => tickDate.format(time)}
                tickMargin={10}
                tickLine={false}
                axisLine={false}
                minTickGap={38}
                tick={{ fill: '#9cb1c7', fontSize: 11 }}
              />
              <YAxis
                domain={['auto', 'auto']}
                width="auto"
                tickLine={false}
                axisLine={false}
                tick={{ fill: '#9cb1c7', fontSize: 11 }}
                tickMargin={10}
              />
              <Tooltip
                labelFormatter={(value) => fullDate.format(Number(value))}
                formatter={(value) => [currency(Number(value)), 'Close']}
                contentStyle={{
                  background: '#0c1624',
                  border: '1px solid #33485d',
                  borderRadius: 6,
                }}
                cursor={{ stroke: '#7e94ad', strokeDasharray: '4 4' }}
                isAnimationActive={false}
              />
              <Area
                dataKey="close"
                type="linear"
                stroke="#3fd5d5"
                strokeWidth={2.6}
                fill={`url(#${fillId})`}
                fillOpacity={1}
                dot={false}
                activeDot={{ r: 4 }}
                isAnimationActive={false}
              />
              <ReferenceDot
                x={last.time}
                y={last.close}
                r={5}
                fill="#3fd5d5"
                stroke="#0c1624"
                strokeWidth={2}
                label={{
                  value: currency(last.close),
                  position: 'top',
                  offset: 7,
                  fill: '#e5f7ff',
                  style: { paintOrder: 'stroke', stroke: '#0c1624', strokeWidth: 3 },
                  fontSize: 14,
                  fontWeight: 600,
                  textAnchor: 'end',
                }}
              />
            </AreaChart>
          </ResponsiveContainer>
        </div>
      )}
      <footer>
        <span>
          {demo ? 'Aether demo' : 'Finnhub'} · {fullDate.format(first.time)} –{' '}
          {fullDate.format(last.time)}
        </span>
        <span>
          {points.length} {points.length === 1 ? 'close' : 'closes'}
        </span>
      </footer>
    </section>
  );
}
