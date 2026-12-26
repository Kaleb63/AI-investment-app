import { useMutation } from '@tanstack/react-query';
import { Link, useLocation } from 'react-router';
import { Sparkles } from 'lucide-react';
import { api } from '../api/services';
import { useSession } from '../context/Session';
import { currency, number, percent } from '../utils/format';
import {
  Allocation,
  HoldingsTable,
  PlaidStatus,
  PortfolioAccess,
  usePortfolioQuery,
} from '../components/common/PortfolioViews';
import { ConnectPortfolio } from '../components/common/ConnectPortfolio';
import { PersonalHoldings } from '../components/common/PersonalHoldings';
import { Badge, ErrorState, Loading, PageHeader, Panel } from '../components/common/UI';

/**
 * Share the portfolio between the overview and holdings routes. Keep local
 * snapshots separate from the server's demo and connected portfolio analysis.
 */
export default function PortfolioPage() {
  const { demo, user, portfolioSource, setPrivatePortfolio, desktopGuest } = useSession();
  const holdingsOnly = useLocation().pathname === '/holdings';
  const { result, portfolio, partial } = usePortfolioQuery();
  const insights = useMutation({ mutationFn: () => api.portfolio(demo, true) });
  if (portfolioSource === 'snapshot') {
    return (
      <>
        <PageHeader
          eyebrow="WINDOWS PROFILE / PERSONAL PORTFOLIO"
          title="Your Robinhood portfolio"
          description="Keep your holdings updated through Plaid or import a local snapshot. Aether cannot place trades."
        />
        <Panel className="mb-6">
          <div className="flex flex-wrap items-center justify-between gap-4 pad">
            <div className="min-w-0 flex-[1_1_26rem]">
              <h2>
                Robinhood via Plaid <Badge>Read-only</Badge>
              </h2>
              <p className="muted small mt-2">
                {user?.plaid_robinhood_connected
                  ? 'Your linked holdings stay separate from this snapshot.'
                  : 'Search for Robinhood in Plaid and select your accounts. Aether never asks for your Robinhood password. Plaid fees may apply to your plan.'}
              </p>
              <p className="muted small mt-1">
                Aether checks holdings when you open it and sends stock tickers to Finnhub for
                analysis.
              </p>
            </div>
            {user?.plaid_robinhood_connected ? (
              <button className="button primary" onClick={() => setPrivatePortfolio('connected')}>
                View connected holdings
              </button>
            ) : (
              <ConnectPortfolio robinhood />
            )}
          </div>
        </Panel>
        <PersonalHoldings />
      </>
    );
  }
  return (
    <>
      <PageHeader
        eyebrow={
          user?.plaid_robinhood_connected && !demo
            ? 'ROBINHOOD LINKED · PLAID'
            : 'PORTFOLIO INTELLIGENCE'
        }
        title={holdingsOnly ? 'Every position. One perspective.' : 'See the bigger picture.'}
        description={
          holdingsOnly
            ? 'Your positions, allocations, and equity scores in one place.'
            : 'Understand how your assets fit together, and where your exposure is concentrated.'
        }
        actions={
          demo ? (
            <Badge>Demo portfolio · simulated data</Badge>
          ) : user?.plaid_robinhood_connected ? (
            <Link to="/settings" className="button secondary">
              Manage connections
            </Link>
          ) : portfolioSource === 'connected' ? (
            <ConnectPortfolio />
          ) : undefined
        }
      />
      <PlaidStatus result={result} />
      {!portfolioSource ? (
        <PortfolioAccess />
      ) : result.isPending ? (
        <Loading text="Retrieving holdings and portfolio analysis…" />
      ) : result.isError ? (
        <>
          <ErrorState error={result.error} retry={() => result.refetch()} />
          {portfolioSource === 'connected' && !user?.plaid_robinhood_connected && (
            <p className="notice">
              If you have not connected an account, use “Connect investment account” above to get
              started.
            </p>
          )}
        </>
      ) : portfolio ? (
        <>
          {!holdingsOnly && (
            <>
              <div className="stat-grid">
                <div className="stat-card">
                  <span>{partial ? 'Partial portfolio value' : 'Portfolio value'}</span>
                  <strong>{currency(portfolio.total_value)}</strong>
                  <small>{demo ? 'Simulated holdings' : 'Connected holdings'}</small>
                </div>
                <div className="stat-card">
                  <span>Positions</span>
                  <strong>{portfolio.position_count}</strong>
                  <small>{partial ? 'Reported positions' : 'Total assets in portfolio'}</small>
                </div>
                <div className="stat-card">
                  <span>Top 3 concentration</span>
                  <strong>{percent(portfolio.top_3_concentration)}</strong>
                  <small>
                    {partial ? 'Share of priced positions' : 'Share of total portfolio'}
                  </small>
                </div>
                <div className="stat-card">
                  <span>Effective positions</span>
                  <strong>{number(portfolio.effective_position_count, 2)}</strong>
                  <small>Backend concentration measure</small>
                </div>
              </div>
              <div className="two-column mt-6">
                <Panel title="Asset allocation" subtitle="By type of investment">
                  <Allocation portfolio={portfolio} />
                </Panel>
                <Panel title="Sector exposure" subtitle="Equity allocation across sectors">
                  <Allocation portfolio={portfolio} sectors />
                </Panel>
              </div>
            </>
          )}
          <Panel
            title="Portfolio holdings"
            subtitle={`${portfolio.position_count} positions · all values in USD`}
            className="mt-6"
          >
            <HoldingsTable holdings={portfolio.holdings} />
          </Panel>
          {!holdingsOnly && (
            <>
              <Panel
                title="Concentration details"
                subtitle="Calculated from the portfolio by the backend"
                className="mt-6"
              >
                <div className="metrics-grid">
                  <div className="metric">
                    <span>Largest position</span>
                    <strong>{percent(portfolio.largest_position?.weight)}</strong>
                    <small>
                      {portfolio.largest_position?.ticker ||
                        portfolio.largest_position?.name ||
                        'N/A'}
                    </small>
                  </div>
                  <div className="metric">
                    <span>Top 5 concentration</span>
                    <strong>{percent(portfolio.top_5_concentration)}</strong>
                  </div>
                  <div className="metric">
                    <span>Concentration index (HHI)</span>
                    <strong>{number(portfolio.concentration_hhi, 2)}</strong>
                  </div>
                </div>
              </Panel>
              <Panel
                title="Portfolio insights"
                subtitle="AI interpretation of your backend-calculated portfolio data"
                actions={<Sparkles size={18} className="accent" />}
                className="mt-6"
              >
                {desktopGuest ? (
                  <p className="notice">Reopen Aether Desktop to generate portfolio insights.</p>
                ) : partial ? (
                  <p className="notice">
                    Portfolio insights need all connections and position values. Refresh your
                    holdings after checking the missing data.
                  </p>
                ) : insights.isPending ? (
                  <Loading text="Generating portfolio insights…" />
                ) : insights.isError ? (
                  <ErrorState error={insights.error} retry={() => insights.mutate()} />
                ) : insights.isSuccess ? (
                  insights.data.ai_explanation ? (
                    <div className="ai-copy">
                      <Badge>AI-generated interpretation</Badge>
                      <p className="preserve-lines">{insights.data.ai_explanation}</p>
                    </div>
                  ) : (
                    <div className="notice">
                      The portfolio analysis is available, but the AI explanation could not be
                      generated.{' '}
                      <button className="text-button" onClick={() => insights.mutate()}>
                        Try again
                      </button>
                    </div>
                  )
                ) : (
                  <div className="pad">
                    <p className="muted mb-4">
                      Explore concentration and diversification in plain language. This request
                      requires an available analysis server and AI provider.
                    </p>
                    <button className="button secondary" onClick={() => insights.mutate()}>
                      <Sparkles size={16} />
                      Generate portfolio insights
                    </button>
                  </div>
                )}
              </Panel>
            </>
          )}
          {result.data?.source === 'bundled-demo' && (
            <p className="data-note">
              Offline demo snapshot · backend-generated sample calculations, not current market
              data.
            </p>
          )}
        </>
      ) : null}
    </>
  );
}
