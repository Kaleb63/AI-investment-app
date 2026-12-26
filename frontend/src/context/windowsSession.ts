import { API_BASE_URL, request, setAccessToken } from '../api/client';
import { api } from '../api/services';
import type { User } from '../types/api';

const prefix = '#aether-launch=';
const resumeKey = 'aether.windows.resume';
const validCode = /^[A-Za-z0-9_-]{43}$/;
let resumeCode: string | null = null;
let nativeExpiry = 0;
const nativePath = '/auth/native-session';

type DesktopSession = Pick<
  User,
  'plaid_environment' | 'plaid_connected' | 'plaid_robinhood_connected'
> & {
  access_token: string;
  resume_code: string;
};

function localApp() {
  return (
    API_BASE_URL === 'http://127.0.0.1:8000' &&
    (window.location.origin === 'http://127.0.0.1:3000' || window.location.origin === API_BASE_URL)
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
  if (nativeExpiry) {
    nativeExpiry = 0;
    setAccessToken(null);
    void request<void>(nativePath + '/end', {
      method: 'POST',
      redirect: 'error',
      keepalive: true,
    }).catch(() => {
      // The WebView revokes the session before delivering this request.
    });
    return;
  }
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

/** WebView2 authenticates this one request. Ordinary browsers receive an empty 204. */
async function openNativeWindow(): Promise<User | null> {
  type NativeSession = Omit<DesktopSession, 'resume_code'> & { profile: User; expires_at: number };
  const session = await request<NativeSession | undefined>(nativePath, {
    method: 'POST',
    redirect: 'error',
  });
  if (!session) return null;
  const { access_token, profile, plaid_environment, plaid_connected, plaid_robinhood_connected } =
    session;
  if (
    !profile?.id ||
    typeof access_token !== 'string' ||
    !access_token ||
    !Number.isSafeInteger(session.expires_at) ||
    session.expires_at * 1000 <= Date.now()
  )
    throw new Error('Invalid Windows session');
  nativeExpiry = session.expires_at * 1000;
  setAccessToken(access_token);
  return { ...profile, plaid_environment, plaid_connected, plaid_robinhood_connected };
}

/** Clear idle screens on expiry, including when the machine wakes from sleep. */
export function watchNativeExpiry(expire: () => void) {
  if (!nativeExpiry) return;
  let timer: ReturnType<typeof setTimeout>;
  function check() {
    clearTimeout(timer);
    if (!nativeExpiry) return;
    const remaining = nativeExpiry - Date.now();
    if (remaining <= 0) expire();
    else timer = setTimeout(check, Math.min(remaining, 2_147_483_647));
  }
  check();
  window.addEventListener('focus', check);
  return () => {
    clearTimeout(timer);
    window.removeEventListener('focus', check);
  };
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
  if (import.meta.env.MODE === 'desktop' && window.location.origin === API_BASE_URL)
    return openNativeWindow();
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
