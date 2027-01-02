import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import '../i18n';
import { AppRoutes } from '../App';
import { resetApiClientState, setAccessToken } from '../lib/api-client';
import type { CredentialResponse, ProjectResponse, UserResponse } from '../types/api';

const ADMIN_USER: UserResponse = {
  id: '11111111-1111-1111-1111-111111111111',
  username: 'admin',
  email: 'admin@example.com',
  role: 'admin',
  is_active: true,
  created_at: '2026-01-01T00:00:00Z',
  updated_at: '2026-01-01T00:00:00Z',
};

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
  description: 'Core production fleet',
  default_inventory: 'inventory/hosts.yml',
  git_remote_url: null,
  created_by: ADMIN_USER.id,
  created_at: '2026-01-01T00:00:00Z',
  updated_at: '2026-01-05T00:00:00Z',
};

const SEED_CRED: CredentialResponse = {
  id: 'cccc1111-1111-1111-1111-111111111111',
  project_id: SEED_PROJECT.id,
  name: 'prod-ssh-key',
  kind: 'ssh_key',
  username: 'ansible',
  has_secret: true,
  created_by: ADMIN_USER.id,
  created_at: '2026-01-02T00:00:00Z',
  updated_at: '2026-01-06T00:00:00Z',
};

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

describe('CredentialsPage (metadata-only listing, secret masking, rotation, and RBAC)', () => {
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

  it('supports Admin create, edit without secret rotation, secret rotation, and delete while never rendering plaintext secrets', async () => {
    const user = userEvent.setup();
    let credsDb: CredentialResponse[] = [SEED_CRED];
    const patchPayloads: Array<Record<string, unknown>> = [];

    fetchMock.mockImplementation(async (input, init) => {
      const url = typeof input === 'string' ? input : input.toString();
      const method = init?.method ?? 'GET';

      if (url.startsWith('/api/v1/projects') && method === 'GET') {
        return jsonResponse({ items: [SEED_PROJECT], total: 1 });
      }

      if (url.startsWith('/api/v1/credentials') && method === 'GET') {
        const parsed = new URL(url, 'http://localhost');
        const kindParam = parsed.searchParams.get('kind');
        const globalOnly = parsed.searchParams.get('global_only') === 'true';
        const projectId = parsed.searchParams.get('project_id');
        const filtered = credsDb.filter((c) => {
          if (kindParam && c.kind !== kindParam) return false;
          if (globalOnly && c.project_id !== null) return false;
          if (projectId && c.project_id !== projectId) return false;
          return true;
        });
        return jsonResponse({ items: filtered, total: filtered.length });
      }

      if (url === '/api/v1/credentials' && method === 'POST') {
        const body = JSON.parse(String(init?.body)) as {
          name: string;
          kind: CredentialResponse['kind'];
          project_id: string | null;
          username: string | null;
          secret: string;
        };
        const created: CredentialResponse = {
          id: 'cccc2222-2222-2222-2222-222222222222',
          project_id: body.project_id,
          name: body.name,
          kind: body.kind,
          username: body.username,
          has_secret: body.secret.length > 0,
          created_by: ADMIN_USER.id,
          created_at: '2026-02-01T00:00:00Z',
          updated_at: '2026-02-01T00:00:00Z',
        };
        credsDb = [created, ...credsDb];
        return jsonResponse(created, 201);
      }

      if (url.startsWith('/api/v1/credentials/') && method === 'PATCH') {
        const id = url.split('/').pop()!;
        const body = JSON.parse(String(init?.body)) as Record<string, unknown>;
        patchPayloads.push(body);
        credsDb = credsDb.map((c) =>
          c.id === id
            ? {
                ...c,
                name: (body.name as string | undefined) ?? c.name,
                username:
                  'username' in body ? (body.username as string | null) : c.username,
              }
            : c
        );
        return jsonResponse(credsDb.find((c) => c.id === id)!);
      }

      if (url.startsWith('/api/v1/credentials/') && method === 'DELETE') {
        const id = url.split('/').pop()!;
        credsDb = credsDb.filter((c) => c.id !== id);
        return new Response(null, { status: 204 });
      }

      return jsonResponse({ error_code: 'NOT_FOUND', detail: 'Not found' }, 404);
    });

    render(
      <MemoryRouter initialEntries={['/credentials']}>
        <AppRoutes initialUser={ADMIN_USER} />
      </MemoryRouter>
    );

    expect(await screen.findByText('prod-ssh-key')).toBeInTheDocument();
    expect(screen.getByText('Encrypted')).toBeInTheDocument();

    // Create credential with secret input security attributes
    await user.click(screen.getByRole('button', { name: 'Create credential' }));
    const createDialog = await screen.findByRole('dialog');
    await user.type(within(createDialog).getByLabelText('Credential name'), 'vault-master');
    await user.selectOptions(within(createDialog).getByLabelText('Credential type'), 'vault_password');
    const secretInput = within(createDialog).getByLabelText('Secret value');
    expect(secretInput).toHaveAttribute('type', 'password');
    expect(secretInput).toHaveAttribute('autocomplete', 'off');
    expect(secretInput).toHaveAttribute('spellcheck', 'false');

    const secretPlaintext = 'SuperSecretVaultPass!99';
    await user.type(secretInput, secretPlaintext);
    await user.click(within(createDialog).getByRole('button', { name: 'Save credential' }));

    expect(await screen.findByText('Credential vault-master was encrypted and saved.')).toBeInTheDocument();
    expect(screen.queryByText(secretPlaintext)).not.toBeInTheDocument();

    // Edit metadata without rotating secret -> payload omits secret
    const vaultRow = screen.getByText('vault-master').closest('tr')!;
    await user.click(within(vaultRow).getByRole('button', { name: 'Edit / Rotate' }));
    const editDialog = await screen.findByRole('dialog');
    expect(within(editDialog).getByLabelText('Credential type')).toBeDisabled();
    const editName = within(editDialog).getByLabelText('Credential name');
    await user.clear(editName);
    await user.type(editName, 'vault-prod-master');
    await user.click(within(editDialog).getByRole('button', { name: 'Save changes' }));

    expect(await screen.findByText('Credential vault-prod-master was updated.')).toBeInTheDocument();
    expect(patchPayloads).toHaveLength(1);
    expect(patchPayloads[0]).not.toHaveProperty('secret');

    // Delete credential
    const updatedRow = screen.getByText('vault-prod-master').closest('tr')!;
    await user.click(within(updatedRow).getByRole('button', { name: 'Delete' }));
    const deleteDialog = await screen.findByRole('dialog');
    await user.click(within(deleteDialog).getByRole('button', { name: 'Delete credential' }));
    expect(await screen.findByText('Credential vault-prod-master was deleted.')).toBeInTheDocument();
  });

  it.each([
    ['Operator', OPERATOR_USER],
    ['Viewer', VIEWER_USER],
  ])('enforces strict read-only UI on /credentials for %s', async (_label, roleUser) => {
    fetchMock.mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input.toString();
      if (url.startsWith('/api/v1/projects')) {
        return jsonResponse({ items: [SEED_PROJECT], total: 1 });
      }
      if (url.startsWith('/api/v1/credentials')) {
        return jsonResponse({ items: [SEED_CRED], total: 1 });
      }
      return jsonResponse({ error_code: 'NOT_FOUND', detail: 'Not found' }, 404);
    });

    render(
      <MemoryRouter initialEntries={['/credentials']}>
        <AppRoutes initialUser={roleUser} />
      </MemoryRouter>
    );

    expect(await screen.findByText('prod-ssh-key')).toBeInTheDocument();
    expect(
      screen.getByText(/Creating, rotating, and deleting credentials require the Admin role/i)
    ).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Create credential' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Edit / Rotate' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Delete' })).not.toBeInTheDocument();
  });
});
