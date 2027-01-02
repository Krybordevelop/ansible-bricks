import { fireEvent, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import '../i18n';
import { AppRoutes } from '../App';
import { resetApiClientState, setAccessToken } from '../lib/api-client';
import type {
  EffectiveVarsResponse,
  InventoryTopologyResponse,
  InventoryVarsFileResponse,
  ProjectResponse,
  UserResponse,
} from '../types/api';

const OPERATOR_USER: UserResponse = {
  id: '22222222-2222-2222-2222-222222222222',
  username: 'ops.jane',
  email: 'jane@example.com',
  role: 'operator',
  is_active: true,
  created_at: '2026-01-02T00:00:00Z',
  updated_at: '2026-01-02T00:00:00Z',
};

const VIEWER_USER: UserResponse = {
  id: '33333333-3333-3333-3333-333333333333',
  username: 'viewer.alex',
  email: 'alex@example.com',
  role: 'viewer',
  is_active: true,
  created_at: '2026-01-03T00:00:00Z',
  updated_at: '2026-01-03T00:00:00Z',
};

const SEED_PROJECT: ProjectResponse = {
  id: 'aaaa1111-1111-1111-1111-111111111111',
  slug: 'prod-infra',
  name: 'Production Infrastructure',
  description: 'Core fleet',
  default_inventory: 'inventory/hosts.yml',
  git_remote_url: null,
  created_by: OPERATOR_USER.id,
  created_at: '2026-01-01T00:00:00Z',
  updated_at: '2026-01-05T00:00:00Z',
};

const SEED_TOPOLOGY: InventoryTopologyResponse = {
  inventory_path: 'inventory/hosts.yml',
  groups: [
    {
      name: 'all',
      children: ['webservers'],
      hosts: [],
      vars: { env: 'prod' },
      parent_groups: [],
    },
    {
      name: 'webservers',
      children: [],
      hosts: ['web-01'],
      vars: { http_port: 80 },
      parent_groups: ['all'],
    },
  ],
  hosts: [
    {
      name: 'web-01',
      groups: ['webservers'],
      vars: { ansible_host: '10.0.1.10' },
    },
  ],
  edges: [
    { source: 'all', target: 'webservers', kind: 'group_child' },
    { source: 'webservers', target: 'web-01', kind: 'group_host' },
  ],
};

const SEED_WEB01_EFFECTIVE: EffectiveVarsResponse = {
  target: 'web-01',
  target_type: 'host',
  inventory_path: 'inventory/hosts.yml',
  group_chain: ['all', 'webservers'],
  effective_vars: {
    http_port: 8443,
    ansible_host: '10.0.1.10',
  },
  variables: [
    {
      key: 'http_port',
      value: 8443,
      source_layer: 'host_vars',
      source_path: 'host_vars/web-01.yml',
      source_entity: 'web-01',
      overridden: [
        {
          value: 80,
          source_layer: 'inventory_group',
          source_path: 'inventory/hosts.yml',
          source_entity: 'webservers',
        },
        {
          value: 8080,
          source_layer: 'group_vars_all',
          source_path: 'group_vars/all.yml',
          source_entity: 'all',
        },
      ],
    },
    {
      key: 'ansible_host',
      value: '10.0.1.10',
      source_layer: 'inventory_host',
      source_path: 'inventory/hosts.yml',
      source_entity: 'web-01',
      overridden: [],
    },
  ],
};

const SEED_HOST_VARS_FILE: InventoryVarsFileResponse = {
  target: 'web-01',
  scope: 'host',
  path: 'host_vars/web-01.yml',
  vars: { http_port: 8443 },
  raw_yaml: 'http_port: 8443\n',
  is_directory: false,
  source_paths: ['host_vars/web-01.yml'],
  created: null,
};

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

describe('InventoryPage (Graph/Table views, Effective Vars Drawer, YAML editor, and RBAC)', () => {
  const fetchMock = vi.fn<typeof fetch>();

  beforeEach(() => {
    resetApiClientState();
    setAccessToken('test-jwt');
    fetchMock.mockReset();
    vi.stubGlobal('fetch', fetchMock);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('supports Table/Graph toggle, Effective Vars provenance & overrides, YAML validation, and protects reserved group "all" for Operator', async () => {
    const user = userEvent.setup();
    const putPayloads: Array<Record<string, unknown>> = [];

    fetchMock.mockImplementation(async (input, init) => {
      const url = typeof input === 'string' ? input : input.toString();
      const method = init?.method ?? 'GET';

      if (url.startsWith('/api/v1/projects?') || url === '/api/v1/projects') {
        return jsonResponse({ items: [SEED_PROJECT], total: 1 });
      }
      if (url.includes('/inventory/hosts/web-01/vars') && method === 'GET') {
        return jsonResponse(SEED_WEB01_EFFECTIVE);
      }
      if (url.includes('/inventory/host-vars/web-01') && method === 'GET') {
        return jsonResponse(SEED_HOST_VARS_FILE);
      }
      if (url.includes('/inventory/host-vars/web-01') && method === 'PUT') {
        const body = JSON.parse(String(init?.body)) as { vars: Record<string, unknown> };
        putPayloads.push(body.vars);
        return jsonResponse({
          ...SEED_HOST_VARS_FILE,
          vars: body.vars,
          raw_yaml: 'http_port: 9443\n',
        });
      }
      if (url.includes('/inventory') && method === 'GET') {
        return jsonResponse(SEED_TOPOLOGY);
      }
      return jsonResponse({ error_code: 'NOT_FOUND', detail: 'Not found' }, 404);
    });

    render(
      <MemoryRouter initialEntries={[`/projects/${SEED_PROJECT.id}/inventory`]}>
        <AppRoutes initialUser={OPERATOR_USER} />
      </MemoryRouter>
    );

    // Graph view renders by default
    expect(await screen.findByRole('region', { name: 'Interactive Ansible inventory topology graph' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Add group' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Add host' })).toBeInTheDocument();

    // Toggle to Table View and inspect reserved group 'all' protection
    await user.click(screen.getByRole('button', { name: 'Table View' }));
    expect(await screen.findByText('web-01')).toBeInTheDocument();

    await user.click(screen.getByRole('tab', { name: /Groups/i }));
    const groupsTable = screen.getByRole('table');
    const allRow = within(groupsTable).getByRole('button', { name: 'all' }).closest('tr')!;
    expect(within(allRow).getByRole('button', { name: 'Delete' })).toBeDisabled();
    const webGroupRow = within(groupsTable)
      .getByRole('button', { name: 'webservers' })
      .closest('tr')!;
    expect(within(webGroupRow).getByRole('button', { name: 'Delete' })).not.toBeDisabled();

    // Switch back to Hosts tab and open Effective Variables Inspector Drawer for web-01
    await user.click(screen.getByRole('tab', { name: /Hosts/i }));
    await user.click(screen.getByRole('button', { name: 'Inspect' }));

    const drawer = await screen.findByRole('dialog');
    expect(within(drawer).getByText('Host: web-01')).toBeInTheDocument();
    expect(within(drawer).getByText('http_port')).toBeInTheDocument();
    expect(within(drawer).getByText('host_vars/web-01.yml')).toBeInTheDocument();

    // Expand overridden values chain
    const overrideToggle = within(drawer).getByRole('button', {
      name: /Overridden values \(2\)/i,
    });
    await user.click(overrideToggle);
    expect(within(drawer).getByText('group_vars/all.yml')).toBeInTheDocument();
    expect(within(drawer).getByText('8080')).toBeInTheDocument();

    // Switch to Vars YAML File tab and validate invalid vs valid YAML via eemeli/yaml
    await user.click(within(drawer).getByRole('tab', { name: 'Vars YAML File' }));
    const yamlEditor = await within(drawer).findByLabelText('YAML content');
    expect(yamlEditor).toHaveValue('http_port: 8443\n');

    // Invalid YAML syntax disables Save
    fireEvent.change(yamlEditor, { target: { value: 'http_port: [broken' } });
    expect(within(drawer).getByRole('button', { name: 'Save YAML' })).toBeDisabled();

    // Non-mapping YAML (array) disables Save
    fireEvent.change(yamlEditor, { target: { value: '- not-a-map\n' } });
    expect(
      within(drawer).getByText('Top-level YAML document must be a key-value mapping (object).')
    ).toBeInTheDocument();
    expect(within(drawer).getByRole('button', { name: 'Save YAML' })).toBeDisabled();

    // Valid mapping enables Save and calls PUT
    fireEvent.change(yamlEditor, { target: { value: 'http_port: 9443\n' } });
    const saveBtn = within(drawer).getByRole('button', { name: 'Save YAML' });
    expect(saveBtn).not.toBeDisabled();
    await user.click(saveBtn);

    expect(await screen.findByText('Saved variables to host_vars/web-01.yml.')).toBeInTheDocument();
    expect(putPayloads).toEqual([{ http_port: 9443 }]);
  });

  it('enforces strict read-only UI for Viewer on Inventory page and Vars Drawer', async () => {
    const user = userEvent.setup();

    fetchMock.mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input.toString();
      if (url.startsWith('/api/v1/projects?') || url === '/api/v1/projects') {
        return jsonResponse({ items: [SEED_PROJECT], total: 1 });
      }
      if (url.includes('/inventory/hosts/web-01/vars')) {
        return jsonResponse(SEED_WEB01_EFFECTIVE);
      }
      if (url.includes('/inventory/host-vars/web-01')) {
        return jsonResponse({ ...SEED_HOST_VARS_FILE, is_directory: true, source_paths: ['host_vars/web-01/00_base.yml'] });
      }
      if (url.includes('/inventory')) {
        return jsonResponse(SEED_TOPOLOGY);
      }
      return jsonResponse({ error_code: 'NOT_FOUND', detail: 'Not found' }, 404);
    });

    render(
      <MemoryRouter initialEntries={[`/projects/${SEED_PROJECT.id}/inventory`]}>
        <AppRoutes initialUser={VIEWER_USER} />
      </MemoryRouter>
    );

    expect(
      await screen.findByText(/viewing this inventory in read-only mode/i)
    ).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Add group' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Add host' })).not.toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Table View' }));
    expect(screen.queryByRole('button', { name: 'Delete' })).not.toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Inspect' }));
    const drawer = await screen.findByRole('dialog');
    await user.click(within(drawer).getByRole('tab', { name: 'Vars YAML File' }));

    expect(
      await within(drawer).findByText('Directory-based vars are read-only here')
    ).toBeInTheDocument();
    expect(within(drawer).queryByRole('button', { name: 'Save YAML' })).not.toBeInTheDocument();
    expect(within(drawer).queryByRole('button', { name: 'Delete file' })).not.toBeInTheDocument();
  });
});
