import { expect, test, type Page } from '@playwright/test';
import demo from '../src/data/demo.json' with { type: 'json' };

const { screen } = demo;
const match = screen.matching_stocks[0];
const scan = {
  id: 'scan-1',
  created_at: '2026-01-02T12:00:00Z',
  criteria: screen.criteria,
  stocks_analyzed: 2,
  matches: 1,
  failures: 2,
  duration_seconds: 0.3,
};
const archive = {
  scan_id: scan.id,
  created_at: scan.created_at,
  source: 'ai_screen',
  model_version: 'research-test-v1',
  weights: match.score.weights,
  criteria: scan.criteria,
  summary: { ...screen.summary, total_requested: 4, unavailable: 1, errored: 1 },
  observations: [
    {
      ...match,
      status: 'matched',
      metrics: { ...match.metrics, beta: 0, eps: null },
      failed_criteria: [],
      unevaluated_criteria: [],
      reason: null,
    },
    { ...screen.rejected_stocks[0], status: 'rejected', reason: null },
    {
      ticker: 'PART',
      status: 'insufficient_data',
      metrics: { ...match.metrics, ticker: 'PART', pe_ratio: null },
      score: {
        ...match.score,
        categories: { ...match.score.categories, valuation: null },
        data_coverage: 80,
        overall_score: 82,
        reasons: match.score.reasons.filter((reason) => !reason.includes('P/E')),
      },
      passed_criteria: ['min_score', 'min_profit_margin'],
      failed_criteria: [],
      unevaluated_criteria: [
        { criterion: 'max_pe_ratio', required_value: 30, reason: 'pe_ratio is unavailable' },
      ],
      reason: 'One or more required criteria could not be evaluated',
    },
    {
      ticker: 'ERR',
      status: 'error',
      metrics: null,
      score: null,
      passed_criteria: [],
      failed_criteria: [],
      unevaluated_criteria: [],
      reason: 'Stock scan timed out',
    },
  ],
};

/** Only serve archived data. A fresh market lookup or another scan ID fails the test. */
async function openHistory(page: Page, snapshot = archive) {
  const requests = {
    details: 0,
    fail: false,
    failRefresh: false,
    evaluations: 0,
    unexpected: [] as string[],
  };
  await page.route('**/*', async (route) => {
    const request = route.request();
    const { origin, pathname } = new URL(request.url());
    if (origin === 'http://127.0.0.1:3000') return route.continue();
    if (origin === 'http://127.0.0.1:8000') {
      if (pathname === '/auth/windows-session')
        return route.fulfill({ json: { access_token: 'test', resume_code: 'b'.repeat(43) } });
      if (pathname === '/') return route.fulfill({ json: { message: 'Ready' } });
      expect(request.headers().authorization).toBe('Bearer test');
      if (pathname === '/scan_history/scan-1/outcomes') {
        if (request.method() === 'POST') {
          requests.evaluations++;
          if (requests.failRefresh) return route.fulfill({ status: 503, json: {} });
        }
        const dates = {
          entry_date: '2026-01-05',
          exit_date: '2026-02-04',
          data_source: 'Mock',
          evaluation_version: 'v1',
        };
        return route.fulfill({
          json: [
            { ...dates, ticker: 'MSFT', status: 'pending' },
            {
              ...dates,
              ticker: 'AAPL',
              status: 'completed',
              direction: 'flat',
              stock_return: 0,
              benchmark_return: 2,
              excess_return: -2,
              entry_price: 100,
              exit_price: 100,
              benchmark_entry_price: 500,
              benchmark_exit_price: 510,
            },
          ],
        });
      }
      expect(request.method()).toBe('GET');
      if (pathname === '/auth/me') return route.fulfill({ json: { id: 'profile' } });
      if (pathname === '/scan_history')
        return route.fulfill({
          json: [
            {
              ...scan,
              has_snapshot: true,
              matches: snapshot.summary.matched,
              stocks_analyzed: snapshot.summary.successfully_analyzed,
              failures: snapshot.summary.unavailable + snapshot.summary.errored,
            },
            { ...scan, id: 'legacy', created_at: '2026-01-01T12:00:00Z' },
          ],
        });
      if (pathname === '/scan_history/scan-1') {
        requests.details++;
        if (requests.fail)
          return route.fulfill({ status: 503, json: { error: { message: 'Archive offline' } } });
        return route.fulfill({ json: snapshot });
      }
    }
    requests.unexpected.push(request.url());
    return route.abort();
  });
  await page.goto('/history#aether-launch=' + 'a'.repeat(43));
  await expect(page.getByRole('button', { name: 'View snapshot' })).toHaveCount(1);
  return requests;
}

