import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import '../i18n';
import { AppRoutes } from '../App';
import { resetApiClientState } from '../lib/api-client';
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

const VIEWER_USER: UserResponse = {
  id: '22222222-2222-2222-2222-222222222222',
  username: 'viewer.user',
  email: 'viewer@example.com',
  role: 'viewer',
  is_active: true,
  created_at: '2026-01-02T00:00:00Z',
  updated_at: '2026-01-02T00:00:00Z',
};

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

describe('Auth flow, protected routes, and RBAC navigation guards', () => {
  const fetchMock = vi.fn<typeof fetch>();

  beforeEach(() => {
    resetApiClientState();
    fetchMock.mockReset();
    vi.stubGlobal('fetch', fetchMock);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('redirects unauthenticated visitors from protected routes to /login after failed refresh', async () => {
    fetchMock.mockResolvedValueOnce(
      jsonResponse({ error_code: 'AUTH_REFRESH_MISSING', detail: 'Missing cookie' }, 401)
    );

    render(
      <MemoryRouter initialEntries={['/settings/tokens']}>
        <AppRoutes />
      </MemoryRouter>
    );

    expect(await screen.findByRole('heading', { name: 'Sign in to Ansiblete' })).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledWith(
      '/api/v1/auth/refresh',
      expect.objectContaining({ method: 'POST', credentials: 'include' })
    );
  });

  it('renders /login directly without issuing a spurious refresh request and handles invalid credentials', async () => {
    const user = userEvent.setup();

    fetchMock.mockResolvedValueOnce(
      jsonResponse(
        { error_code: 'AUTH_INVALID_CREDENTIALS', detail: 'Invalid username/email or password.' },
        401
      )
    );

    render(
      <MemoryRouter initialEntries={['/login']}>
        <AppRoutes />
      </MemoryRouter>
    );

    expect(screen.getByRole('heading', { name: 'Sign in to Ansiblete' })).toBeInTheDocument();
    expect(fetchMock).not.toHaveBeenCalled();

    // Validation check on empty submit
    await user.click(screen.getByRole('button', { name: 'Sign in' }));
    expect(screen.getByText('Enter your username or email address.')).toBeInTheDocument();
    expect(screen.getByText('Enter your password.')).toBeInTheDocument();
    expect(fetchMock).not.toHaveBeenCalled();

    // Submit invalid credentials
    await user.type(screen.getByLabelText('Username or email'), 'admin');
    await user.type(screen.getByLabelText('Password'), 'wrongpass123');
    await user.click(screen.getByRole('button', { name: 'Sign in' }));

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Invalid username/email or password.'
    );
  });

  it('logs in Admin, renders Users navigation item, and signs out cleanly', async () => {
    const user = userEvent.setup();

    fetchMock.mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input.toString();
      if (url === '/api/v1/auth/login') {
        return jsonResponse({
          access_token: 'admin-jwt',
          token_type: 'bearer',
          expires_in: 900,
          user: ADMIN_USER,
        });
      }
      if (url === '/api/v1/auth/logout') {
        return new Response(null, { status: 204 });
      }
      if (url.startsWith('/api/v1/projects')) {
        return jsonResponse({ items: [], total: 0 });
      }
      return jsonResponse({ error_code: 'NOT_FOUND', detail: 'Not found' }, 404);
    });

    render(
      <MemoryRouter initialEntries={['/login']}>
        <AppRoutes />
      </MemoryRouter>
    );

    await user.type(screen.getByLabelText('Username or email'), 'admin');
    await user.type(screen.getByLabelText('Password'), 'AdminPassword123!');
    await user.click(screen.getByRole('button', { name: 'Sign in' }));

    expect(await screen.findByRole('heading', { name: 'Welcome back, admin' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Users' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'API Tokens' })).toBeInTheDocument();

    // Sign out
    await user.click(screen.getByRole('button', { name: 'Sign out' }));
    expect(await screen.findByRole('heading', { name: 'Sign in to Ansiblete' })).toBeInTheDocument();
  });

  it('hides Users nav item and displays localized Access Denied when a Viewer visits /users', async () => {
    fetchMock.mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input.toString();
      if (url.startsWith('/api/v1/projects')) {
        return jsonResponse({ items: [], total: 0 });
      }
      return jsonResponse({ error_code: 'NOT_FOUND', detail: 'Not found' }, 404);
    });

    render(
      <MemoryRouter initialEntries={['/users']}>
        <AppRoutes initialUser={VIEWER_USER} />
      </MemoryRouter>
    );

    expect(
      await screen.findByRole('heading', { name: 'You do not have permission to view this page' })
    ).toBeInTheDocument();
    expect(screen.getByText('Required role: Admin')).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'Users' })).not.toBeInTheDocument();
    await waitFor(() => {
      const calledUrls = fetchMock.mock.calls.map(([input]) =>
        typeof input === 'string' ? input : input.toString()
      );
      expect(calledUrls.some((u) => u.startsWith('/api/v1/users'))).toBe(false);
    });
  });
});
