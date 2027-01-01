import { expect, test } from '@playwright/test';
import {
  SEED_ADMIN,
  attachHealthMonitor,
  maybeCaptureScreenshot,
  setupMockApi,
} from './helpers/mock-api';

test.describe('Personal Access Tokens (/settings/tokens)', () => {
  test('lists active/expired/revoked tokens, creates PAT with one-time secret dialog, and revokes PAT', async ({
    page,
  }) => {
    const health = attachHealthMonitor(page);
    await setupMockApi(page, SEED_ADMIN);

    await page.goto('/settings/tokens');
    await expect(page.getByRole('heading', { name: 'Personal Access Tokens' })).toBeVisible();

    // Verify statuses of seeded tokens
    const activeRow = page.locator('tr', { hasText: 'ci-deploy' });
    await expect(activeRow.getByText('ans_pat_ci01')).toBeVisible();
    await expect(activeRow.getByText('Active')).toBeVisible();

    const expiredRow = page.locator('tr', { hasText: 'legacy-inventory-sync' });
    await expect(expiredRow.getByText('Expired')).toBeVisible();

    const revokedRow = page.locator('tr', { hasText: 'retired-runner' });
    await expect(revokedRow.getByRole('button', { name: 'Revoked' })).toBeDisabled();

    await maybeCaptureScreenshot(page, '05-tokens-settings-desktop.png');

    // Create a new PAT
    await page.getByRole('button', { name: 'Create token' }).click();
    const createDialog = page.getByRole('dialog');
    await createDialog.getByLabel('Token name').fill('e2e-automation');
    await createDialog.getByLabel('Expiration').selectOption('30');
    await createDialog.getByRole('button', { name: 'Generate token' }).click();

    // One-time secret dialog appears with ans_pat_... plaintext
    const secretDialog = page.getByRole('dialog');
    await expect(secretDialog.getByText('This token will only be shown once')).toBeVisible();
    const secretValue = await secretDialog.getByLabel('Personal access token').inputValue();
    expect(secretValue.startsWith('ans_pat_')).toBe(true);

    await maybeCaptureScreenshot(page, '06-token-one-time-secret-desktop.png');

    // Acknowledge closes dialog and clears plaintext from DOM
    await secretDialog.getByRole('button', { name: 'I have saved this token' }).click();
    await expect(page.getByRole('dialog')).toHaveCount(0);
    await expect(page.locator(`input[value="${secretValue}"]`)).toHaveCount(0);

    // New token appears in the table
    const newRow = page.locator('tr', { hasText: 'e2e-automation' });
    await expect(newRow).toBeVisible();

    // Revoke the new token
    await newRow.getByRole('button', { name: 'Revoke' }).click();
    const revokeDialog = page.getByRole('dialog');
    await revokeDialog.getByRole('button', { name: 'Revoke token' }).click();

    await expect(page.getByText('Personal access token e2e-automation revoked.')).toBeVisible();
    await expect(newRow.getByRole('button', { name: 'Revoked' })).toBeDisabled();

    health.assertClean();
  });
});
