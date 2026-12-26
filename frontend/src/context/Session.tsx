import { createContext, useContext, useEffect, useState, type ReactNode } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { setAccessToken } from '../api/client';
import type { Analysis, User } from '../types/api';
import { endWindowsSession, startWindowsSession, watchNativeExpiry } from './windowsSession';

// Open the session once, before BrowserRouter or StrictMode's repeated setup.
let windowsStartup = startWindowsSession();

type PrivatePortfolio = 'snapshot' | 'connected';
interface Session {
  desktopGuest: boolean;
  demo: boolean;
  profileUnavailable: boolean;
  setDemo: (value: boolean) => void;
  user: User | null;
  closeProfile: () => void;
  portfolioSource: 'demo' | PrivatePortfolio | null;
  setPrivatePortfolio: (source: PrivatePortfolio) => void;
  setRobinhoodConnected: (connected: boolean) => void;
  recent: Analysis[];
  remember: (value: Analysis) => void;
}
const Context = createContext<Session | null>(null);

/**
 * Ordinary browser visits start in demo mode. Wait for the desktop profile
 * before mounting any pages so private and demo queries never race each other.
 */
export function SessionProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const [demo, updateDemo] = useState(true);
  const [profile, setProfile] = useState<User | 'opening' | 'failed' | null>(
    windowsStartup ? 'opening' : null,
  );
  const user = typeof profile === 'string' ? null : profile;
  const desktopGuest = import.meta.env.MODE === 'desktop' && !user;
  // Remain local unless the launcher confirms a saved production connection.
  const [privatePortfolio, setPrivatePortfolio] = useState<PrivatePortfolio>('snapshot');
  const [recent, setRecent] = useState<Analysis[]>([]);
  useEffect(() => {
    if (!windowsStartup) return;
    let mounted = true;
    void windowsStartup
      .then((opened) => {
        if (!mounted) return;
        windowsStartup = null;
        if (opened) {
          if (opened.plaid_environment === 'production' && opened.plaid_connected === true)
            setPrivatePortfolio('connected');
          updateDemo(false);
        }
        setProfile(opened ?? (import.meta.env.MODE === 'desktop' ? null : 'failed'));
      })
      .catch(() => {
        if (!mounted) return;
        windowsStartup = null;
        setProfile('failed');
      });
    return () => {
      mounted = false;
    };
  }, []);
  /** Switching modes clears cached queries and recent analyses but keeps the profile open. */
  function setDemo(value: boolean) {
    if (!value && desktopGuest) {
      setProfile('failed');
      return;
    }
    queryClient.cancelQueries();
    queryClient.clear();
    setRecent([]);
    updateDemo(value);
  }
  /** Keep the setup shortcut in sync when switching back to a local snapshot. */
  function setRobinhoodConnected(connected: boolean) {
    setProfile((current) =>
      current && typeof current !== 'string' && current.id === user?.id
        ? { ...current, plaid_robinhood_connected: connected }
        : current,
    );
  }
  /** Revoke the tab's session and discard private state without deleting saved data. */
  function closeProfile() {
    setAccessToken(null);
    endWindowsSession();
    setProfile(null);
    setPrivatePortfolio('snapshot');
    setDemo(true);
  }
  useEffect(() => {
    if (!user) return;
    const handler = () => {
      closeProfile();
      setProfile('failed');
    };
    window.addEventListener('session-expired', handler);
    const stopWatching = watchNativeExpiry(handler);
    return () => {
      stopWatching?.();
      window.removeEventListener('session-expired', handler);
    };
  }, [queryClient, user]);
  /** Keep the latest analysis for each of the 12 most recent tickers, newest first. */
  function remember(value: Analysis) {
    setRecent((previous) =>
      [value, ...previous.filter((item) => item.ticker !== value.ticker)].slice(0, 12),
    );
  }
  if (profile === 'opening') {
    return (
      <div className="loading-state" role="status">
        Opening your Windows profile…
      </div>
    );
  }
  return (
    <Context.Provider
      value={{
        desktopGuest,
        demo,
        setDemo,
        user,
        closeProfile,
        portfolioSource: demo ? 'demo' : user ? privatePortfolio : null,
        setPrivatePortfolio,
        setRobinhoodConnected,
        recent,
        remember,
        profileUnavailable: profile === 'failed',
      }}
    >
      {children}
    </Context.Provider>
  );
}

/** Return the current session and its actions. Calling outside SessionProvider throws. */
export function useSession() {
  const value = useContext(Context);
  if (!value) throw new Error('Session provider is missing.');
  return value;
}
