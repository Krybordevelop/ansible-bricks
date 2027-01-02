import { expect, test } from '@playwright/test';
import {
  SEED_OPERATOR,
  SEED_PROJECTS,
  SEED_VIEWER,
  attachHealthMonitor,
  maybeCaptureScreenshot,
  setupMockApi,
} from './helpers/mock-api';

test.describe('Inventory Visualizer, Effective Variables Drawer & YAML Editor', () => {
  test('Operator explores Graph & Table views, inspects provenance & overrides, edits host_vars YAML, and manages groups/hosts', async ({
    page,
  }) => {
    const health = attachHealthMonitor(page);
    await setupMockApi(page, SEED_OPERATOR);

    await page.goto(`/projects/${SEED_PROJECTS[0].id}/inventory`);
    await expect(page.getByRole('heading', { name: 'Inventory Visualizer' })).toBeVisible();

    // Graph View renders auto-layouted nodes, controls, and minimap
    const graphRegion = page.getByRole('region', {
      name: 'Interactive Ansible inventory topology graph',
    });
    await expect(graphRegion).toBeVisible();
    await expect(page.getByTestId('graph-node-group-all')).toBeVisible();
    await expect(page.getByTestId('graph-node-group-webservers')).toBeVisible();
    await expect(page.getByTestId('graph-node-host-web-01')).toBeVisible();

    await maybeCaptureScreenshot(page, '09-inventory-graph-desktop.png');

    // Click host node web-01 to open Effective Variables Inspector Drawer
    await page.getByTestId('graph-node-host-web-01').click();
    const drawer = page.getByRole('dialog');
    await expect(drawer.getByRole('heading', { name: 'Host: web-01' })).toBeVisible();
    await expect(drawer.getByText('http_port')).toBeVisible();
    await expect(drawer.getByText('8443')).toBeVisible();
    await expect(drawer.getByText('host_vars/web-01.yml').first()).toBeVisible();

    // Expand overridden values provenance chain
    await drawer.getByRole('button', { name: /Overridden values/i }).first().click();
    await expect(drawer.getByText('group_vars/webservers.yml').first()).toBeVisible();
    await expect(drawer.getByText('group_vars/all.yml').first()).toBeVisible();

    await maybeCaptureScreenshot(page, '10-inventory-vars-drawer-desktop.png');

    // Switch to Vars YAML File tab, validate syntax error & save updated YAML
    await drawer.getByRole('tab', { name: 'Vars YAML File' }).click();
    const yamlEditor = drawer.getByLabel('YAML content');
    await expect(yamlEditor).toBeVisible();
    await expect(yamlEditor).toContainText('http_port: 8443');

    await yamlEditor.fill('http_port: [unclosed');
    await expect(drawer.getByRole('button', { name: 'Save YAML' })).toBeDisabled();

    await yamlEditor.fill('http_port: 9443\nworker_connections: 4096\n');
    const saveBtn = drawer.getByRole('button', { name: 'Save YAML' });
    await expect(saveBtn).toBeEnabled();
    await saveBtn.click();

    await expect(page.getByText('Saved variables to host_vars/web-01.yml.')).toBeVisible();

    // Switch back to Effective Variables tab and verify updated value
    await drawer.getByRole('tab', { name: 'Effective Variables' }).click();
    await expect(drawer.getByText('9443')).toBeVisible();

    // Close drawer
    await drawer.getByRole('button', { name: 'Close inspector drawer' }).click();
    await expect(page.getByRole('dialog')).toHaveCount(0);

    // Toggle to Table View
    await page.getByRole('button', { name: 'Table View' }).click();
    await expect(page.locator('table').getByText('web-01', { exact: true })).toBeVisible();
    await expect(page.locator('table').getByText('db-01', { exact: true })).toBeVisible();

    await maybeCaptureScreenshot(page, '11-inventory-table-desktop.png');

    // Switch to Groups sub-tab and verify reserved group 'all' cannot be deleted
    await page.getByRole('tab', { name: /Groups/i }).click();
    const allRow = page.locator('tbody tr', { hasText: 'Reserved' });
    await expect(allRow.getByRole('button', { name: 'Delete' })).toBeDisabled();

    // Add a new Group
    await page.getByRole('button', { name: 'Add group' }).click();
    const addGroupDialog = page.getByRole('dialog');
    await addGroupDialog.getByLabel('Group name').fill('cache');
    await addGroupDialog.getByLabel('Parent group (optional)').selectOption('prod');
    await addGroupDialog.getByRole('button', { name: 'Save group' }).click();
    await expect(page.getByText('Group cache was saved.')).toBeVisible();
    await expect(page.locator('table').getByText('cache', { exact: true })).toBeVisible();

    // Add a new Host to the new group
    await page.getByRole('button', { name: 'Add host' }).click();
    const addHostDialog = page.getByRole('dialog');
    await addHostDialog.getByLabel('Host name').fill('redis-01');
    await addHostDialog.getByLabel('Target group').selectOption('cache');
    await addHostDialog.getByRole('button', { name: 'Save host' }).click();
    await expect(page.getByText('Host redis-01 was saved.')).toBeVisible();

    // Delete the new Host from Hosts tab
    await page.getByRole('tab', { name: /Hosts/i }).click();
    const redisRow = page.locator('tbody tr', { hasText: 'redis-01' });
    await redisRow.getByRole('button', { name: 'Delete' }).click();
    const deleteHostDialog = page.getByRole('dialog');
    await deleteHostDialog.getByRole('button', { name: 'Delete host' }).click();
    await expect(page.getByText('Host redis-01 was deleted.')).toBeVisible();

    // Delete the new Group from Groups tab
    await page.getByRole('tab', { name: /Groups/i }).click();
    const cacheRow = page.locator('tbody tr', { hasText: 'cache' });
    await cacheRow.getByRole('button', { name: 'Delete' }).click();
    const deleteGroupDialog = page.getByRole('dialog');
    await deleteGroupDialog.getByRole('button', { name: 'Delete group' }).click();
    await expect(page.getByText('Group cache was deleted.')).toBeVisible();

    health.assertClean();
  });

  test('Viewer has strictly read-only access on Inventory Visualizer and Effective Vars Drawer', async ({
    page,
  }) => {
    const health = attachHealthMonitor(page);
    await setupMockApi(page, SEED_VIEWER);

    await page.goto(`/projects/${SEED_PROJECTS[0].id}/inventory`);
    await expect(page.getByText(/viewing this inventory in read-only mode/i)).toBeVisible();
    await expect(page.getByRole('button', { name: 'Add group' })).toHaveCount(0);
    await expect(page.getByRole('button', { name: 'Add host' })).toHaveCount(0);

    // Can still inspect host and view effective vars & read-only YAML
    await page.getByTestId('graph-node-host-web-01').click();
    const drawer = page.getByRole('dialog');
    await expect(drawer.getByRole('heading', { name: 'Host: web-01' })).toBeVisible();

    await drawer.getByRole('tab', { name: 'Vars YAML File' }).click();
    await expect(drawer.getByLabel('YAML content')).toHaveAttribute('readonly', '');
    await expect(drawer.getByRole('button', { name: 'Save YAML' })).toHaveCount(0);
    await expect(drawer.getByRole('button', { name: 'Delete file' })).toHaveCount(0);

    await drawer.getByRole('button', { name: 'Close inspector drawer' }).click();

    await page.getByRole('button', { name: 'Table View' }).click();
    await expect(page.getByRole('button', { name: 'Delete' })).toHaveCount(0);

    health.assertClean();
  });
});