test('profile history opens saved evidence on demand and keeps legacy summaries usable', async ({
  page,
}, info) => {
  const requests = await openHistory(page);
  await expect(page.getByText('Summary only')).toBeVisible();
  await expect(page.getByRole('link', { name: 'Reuse' })).toHaveCount(2);
  expect(requests.details).toBe(0);
  const view = page.getByRole('button', { name: 'View snapshot' });
  await view.click();
  const dialog = page.getByRole('dialog', { name: 'Scan snapshot' });
  await expect(dialog).toContainText(archive.model_version);
  await expect(dialog).toContainText(/Growth\s*25%/);
  const rows = dialog.locator('summary');
  await expect(rows).toHaveCount(4);
  await dialog.screenshot({ path: info.outputPath('snapshot.png') });
  await rows.filter({ hasText: 'AAPL' }).click();
  const metrics = dialog.locator('.metric');
  await expect(metrics.filter({ hasText: 'Beta' })).toContainText('0');
  await expect(metrics.filter({ hasText: 'Earnings per share' })).toContainText('N/A');
  expect(await dialog.evaluate((el) => el.scrollWidth <= el.clientWidth)).toBe(true);

  const filter = dialog.getByRole('combobox', { name: 'Result', exact: true });
  await filter.selectOption({ label: 'Rejected' });
  await expect(rows).toHaveCount(1);
  await rows.filter({ hasText: 'MSFT' }).click();
  await expect(dialog).toContainText(/Maximum P\/E.*32×.*≤ 30×/);
  await filter.selectOption({ label: 'All results' });
  const search = dialog.getByLabel('Find ticker');
  await search.fill('part');
  await expect(rows).toHaveCount(1);
  await expect(rows).toContainText('Insufficient data');
  await expect(rows).toContainText(/Coverage\s*80%/);
  await search.fill('ERR');
  await expect(rows).toContainText(/Score\s*N\/A/);
  await rows.click();
  await expect(dialog.getByText('Stock scan timed out')).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(dialog).toBeHidden();
  await expect(view).toBeFocused();
  expect(requests.unexpected).toEqual([]);
});

test('outcomes follow the ticker and saved evidence survives refresh failures', async ({
  page,
}) => {
  const requests = await openHistory(page);
  await page.getByRole('button', { name: 'View snapshot' }).click();
  const dialog = page.getByRole('dialog');
  const row = dialog.locator('summary').filter({ hasText: 'AAPL' });
  await expect(row).toContainText('Flat 0%');
  await expect(row).toContainText('Excess -2 pp');
  await expect(dialog.locator('summary').filter({ hasText: 'MSFT' })).toContainText('Pending');
  await row.click();
  await expect(dialog).toContainText('SPY $500.00 → $510.00');
  requests.failRefresh = true;
  await dialog.getByRole('button', { name: 'Refresh outcomes' }).click();
  await expect(dialog.getByRole('alert')).toContainText('Showing saved outcomes');
  await expect(row).toContainText('Flat 0%');
  expect(requests.evaluations).toBe(2);
});

test('snapshot errors can be retried without rerunning the screen', async ({ page }) => {
  const requests = await openHistory(page);
  requests.fail = true;
  await page.getByRole('button', { name: 'View snapshot' }).click();
  const dialog = page.getByRole('dialog', { name: 'Scan snapshot' });
  await expect(dialog.getByRole('alert')).toContainText('Archive offline');
  requests.fail = false;
  await dialog.getByRole('button', { name: 'Try again' }).click();
  await expect(dialog).toContainText(archive.model_version);
  await dialog.getByRole('button', { name: 'Close snapshot' }).click();
  await expect(dialog).toBeHidden();
  expect(requests.unexpected).toEqual([]);
});

test('search covers the entire scan before all rows are rendered', async ({ page }) => {
  const observations = Array.from({ length: 101 }, (_, index) => ({
    ...archive.observations[0],
    ticker: `STOCK${index}`,
    metrics: { ...match.metrics, ticker: `STOCK${index}` },
  }));
  const requests = await openHistory(page, {
    ...archive,
    observations,
    summary: {
      ...screen.summary,
      total_requested: 101,
      successfully_analyzed: 101,
      matched: 101,
      rejected: 0,
      unavailable: 0,
      errored: 0,
    },
  });
  await page.getByRole('button', { name: 'View snapshot' }).click();
  const dialog = page.getByRole('dialog', { name: 'Scan snapshot' });
  const rows = dialog.locator('summary');
  await expect(rows).toHaveCount(50);
  const search = dialog.getByRole('searchbox', { name: 'Find ticker' });
  await search.fill('stock100');
  await expect(rows).toHaveCount(1);
  await expect(rows).toContainText('STOCK100');
  await search.clear();
  await dialog.getByRole('button', { name: 'Show more results' }).click();
  await expect(rows).toHaveCount(100);
  expect(requests.unexpected).toEqual([]);
});
