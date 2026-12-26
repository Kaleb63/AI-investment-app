import { expect, test } from '@playwright/test';
import demo from '../src/data/demo.json' with { type: 'json' };

test.use({ reducedMotion: 'reduce', timezoneId: 'America/New_York' });

test('demo price chart switches symbols and time ranges locally', async ({ page }) => {
  const calls: string[] = [];
  await page.route('http://127.0.0.1:8000/**', (route) => {
    calls.push(new URL(route.request().url()).pathname);
    return route.fulfill({ json: { message: 'Ready' } });
  });
  await page.goto('/stocks/AAPL');
  const chart = page.getByRole('region', { name: 'AAPL price history' });
  await expect(chart).toContainText('Simulated weekly closes');
  await expect(chart.getByText('$200.00', { exact: true })).toBeVisible();
  await expect(chart).toContainText('53 closes');
  await chart.getByRole('button', { name: '1M' }).press('Enter');
  await expect(chart).toContainText('5 closes');
  await expect(chart).toContainText('Dec 10, 2025');
  await expect(chart).toContainText('Jan 7, 2026');
  await expect(chart.locator('.recharts-area-curve')).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  const search = page.getByLabel('Search by ticker').last();
  await search.fill('msft');
  await search.press('Enter');
  const microsoft = page.getByRole('region', { name: 'MSFT price history' });
  await expect(microsoft.getByText('$420.00', { exact: true })).toBeVisible();
  await expect(microsoft).toContainText('53 closes');
  await expect(chart).toHaveCount(0);
  expect(calls.filter((path) => path !== '/')).toEqual([]);
});

test('live history stays on demand, retries separately and reuses the daily series', async ({
  page,
}) => {
  let histories = 0;
  await page.route('http://127.0.0.1:8000/**', (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path === '/') return route.fulfill({ json: { message: 'Ready' } });
    if (path === '/analysis/AAPL') return route.fulfill({ json: demo.screen.matching_stocks[0] });
    if (path === '/stock/AAPL')
      return route.fulfill({ json: { ticker: 'AAPL', price: 107, quote: {} } });
    if (path !== '/historical/AAPL') return route.abort();
    histories++;
    if (histories === 1) {
      return route.fulfill({ status: 502, json: { error: { message: 'Price data unavailable' } } });
    }
    return route.fulfill({
      json: {
        ticker: 'AAPL',
        start_date: '2024-04-03',
        end_date: '2025-04-08',
        latest_close: 105,
        observations: 3,
        prices: [
          { date: '2025-03-03', close: 100 },
          { date: '2025-04-04', close: 110 },
          { date: '2025-04-07', close: 105 },
        ],
        annualized_volatility: null,
        returns: {},
        moving_averages: {},
      },
    });
  });
  await page.goto('/stocks/AAPL');
  await page.getByRole('button', { name: 'Demo mode' }).click();
  const load = page.getByRole('button', { name: /Load historical statistics/ });
  await expect(load).toBeVisible();
  expect(histories).toBe(0);
  await expect(page.getByText(/Simulated weekly/)).toHaveCount(0);
  await load.click();
  await expect(page.getByRole('alert')).toContainText('Price data unavailable');
  await expect(page.getByRole('heading', { name: 'Investment score' })).toBeVisible();
  await page.getByRole('button', { name: 'Try again' }).click();
  const chart = page.getByRole('region', { name: 'AAPL price history' });
  await expect(chart.getByText('$105.00', { exact: true })).toBeVisible();
  await expect(chart).toContainText('+5%');
  // The April 4 close is 32 days into a 35-day span, not halfway across.
  const plot = chart.locator('.recharts-area-curve');
  const box = await plot.boundingBox();
  await page.mouse.move(box!.x + box!.width * (32 / 35), box!.y + box!.height / 2);
  await expect(chart.locator('.recharts-tooltip-wrapper')).toContainText('Apr 4, 2025');
  await expect(chart.locator('.recharts-tooltip-wrapper')).toContainText('$110.00');
  await chart.getByRole('button', { name: '1M' }).click();
  await expect(chart).toContainText('2 closes');
  await expect(chart).toContainText('-4.55%');
  await expect(chart).toContainText('Apr 7, 2025');
  await expect(page.getByText(/3 observations/)).toContainText('Mar 3, 2025 – Apr 7, 2025');
  expect(histories).toBe(2);
});
