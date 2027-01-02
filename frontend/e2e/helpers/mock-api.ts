import fs from 'node:fs';
import path from 'node:path';
import { expect, type Page, type Route } from '@playwright/test';
import { stringify } from 'yaml';
import type {
  CredentialKind,
  CredentialResponse,
  EffectiveVarsResponse,
  InventoryEdge,
  InventoryGroupNode,
  InventoryHostNode,
  InventoryTopologyResponse,
  InventoryVarsFileResponse,
  PatResponse,
  ProjectDetailResponse,
  ProjectLayoutStatus,
  UserResponse,
  UserRole,
  VariableProvenanceEntry,
  VarOverrideEntry,
  VarSourceLayer,
} from '../../src/types/api';

interface MockInventoryState {
  inventoryPath: string;
  groups: InventoryGroupNode[];
  hosts: InventoryHostNode[];
  groupVarsFiles: Record<string, Record<string, unknown>>;
  hostVarsFiles: Record<string, Record<string, unknown>>;
}

export interface MockApiState {
  sessionUser: UserResponse | null;
  users: UserResponse[];
  tokens: PatResponse[];
  projects: ProjectDetailResponse[];
  credentials: CredentialResponse[];
  inventories: Record<string, MockInventoryState>;
  tokenCounter: number;
  userCounter: number;
  projectCounter: number;
  credentialCounter: number;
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

const HEALTHY_LAYOUT: ProjectLayoutStatus = {
  root_exists: true,
  ansible_cfg: true,
  inventory: true,
  group_vars: true,
  host_vars: true,
  playbooks: true,
  roles: true,
};

export const SEED_PROJECTS: ProjectDetailResponse[] = [
  {
    id: '10000000-0000-0000-0000-000000000001',
    slug: 'prod-infra',
    name: 'Production Infrastructure',
    description: 'Core web, database, and edge server automation',
    default_inventory: 'inventory/hosts.yml',
    git_remote_url: 'https://github.com/ansiblete/prod-infra.git',
    created_by: SEED_ADMIN.id,
    created_at: '2026-01-02T08:00:00Z',
    updated_at: '2026-01-12T10:30:00Z',
    layout: { ...HEALTHY_LAYOUT },
  },
  {
    id: '10000000-0000-0000-0000-000000000002',
    slug: 'staging-cluster',
    name: 'Staging Cluster',
    description: 'Pre-release verification environment',
    default_inventory: 'inventory/hosts.yml',
    git_remote_url: null,
    created_by: SEED_ADMIN.id,
    created_at: '2026-01-04T09:00:00Z',
    updated_at: '2026-01-10T15:00:00Z',
    layout: { ...HEALTHY_LAYOUT, roles: false },
  },
];

export const SEED_CREDENTIALS: CredentialResponse[] = [
  {
    id: '20000000-0000-0000-0000-000000000001',
    project_id: SEED_PROJECTS[0].id,
    name: 'prod-deploy-ssh-key',
    kind: 'ssh_key',
    username: 'ansible',
    has_secret: true,
    created_by: SEED_ADMIN.id,
    created_at: '2026-01-03T08:00:00Z',
    updated_at: '2026-01-11T09:00:00Z',
  },
  {
    id: '20000000-0000-0000-0000-000000000002',
    project_id: null,
    name: 'global-vault-password',
    kind: 'vault_password',
    username: null,
    has_secret: true,
    created_by: SEED_ADMIN.id,
    created_at: '2026-01-04T08:00:00Z',
    updated_at: '2026-01-11T10:00:00Z',
  },
  {
    id: '20000000-0000-0000-0000-000000000003',
    project_id: SEED_PROJECTS[1].id,
    name: 'staging-become-pass',
    kind: 'become_password',
    username: 'root',
    has_secret: true,
    created_by: SEED_ADMIN.id,
    created_at: '2026-01-05T08:00:00Z',
    updated_at: '2026-01-11T11:00:00Z',
  },
];

function createSeedInventoryForProd(): MockInventoryState {
  return {
    inventoryPath: 'inventory/hosts.yml',
    groups: [
      {
        name: 'all',
        children: ['prod'],
        hosts: [],
        vars: { env: 'production', http_port: 8080 },
        parent_groups: [],
      },
      {
        name: 'prod',
        children: ['webservers', 'databases'],
        hosts: [],
        vars: { region: 'eu-west-1' },
        parent_groups: ['all'],
      },
      {
        name: 'webservers',
        children: [],
        hosts: ['web-01', 'web-02'],
        vars: { http_port: 80, nginx_workers: 4 },
        parent_groups: ['prod'],
      },
      {
        name: 'databases',
        children: [],
        hosts: ['db-01'],
        vars: { pg_port: 5432 },
        parent_groups: ['prod'],
      },
    ],
    hosts: [
      {
        name: 'web-01',
        groups: ['webservers'],
        vars: { ansible_host: '10.10.1.11' },
      },
      {
        name: 'web-02',
        groups: ['webservers'],
        vars: { ansible_host: '10.10.1.12' },
      },
      {
        name: 'db-01',
        groups: ['databases'],
        vars: { ansible_host: '10.10.2.10' },
      },
    ],
    groupVarsFiles: {
      all: { env: 'production', timezone: 'UTC', http_port: 8080 },
      webservers: { http_port: 8081, tls_enabled: true },
    },
    hostVarsFiles: {
      'web-01': { http_port: 8443, worker_connections: 2048 },
    },
  };
}

function createSeedInventoryForStaging(): MockInventoryState {
  return {
    inventoryPath: 'inventory/hosts.yml',
    groups: [
      {
        name: 'all',
        children: ['staging'],
        hosts: [],
        vars: { env: 'staging' },
        parent_groups: [],
      },
      {
        name: 'staging',
        children: [],
        hosts: ['stg-app-01'],
        vars: { debug_mode: true },
        parent_groups: ['all'],
      },
    ],
    hosts: [
      {
        name: 'stg-app-01',
        groups: ['staging'],
        vars: { ansible_host: '10.20.0.10' },
      },
    ],
    groupVarsFiles: {
      all: { env: 'staging' },
    },
    hostVarsFiles: {},
  };
}

function buildTopologyResponse(inv: MockInventoryState): InventoryTopologyResponse {
  const edges: InventoryEdge[] = [];
  for (const group of inv.groups) {
    for (const child of group.children) {
      edges.push({ source: group.name, target: child, kind: 'group_child' });
    }
    for (const host of group.hosts) {
      edges.push({ source: group.name, target: host, kind: 'group_host' });
    }
  }
  return {
    inventory_path: inv.inventoryPath,
    groups: inv.groups.map((g) => ({
      ...g,
      children: [...g.children],
      hosts: [...g.hosts],
      parent_groups: [...g.parent_groups],
      vars: { ...g.vars },
    })),
    hosts: inv.hosts.map((h) => ({
      ...h,
      groups: [...h.groups],
      vars: { ...h.vars },
    })),
    edges,
  };
}

function computeGroupAncestors(inv: MockInventoryState, startGroups: string[]): string[] {
  const groupByName = new Map(inv.groups.map((g) => [g.name, g]));
  const ordered: string[] = [];
  const visit = (name: string) => {
    if (ordered.includes(name)) return;
    const node = groupByName.get(name);
    if (node) {
      for (const parent of node.parent_groups) {
        visit(parent);
      }
    }
    if (!ordered.includes(name)) {
      ordered.push(name);
    }
  };
  visit('all');
  for (const g of startGroups) {
    visit(g);
  }
  return ordered;
}

function buildEffectiveVars(
  inv: MockInventoryState,
  targetType: 'host' | 'group',
  targetName: string
): EffectiveVarsResponse | null {
  const groupByName = new Map(inv.groups.map((g) => [g.name, g]));
  const hostNode = inv.hosts.find((h) => h.name === targetName);
  const groupNode = groupByName.get(targetName);

  if (targetType === 'host' && !hostNode) {
    return null;
  }
  if (targetType === 'group' && !groupNode) {
    return null;
  }

  const groupChain =
    targetType === 'host'
      ? computeGroupAncestors(inv, hostNode!.groups)
      : computeGroupAncestors(inv, [targetName]);

  const layers: Array<{
    layer: VarSourceLayer;
    sourcePath: string;
    entity: string | null;
    vars: Record<string, unknown>;
  }> = [];

  if (inv.groupVarsFiles.all) {
    layers.push({
      layer: 'group_vars_all',
      sourcePath: 'group_vars/all.yml',
      entity: 'all',
      vars: inv.groupVarsFiles.all,
    });
  }

  const allGroup = groupByName.get('all');
  if (allGroup && Object.keys(allGroup.vars).length > 0) {
    layers.push({
      layer: 'inventory_all',
      sourcePath: inv.inventoryPath,
      entity: 'all',
      vars: allGroup.vars,
    });
  }

  for (const gName of groupChain) {
    if (gName === 'all') continue;
    if (inv.groupVarsFiles[gName]) {
      layers.push({
        layer: 'group_vars',
        sourcePath: `group_vars/${gName}.yml`,
        entity: gName,
        vars: inv.groupVarsFiles[gName],
      });
    }
    const g = groupByName.get(gName);
    if (g && Object.keys(g.vars).length > 0) {
      layers.push({
        layer: 'inventory_group',
        sourcePath: inv.inventoryPath,
        entity: gName,
        vars: g.vars,
      });
    }
  }

  if (targetType === 'host' && hostNode) {
    if (Object.keys(hostNode.vars).length > 0) {
      layers.push({
        layer: 'inventory_host',
        sourcePath: inv.inventoryPath,
        entity: hostNode.name,
        vars: hostNode.vars,
      });
    }
    if (inv.hostVarsFiles[hostNode.name]) {
      layers.push({
        layer: 'host_vars',
        sourcePath: `host_vars/${hostNode.name}.yml`,
        entity: hostNode.name,
        vars: inv.hostVarsFiles[hostNode.name],
      });
    }
  }

  const byKey = new Map<string, VariableProvenanceEntry>();
  for (const item of layers) {
    for (const [key, value] of Object.entries(item.vars)) {
      const existing = byKey.get(key);
      if (existing) {
        const overridden: VarOverrideEntry[] = [
          {
            value: existing.value,
            source_layer: existing.source_layer,
            source_path: existing.source_path,
            source_entity: existing.source_entity,
          },
          ...existing.overridden,
        ];
        byKey.set(key, {
          key,
          value,
          source_layer: item.layer,
          source_path: item.sourcePath,
          source_entity: item.entity,
          overridden,
        });
      } else {
        byKey.set(key, {
          key,
          value,
          source_layer: item.layer,
          source_path: item.sourcePath,
          source_entity: item.entity,
          overridden: [],
        });
      }
    }
  }

  const variables = Array.from(byKey.values()).sort((a, b) => a.key.localeCompare(b.key));
  const effectiveVars: Record<string, unknown> = {};
  for (const entry of variables) {
    effectiveVars[entry.key] = entry.value;
  }

  return {
    target: targetName,
    target_type: targetType,
    inventory_path: inv.inventoryPath,
    group_chain: groupChain,
    effective_vars: effectiveVars,
    variables,
  };
}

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
    projects: SEED_PROJECTS.map((p) => ({ ...p, layout: { ...p.layout } })),
    credentials: SEED_CREDENTIALS.map((c) => ({ ...c })),
    inventories: {
      [SEED_PROJECTS[0].id]: createSeedInventoryForProd(),
      [SEED_PROJECTS[1].id]: createSeedInventoryForStaging(),
    },
    tokenCounter: 100,
    userCounter: 100,
    projectCounter: 100,
    credentialCounter: 100,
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

