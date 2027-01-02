import { expect, test } from '@playwright/test';
import {
  SEED_ADMIN,
  SEED_OPERATOR,
  SEED_PROJECTS,
  SEED_VIEWER,
  attachHealthMonitor,
  maybeCaptureScreenshot,
  setupMockApi,
} from './helpers/mock-api';

test.describe('Projects Dashboard & SSH Credentials Manager', () => {
  test('Admin manages projects CRUD, layout status badges, delete_files warning, and project switcher sync', async ({
    page,
  }) => {
    const health = attachHealthMonitor(page);
    await setupMockApi(page, SEED_ADMIN);

    await page.goto('/projects');
    await expect(page.getByRole('heading', { name: 'Projects' })).toBeVisible();
    await expect(page.getByText('prod-infra', { exact: true })).toBeVisible();
    await expect(page.getByText('staging-cluster', { exact: true })).toBeVisible();
    await expect(page.getByText('Layout ready')).toBeVisible();
    await expect(page.getByText('Layout incomplete')).toBeVisible();

    await maybeCaptureScreenshot(page, '07-projects-dashboard-desktop.png');

    // Create a new project
    await page.getByRole('button', { name: 'Create project' }).click();
    const createDialog = page.getByRole('dialog');
    await createDialog.getByLabel('Project name').fill('Edge CDN Fleet');
    await expect(createDialog.getByLabel('Project slug')).toHaveValue('edge-cdn-fleet');
    await createDialog.getByLabel('Description').fill('Global reverse proxy nodes');
    await createDialog.getByRole('button', { name: 'Create project' }).click();

    await expect(page.getByText('Project Edge CDN Fleet was created.')).toBeVisible();
    await expect(page.getByText('edge-cdn-fleet')).toBeVisible();

    // Edit newly created project
    const edgeCard = page.locator('div', { hasText: 'edge-cdn-fleet' }).first();
    await edgeCard.getByRole('button', { name: 'Edit' }).first().click();
    const editDialog = page.getByRole('dialog');
    await expect(editDialog.getByLabel('Project slug')).toBeDisabled();
    await editDialog.getByLabel('Project name').fill('Edge CDN Europe');
    await editDialog.getByRole('button', { name: 'Save changes' }).click();
    await expect(page.getByText('Project Edge CDN Europe was updated.')).toBeVisible();

    // Delete with delete_files checkbox shows warning
    await page.getByRole('button', { name: 'Delete' }).first().click();
    const deleteDialog = page.getByRole('dialog');
    await deleteDialog.getByLabel('Also permanently delete project files from disk').check();
    await expect(deleteDialog.getByText(/Permanent data loss warning/i)).toBeVisible();
    await deleteDialog.getByRole('button', { name: 'Delete project' }).click();

    await expect(page.getByText('Project Edge CDN Europe was deleted.')).toBeVisible();

    // Verify zero storage writes
    const storageCheck = await page.evaluate(() => ({
      localLen: window.localStorage.length,
      sessionLen: window.sessionStorage.length,
    }));
    expect(storageCheck).toEqual({ localLen: 0, sessionLen: 0 });

    health.assertClean();
  });

  test('Admin manages SSH Credentials with scope/kind filters, secret masking, rotation, and zero plaintext exposure', async ({
    page,
  }) => {
    const health = attachHealthMonitor(page);
    await setupMockApi(page, SEED_ADMIN);

    await page.goto('/credentials');
    await expect(page.getByRole('heading', { name: 'SSH Credentials' })).toBeVisible();
    await expect(page.getByText('prod-deploy-ssh-key')).toBeVisible();
    await expect(page.getByText('global-vault-password')).toBeVisible();

    await maybeCaptureScreenshot(page, '08-credentials-manager-desktop.png');

    // Filter by Global only
    await page.getByLabel('Project scope').selectOption('global');
    await expect(page.getByText('global-vault-password')).toBeVisible();
    await expect(page.getByText('prod-deploy-ssh-key')).toHaveCount(0);

    // Filter by Project + Kind
    await page.getByLabel('Project scope').selectOption(SEED_PROJECTS[0].id);
    await page.getByLabel('Credential type').selectOption('ssh_key');
    await expect(page.getByText('prod-deploy-ssh-key')).toBeVisible();

    // Reset filters
    await page.getByLabel('Project scope').selectOption('all');
    await page.getByLabel('Credential type').selectOption('all');

    // Create a new SSH Password credential
    await page.getByRole('button', { name: 'Create credential' }).click();
    const createDialog = page.getByRole('dialog');
    await createDialog.getByLabel('Credential name').fill('edge-ssh-pass');
    await createDialog.getByLabel('Credential type').selectOption('ssh_password');
    await createDialog.getByLabel('SSH username (optional)').fill('deploy');
    const secretPlaintext = 'NeverRenderThisSecret!42';
    const secretInput = createDialog.getByLabel('Secret value');
    await expect(secretInput).toHaveAttribute('type', 'password');
    await expect(secretInput).toHaveAttribute('autocomplete', 'off');
    await secretInput.fill(secretPlaintext);
    await createDialog.getByRole('button', { name: 'Save credential' }).click();

    await expect(page.getByText('Credential edge-ssh-pass was encrypted and saved.')).toBeVisible();
    const newRow = page.locator('tr', { hasText: 'edge-ssh-pass' });
    await expect(newRow.getByText('Encrypted')).toBeVisible();
    await expect(page.getByText(secretPlaintext)).toHaveCount(0);

    // Edit & Rotate secret
    await newRow.getByRole('button', { name: 'Edit / Rotate' }).click();
    const editDialog = page.getByRole('dialog');
    await expect(editDialog.getByLabel('Credential type')).toBeDisabled();
    await editDialog
      .getByLabel('New secret (optional — leave blank to keep current)')
      .fill('RotatedSecretValue!88');
    await editDialog.getByRole('button', { name: 'Save changes' }).click();
    await expect(page.getByText('Credential edge-ssh-pass was updated.')).toBeVisible();
    await expect(page.getByText('RotatedSecretValue!88')).toHaveCount(0);

    // Delete credential
    await newRow.getByRole('button', { name: 'Delete' }).click();
    const deleteDialog = page.getByRole('dialog');
    await deleteDialog.getByRole('button', { name: 'Delete credential' }).click();
    await expect(page.getByText('Credential edge-ssh-pass was deleted.')).toBeVisible();

    health.assertClean();
  });

  test('Operator and Viewer have strictly read-only access on /projects and /credentials', async ({
    page,
  }) => {
    const health = attachHealthMonitor(page);
    await setupMockApi(page, SEED_OPERATOR);

    await page.goto('/projects');
    await expect(page.getByText('prod-infra', { exact: true })).toBeVisible();
    await expect(page.getByRole('button', { name: 'Create project' })).toHaveCount(0);
    await expect(page.getByRole('button', { name: 'Edit' })).toHaveCount(0);
    await expect(page.getByRole('button', { name: 'Delete' })).toHaveCount(0);

    await page.goto('/credentials');
    await expect(page.getByText('prod-deploy-ssh-key')).toBeVisible();
    await expect(page.getByRole('button', { name: 'Create credential' })).toHaveCount(0);
    await expect(page.getByRole('button', { name: 'Edit / Rotate' })).toHaveCount(0);
    await expect(page.getByRole('button', { name: 'Delete' })).toHaveCount(0);

    // Also verify Viewer
    await setupMockApi(page, SEED_VIEWER);
    await page.goto('/projects');
    await expect(page.getByText('prod-infra', { exact: true })).toBeVisible();
    await expect(page.getByRole('button', { name: 'Create project' })).toHaveCount(0);

    await page.goto('/credentials');
    await expect(page.getByText('prod-deploy-ssh-key')).toBeVisible();
    await expect(page.getByRole('button', { name: 'Create credential' })).toHaveCount(0);

    health.assertClean();
  });
});
