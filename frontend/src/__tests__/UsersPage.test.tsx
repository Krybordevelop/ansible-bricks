import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import '../i18n';
import { AppRoutes } from '../App';
import { resetApiClientState, setAccessToken } from '../lib/api-client';
import type { UserResponse } from '../types/api';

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
  created_at: '2026-01-05T10:30:00Z',
  updated_at: '2026-01-05T10:30:00Z',
};

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

describe('UsersPage (Admin CRUD & self-protection)', () => {
  const fetchMock = vi.fn<typeof fetch>();

  beforeEach(() => {
    resetApiClientState();
    setAccessToken('admin-jwt');
    fetchMock.mockReset();
    vi.stubGlobal('fetch', fetchMock);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('lists users, protects current admin from self-deactivation/self-demotion, and supports create/edit/deactivate', async () => {
    const user = userEvent.setup();
    let usersDb: UserResponse[] = [ADMIN_USER, OPERATOR_USER];
    const patchBodies: Array<Record<string, unknown>> = [];

    fetchMock.mockImplementation(async (input, init) => {
      const url = typeof input === 'string' ? input : input.toString();
      const method = init?.method ?? 'GET';

      if (url.startsWith('/api/v1/projects') && method === 'GET') {
        return jsonResponse({ items: [], total: 0 });
      }

      if (url.startsWith('/api/v1/users') && method === 'GET') {
        const parsed = new URL(url, 'http://localhost');
        const roleFilter = parsed.searchParams.get('role');
        const items = roleFilter
          ? usersDb.filter((u) => u.role === roleFilter)
          : usersDb;
        return jsonResponse({ items, total: items.length });
      }

      if (url === '/api/v1/users' && method === 'POST') {
        const payload = JSON.parse(String(init?.body)) as {
          username: string;
          email: string;
          role: UserResponse['role'];
          is_active: boolean;
        };
        if (usersDb.some((u) => u.username === payload.username)) {
          return jsonResponse(
            { error_code: 'USER_CONFLICT', detail: 'Already exists.' },
            409
          );
        }
        const created: UserResponse = {
          id: '33333333-3333-3333-3333-333333333333',
          username: payload.username,
          email: payload.email,
          role: payload.role,
          is_active: payload.is_active,
          created_at: '2026-02-01T00:00:00Z',
          updated_at: '2026-02-01T00:00:00Z',
        };
        usersDb = [...usersDb, created];
        return jsonResponse(created, 201);
      }

      if (url.startsWith('/api/v1/users/') && method === 'PATCH') {
        const id = url.split('/').pop()!;
        const body = JSON.parse(String(init?.body)) as Record<string, unknown>;
        patchBodies.push(body);
        usersDb = usersDb.map((u) =>
          u.id === id
            ? {
                ...u,
                email: (body.email as string | undefined) ?? u.email,
                role: (body.role as UserResponse['role'] | undefined) ?? u.role,
                is_active: (body.is_active as boolean | undefined) ?? u.is_active,
              }
            : u
        );
        return jsonResponse(usersDb.find((u) => u.id === id)!);
      }

      if (url.startsWith('/api/v1/users/') && method === 'DELETE') {
        const id = url.split('/').pop()!;
        usersDb = usersDb.map((u) => (u.id === id ? { ...u, is_active: false } : u));
        return jsonResponse(usersDb.find((u) => u.id === id)!, 200);
      }

      return jsonResponse({ error_code: 'NOT_FOUND', detail: 'Not found' }, 404);
    });

    render(
      <MemoryRouter initialEntries={['/users']}>
        <AppRoutes initialUser={ADMIN_USER} />
      </MemoryRouter>
    );

    expect(await screen.findByText('ops.jane')).toBeInTheDocument();
    expect(screen.getByText('You')).toBeInTheDocument();

    // Verify self-deactivation button is disabled on current admin row
    const adminRow = screen.getByText('You').closest('tr')!;
    const selfDeactivateBtn = within(adminRow).getByRole('button', { name: 'Deactivate' });
    expect(selfDeactivateBtn).toBeDisabled();

    // Verify self edit modal disables role and active checkbox
    await user.click(within(adminRow).getByRole('button', { name: 'Edit' }));
    const selfDialog = await screen.findByRole('dialog');
    expect(within(selfDialog).getByLabelText('Role')).toBeDisabled();
    expect(within(selfDialog).getByLabelText('Account is active')).toBeDisabled();
    expect(
      within(selfDialog).getByText(
        'Role and active status cannot be lowered or disabled on your own administrator account.'
      )
    ).toBeInTheDocument();
    await user.click(within(selfDialog).getByRole('button', { name: 'Cancel' }));

    // Create user: test conflict error first, then succeed
    await user.click(screen.getByRole('button', { name: 'Create user' }));
    const createDialog = await screen.findByRole('dialog');
    await user.type(within(createDialog).getByLabelText('Username'), 'admin');
    await user.type(within(createDialog).getByLabelText('Email address'), 'dup@example.com');
    await user.type(within(createDialog).getByLabelText('Initial password'), 'StrongPass123!');
    await user.click(within(createDialog).getByRole('button', { name: 'Create user' }));

    expect(
      await within(createDialog).findByText('A user with this username or email already exists.')
    ).toBeInTheDocument();

    const usernameInput = within(createDialog).getByLabelText('Username');
    await user.clear(usernameInput);
    await user.type(usernameInput, 'bob.viewer');
    const emailInput = within(createDialog).getByLabelText('Email address');
    await user.clear(emailInput);
    await user.type(emailInput, 'bob@example.com');
    await user.click(within(createDialog).getByRole('button', { name: 'Create user' }));

    expect(await screen.findByText('bob.viewer')).toBeInTheDocument();

    // Edit ops.jane without password -> payload must omit password
    const janeRow = screen.getByText('ops.jane').closest('tr')!;
    await user.click(within(janeRow).getByRole('button', { name: 'Edit' }));
    const editDialog = await screen.findByRole('dialog');
    await user.selectOptions(within(editDialog).getByLabelText('Role'), 'admin');
    await user.click(within(editDialog).getByRole('button', { name: 'Save changes' }));

    expect(await screen.findByText('User ops.jane was updated.')).toBeInTheDocument();
    expect(patchBodies).toHaveLength(1);
    expect(patchBodies[0]).not.toHaveProperty('password');
    expect(patchBodies[0].role).toBe('admin');

    // Deactivate bob.viewer
    const bobRow = screen.getByText('bob.viewer').closest('tr')!;
    await user.click(within(bobRow).getByRole('button', { name: 'Deactivate' }));
    const confirmDialog = await screen.findByRole('dialog');
    await user.click(within(confirmDialog).getByRole('button', { name: 'Deactivate user' }));

    expect(await screen.findByText('User bob.viewer was deactivated.')).toBeInTheDocument();
    expect(within(screen.getByText('bob.viewer').closest('tr')!).getByText('Inactive')).toBeInTheDocument();
  });
});