    // --- Inventory endpoints ---
    const invMatch = pathname.match(/^\/api\/v1\/projects\/([^/]+)\/inventory(?:\/(.*))?$/);
    if (invMatch) {
      if (!state.sessionUser) {
        return fulfillJson(route, { error_code: 'AUTH_TOKEN_MISSING', detail: 'Unauthorized' }, 401);
      }
      const projectId = decodeURIComponent(invMatch[1]);
      const subPath = invMatch[2] ?? '';
      const inv = state.inventories[projectId];
      if (!inv) {
        return fulfillJson(route, { error_code: 'PROJECT_NOT_FOUND', detail: 'Project not found.' }, 404);
      }

      if (subPath === '' && method === 'GET') {
        return fulfillJson(route, buildTopologyResponse(inv));
      }

      const hostVarsEffMatch = subPath.match(/^hosts\/([^/]+)\/vars$/);
      if (hostVarsEffMatch && method === 'GET') {
        const hostName = decodeURIComponent(hostVarsEffMatch[1]);
        const effective = buildEffectiveVars(inv, 'host', hostName);
        if (!effective) {
          return fulfillJson(route, { error_code: 'INVENTORY_HOST_NOT_FOUND', detail: 'Host not found.' }, 404);
        }
        return fulfillJson(route, effective);
      }

      const groupVarsEffMatch = subPath.match(/^groups\/([^/]+)\/vars$/);
      if (groupVarsEffMatch && method === 'GET') {
        const groupName = decodeURIComponent(groupVarsEffMatch[1]);
        const effective = buildEffectiveVars(inv, 'group', groupName);
        if (!effective) {
          return fulfillJson(route, { error_code: 'INVENTORY_GROUP_NOT_FOUND', detail: 'Group not found.' }, 404);
        }
        return fulfillJson(route, effective);
      }

      if (subPath === 'groups' && method === 'POST') {
        if (state.sessionUser.role === 'viewer') {
          return fulfillJson(route, { error_code: 'AUTH_INSUFFICIENT_ROLE', detail: 'Operator+ required.' }, 403);
        }
        const body = req.postDataJSON() as {
          name: string;
          parent_group?: string | null;
          vars?: Record<string, unknown> | null;
        };
        const parent = body.parent_group || 'all';
        const existing = inv.groups.find((g) => g.name === body.name);
        if (existing) {
          existing.vars = { ...existing.vars, ...(body.vars ?? {}) };
          return fulfillJson(route, {
            inventory_path: inv.inventoryPath,
            name: existing.name,
            parent_group: parent,
            vars: existing.vars,
            created: false,
          });
        }
        const newGroup: InventoryGroupNode = {
          name: body.name,
          children: [],
          hosts: [],
          vars: { ...(body.vars ?? {}) },
          parent_groups: body.name === 'all' ? [] : [parent],
        };
        inv.groups.push(newGroup);
        const parentNode = inv.groups.find((g) => g.name === parent);
        if (parentNode && !parentNode.children.includes(body.name)) {
          parentNode.children.push(body.name);
        }
        return fulfillJson(route, {
          inventory_path: inv.inventoryPath,
          name: newGroup.name,
          parent_group: parent,
          vars: newGroup.vars,
          created: true,
        });
      }

      const deleteGroupMatch = subPath.match(/^groups\/([^/]+)$/);
      if (deleteGroupMatch && method === 'DELETE') {
        if (state.sessionUser.role === 'viewer') {
          return fulfillJson(route, { error_code: 'AUTH_INSUFFICIENT_ROLE', detail: 'Operator+ required.' }, 403);
        }
        const groupName = decodeURIComponent(deleteGroupMatch[1]);
        if (groupName === 'all') {
          return fulfillJson(route, { error_code: 'INVENTORY_RESERVED_GROUP', detail: 'Cannot delete all.' }, 400);
        }
        inv.groups = inv.groups
          .filter((g) => g.name !== groupName)
          .map((g) => ({
            ...g,
            children: g.children.filter((c) => c !== groupName),
            parent_groups: g.parent_groups.filter((p) => p !== groupName),
          }));
        inv.hosts = inv.hosts.map((h) => ({
          ...h,
          groups: h.groups.filter((g) => g !== groupName),
        }));
        return route.fulfill({ status: 204 });
      }

      if (subPath === 'hosts' && method === 'POST') {
        if (state.sessionUser.role === 'viewer') {
          return fulfillJson(route, { error_code: 'AUTH_INSUFFICIENT_ROLE', detail: 'Operator+ required.' }, 403);
        }
        const body = req.postDataJSON() as {
          name: string;
          group?: string;
          vars?: Record<string, unknown> | null;
        };
        const targetGroup = body.group || 'all';
        let host = inv.hosts.find((h) => h.name === body.name);
        let created = false;
        if (!host) {
          host = { name: body.name, groups: [targetGroup], vars: { ...(body.vars ?? {}) } };
          inv.hosts.push(host);
          created = true;
        } else {
          if (!host.groups.includes(targetGroup)) {
            host.groups.push(targetGroup);
          }
          host.vars = { ...host.vars, ...(body.vars ?? {}) };
        }
        const groupNode = inv.groups.find((g) => g.name === targetGroup);
        if (groupNode && !groupNode.hosts.includes(body.name)) {
          groupNode.hosts.push(body.name);
        }
        return fulfillJson(route, {
          inventory_path: inv.inventoryPath,
          name: host.name,
          group: targetGroup,
          vars: host.vars,
          created,
        });
      }

      const deleteHostMatch = subPath.match(/^hosts\/([^/]+)$/);
      if (deleteHostMatch && method === 'DELETE') {
        if (state.sessionUser.role === 'viewer') {
          return fulfillJson(route, { error_code: 'AUTH_INSUFFICIENT_ROLE', detail: 'Operator+ required.' }, 403);
        }
        const hostName = decodeURIComponent(deleteHostMatch[1]);
        const targetGroup = url.searchParams.get('group');
        if (targetGroup) {
          inv.hosts = inv.hosts
            .map((h) =>
              h.name === hostName ? { ...h, groups: h.groups.filter((g) => g !== targetGroup) } : h
            )
            .filter((h) => h.groups.length > 0);
          inv.groups = inv.groups.map((g) =>
            g.name === targetGroup ? { ...g, hosts: g.hosts.filter((h) => h !== hostName) } : g
          );
        } else {
          inv.hosts = inv.hosts.filter((h) => h.name !== hostName);
          inv.groups = inv.groups.map((g) => ({
            ...g,
            hosts: g.hosts.filter((h) => h !== hostName),
          }));
        }
        return route.fulfill({ status: 204 });
      }

      const varsFileMatch = subPath.match(/^(group-vars|host-vars)\/([^/]+)$/);
      if (varsFileMatch) {
        const scope = varsFileMatch[1] === 'group-vars' ? 'group' : 'host';
        const target = decodeURIComponent(varsFileMatch[2]);
        const store = scope === 'group' ? inv.groupVarsFiles : inv.hostVarsFiles;
        const relPath = scope === 'group' ? `group_vars/${target}.yml` : `host_vars/${target}.yml`;

        if (method === 'GET') {
          if (!(target in store)) {
            return fulfillJson(
              route,
              { error_code: 'INVENTORY_VARS_NOT_FOUND', detail: 'Vars file not found.' },
              404
            );
          }
          const vars = store[target];
          const response: InventoryVarsFileResponse = {
            target,
            scope,
            path: relPath,
            vars,
            raw_yaml: Object.keys(vars).length > 0 ? stringify(vars) : '',
            is_directory: false,
            source_paths: [relPath],
            created: null,
          };
          return fulfillJson(route, response);
        }

        if (method === 'PUT') {
          if (state.sessionUser.role === 'viewer') {
            return fulfillJson(route, { error_code: 'AUTH_INSUFFICIENT_ROLE', detail: 'Operator+ required.' }, 403);
          }
          const body = req.postDataJSON() as { vars: Record<string, unknown> };
          const existed = target in store;
          store[target] = { ...body.vars };
          const response: InventoryVarsFileResponse = {
            target,
            scope,
            path: relPath,
            vars: store[target],
            raw_yaml: Object.keys(store[target]).length > 0 ? stringify(store[target]) : '',
            is_directory: false,
            source_paths: [relPath],
            created: !existed,
          };
          return fulfillJson(route, response);
        }

        if (method === 'DELETE') {
          if (state.sessionUser.role === 'viewer') {
            return fulfillJson(route, { error_code: 'AUTH_INSUFFICIENT_ROLE', detail: 'Operator+ required.' }, 403);
          }
          delete store[target];
          return route.fulfill({ status: 204 });
        }
      }
    }

