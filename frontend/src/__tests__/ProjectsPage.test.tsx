import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import '../i18n';
import { AppRoutes } from '../App';
import { resetApiClientState, setAccessToken } from '../lib/api-client';
import type { ProjectDetailResponse, ProjectLayoutStatus, UserResponse } from '../types/api';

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

const HEALTHY_LAYOUT: ProjectLayoutStatus = {
  root_exists: true,
  ansible_cfg: true,
  inventory: true,
  group_vars: true,
  host_vars: true,
  playbooks: true,
  roles: true,
};

const SEED_PROJECT: ProjectDetailResponse = {
  id: 'aaaa1111-1111-1111-1111-111111111111',
  slug: 'prod-infra',
  name: 'Production Infrastructure',
  description: 'Core production fleet',
  default_inventory: 'inventory/hosts.yml',
  git_remote_url: 'https://github.com/org/prod-infra.git',
  created_by: ADMIN_USER.id,
  created_at: '2026-01-01T00:00:00Z',
  updated_at: '2026-01-05T00:00:00Z',
  layout: HEALTHY_LAYOUT,
};

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

describe('ProjectsPage (Projects CRUD, layout status, Project Switcher, and RBAC)', () => {
  const fetchMock = vi.fn<typeof fetch>();

  beforeEach(() => {
    resetApiClientState();
    localStorage.clear();
    sessionStorage.clear();
    setAccessToken('test-jwt');
    fetchMock.mockReset();
    vi.stubGlobal('fetch', fetchMock);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('allows Admin to list, create, edit, and delete projects with delete_files warning and syncs Project Switcher in memory', async () => {
    const user = userEvent.setup();
    let projectsDb: ProjectDetailResponse[] = [SEED_PROJECT];
    const deleteUrls: string[] = [];

    fetchMock.mockImplementation(async (input, init) => {
      const url = typeof input === 'string' ? input : input.toString();
      const method = init?.method ?? 'GET';

      if (url.startsWith('/api/v1/projects') && method === 'GET') {
        const parsed = new URL(url, 'http://localhost');
        if (parsed.pathname === '/api/v1/projects') {
          const items = projectsDb.map((p) => {
            const { layout: _layout, ...summary } = p;
            void _layout;
            return summary;
          });
          return jsonResponse({ items, total: items.length });
        }
        const projectId = parsed.pathname.split('/').pop()!;
        const match = projectsDb.find((p) => p.id === projectId);
        return match
          ? jsonResponse(match)
          : jsonResponse({ error_code: 'PROJECT_NOT_FOUND', detail: 'Not found' }, 404);
      }

      if (url === '/api/v1/projects' && method === 'POST') {
        const body = JSON.parse(String(init?.body)) as {
          slug: string;
          name: string;
          description: string | null;
          default_inventory: string | null;
          git_remote_url: string | null;
        };
        if (projectsDb.some((p) => p.slug === body.slug)) {
          return jsonResponse(
            { error_code: 'PROJECT_SLUG_CONFLICT', detail: 'Conflict' },
            409
          );
        }
        const created: ProjectDetailResponse = {
          id: 'bbbb2222-2222-2222-2222-222222222222',
          slug: body.slug,
          name: body.name,
          description: body.description,
          default_inventory: body.default_inventory,
          git_remote_url: body.git_remote_url,
          created_by: ADMIN_USER.id,
          created_at: '2026-02-01T00:00:00Z',
          updated_at: '2026-02-01T00:00:00Z',
          layout: HEALTHY_LAYOUT,
        };
        projectsDb = [created, ...projectsDb];
        return jsonResponse(created, 201);
      }

      if (url.startsWith('/api/v1/projects/') && method === 'PATCH') {
        const projectId = url.split('/').pop()!;
        const body = JSON.parse(String(init?.body)) as {
          name?: string;
          description?: string | null;
        };
        projectsDb = projectsDb.map((p) =>
          p.id === projectId
            ? { ...p, name: body.name ?? p.name, description: body.description ?? p.description }
            : p
        );
        return jsonResponse(projectsDb.find((p) => p.id === projectId)!);
      }

      if (url.startsWith('/api/v1/projects/') && method === 'DELETE') {
        deleteUrls.push(url);
        const parsed = new URL(url, 'http://localhost');
        const projectId = parsed.pathname.split('/').pop()!;
        projectsDb = projectsDb.filter((p) => p.id !== projectId);
        return new Response(null, { status: 204 });
      }

      return jsonResponse({ error_code: 'NOT_FOUND', detail: 'Not found' }, 404);
    });

    render(
      <MemoryRouter initialEntries={['/projects']}>
        <AppRoutes initialUser={ADMIN_USER} />
      </MemoryRouter>
    );

    expect(await screen.findByText('prod-infra')).toBeInTheDocument();
    expect(await screen.findByText('Layout ready')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Open Inventory' })).toHaveAttribute(
      'href',
      `/projects/${SEED_PROJECT.id}/inventory`
    );

    // Top-bar Project Switcher is wired and strictly in-memory
    const switcher = screen.getByLabelText('Active project') as HTMLSelectElement;
    expect(switcher).not.toBeDisabled();
    expect(switcher.value).toBe(SEED_PROJECT.id);
    expect(localStorage.length).toBe(0);
    expect(sessionStorage.length).toBe(0);

    // Create a new project
    await user.click(screen.getByRole('button', { name: 'Create project' }));
    const createDialog = await screen.findByRole('dialog');
    await user.type(within(createDialog).getByLabelText('Project name'), 'Staging Cluster');
    expect(within(createDialog).getByLabelText('Project slug')).toHaveValue('staging-cluster');
    await user.click(within(createDialog).getByRole('button', { name: 'Create project' }));

    expect(await screen.findByText('Project Staging Cluster was created.')).toBeInTheDocument();
    expect(await screen.findByText('staging-cluster')).toBeInTheDocument();

    // Edit the newly created project (slug disabled)
    const editButtons = screen.getAllByRole('button', { name: 'Edit' });
    await user.click(editButtons[0]);
    const editDialog = await screen.findByRole('dialog');
    expect(within(editDialog).getByLabelText('Project slug')).toBeDisabled();
    const nameInput = within(editDialog).getByLabelText('Project name');
    await user.clear(nameInput);
    await user.type(nameInput, 'Staging EU Cluster');
    await user.click(within(editDialog).getByRole('button', { name: 'Save changes' }));
    expect(await screen.findByText('Project Staging EU Cluster was updated.')).toBeInTheDocument();

    // Delete with delete_files enabled shows permanent data-loss warning
    const deleteButtons = screen.getAllByRole('button', { name: 'Delete' });
    await user.click(deleteButtons[0]);
    const deleteDialog = await screen.findByRole('dialog');
    await user.click(
      within(deleteDialog).getByLabelText('Also permanently delete project files from disk')
    );
    expect(within(deleteDialog).getByText(/Permanent data loss warning/i)).toBeInTheDocument();
    await user.click(within(deleteDialog).getByRole('button', { name: 'Delete project' }));

    expect(await screen.findByText('Project Staging EU Cluster was deleted.')).toBeInTheDocument();
    expect(deleteUrls).toEqual([
      '/api/v1/projects/bbbb2222-2222-2222-2222-222222222222?delete_files=true',
    ]);
  });

  it.each([
    ['Operator', OPERATOR_USER],
    ['Viewer', VIEWER_USER],
  ])('enforces strict read-only UI on /projects for %s', async (_label, roleUser) => {
    fetchMock.mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input.toString();
      if (url.startsWith('/api/v1/projects/')) {
        return jsonResponse(SEED_PROJECT);
      }
      if (url.startsWith('/api/v1/projects')) {
        const { layout: _layout, ...summary } = SEED_PROJECT;
        void _layout;
        return jsonResponse({ items: [summary], total: 1 });
      }
      return jsonResponse({ error_code: 'NOT_FOUND', detail: 'Not found' }, 404);
    });

    render(
      <MemoryRouter initialEntries={['/projects']}>
        <AppRoutes initialUser={roleUser} />
      </MemoryRouter>
    );

    expect(await screen.findByText('prod-infra')).toBeInTheDocument();
    expect(
      screen.getByText(/Project creation, editing, and deletion require the Admin role/i)
    ).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Create project' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Edit' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Delete' })).not.toBeInTheDocument();
  });
});
