import { expect, test } from '@playwright/test';
import {
  SEED_ADMIN,
  attachHealthMonitor,
  maybeCaptureScreenshot,
  setupMockApi,
} from './helpers/mock-api';

test.describe('Admin User Management (/users)', () => {
  test('supports filtering, creating, editing, self-protection, and deactivating users', async ({
    page,
  }) => {
    const health = attachHealthMonitor(page);
    await setupMockApi(page, SEED_ADMIN);

    await page.goto('/users');
    await expect(page.getByRole('heading', { name: 'User Management' })).toBeVisible();
    await expect(page.getByText('ops.jane')).toBeVisible();
    await expect(page.getByText('viewer.alex')).toBeVisible();

    // Self-protection: current admin row has disabled Deactivate button
    const adminRow = page.locator('tr', { hasText: 'admin@example.com' });
    await expect(adminRow.getByText('You')).toBeVisible();
    await expect(adminRow.getByRole('button', { name: 'Deactivate' })).toBeDisabled();

    await maybeCaptureScreenshot(page, '04-users-management-desktop.png');

    // Create a new Operator user
    await page.getByRole('button', { name: 'Create user' }).click();
    const createDialog = page.getByRole('dialog');
    await expect(createDialog.getByRole('heading', { name: 'Create user account' })).toBeVisible();

    await createDialog.getByLabel('Username').fill('deploy.sam');
    await createDialog.getByLabel('Email address').fill('sam@example.com');
    await createDialog.getByLabel('Initial password').fill('StrongPass123!');
    await createDialog.getByLabel('Role').selectOption('operator');
    await createDialog.getByRole('button', { name: 'Create user' }).click();

    await expect(page.getByText('User deploy.sam was created.')).toBeVisible();
    await expect(page.locator('table').getByText('deploy.sam', { exact: true })).toBeVisible();

    // Edit newly created user role to admin
    const samRow = page.locator('tr', { hasText: 'deploy.sam' });
    await samRow.getByRole('button', { name: 'Edit' }).click();
    const editDialog = page.getByRole('dialog');
    await editDialog.getByLabel('Role').selectOption('admin');
    await editDialog.getByRole('button', { name: 'Save changes' }).click();

    await expect(page.getByText('User deploy.sam was updated.')).toBeVisible();

    // Deactivate newly created user
    await samRow.getByRole('button', { name: 'Deactivate' }).click();
    const confirmDialog = page.getByRole('dialog');
    await confirmDialog.getByRole('button', { name: 'Deactivate user' }).click();

    await expect(page.getByText('User deploy.sam was deactivated.')).toBeVisible();
    await expect(samRow.getByText('Inactive')).toBeVisible();

    // Filter by Inactive only
    await page.getByLabel('Status').selectOption('inactive');
    await expect(page.locator('table').getByText('deploy.sam', { exact: true })).toBeVisible();
    await expect(page.locator('table').getByText('ops.jane', { exact: true })).toHaveCount(0);

    health.assertClean();
  });
});
