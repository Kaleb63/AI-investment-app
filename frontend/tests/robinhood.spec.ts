import { expect, test } from '@playwright/test';
import demo from '../src/data/demo.json' with { type: 'json' };

// Stub both provider boundaries. No real account, Plaid script or API is used.
test('Robinhood checks coverage, accepts only Robinhood, refreshes and disconnects', async ({
  page,
}, info) => {
  let linked = false;
  let checks = 0;
  let exchanges = 0;
  let reads = 0;
  let launches = 0;
  const unexpected: string[] = [];
  const connection = {
    id: 'link-id',
    institution_id: 'ins_test',
    institution_name: 'Robinhood',
    connection_status: 'active',
  };
  await page.route('**/*', async (route) => {
    const req = route.request();
    const url = new URL(req.url());
    if (url.origin === 'http://127.0.0.1:3000') return route.continue();
    if (url.origin === 'https://cdn.plaid.com')
      return route.fulfill({
        contentType: 'application/javascript',
        body: `window.Plaid = { create(options) {
          setTimeout(() => options.onLoad?.(), 0);
          return { open() {
            options.onSuccess('public-example', {institution: {
              institution_id: options.token === 'link-2' ? 'other' : 'ins_test', name: 'Robinhood'
            }});
          }, exit() {}, destroy() {}, submit() {} };
        } };`,
      });
    if (url.origin !== 'http://127.0.0.1:8000') {
      unexpected.push(url.origin);
      return route.abort();
    }
    const path = url.pathname;
    const json = (body: unknown) => route.fulfill({ json: body });
    if (path === '/auth/windows-session') {
      launches++;
      return json({
        access_token: 'test',
        resume_code: String.fromCharCode(97 + launches).repeat(43),
        plaid_environment: 'production',
        plaid_connected: linked,
        plaid_robinhood_connected: linked,
      });
    }
    if (path === '/') return json({ message: 'Ready' });
    expect(req.headers().authorization).toBe('Bearer test');
    if (path === '/auth/me') return json({ id: 'test', email: 'test@windows.aether.invalid' });
    if (path === '/personal/holdings') return route.fulfill({ status: 204 });
    if (path === '/create_link_token') {
      expect(req.method()).toBe('POST');
      expect(url.searchParams.get('robinhood')).toBe('true');
      checks++;
      if (checks === 1)
        return route.fulfill({
          status: 503,
          json: { error: { message: 'Plaid did not list Robinhood for US Investments.' } },
        });
      return json({ link_token: 'link-' + checks, institution_ids: ['ins_test'] });
    }
    if (path === '/exchange_public_token') {
      expect(req.postDataJSON()).toEqual({
        public_token: 'public-example',
        institution_id: 'ins_test',
        institution_name: 'Robinhood',
      });
      exchanges++;
      linked = true;
      return json(connection);
    }
    if (path === '/portfolio_analysis') {
      expect(url.searchParams.get('include_ai')).toBe('false');
      expect(linked).toBe(true);
      reads++;
      return json({
        ...demo.portfolio,
        simulated: false,
        failed_connections: reads === 1 ? 1 : 0,
        holdings: [{ ...demo.portfolio.holdings[0], shares: 0.000123456 }],
      });
    }
    if (path === '/plaid/connections') return json(linked ? [connection] : []);
    if (path === '/plaid/connections/link-id' && req.method() === 'DELETE') {
      expect(url.searchParams.get('revoke')).toBe('true');
      linked = false;
      return route.fulfill({ status: 204 });
    }
    unexpected.push(path);
    return route.abort();
  });
  await page.goto('/portfolio#aether-launch=' + 'a'.repeat(43));
  const connect = page.getByRole('button', { name: 'Connect Robinhood' });
  const proceed = page.getByRole('button', { name: 'Continue with Plaid' });
  await expect(connect).toBeVisible();
  await page.screenshot({ path: info.outputPath('setup.png') });
  expect(checks).toBe(0);
  await connect.click();
  await expect(page.getByText('Plaid did not list Robinhood for US Investments.')).toBeVisible();
  await connect.click();
  await proceed.click();
  await expect(page.getByText(/Choose Robinhood in Plaid/)).toBeVisible();
  expect(exchanges).toBe(0);
  await connect.click();
  await proceed.click();
  await expect(page.getByText('Partial portfolio value')).toBeVisible();
  await expect(page.getByText('0.000123456')).toBeVisible();
  expect(exchanges).toBe(1);
  await page.getByRole('button', { name: 'Refresh holdings' }).click();
  await expect(page.getByText('Portfolio value', { exact: true })).toBeVisible();
  await expect(page.getByText(/Last checked with Plaid/)).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await page.screenshot({ path: info.outputPath('linked.png') });
  const before = reads;
  await page.reload();
  await expect(page.getByRole('button', { name: 'Refresh holdings' })).toBeVisible();
  expect(reads).toBeGreaterThan(before);
  await page.goto('/settings');
  page.once('dialog', (dialog) => dialog.accept());
  await page.getByRole('button', { name: 'Disconnect from Plaid' }).click();
  await expect(page.getByText('Local snapshot', { exact: true })).toBeVisible();
  expect(linked).toBe(false);
  expect(unexpected).toEqual([]);
});
