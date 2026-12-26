import { Link } from 'react-router';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { LogOut, RefreshCw, Unplug } from 'lucide-react';
import { API_BASE_URL } from '../api/client';
import { api } from '../api/services';
import { useSession } from '../context/Session';
import { Badge, Empty, ErrorState, Loading, PageHeader, Panel } from '../components/common/UI';
import { ConnectPortfolio } from '../components/common/ConnectPortfolio';

/**
 * Check server reachability in either mode. Only the connected Windows portfolio
 * requests the user's private Plaid connection list.
 */
export default function SettingsPage() {
  const {
    demo,
    desktopGuest,
    setDemo,
    user,
    closeProfile,
    portfolioSource,
    setPrivatePortfolio,
    setRobinhoodConnected,
  } = useSession();
  const connected = portfolioSource === 'connected';
  const queryClient = useQueryClient();
  const health = useQuery({
    queryKey: ['health'],
    queryFn: ({ signal }) => api.health(signal),
    staleTime: 60000,
    retry: false,
  });
  const connections = useQuery({
    queryKey: ['connections', user?.id],
    queryFn: ({ signal }) => api.connections(signal),
    enabled: connected,
  });
  const remove = useMutation({
    mutationFn: api.disconnectPlaid,
    onSuccess: (_, id) => {
      const remaining = connections.data?.filter((item) => item.id !== id);
      if (remaining) {
        queryClient.setQueryData(['connections', user?.id], remaining);
        setRobinhoodConnected(
          user?.plaid_environment === 'production' &&
            remaining.some((item) => /robinhood/i.test(item.institution_name ?? '')),
        );
        if (remaining.length === 0) setPrivatePortfolio('snapshot');
      }
      queryClient.invalidateQueries({ queryKey: ['connections'] });
      queryClient.removeQueries({ queryKey: ['portfolio'] });
    },
  });
  return (
    <>
      <PageHeader
        eyebrow="WORKSPACE / SETTINGS"
        title="Make the workspace yours."
        description="Choose your data environment and check the research server."
      />
      <div className="two-column">
        <Panel title="Data environment">
          <div className="pad">
            <div className="setting-row">
              <div>
                <strong>{demo ? 'Demo workspace' : 'Live research'}</strong>
                <p className="muted small">
                  Demo data is simulated and labeled throughout the workspace.
                </p>
              </div>
              {!desktopGuest && (
                <button className="button secondary" onClick={() => setDemo(!demo)}>
                  {demo ? 'Use live research' : 'Use demo'}
                </button>
              )}
            </div>
          </div>
        </Panel>
        <Panel title="Workspace">
          <div className="pad">
            <strong>
              {user ? 'Windows profile' : desktopGuest ? 'Profile closed' : 'Browser workspace'}
            </strong>
            <p className="muted small mb-4">
              {user
                ? 'Close your profile to return to the demo. Your saved data stays on this computer.'
                : desktopGuest
                  ? 'Close this window and reopen Aether Desktop to access your saved portfolio and research.'
                  : 'Double-click Aether Desktop.cmd to open your personal portfolio and library with your Windows profile.'}
            </p>
            {user && (
              <button className="button secondary" onClick={closeProfile}>
                <LogOut size={15} />
                Close profile
              </button>
            )}
          </div>
        </Panel>
      </div>
      <Panel
        title="Research server"
        subtitle="Connectivity and configuration"
        className="mt-6"
        actions={
          <button
            className="text-button"
            disabled={health.isFetching}
            onClick={() => health.refetch()}
          >
            <RefreshCw size={14} />
            Check connection
          </button>
        }
      >
        <div className="pad">
          <div className="setting-row">
            <code>{API_BASE_URL}</code>
            <Badge tone={health.isError ? 'amber' : 'cyan'}>
              {health.isFetching ? 'Checking' : health.isError ? 'Unavailable' : 'Reachable'}
            </Badge>
          </div>
          {health.data && <p className="muted small mt-4">{health.data.message}</p>}
          {health.isError && <ErrorState error={health.error} />}
          <p className="muted small mt-4">
            A reachable server does not guarantee that every data provider is configured. Provider
            errors appear within the affected feature.
          </p>
        </div>
      </Panel>
      {user && !demo && (
        <Panel title="Portfolio source" className="mt-6">
          <div className="setting-row pad">
            <div>
              <strong>{connected ? 'Connected portfolio' : 'Local snapshot'}</strong>
              <p className="muted small mb-4">
                {connected
                  ? 'Aether checks Plaid for holdings and sends equity tickers to Finnhub for analysis. Your local snapshot stays separate.'
                  : 'Connect Robinhood or import a snapshot. Saved production connections open automatically next time.'}
              </p>
              <Link className="text-link" to="/portfolio">
                {connected ? 'View portfolio' : 'Open portfolio'}
              </Link>
            </div>
            <button
              className="button secondary"
              onClick={() => setPrivatePortfolio(connected ? 'snapshot' : 'connected')}
            >
              {connected ? 'Use local snapshot' : 'Use connected portfolio'}
            </button>
          </div>
        </Panel>
      )}
      {connected && (
        <Panel
          title="Connected accounts"
          subtitle="Link each account once. Plaid fees may apply to production connections."
          className="mt-6 personal-panel"
          actions={<ConnectPortfolio />}
        >
          {remove.isError && <ErrorState error={remove.error} />}
          {!user?.plaid_environment && (
            <p className="notice">Restart Aether before disconnecting an account from Plaid.</p>
          )}
          {connections.isPending ? (
            <Loading text="Loading connections…" />
          ) : connections.isError ? (
            <ErrorState error={connections.error} retry={() => connections.refetch()} />
          ) : !connections.data?.length ? (
            <Empty
              title="No investment accounts connected"
              text="Connect an account through Plaid to begin viewing your holdings."
            />
          ) : (
            <div className="connection-list">
              {connections.data.map((item) => (
                <div key={item.id}>
                  <strong>{item.institution_name || 'Investment account'}</strong>
                  <Badge tone="muted">{item.connection_status}</Badge>
                  <button
                    className="text-button danger"
                    disabled={remove.isPending || !user?.plaid_environment}
                    onClick={() => {
                      if (
                        window.confirm(
                          `Disconnect ${item.institution_name || 'this investment account'} from Plaid? This revokes Aether’s access to all accounts on this connection. Your brokerage account and local snapshot stay unchanged.`,
                        )
                      )
                        remove.mutate(item.id);
                    }}
                  >
                    <Unplug size={15} />
                    Disconnect from Plaid
                  </button>
                </div>
              ))}
            </div>
          )}
        </Panel>
      )}
      <div id="about">
        <Panel
          title="Built for understanding"
          subtitle="The Aether research approach"
          className="mt-6"
        >
          <div className="about-grid">
            <div>
              <span>01</span>
              <h3>Market evidence</h3>
              <p>Financial data comes through the backend. Unavailable metrics remain N/A.</p>
            </div>
            <div>
              <span>02</span>
              <h3>Transparent rules</h3>
              <p>
                The backend calculates scores, filters companies, and measures portfolio
                concentration.
              </p>
            </div>
            <div>
              <span>03</span>
              <h3>AI interpretation</h3>
              <p>
                AI explains evidence and translates queries into criteria. Its output is clearly
                distinguished.
              </p>
            </div>
          </div>
          <p className="data-note pad">
            Aether is a research and demonstration tool. It cannot place trades. Scoring is not a
            prediction or investment advice.
          </p>
        </Panel>
      </div>
    </>
  );
}