    // --- Projects endpoints ---
    if (pathname === '/api/v1/projects' && method === 'GET') {
      if (!state.sessionUser) {
        return fulfillJson(route, { error_code: 'AUTH_TOKEN_MISSING', detail: 'Unauthorized' }, 401);
      }
      const searchParam = url.searchParams.get('search')?.toLowerCase() ?? '';
      const filtered = state.projects
        .filter((p) => {
          if (!searchParam) return true;
          return (
            p.name.toLowerCase().includes(searchParam) ||
            p.slug.toLowerCase().includes(searchParam) ||
            (p.description?.toLowerCase().includes(searchParam) ?? false)
          );
        })
        .map((p) => {
          const { layout: _layout, ...summary } = p;
          void _layout;
          return summary;
        });
      return fulfillJson(route, { items: filtered, total: filtered.length });
    }

    if (pathname === '/api/v1/projects' && method === 'POST') {
      if (!state.sessionUser || state.sessionUser.role !== 'admin') {
        return fulfillJson(route, { error_code: 'AUTH_INSUFFICIENT_ROLE', detail: 'Admin required.' }, 403);
      }
      const body = req.postDataJSON() as {
        slug: string;
        name: string;
        description?: string | null;
        default_inventory?: string | null;
        git_remote_url?: string | null;
      };
      if (state.projects.some((p) => p.slug === body.slug)) {
        return fulfillJson(route, { error_code: 'PROJECT_SLUG_CONFLICT', detail: 'Slug conflict.' }, 409);
      }
      state.projectCounter += 1;
      const now = new Date().toISOString();
      const created: ProjectDetailResponse = {
        id: `10000000-0000-0000-0000-000000000${state.projectCounter}`,
        slug: body.slug,
        name: body.name,
        description: body.description ?? null,
        default_inventory: body.default_inventory ?? 'inventory/hosts.yml',
        git_remote_url: body.git_remote_url ?? null,
        created_by: state.sessionUser.id,
        created_at: now,
        updated_at: now,
        layout: { ...HEALTHY_LAYOUT },
      };
      state.projects = [created, ...state.projects];
      state.inventories[created.id] = createSeedInventoryForStaging();
      return fulfillJson(route, created, 201);
    }

