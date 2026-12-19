import { expect, test } from '@playwright/test';

// Mock every API request. No real profile, financial data or broker is used.
test('Windows holdings, review, reload and manual trade handoff', async ({ page }, info) => {
  const unexpected: string[] = [];
  let saved = false;
  let launches = 0;
  const data = {
    as_of: '2025-01-10',
    holdings: [{ ticker: 'AAPL', shares: '2.5', price: null, value: null }],
    total_value: null,
    source: 'activity',
  };
  await page.route('**/*', async (route) => {
    const req = route.request();
    const url = new URL(req.url());
    if (url.origin === 'http://127.0.0.1:3000') return route.continue();
    if (url.origin !== 'http://127.0.0.1:8000') {
      unexpected.push(url.origin);
      return route.abort();
    }
    const path = url.pathname;
    const json = (value: unknown) => route.fulfill({ json: value });
    if (path === '/auth/windows-session') {
      expect(req.postDataJSON().code).toEqual((launches ? 'b' : 'a').repeat(43));
      launches++;
      return json({ access_token: 'test', resume_code: (launches === 1 ? 'b' : 'c').repeat(43) });
    }
    if (path === '/') return json({ message: 'Ready' });
    expect(req.headers().authorization).toBe('Bearer test');
    if (path === '/auth/me') return json({ id: 'test', email: 'test@windows.aether.invalid' });
    if (path === '/personal/holdings/preview') {
      expect(req.postDataJSON().csv).toContain('AAPL');
      return json(data);
    }
    if (path === '/personal/holdings') {
      if (req.method() === 'POST') {
        expect(req.postDataJSON().confirm_activity).toBe(true);
        saved = true;
      }
      return saved ? json(data) : route.fulfill({ status: 204 });
    }
    unexpected.push(path);
    return route.abort();
  });
  await page.goto('/portfolio#aether-launch=' + 'a'.repeat(43));
  await expect(page.getByText('Import Robinhood holdings')).toBeVisible();
  expect(new URL(page.url()).hash).toBe('');
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth),
  ).toBeTruthy();
  await page.screenshot({ path: info.outputPath('import.png'), fullPage: true });
  await page.getByLabel('CSV file').setInputFiles({
    name: 'activity.csv',
    mimeType: 'text/csv',
    buffer: Buffer.from(
      'Activity Date,Instrument,Description,Trans Code,Quantity\n1/1/2025,AAPL,Apple,Buy,2.5',
    ),
  });
  await page.getByLabel('As of').fill(data.as_of);
  await page.getByRole('button', { name: 'Preview holdings' }).click();
  const save = page.getByRole('button', { name: 'Save snapshot' });
  await expect(save).toBeDisabled();
  expect(saved).toBe(false);
  await page.getByRole('checkbox').check();
  await save.click();
  await expect(page.getByRole('table', { name: 'Saved positions' })).toBeVisible();
  await page.reload();
  await expect(page.getByText('Unavailable', { exact: true })).toBeVisible();
  expect(launches).toBe(2);
  await page.getByRole('button', { name: 'Draft for AAPL' }).click();
  await page.getByRole('combobox', { name: 'Action' }).selectOption('Sell');
  await page.getByRole('textbox', { name: 'Shares', exact: true }).fill('0.25');
  await page.getByRole('button', { name: 'Review draft' }).click();
  await expect(page.getByText('Sell 0.25 AAPL shares')).toBeVisible();
  await expect(page.getByRole('link', { name: 'Open AAPL on Robinhood' })).toHaveAttribute(
    'href',
    'https://robinhood.com/us/en/stocks/AAPL/',
  );
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth),
  ).toBeTruthy();
  await page.screenshot({ path: info.outputPath('draft.png'), fullPage: true });
  expect(unexpected).toEqual([]);
});
