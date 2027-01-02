import { expect, test } from '@playwright/test';
import {
  SEED_PROJECTS,
  attachHealthMonitor,
  maybeCaptureScreenshot,
  setupMockApi,
} from './helpers/mock-api';

test.describe('App shell, login flow, and unauthenticated redirect', () => {
  test('redirects unauthenticated root request cleanly to /login', async ({ page }) => {
    const health = attachHealthMonitor(page, { allowExpected401Refresh: true });
    await setupMockApi(page, null);

    await page.goto('/');
    await expect(page).toHaveURL(/\/login$/);
    await expect(page.getByRole('heading', { name: 'Sign in to Ansiblete' })).toBeVisible();

    await maybeCaptureScreenshot(page, '01-login-desktop.png');
    health.assertClean();
  });

  test('signs in as Admin, navigates shell landmarks, switches active project, and signs out cleanly', async ({
    page,
  }) => {
    const health = attachHealthMonitor(page);
    await setupMockApi(page, null);

    await page.goto('/login');
    await expect(page.getByRole('heading', { name: 'Sign in to Ansiblete' })).toBeVisible();

    await page.getByLabel('Username or email').fill('admin');
    await page.getByLabel('Password', { exact: true }).fill('AnsibletePass123!');
    await page.getByRole('button', { name: 'Sign in' }).click();

    await expect(page).toHaveURL(/\/$/);
    await expect(page.getByRole('heading', { name: 'Welcome back, admin' })).toBeVisible();

    // Verify semantic landmarks, live Project Switcher, and Credentials nav item
    const nav = page.locator('nav[aria-label="Primary navigation"]');
    await expect(nav).toBeVisible();
    await expect(nav.getByRole('link', { name: 'Credentials', exact: true })).toBeVisible();
    await expect(page.locator('header')).toBeVisible();
    await expect(page.locator('main#main-content')).toBeVisible();

    const projectSwitcher = page.getByLabel('Active project');
    await expect(projectSwitcher).toBeEnabled();
    await expect(projectSwitcher).toHaveValue(SEED_PROJECTS[0].id);
    await projectSwitcher.selectOption(SEED_PROJECTS[1].id);
    await expect(projectSwitcher).toHaveValue(SEED_PROJECTS[1].id);

    // Verify zero tokens or project state written to Web Storage
    const storageCheck = await page.evaluate(() => ({
      localLen: window.localStorage.length,
      sessionLen: window.sessionStorage.length,
    }));
    expect(storageCheck).toEqual({ localLen: 0, sessionLen: 0 });

    await maybeCaptureScreenshot(page, '02-dashboard-admin-desktop.png');

    // Navigate to an upcoming workspace placeholder and collapse/expand sidebar
    await nav.getByRole('link', { name: 'Playbooks', exact: true }).click();
    await expect(page).toHaveURL(/\/playbooks$/);
    await expect(page.getByRole('heading', { name: 'Playbook Constructor' })).toBeVisible();
    await expect(page.getByText('Coming Soon')).toBeVisible();

    await page.getByRole('button', { name: 'Collapse sidebar' }).click();
    await expect(page.getByRole('button', { name: 'Expand sidebar' })).toBeVisible();
    await page.getByRole('button', { name: 'Expand sidebar' }).click();

    // Sign out
    await page.getByRole('button', { name: 'Sign out' }).click();
    await expect(page).toHaveURL(/\/login$/);
    await expect(page.getByRole('heading', { name: 'Sign in to Ansiblete' })).toBeVisible();

    health.assertClean();
  });
});