    const projectDetailMatch = pathname.match(/^\/api\/v1\/projects\/([^/]+)$/);
    if (projectDetailMatch) {
      if (!state.sessionUser) {
        return fulfillJson(route, { error_code: 'AUTH_TOKEN_MISSING', detail: 'Unauthorized' }, 401);
      }
      const projectId = decodeURIComponent(projectDetailMatch[1]);
      const target = state.projects.find((p) => p.id === projectId);
      if (!target) {
        return fulfillJson(route, { error_code: 'PROJECT_NOT_FOUND', detail: 'Not found' }, 404);
      }
      if (method === 'GET') {
        return fulfillJson(route, target);
      }
      if (method === 'PATCH') {
        if (state.sessionUser.role !== 'admin') {
          return fulfillJson(route, { error_code: 'AUTH_INSUFFICIENT_ROLE', detail: 'Admin required.' }, 403);
        }
        const body = req.postDataJSON() as {
          name?: string;
          description?: string | null;
          default_inventory?: string | null;
          git_remote_url?: string | null;
        };
        const updated: ProjectDetailResponse = {
          ...target,
          name: body.name ?? target.name,
          description: 'description' in body ? (body.description ?? null) : target.description,
          default_inventory:
            'default_inventory' in body ? (body.default_inventory ?? null) : target.default_inventory,
          git_remote_url:
            'git_remote_url' in body ? (body.git_remote_url ?? null) : target.git_remote_url,
          updated_at: new Date().toISOString(),
        };
        state.projects = state.projects.map((p) => (p.id === projectId ? updated : p));
        return fulfillJson(route, updated);
      }
      if (method === 'DELETE') {
        if (state.sessionUser.role !== 'admin') {
          return fulfillJson(route, { error_code: 'AUTH_INSUFFICIENT_ROLE', detail: 'Admin required.' }, 403);
        }
        state.projects = state.projects.filter((p) => p.id !== projectId);
        delete state.inventories[projectId];
        return route.fulfill({ status: 204 });
      }
    }

