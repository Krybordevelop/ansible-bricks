import fs from 'node:fs';
import path from 'node:path';
import { expect, type Page, type Route } from '@playwright/test';
import type { PatResponse, UserResponse, UserRole } from '../../src/types/api';

export interface MockApiState {
  sessionUser: UserResponse | null;
  users: UserResponse[];
  tokens: PatResponse[];
  tokenCounter: number;
  userCounter: number;
}

export const SEED_ADMIN: UserResponse = {
  id: '11111111-1111-1111-1111-111111111111',
  username: 'admin',
  email: 'admin@example.com',
  role: 'admin',
  is_active: true,
  created_at: '2026-01-01T08:00:00Z',
  updated_at: '2026-01-01T08:00:00Z',
};

export const SEED_OPERATOR: UserResponse = {
  id: '22222222-2222-2222-2222-222222222222',
  username: 'ops.jane',
  email: 'jane@example.com',
  role: 'operator',
  is_active: true,
  created_at: '2026-01-03T10:15:00Z',
  updated_at: '2026-01-03T10:15:00Z',
};

export const SEED_VIEWER: UserResponse = {
  id: '33333333-3333-3333-3333-333333333333',
  username: 'viewer.alex',
  email: 'alex@example.com',
  role: 'viewer',
  is_active: true,
  created_at: '2026-01-04T12:00:00Z',
  updated_at: '2026-01-04T12:00:00Z',
};

export const SEED_TOKENS: PatResponse[] = [
  {
    id: 'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa',
    user_id: SEED_ADMIN.id,
    name: 'ci-deploy',
    token_prefix: 'ans_pat_ci01',
    expires_at: '2030-06-01T00:00:00Z',
    last_used_at: '2026-01-12T14:30:00Z',
    revoked_at: null,
    created_at: '2026-01-02T09:00:00Z',
  },
  {
    id: 'bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb',
    user_id: SEED_ADMIN.id,
    name: 'legacy-inventory-sync',
    token_prefix: 'ans_pat_old9',
    expires_at: '2025-01-01T00:00:00Z',
    last_used_at: null,
    revoked_at: null,
    created_at: '2024-06-01T09:00:00Z',
  },
  {
    id: 'cccccccc-cccc-cccc-cccc-cccccccccccc',
    user_id: SEED_ADMIN.id,
    name: 'retired-runner',
    token_prefix: 'ans_pat_rev2',
    expires_at: null,
    last_used_at: null,
    revoked_at: '2026-01-05T18:00:00Z',
    created_at: '2026-01-01T11:00:00Z',
  },
];

export interface HealthMonitor {
  consoleErrors: string[];
  pageErrors: string[];
  failedRequests: string[];
  assertClean: () => void;
}

export function attachHealthMonitor(
  page: Page,
  options: { allowExpected401Refresh?: boolean } = {}
): HealthMonitor {
  const consoleErrors: string[] = [];
  const pageErrors: string[] = [];
  const failedRequests: string[] = [];

  page.on('console', (msg) => {
    if (msg.type() === 'error') {
      const text = msg.text();
      if (
        options.allowExpected401Refresh &&
        text.includes('401 (Unauthorized)') &&
        text.includes('Failed to load resource')
      ) {
        return;
      }
      consoleErrors.push(text);
    }
  });

  page.on('pageerror', (err) => {
    pageErrors.push(err.message);
  });

  page.on('requestfailed', (req) => {
    failedRequests.push(`${req.method()} ${req.url()} (${req.failure()?.errorText ?? 'failed'})`);
  });

  page.on('response', (res) => {
    if (res.status() >= 400) {
      if (
        options.allowExpected401Refresh &&
        res.status() === 401 &&
        res.url().endsWith('/api/v1/auth/refresh')
      ) {
        return;
      }
      failedRequests.push(`${res.status()} ${res.url()}`);
    }
  });

  return {
    consoleErrors,
    pageErrors,
    failedRequests,
    assertClean() {
      expect(consoleErrors, 'Expected zero console errors').toEqual([]);
      expect(pageErrors, 'Expected zero uncaught page errors').toEqual([]);
      expect(failedRequests, 'Expected zero unexpected failed network requests').toEqual([]);
    },
  };
}

export async function maybeCaptureScreenshot(page: Page, filename: string): Promise<void> {
  const artifactDir = process.env.CONVEYOR_ARTIFACT_DIR;
  if (!artifactDir) {
    return;
  }
  fs.mkdirSync(artifactDir, { recursive: true });
  await page.screenshot({
    path: path.join(artifactDir, filename),
    fullPage: true,
  });
}

function fulfillJson(route: Route, body: unknown, status = 200): Promise<void> {
  return route.fulfill({
    status,
    contentType: 'application/json',
    body: JSON.stringify(body),
  });
}

