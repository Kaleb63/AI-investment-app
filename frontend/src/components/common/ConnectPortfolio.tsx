import { useState } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { usePlaidLink } from 'react-plaid-link';
import { Link2 } from 'lucide-react';
import { api } from '../../api/services';
import { useSession } from '../../context/Session';
import type { Connection } from '../../types/api';
import { Badge, ErrorState } from './UI';

/**
 * Open Link on user action and call finished only after the server saves the connection.
 * In Robinhood mode, discard the token without exchange if Link returns a different institution.
 */
function PlaidLauncher({
  token,
  institutionIds,
  finished,
  cancel,
  mismatch,
}: {
  token: string;
  institutionIds?: string[];
  finished: (connection: Connection) => void;
  cancel: () => void;
  mismatch: () => void;
}) {
  const [exitError, setExitError] = useState<string | null>(null);
  const exchange = useMutation({
    gcTime: 0,
    mutationFn: ({
      publicToken,
      institutionId,
      institutionName,
    }: {
      publicToken: string;
      institutionId?: string;
      institutionName?: string;
    }) => api.exchangeToken(publicToken, institutionId, institutionName),
    onSuccess: finished,
  });
  const { open, ready, error } = usePlaidLink({
    token,
    onSuccess: (publicToken, metadata) => {
      const institutionId = metadata.institution?.institution_id;
      if (institutionIds && (!institutionId || !institutionIds.includes(institutionId))) {
        mismatch();
        return;
      }
      exchange.mutate({
        publicToken,
        institutionId,
        institutionName: metadata.institution?.name,
      });
    },
    onExit: (err) => {
      if (err) setExitError(err.display_message || 'The connection was interrupted.');
      else cancel();
    },
  });
  return (
    <div>
      <div className="flex flex-wrap gap-2">
        <button
          className="button primary"
          disabled={!ready || exchange.isPending || exchange.isSuccess}
          onClick={() => {
            setExitError(null);
            open();
          }}
        >
          {exchange.isPending
            ? 'Saving connection…'
            : ready
              ? 'Continue with Plaid'
              : 'Loading Plaid…'}
        </button>
        <button className="button secondary" disabled={exchange.isPending} onClick={cancel}>
          Cancel
        </button>
      </div>
      {error && (
        <ErrorState
          error={new Error('Plaid could not load. Check your connection and try again.')}
        />
      )}
      {exitError && <ErrorState error={new Error(exitError)} />}
      {exchange.isError && (
        <ErrorState error={exchange.error} retry={() => exchange.mutate(exchange.variables!)} />
      )}
    </div>
  );
}

/** Request a Link token only on a click. Robinhood uses the production preflight check. */
export function ConnectPortfolio({ robinhood = false }: { robinhood?: boolean }) {
  const { user, setPrivatePortfolio, setRobinhoodConnected } = useSession();
  const [complete, setComplete] = useState(false);
  const [wrongInstitution, setWrongInstitution] = useState(false);
  const queryClient = useQueryClient();
  const create = useMutation({
    gcTime: 0,
    mutationFn: async () => {
      const data = await api.linkToken(robinhood);
      if (robinhood && (!Array.isArray(data.institution_ids) || !data.institution_ids.length))
        throw new Error(
          'Aether could not verify Robinhood availability. Check Plaid Investments access.',
        );
      return data;
    },
    onMutate: () => {
      setWrongInstitution(false);
      setComplete(false);
    },
  });
  /** After a successful exchange, discard the Link token and mark holdings and connections stale. */
  function finish(connection: Connection) {
    create.reset();
    setComplete(true);
    if (
      robinhood ||
      (user?.plaid_environment === 'production' &&
        /robinhood/i.test(connection.institution_name ?? ''))
    )
      setRobinhoodConnected(true);
    if (robinhood) setPrivatePortfolio('connected');
    queryClient.invalidateQueries({ queryKey: ['portfolio'] });
    queryClient.invalidateQueries({ queryKey: ['connections'] });
  }
  return (
    <div className="max-w-[min(100%,24rem)]">
      {!robinhood && user?.plaid_environment === 'sandbox' && (
        <div className="mb-2">
          <Badge tone="amber">Plaid sandbox · test accounts only</Badge>
        </div>
      )}
      {!robinhood && create.data && user?.plaid_environment === 'production' && (
        <p className="small muted mb-2">
          Link each account once. Plaid fees may apply. Aether sends equity tickers to Finnhub for
          analysis.
        </p>
      )}
      {create.data ? (
        <PlaidLauncher
          token={create.data.link_token}
          institutionIds={robinhood ? create.data.institution_ids : undefined}
          finished={finish}
          cancel={create.reset}
          mismatch={() => {
            create.reset();
            setWrongInstitution(true);
          }}
        />
      ) : (
        <button
          className="button primary"
          disabled={create.isPending}
          onClick={() => create.mutate()}
        >
          <Link2 size={16} />
          {create.isPending
            ? 'Preparing secure connection…'
            : robinhood
              ? 'Connect Robinhood'
              : 'Connect investment account'}
        </button>
      )}
      {create.isError && <ErrorState error={create.error} />}
      {wrongInstitution && (
        <ErrorState
          error={new Error('Choose Robinhood in Plaid. Aether did not save this connection.')}
        />
      )}
      {complete && (
        <p className="notice" role="status">
          Account connected. Your holdings are refreshing.
        </p>
      )}
    </div>
  );
}