    // --- Credentials endpoints ---
    if (pathname === '/api/v1/credentials' && method === 'GET') {
      if (!state.sessionUser) {
        return fulfillJson(route, { error_code: 'AUTH_TOKEN_MISSING', detail: 'Unauthorized' }, 401);
      }
      const projectId = url.searchParams.get('project_id');
      const globalOnly = url.searchParams.get('global_only') === 'true';
      const kindParam = url.searchParams.get('kind');

      const filtered = state.credentials.filter((c) => {
        if (globalOnly && c.project_id !== null) return false;
        if (projectId && c.project_id !== projectId) return false;
        if (kindParam && c.kind !== kindParam) return false;
        return true;
      });
      return fulfillJson(route, { items: filtered, total: filtered.length });
    }

    if (pathname === '/api/v1/credentials' && method === 'POST') {
      if (!state.sessionUser || state.sessionUser.role !== 'admin') {
        return fulfillJson(route, { error_code: 'AUTH_INSUFFICIENT_ROLE', detail: 'Admin required.' }, 403);
      }
      const body = req.postDataJSON() as {
        project_id?: string | null;
        name: string;
        kind: CredentialKind;
        username?: string | null;
        secret: string;
      };
      state.credentialCounter += 1;
      const now = new Date().toISOString();
      const created: CredentialResponse = {
        id: `20000000-0000-0000-0000-000000000${state.credentialCounter}`,
        project_id: body.project_id ?? null,
        name: body.name,
        kind: body.kind,
        username: body.username ?? null,
        has_secret: body.secret.length > 0,
        created_by: state.sessionUser.id,
        created_at: now,
        updated_at: now,
      };
      state.credentials = [created, ...state.credentials];
      return fulfillJson(route, created, 201);
    }