export async function setupMockApi(
  page: Page,
  initialSessionUser: UserResponse | null = null
): Promise<MockApiState> {
  const state: MockApiState = {
    sessionUser: initialSessionUser ? { ...initialSessionUser } : null,
    users: [{ ...SEED_ADMIN }, { ...SEED_OPERATOR }, { ...SEED_VIEWER }],
    tokens: SEED_TOKENS.map((t) => ({ ...t })),
    tokenCounter: 100,
    userCounter: 100,
  };

  await page.route('**/api/v1/**', async (route) => {
    const req = route.request();
    const url = new URL(req.url());
    const pathname = url.pathname;
    const method = req.method();

    if (pathname === '/api/v1/health' && method === 'GET') {
      return fulfillJson(route, {
        status: 'ok',
        service: 'ansiblete-backend',
        version: '0.1.0',
      });
    }

    if (pathname === '/api/v1/auth/login' && method === 'POST') {
      const body = req.postDataJSON() as { identifier: string; password: string };
      const matched = state.users.find(
        (u) =>
          u.username === body.identifier ||
          u.email.toLowerCase() === body.identifier.toLowerCase()
      );
      if (!matched || body.password !== 'AnsibletePass123!') {
        return fulfillJson(
          route,
          {
            error_code: 'AUTH_INVALID_CREDENTIALS',
            detail: 'Invalid username/email or password.',
          },
          401
        );
      }
      if (!matched.is_active) {
        return fulfillJson(
          route,
          {
            error_code: 'AUTH_USER_INACTIVE',
            detail: 'User account is inactive.',
          },
          401
        );
      }
      state.sessionUser = { ...matched };
      return fulfillJson(route, {
        access_token: `mock-jwt-${matched.username}`,
        token_type: 'bearer',
        expires_in: 900,
        user: matched,
      });
    }

    if (pathname === '/api/v1/auth/refresh' && method === 'POST') {
      if (!state.sessionUser) {
        return fulfillJson(
          route,
          {
            error_code: 'AUTH_REFRESH_MISSING',
            detail: 'Refresh token cookie is missing.',
          },
          401
        );
      }
      return fulfillJson(route, {
        access_token: `mock-refreshed-jwt-${state.sessionUser.username}`,
        token_type: 'bearer',
        expires_in: 900,
        user: state.sessionUser,
      });
    }

    if (pathname === '/api/v1/auth/logout' && method === 'POST') {
      state.sessionUser = null;
      return route.fulfill({ status: 204 });
    }

    if (pathname === '/api/v1/auth/me' && method === 'GET') {
      if (!state.sessionUser) {
        return fulfillJson(
          route,
          { error_code: 'AUTH_TOKEN_MISSING', detail: 'Missing credentials.' },
          401
        );
      }
      return fulfillJson(route, { ...state.sessionUser, auth_method: 'jwt' });
    }

    // Users endpoints (Admin only)
    if (pathname === '/api/v1/users' && method === 'GET') {
      if (!state.sessionUser) {
        return fulfillJson(route, { error_code: 'AUTH_TOKEN_MISSING', detail: 'Unauthorized' }, 401);
      }
      if (state.sessionUser.role !== 'admin') {
        return fulfillJson(
          route,
          { error_code: 'AUTH_INSUFFICIENT_ROLE', detail: 'Admin required.' },
          403
        );
      }

      const roleParam = url.searchParams.get('role');
      const activeParam = url.searchParams.get('is_active');
      const searchParam = url.searchParams.get('search')?.toLowerCase() ?? '';

      const filtered = state.users.filter((u) => {
        if (roleParam && u.role !== roleParam) return false;
        if (activeParam === 'true' && !u.is_active) return false;
        if (activeParam === 'false' && u.is_active) return false;
        if (
          searchParam &&
          !u.username.toLowerCase().includes(searchParam) &&
          !u.email.toLowerCase().includes(searchParam)
        ) {
          return false;
        }
        return true;
      });
      return fulfillJson(route, { items: filtered, total: filtered.length });
    }

    if (pathname === '/api/v1/users' && method === 'POST') {
      if (!state.sessionUser || state.sessionUser.role !== 'admin') {
        return fulfillJson(
          route,
          { error_code: 'AUTH_INSUFFICIENT_ROLE', detail: 'Admin required.' },
          403
        );
      }
      const body = req.postDataJSON() as {
        username: string;
        email: string;
        password: string;
        role: UserRole;
        is_active?: boolean;
      };
      const exists = state.users.some(
        (u) =>
          u.username === body.username ||
          u.email.toLowerCase() === body.email.toLowerCase()
      );
      if (exists) {
        return fulfillJson(
          route,
          { error_code: 'USER_CONFLICT', detail: 'User already exists.' },
          409
        );
      }
      state.userCounter += 1;
      const now = new Date().toISOString();
      const created: UserResponse = {
        id: `44444444-4444-4444-4444-444444440${state.userCounter}`,
        username: body.username,
        email: body.email.toLowerCase(),
        role: body.role,
        is_active: body.is_active ?? true,
        created_at: now,
        updated_at: now,
      };
      state.users = [created, ...state.users];
      return fulfillJson(route, created, 201);
    }

    if (pathname.startsWith('/api/v1/users/') && method === 'PATCH') {
      if (!state.sessionUser || state.sessionUser.role !== 'admin') {
        return fulfillJson(
          route,
          { error_code: 'AUTH_INSUFFICIENT_ROLE', detail: 'Admin required.' },
          403
        );
      }
      const userId = pathname.split('/').pop()!;
      const target = state.users.find((u) => u.id === userId);
      if (!target) {
        return fulfillJson(route, { error_code: 'USER_NOT_FOUND', detail: 'Not found' }, 404);
      }
      const body = req.postDataJSON() as {
        email?: string;
        role?: UserRole;
        is_active?: boolean;
        password?: string;
      };
      if (
        target.id === state.sessionUser.id &&
        (body.is_active === false || (body.role !== undefined && body.role !== 'admin'))
      ) {
        return fulfillJson(
          route,
          { error_code: 'USER_SELF_ACTION_FORBIDDEN', detail: 'Forbidden self action.' },
          400
        );
      }
      const updated: UserResponse = {
        ...target,
        email: body.email ?? target.email,
        role: body.role ?? target.role,
        is_active: body.is_active ?? target.is_active,
        updated_at: new Date().toISOString(),
      };
      state.users = state.users.map((u) => (u.id === userId ? updated : u));
      if (state.sessionUser.id === userId) {
        state.sessionUser = { ...updated };
      }
      return fulfillJson(route, updated, 200);
    }

    if (pathname.startsWith('/api/v1/users/') && method === 'DELETE') {
      if (!state.sessionUser || state.sessionUser.role !== 'admin') {
        return fulfillJson(
          route,
          { error_code: 'AUTH_INSUFFICIENT_ROLE', detail: 'Admin required.' },
          403
        );
      }
      const userId = pathname.split('/').pop()!;
      const target = state.users.find((u) => u.id === userId);
      if (!target) {
        return fulfillJson(route, { error_code: 'USER_NOT_FOUND', detail: 'Not found' }, 404);
      }
      if (target.id === state.sessionUser.id) {
        return fulfillJson(
          route,
          { error_code: 'USER_SELF_ACTION_FORBIDDEN', detail: 'Cannot deactivate self.' },
          400
        );
      }
      const deactivated: UserResponse = {
        ...target,
        is_active: false,
        updated_at: new Date().toISOString(),
      };
      state.users = state.users.map((u) => (u.id === userId ? deactivated : u));
      return fulfillJson(route, deactivated, 200);
    }

    // Tokens endpoints
    if (pathname === '/api/v1/tokens' && method === 'GET') {
      if (!state.sessionUser) {
        return fulfillJson(route, { error_code: 'AUTH_TOKEN_MISSING', detail: 'Unauthorized' }, 401);
      }
      const owned = state.tokens.filter((t) => t.user_id === state.sessionUser!.id);
      return fulfillJson(route, { items: owned, total: owned.length });
    }

    if (pathname === '/api/v1/tokens' && method === 'POST') {
      if (!state.sessionUser) {
        return fulfillJson(route, { error_code: 'AUTH_TOKEN_MISSING', detail: 'Unauthorized' }, 401);
      }
      const body = req.postDataJSON() as { name: string; expires_in_days?: number | null };
      state.tokenCounter += 1;
      const now = new Date();
      const expiresAt =
        body.expires_in_days != null
          ? new Date(now.getTime() + body.expires_in_days * 86_400_000).toISOString()
          : null;
      const prefix = `ans_pat_e${state.tokenCounter}`;
      const plaintext = `${prefix}_secretvalue_abcdef1234567890`;
      const created: PatResponse = {
        id: `dddddddd-dddd-dddd-dddd-dddddddd0${state.tokenCounter}`,
        user_id: state.sessionUser.id,
        name: body.name.trim(),
        token_prefix: prefix,
        expires_at: expiresAt,
        last_used_at: null,
        revoked_at: null,
        created_at: now.toISOString(),
      };
      state.tokens = [created, ...state.tokens];
      return fulfillJson(route, { ...created, token: plaintext }, 201);
    }

    if (pathname.startsWith('/api/v1/tokens/') && method === 'DELETE') {
      if (!state.sessionUser) {
        return fulfillJson(route, { error_code: 'AUTH_TOKEN_MISSING', detail: 'Unauthorized' }, 401);
      }
      const tokenId = pathname.split('/').pop()!;
      const target = state.tokens.find((t) => t.id === tokenId);
      if (!target) {
        return fulfillJson(route, { error_code: 'PAT_NOT_FOUND', detail: 'Not found' }, 404);
      }
      state.tokens = state.tokens.map((t) =>
        t.id === tokenId ? { ...t, revoked_at: new Date().toISOString() } : t
      );
      return route.fulfill({ status: 204 });
    }

    return fulfillJson(route, { error_code: 'NOT_FOUND', detail: 'Route not mocked' }, 404);
  });

  return state;
}
