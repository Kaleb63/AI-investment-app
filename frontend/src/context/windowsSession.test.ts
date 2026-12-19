import { afterEach, expect, it, vi } from 'vitest';

const origin = 'http://127.0.0.1:3000';
const api = 'http://127.0.0.1:8000';
const launch = 'a'.repeat(43);
const resume = 'b'.repeat(43);
const rotated = 'c'.repeat(43);
const profile = { id: 'desktop', email: 'test@example.invalid' };

/** A fresh page with a tab-scoped storage map and no real network requests. */
function page(hash = '#aether-launch=' + launch, pageOrigin = origin) {
  const values = new Map<string, string>();
  const location = { origin: pageOrigin, hash, pathname: '/portfolio', search: '?test=1' };
  const replaceState = vi.fn(() => {
    location.hash = '';
  });
  vi.stubGlobal('window', {
    location,
    history: { state: null, replaceState },
    sessionStorage: {
      getItem: (key: string) => values.get(key) ?? null,
      setItem: (key: string, value: string) => values.set(key, value),
      removeItem: (key: string) => values.delete(key),
    },
  });
  const fetch = vi.fn();
  vi.stubGlobal('fetch', fetch);
  vi.stubEnv('VITE_API_BASE_URL', api);
  return { fetch, replaceState, values };
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
  vi.resetModules();
});

it('clears the launch fragment before exchange, rotates on reload and revokes on sign-out', async () => {
  const { fetch, replaceState, values } = page();
  fetch
    .mockResolvedValueOnce(Response.json({ access_token: 'first', resume_code: resume }))
    .mockResolvedValueOnce(Response.json(profile))
    .mockResolvedValueOnce(Response.json({ access_token: 'second', resume_code: rotated }))
    .mockResolvedValueOnce(Response.json(profile))
    .mockResolvedValueOnce(new Response(null, { status: 204 }));
  const first = await import('./windowsSession');
  const opening = first.startWindowsSession();
  expect(replaceState).toHaveBeenCalledWith(null, '', '/portfolio?test=1');
  expect(replaceState.mock.invocationCallOrder[0]).toBeLessThan(fetch.mock.invocationCallOrder[0]);
  expect(first.startWindowsSession()).toBeNull();
  expect(await opening).toEqual(profile);
  expect(fetch.mock.calls[0][0]).toBe(api + '/auth/windows-session');
  expect(fetch.mock.calls[0][1]).toMatchObject({
    method: 'POST',
    body: JSON.stringify({ code: launch }),
    redirect: 'error',
  });
  expect(fetch.mock.calls[1][0]).toBe(api + '/auth/me');
  expect(fetch.mock.calls[1][1].headers.Authorization).toBe('Bearer first');
  expect([...values.values()]).toEqual([resume]);

  vi.resetModules();
  const refreshed = await import('./windowsSession');
  expect(await refreshed.startWindowsSession()).toEqual(profile);
  expect(fetch.mock.calls[2][1].body).toBe(JSON.stringify({ code: resume }));
  expect(fetch.mock.calls[2][1].headers.Authorization).toBeUndefined();
  expect(fetch.mock.calls[3][1].headers.Authorization).toBe('Bearer second');
  expect([...values.values()]).toEqual([rotated]);
  refreshed.endWindowsSession();
  expect(values.size).toBe(0);
  expect(fetch.mock.calls[4][0]).toBe(api + '/auth/windows-session/end');
  expect(fetch.mock.calls[4][1].body).toBe(JSON.stringify({ code: rotated }));
  expect(refreshed.startWindowsSession()).toBeNull();
  expect(fetch).toHaveBeenCalledTimes(5);
});

it('keeps only connection flags alongside the verified profile', async () => {
  const { fetch, values } = page();
  const flags = {
    plaid_connected: true,
    plaid_environment: 'production',
    plaid_robinhood_connected: true,
  };
  fetch
    .mockResolvedValueOnce(
      Response.json({ ...flags, access_token: 'private', resume_code: resume }),
    )
    .mockResolvedValueOnce(Response.json(profile));
  const { startWindowsSession } = await import('./windowsSession');
  expect(await startWindowsSession()).toStrictEqual({ ...profile, ...flags });
  expect([...values.values()]).toEqual([resume]);
});

it.each([
  ['#about', origin, api],
  ['#aether-launch=' + launch, 'http://localhost:3000', api],
  ['#aether-launch=' + launch, origin, 'https://example.invalid'],
])('skips exchange outside a local desktop launch', async (hash, pageOrigin, apiOrigin) => {
  const { fetch, replaceState } = page(hash, pageOrigin);
  vi.stubEnv('VITE_API_BASE_URL', apiOrigin);
  const { startWindowsSession } = await import('./windowsSession');
  expect(startWindowsSession()).toBeNull();
  expect(replaceState).not.toHaveBeenCalled();
  expect(fetch).not.toHaveBeenCalled();
});

it('removes an invalid launch fragment without sending it', async () => {
  const { fetch, replaceState } = page('#aether-launch=' + launch + '&extra=1');
  const { startWindowsSession } = await import('./windowsSession');
  expect(await startWindowsSession()).toBeNull();
  expect(replaceState).toHaveBeenCalledOnce();
  expect(fetch).not.toHaveBeenCalled();
});

it('discards a rotated code and bearer token when profile verification fails', async () => {
  const { fetch, values } = page();
  fetch
    .mockResolvedValueOnce(Response.json({ access_token: 'unverified', resume_code: resume }))
    .mockResolvedValueOnce(Response.json({}, { status: 503 }))
    .mockRejectedValueOnce(new Error('offline'))
    .mockResolvedValueOnce(Response.json({ message: 'ok' }));
  const { startWindowsSession } = await import('./windowsSession');
  expect(await startWindowsSession()).toBeNull();
  expect(values.size).toBe(0);
  expect(fetch.mock.calls[2][0]).toBe(api + '/auth/windows-session/end');
  const { request } = await import('../api/client');
  await request('/');
  expect(fetch.mock.calls[3][1].headers.Authorization).toBeUndefined();
});
