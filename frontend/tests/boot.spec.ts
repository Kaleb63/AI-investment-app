import { expect, test } from '@playwright/test';

test.beforeEach(async ({ page }) => {
  await page.route('http://127.0.0.1:8000/**', (route) =>
    route.fulfill({ status: 503, headers: { 'access-control-allow-origin': '*' } }),
  );
});

test('reveals the demo workspace automatically within four seconds', async ({ page }) => {
  await page.goto('/', { waitUntil: 'domcontentloaded' });
  const boot = page.getByRole('dialog', { name: 'Aether startup' });
  await expect(boot).toBeVisible();
  await expect(boot).toBeHidden({ timeout: 4_000 });
  await expect(page.getByRole('button', { name: 'Demo mode', exact: true })).toBeVisible();
});

test('skips the reveal with Escape and keeps it dismissed during navigation', async ({
  page,
}, info) => {
  await page.goto('/', { waitUntil: 'domcontentloaded' });
  const boot = page.getByRole('dialog', { name: 'Aether startup' });
  await expect(boot).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(boot).toBeHidden({ timeout: 1_000 });

  if (info.project.name === 'compact') {
    await page.getByRole('button', { name: 'Open navigation' }).click();
  }
  await page.getByRole('link', { name: 'Stock screener', exact: true }).click();
  await expect(page).toHaveURL('/screener');
  await expect(boot).toHaveCount(0);
});

test('skips the reveal when the backdrop is clicked', async ({ page }) => {
  await page.goto('/', { waitUntil: 'domcontentloaded' });
  const boot = page.getByRole('dialog', { name: 'Aether startup' });
  await expect(boot).toBeVisible();
  const position = { x: 12, y: 12 };
  await boot.click({ position });
  await expect(boot).toBeHidden({ timeout: 1_000 });
});

test.describe('with reduced motion', () => {
  test.use({ reducedMotion: 'reduce' });

  test('opens the demo workspace without the startup reveal', async ({ page }) => {
    await page.goto('/');
    await expect(page.getByRole('button', { name: 'Demo mode', exact: true })).toBeVisible();
    await expect(page.getByRole('dialog', { name: 'Aether startup' })).toHaveCount(0);
  });
});
