import { expect, test } from '@playwright/test';
import {
  SEED_ADMIN,
  SEED_VIEWER,
  attachHealthMonitor,
  maybeCaptureScreenshot,
  setupMockApi,
} from './helpers/mock-api';

test.describe('RBAC navigation and route restrictions', () => {
  test('Viewer does not see Users nav item and sees localized Access Denied at /users', async ({
    page,
  }) => {
    const health = attachHealthMonitor(page);
    await setupMockApi(page, SEED_VIEWER);

    await page.goto('/');
    await expect(page.getByRole('heading', { name: 'Welcome back, viewer.alex' })).toBeVisible();
    const nav = page.locator('nav[aria-label="Primary navigation"]');
    await expect(nav.getByRole('link', { name: 'Users', exact: true })).toHaveCount(0);
    await expect(nav.getByRole('link', { name: 'API Tokens', exact: true })).toBeVisible();

    // Direct navigation to /users must render Access Denied without triggering 403 network calls
    await page.goto('/users');
    await expect(
      page.getByRole('heading', { name: 'You do not have permission to view this page' })
    ).toBeVisible();
    await expect(page.getByText('Required role: Admin')).toBeVisible();

    await maybeCaptureScreenshot(page, '03-viewer-access-denied-desktop.png');
    health.assertClean();
  });

  test('Admin sees Users nav item and can load /users directly', async ({ page }) => {
    const health = attachHealthMonitor(page);
    await setupMockApi(page, SEED_ADMIN);

    await page.goto('/users');
    await expect(page.getByRole('heading', { name: 'User Management' })).toBeVisible();
    await expect(page.getByRole('link', { name: 'Users' })).toBeVisible();
    await expect(page.getByText('ops.jane')).toBeVisible();

    health.assertClean();
  });
});