    const credDetailMatch = pathname.match(/^\/api\/v1\/credentials\/([^/]+)$/);
    if (credDetailMatch) {
      if (!state.sessionUser) {
        return fulfillJson(route, { error_code: 'AUTH_TOKEN_MISSING', detail: 'Unauthorized' }, 401);
      }
      const credId = decodeURIComponent(credDetailMatch[1]);
      const target = state.credentials.find((c) => c.id === credId);
      if (!target) {
        return fulfillJson(route, { error_code: 'CREDENTIAL_NOT_FOUND', detail: 'Not found' }, 404);
      }
      if (method === 'GET') {
        return fulfillJson(route, target);
      }
      if (method === 'PATCH') {
        if (state.sessionUser.role !== 'admin') {
          return fulfillJson(route, { error_code: 'AUTH_INSUFFICIENT_ROLE', detail: 'Admin required.' }, 403);
        }
        const body = req.postDataJSON() as {
          project_id?: string | null;
          name?: string;
          username?: string | null;
          secret?: string;
        };
        const updated: CredentialResponse = {
          ...target,
          project_id: 'project_id' in body ? (body.project_id ?? null) : target.project_id,
          name: body.name ?? target.name,
          username: 'username' in body ? (body.username ?? null) : target.username,
          has_secret: true,
          updated_at: new Date().toISOString(),
        };
        state.credentials = state.credentials.map((c) => (c.id === credId ? updated : c));
        return fulfillJson(route, updated);
      }
      if (method === 'DELETE') {
        if (state.sessionUser.role !== 'admin') {
          return fulfillJson(route, { error_code: 'AUTH_INSUFFICIENT_ROLE', detail: 'Admin required.' }, 403);
        }
        state.credentials = state.credentials.filter((c) => c.id !== credId);
        return route.fulfill({ status: 204 });
      }
    }

    // --- Users endpoints (Admin only) ---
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

    // --- Tokens endpoints ---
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
