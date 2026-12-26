import { expect, test, type Page, type Route } from '@playwright/test';
import type { OutcomeStats, ResearchPerformance } from '../src/api/research';

test.use({ reducedMotion: 'reduce' });

const empty: OutcomeStats = {
  completed: 0,
  pending: 0,
  retry: 0,
  unavailable: 0,
  overlapping: 0,
  avg_return: null,
  avg_benchmark: null,
  avg_excess: null,
  win_rate: null,
};
const matched = {
  ...empty,
  completed: 1,
  avg_return: 10,
  avg_benchmark: 3,
  avg_excess: 7,
  win_rate: 100,
};
const rejected = {
  ...empty,
  completed: 1,
  avg_return: 0,
  avg_benchmark: 3,
  avg_excess: -3,
  win_rate: 0,
};
const profile: ResearchPerformance = {
  total: 5,
  insufficient_data: 1,
  errors: 1,
  overall: {
    ...matched,
    completed: 2,
    pending: 1,
    overlapping: 2,
    avg_return: 5,
    avg_excess: 2,
    win_rate: 50,
  },
  by_score: [
    { ...empty, band: '90–100', pending: 1 },
    { ...matched, band: '80–89' },
    { ...rejected, band: '70–79' },
    { ...empty, band: '60–69' },
    { ...empty, band: 'Below 60' },
  ],
  by_decision: [
    { ...matched, decision: 'matched', pending: 1 },
    { ...rejected, decision: 'rejected' },
  ],
  by_model: [
    { ...matched, pending: 1, model_version: 'test-v1', weights: { growth: 25, valuation: 75 } },
    { ...rejected, model_version: 'test-v1', weights: { growth: 50, valuation: 50 } },
  ],
};

/** Reject every non-fixture request, including attempts to evaluate a saved screen. */
async function mockServer(
  page: Page,
  serve?: (route: Route, decision: string | null) => Promise<void>,
) {
  const unexpected: string[] = [];
  await page.route('**/*', async (route) => {
    const request = route.request();
    const { origin, pathname, searchParams } = new URL(request.url());
    if (origin === 'http://127.0.0.1:3000') return route.fallback();
    if (origin === 'http://127.0.0.1:8000') {
      if (pathname === '/') return route.fulfill({ json: { message: 'Ready' } });
      if (serve && pathname === '/auth/windows-session')
        return route.fulfill({ json: { access_token: 'test', resume_code: 'b'.repeat(43) } });
      if (
        serve &&
        request.method() === 'GET' &&
        request.headers().authorization === 'Bearer test'
      ) {
        if (pathname === '/auth/me') return route.fulfill({ json: { id: 'profile' } });
        if (pathname === '/research/performance') return serve(route, searchParams.get('decision'));
      }
    }
    unexpected.push(request.method() + ' ' + pathname);
    return route.abort();
  });
  await page.goto(serve ? '/research#aether-launch=' + 'a'.repeat(43) : '/research');
  return unexpected;
}

test('demo filters stay local and guest mode clears the sample', async ({ page }, info) => {
  const unexpected = await mockServer(page);
  await expect(page.getByText('Simulated outcomes')).toBeVisible();
  await expect(page.locator('.performance-chart svg').first()).toBeVisible();
  await expect(page.getByText('100 of 100')).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await page.screenshot({ path: info.outputPath('performance.png'), fullPage: true });
  const filter = page.getByRole('button', { name: 'Rejected', exact: true });
  await filter.focus();
  await page.keyboard.press('Enter');
  await expect(filter).toHaveAttribute('aria-pressed', 'true');
  await expect(page.getByRole('rowheader', { name: 'Matched' })).toHaveCount(0);
  await expect(page.getByText('50 of 50')).toBeVisible();
  await page.getByRole('button', { name: 'Demo mode' }).click();
  await expect(page.getByText(/Double-click Aether Desktop/)).toBeVisible();
  await expect(page.getByText('Simulated outcomes')).toHaveCount(0);
  await expect(page.getByRole('table')).toHaveCount(0);
  expect(unexpected).toEqual([]);
});

test('saved outcomes show real zeros, missing values, overlap and distinct weights', async ({
  page,
}) => {
  let release!: () => void;
  const held = new Promise<void>((resolve) => {
    release = resolve;
  });
  const unexpected = await mockServer(page, async (route, decision) => {
    if (decision === 'matched') await held;
    if (decision === 'rejected') {
      return route.fulfill({
        json: {
          ...profile,
          overall: rejected,
          by_decision: [profile.by_decision[1]],
          by_model: [profile.by_model[1]],
          by_score: [{ ...rejected, band: '70–79' }],
        },
      });
    }
    return route.fulfill({ json: profile });
  });
  await expect(page.getByText('2 of 2')).toBeVisible();
  await expect(page.getByRole('row', { name: /80–89/ })).toContainText('+7 pp');
  await expect(page.getByRole('row', { name: /90–100/ })).toContainText('N/A');
  await expect(page.getByRole('rowheader', { name: /test-v1/ })).toHaveCount(2);
  await expect(page.getByText(/Growth 25%/)).toBeVisible();
  await expect(page.getByText(/Growth 50%/)).toBeVisible();
  await page.getByRole('button', { name: 'Matched', exact: true }).click();
  await expect(page.getByText('Reading saved outcomes.')).toBeVisible();
  await page.getByRole('button', { name: 'Rejected', exact: true }).click();
  await expect(page.getByText('0 of 1')).toBeVisible();
  release();
  await expect(page.locator('.stat-grid strong')).toHaveText(['0%', '3%', '-3 pp', '0%']);
  await expect(page.getByText(/Across all 5 saved observations/)).toBeVisible();
  await expect(page.getByText(/Growth 25%/)).toHaveCount(0);
  await page.getByRole('button', { name: 'Live research', exact: true }).click();
  await expect(page.getByText('Simulated outcomes')).toBeVisible();
  await expect(page.getByRole('rowheader', { name: /test-v1/ })).toHaveCount(0);
  expect(unexpected).toEqual([]);
});

test('retry and reload distinguish an empty archive from unmet evaluation dates', async ({
  page,
}) => {
  let state = 'error';
  const unexpected = await mockServer(page, async (route) => {
    if (state === 'error')
      return route.fulfill({ status: 503, json: { error: { message: 'Archive offline' } } });
    const none = {
      total: 0,
      insufficient_data: 0,
      errors: 0,
      overall: empty,
      by_score: [],
      by_decision: [],
      by_model: [],
    };
    return route.fulfill({
      json:
        state === 'empty'
          ? none
          : {
              ...none,
              total: 6,
              overall: { ...empty, pending: 3, retry: 2, unavailable: 1 },
            },
    });
  });
  await expect(page.getByRole('alert')).toContainText('Archive offline');
  state = 'empty';
  await page.getByRole('button', { name: 'Try again' }).click();
  await expect(page.getByText('No saved observations yet')).toBeVisible();
  state = 'pending';
  await page.getByRole('button', { name: 'Reload summary' }).click();
  await expect(page.getByText('No completed outcomes')).toBeVisible();
  await expect(page.locator('.performance-coverage dd')).toHaveText(['0', '3', '2', '1']);
  await expect(page.locator('.stat-grid strong')).toHaveText(['N/A', 'N/A', 'N/A', 'N/A']);
  await expect(page.locator('.performance-chart')).toHaveCount(0);
  expect(unexpected).toEqual([]);
});
