import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import {
  authApi,
  clearAccessToken,
  getAccessToken,
  registerSessionHandlers,
  resetApiClientState,
  setAccessToken,
  tokensApi,
  usersApi,
} from '../lib/api-client';
import { ApiError } from '../lib/errors';
import type { AuthTokenResponse, UserResponse } from '../types/api';

const ADMIN_USER: UserResponse = {
  id: '11111111-1111-1111-1111-111111111111',
  username: 'admin',
  email: 'admin@example.com',
  role: 'admin',
  is_active: true,
  created_at: '2026-01-01T00:00:00Z',
  updated_at: '2026-01-01T00:00:00Z',
};

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

describe('api-client', () => {
  const fetchMock = vi.fn<typeof fetch>();

  beforeEach(() => {
    resetApiClientState();
    localStorage.clear();
    sessionStorage.clear();
    fetchMock.mockReset();
    vi.stubGlobal('fetch', fetchMock);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('stores JWT strictly in memory and never in localStorage or sessionStorage', async () => {
    const tokenPayload: AuthTokenResponse = {
      access_token: 'jwt-in-memory-secret',
      token_type: 'bearer',
      expires_in: 900,
      user: ADMIN_USER,
    };
    fetchMock.mockResolvedValueOnce(jsonResponse(tokenPayload, 200));

    const session = await authApi.login({ identifier: 'admin', password: 'super-secret-password' });

    expect(session.access_token).toBe('jwt-in-memory-secret');
    expect(getAccessToken()).toBe('jwt-in-memory-secret');
    expect(localStorage.length).toBe(0);
    expect(sessionStorage.length).toBe(0);

    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe('/api/v1/auth/login');
    expect(init?.credentials).toBe('include');
    expect(init?.method).toBe('POST');
  });

  it('performs single-flight 401 refresh and retries concurrent protected requests once', async () => {
    setAccessToken('expired-jwt');
    let refreshCalls = 0;

    fetchMock.mockImplementation(async (input, init) => {
      const url = typeof input === 'string' ? input : input.toString();
      const authHeader = new Headers(init?.headers).get('Authorization');

      if (url === '/api/v1/auth/refresh') {
        refreshCalls += 1;
        await new Promise((resolve) => setTimeout(resolve, 15));
        return jsonResponse({
          access_token: 'fresh-jwt',
          token_type: 'bearer',
          expires_in: 900,
          user: ADMIN_USER,
        });
      }

      if (authHeader === 'Bearer expired-jwt') {
        return jsonResponse(
          { error_code: 'AUTH_TOKEN_EXPIRED', detail: 'Access token has expired.' },
          401
        );
      }

      if (url.startsWith('/api/v1/users')) {
        return jsonResponse({ items: [ADMIN_USER], total: 1 });
      }
      if (url.startsWith('/api/v1/tokens')) {
        return jsonResponse({ items: [], total: 0 });
      }
      return jsonResponse({ error_code: 'NOT_FOUND', detail: 'Not found' }, 404);
    });

    const onRefreshed = vi.fn();
    registerSessionHandlers({ onRefreshed });

    const [usersRes, tokensRes] = await Promise.all([usersApi.list(), tokensApi.list()]);

    expect(refreshCalls).toBe(1);
    expect(usersRes.total).toBe(1);
    expect(tokensRes.total).toBe(0);
    expect(getAccessToken()).toBe('fresh-jwt');
    expect(onRefreshed).toHaveBeenCalledTimes(1);
  });

  it('clears memory token and notifies handler when refresh fails without infinite retries', async () => {
    setAccessToken('expired-jwt');
    const onExpired = vi.fn();
    registerSessionHandlers({ onExpired });

    fetchMock.mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input.toString();
      if (url === '/api/v1/auth/refresh') {
        return jsonResponse(
          { error_code: 'AUTH_REFRESH_EXPIRED', detail: 'Refresh token has expired.' },
          401
        );
      }
      return jsonResponse(
        { error_code: 'AUTH_TOKEN_EXPIRED', detail: 'Access token has expired.' },
        401
      );
    });

    await expect(usersApi.list()).rejects.toMatchObject({
      name: 'ApiError',
      status: 401,
      errorCode: 'AUTH_REFRESH_EXPIRED',
    });

    expect(getAccessToken()).toBeNull();
    expect(onExpired).toHaveBeenCalledTimes(1);
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it('does not trigger refresh retry on /auth/login 401 errors', async () => {
    fetchMock.mockResolvedValueOnce(
      jsonResponse(
        { error_code: 'AUTH_INVALID_CREDENTIALS', detail: 'Invalid credentials.' },
        401
      )
    );

    await expect(
      authApi.login({ identifier: 'admin', password: 'wrong-password' })
    ).rejects.toBeInstanceOf(ApiError);

    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it('calls POST /api/v1/auth/logout with credentials include and clears memory token', async () => {
    setAccessToken('active-jwt');
    fetchMock.mockResolvedValueOnce(new Response(null, { status: 204 }));

    await authApi.logout();

    expect(getAccessToken()).toBeNull();
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe('/api/v1/auth/logout');
    expect(init?.method).toBe('POST');
    expect(init?.credentials).toBe('include');

    clearAccessToken();
  });
});
