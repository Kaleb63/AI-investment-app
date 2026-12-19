import { API_BASE_URL, request, setAccessToken } from '../api/client';
import { api } from '../api/services';
import type { User } from '../types/api';

const prefix = '#aether-launch=';
const resumeKey = 'aether.windows.resume';
const validCode = /^[A-Za-z0-9_-]{43}$/;
let resumeCode: string | null = null;

type DesktopSession = Pick<
  User,
  'plaid_environment' | 'plaid_connected' | 'plaid_robinhood_connected'
> & {
  access_token: string;
  resume_code: string;
};

function localApp() {
  return (
    window.location.origin === 'http://127.0.0.1:3000' && API_BASE_URL === 'http://127.0.0.1:8000'
  );
}

/** Keep only the rotating code in this tab. With storage blocked, relaunch after a reload. */
function saveResumeCode(code: string | null) {
  resumeCode = code;
  try {
    if (code) window.sessionStorage.setItem(resumeKey, code);
    else window.sessionStorage.removeItem(resumeKey);
  } catch {
    // An open profile can still sign out using the in-memory code.
  }
}

/** Forget the code immediately. An offline backend cannot block local sign-out. */
export function endWindowsSession() {
  if (!resumeCode || !localApp()) return;
  const code = resumeCode;
  saveResumeCode(null);
  if (!validCode.test(code)) return;
  void request<void>('/auth/windows-session/end', {
    method: 'POST',
    body: { code },
    redirect: 'error',
    keepalive: true,
  }).catch(() => {
    // Revocation is best effort. Never restore or log a discarded code.
  });
}

/** Exchange a one-time launcher or resume code. Never retain an unverified profile. */
async function exchange(code: string): Promise<User | null> {
  if (!validCode.test(code)) return null;
  try {
    const {
      access_token,
      resume_code,
      plaid_environment,
      plaid_connected,
      plaid_robinhood_connected,
    } = await request<DesktopSession>('/auth/windows-session', {
      method: 'POST',
      body: { code },
      redirect: 'error',
    });
    if (
      typeof access_token !== 'string' ||
      !access_token ||
      typeof resume_code !== 'string' ||
      !validCode.test(resume_code) ||
      resume_code === code
    )
      return null;
    saveResumeCode(resume_code);
    setAccessToken(access_token);
    const profile = await api.me();
    if (!profile?.id) throw new Error('Missing Windows profile');
    return { ...profile, plaid_environment, plaid_connected, plaid_robinhood_connected };
  } catch {
    setAccessToken(null);
    endWindowsSession();
    return null;
  }
}

/** Run before the router reads the URL. No promise means an ordinary web visit. */
export function startWindowsSession(): Promise<User | null> | null {
  if (typeof window === 'undefined' || !localApp()) return null;
  const { hash, pathname, search } = window.location;
  const launch = hash.startsWith(prefix);
  if (launch) window.history.replaceState(window.history.state, '', pathname + search);
  try {
    resumeCode = window.sessionStorage.getItem(resumeKey);
  } catch {
    // A fresh desktop launch does not require browser storage.
  }
  if (launch) {
    endWindowsSession();
    return exchange(hash.slice(prefix.length));
  }
  if (!resumeCode) return null;
  const code = resumeCode;
  saveResumeCode(null);
  return exchange(code);
}
