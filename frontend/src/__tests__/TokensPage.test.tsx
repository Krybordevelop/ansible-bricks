import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import '../i18n';
import { AppRoutes } from '../App';
import { resetApiClientState, setAccessToken } from '../lib/api-client';
import type { PatResponse, UserResponse } from '../types/api';

const OPERATOR_USER: UserResponse = {
  id: '22222222-2222-2222-2222-222222222222',
  username: 'ops.jane',
  email: 'jane@example.com',
  role: 'operator',
  is_active: true,
  created_at: '2026-01-05T10:30:00Z',
  updated_at: '2026-01-05T10:30:00Z',
};

const ACTIVE_TOKEN: PatResponse = {
  id: 'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa',
  user_id: OPERATOR_USER.id,
  name: 'ci-runner',
  token_prefix: 'ans_pat_abcd',
  expires_at: '2030-01-01T00:00:00Z',
  last_used_at: '2026-01-10T08:00:00Z',
  revoked_at: null,
  created_at: '2026-01-06T00:00:00Z',
};

const EXPIRED_TOKEN: PatResponse = {
  id: 'bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb',
  user_id: OPERATOR_USER.id,
  name: 'old-script',
  token_prefix: 'ans_pat_efgh',
  expires_at: '2025-01-01T00:00:00Z',
  last_used_at: null,
  revoked_at: null,
  created_at: '2024-12-01T00:00:00Z',
};

const REVOKED_TOKEN: PatResponse = {
  id: 'cccccccc-cccc-cccc-cccc-cccccccccccc',
  user_id: OPERATOR_USER.id,
  name: 'compromised-key',
  token_prefix: 'ans_pat_ijkl',
  expires_at: null,
  last_used_at: null,
  revoked_at: '2026-01-08T00:00:00Z',
  created_at: '2026-01-07T00:00:00Z',
};

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

describe('TokensPage (PAT listing, one-time secret dialog, and revocation)', () => {
  const fetchMock = vi.fn<typeof fetch>();

  beforeEach(() => {
    resetApiClientState();
    setAccessToken('operator-jwt');
    fetchMock.mockReset();
    vi.stubGlobal('fetch', fetchMock);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('lists active/expired/revoked PATs, shows one-time secret once upon creation, and revokes tokens', async () => {
    const user = userEvent.setup();
    const writeTextMock = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, 'clipboard', {
      value: { writeText: writeTextMock },
      configurable: true,
    });

    let tokensDb: PatResponse[] = [ACTIVE_TOKEN, EXPIRED_TOKEN, REVOKED_TOKEN];
    const generatedSecret = 'ans_pat_newtoken_supersecret_999999';

    fetchMock.mockImplementation(async (input, init) => {
      const url = typeof input === 'string' ? input : input.toString();
      const method = init?.method ?? 'GET';

      if (url.startsWith('/api/v1/projects') && method === 'GET') {
        return jsonResponse({ items: [], total: 0 });
      }

      if (url === '/api/v1/tokens' && method === 'GET') {
        return jsonResponse({ items: tokensDb, total: tokensDb.length });
      }

      if (url === '/api/v1/tokens' && method === 'POST') {
        const body = JSON.parse(String(init?.body)) as {
          name: string;
          expires_in_days: number | null;
        };
        const created: PatResponse = {
          id: 'dddddddd-dddd-dddd-dddd-dddddddddddd',
          user_id: OPERATOR_USER.id,
          name: body.name,
          token_prefix: 'ans_pat_newt',
          expires_at: body.expires_in_days ? '2030-06-01T00:00:00Z' : null,
          last_used_at: null,
          revoked_at: null,
          created_at: '2026-02-01T00:00:00Z',
        };
        tokensDb = [created, ...tokensDb];
        return jsonResponse({ ...created, token: generatedSecret }, 201);
      }

      if (url.startsWith('/api/v1/tokens/') && method === 'DELETE') {
        const id = url.split('/').pop()!;
        tokensDb = tokensDb.map((t) =>
          t.id === id ? { ...t, revoked_at: '2026-02-02T00:00:00Z' } : t
        );
        return new Response(null, { status: 204 });
      }

      return jsonResponse({ error_code: 'NOT_FOUND', detail: 'Not found' }, 404);
    });

    render(
      <MemoryRouter initialEntries={['/settings/tokens']}>
        <AppRoutes initialUser={OPERATOR_USER} />
      </MemoryRouter>
    );

    expect(await screen.findByText('ci-runner')).toBeInTheDocument();
    expect(screen.getByText('ans_pat_abcd')).toBeInTheDocument();
    expect(within(screen.getByText('ci-runner').closest('tr')!).getByText('Active')).toBeInTheDocument();
    expect(within(screen.getByText('old-script').closest('tr')!).getByText('Expired')).toBeInTheDocument();
    const revokedRow = screen.getByText('compromised-key').closest('tr')!;
    expect(within(revokedRow).getByRole('button', { name: 'Revoked' })).toBeDisabled();

    // Create a new token
    await user.click(screen.getByRole('button', { name: 'Create token' }));
    const createDialog = await screen.findByRole('dialog');
    await user.type(within(createDialog).getByLabelText('Token name'), 'deploy-bot');
    await user.selectOptions(within(createDialog).getByLabelText('Expiration'), '90');
    await user.click(within(createDialog).getByRole('button', { name: 'Generate token' }));

    // One-time secret dialog opens immediately with plaintext secret
    const secretDialog = await screen.findByRole('dialog');
    expect(
      within(secretDialog).getByText('This token will only be shown once')
    ).toBeInTheDocument();
    const secretInput = within(secretDialog).getByLabelText(
      'Personal access token'
    ) as HTMLInputElement;
    expect(secretInput.value).toBe(generatedSecret);

    // Copy to clipboard
    await user.click(within(secretDialog).getByRole('button', { name: 'Copy token' }));
    expect(writeTextMock).toHaveBeenCalledWith(generatedSecret);
    expect(
      await within(secretDialog).findByRole('button', { name: 'Copied to clipboard' })
    ).toBeInTheDocument();

    // Acknowledge closes dialog and clears plaintext completely
    await user.click(within(secretDialog).getByRole('button', { name: 'I have saved this token' }));
    expect(screen.queryByDisplayValue(generatedSecret)).not.toBeInTheDocument();
    expect(await screen.findByText('deploy-bot')).toBeInTheDocument();

    // Revoke ci-runner
    const ciRow = screen.getByText('ci-runner').closest('tr')!;
    await user.click(within(ciRow).getByRole('button', { name: 'Revoke' }));
    const revokeDialog = await screen.findByRole('dialog');
    await user.click(within(revokeDialog).getByRole('button', { name: 'Revoke token' }));

    expect(
      await screen.findByText('Personal access token ci-runner revoked.')
    ).toBeInTheDocument();
    expect(
      within(screen.getByText('ci-runner').closest('tr')!).getByRole('button', { name: 'Revoked' })
    ).toBeDisabled();
  });
});
