import type {
  ApiErrorResponse,
  AuthTokenResponse,
  CredentialCreateRequest,
  CredentialListParams,
  CredentialListResponse,
  CredentialResponse,
  CredentialUpdateRequest,
  CurrentUserResponse,
  EffectiveVarsResponse,
  InventoryGroupMutationResponse,
  InventoryGroupUpsertRequest,
  InventoryHostMutationResponse,
  InventoryHostUpsertRequest,
  InventoryTopologyResponse,
  InventoryVarsFileResponse,
  InventoryVarsFileWriteRequest,
  LoginRequest,
  PatCreateRequest,
  PatCreateResponse,
  PatListResponse,
  ProjectCreateRequest,
  ProjectDetailResponse,
  ProjectListParams,
  ProjectListResponse,
  ProjectUpdateRequest,
  UserCreateRequest,
  UserListParams,
  UserListResponse,
  UserResponse,
  UserUpdateRequest,
} from '../types/api';
import { ApiError } from './errors';

const API_BASE = '/api/v1';

const AUTH_NO_RETRY_PATHS = new Set<string>(['/auth/login', '/auth/refresh', '/auth/logout']);

// Strictly in-memory access token storage (never localStorage, sessionStorage, or document.cookie).
let inMemoryAccessToken: string | null = null;
let singleFlightRefresh: Promise<AuthTokenResponse> | null = null;

interface SessionHandlers {
  onRefreshed?: (session: AuthTokenResponse) => void;
  onExpired?: () => void;
}

let sessionHandlers: SessionHandlers = {};

export function registerSessionHandlers(handlers: SessionHandlers): () => void {
  sessionHandlers = handlers;
  return () => {
    if (sessionHandlers === handlers) {
      sessionHandlers = {};
    }
  };
}

export function getAccessToken(): string | null {
  return inMemoryAccessToken;
}

export function setAccessToken(token: string | null): void {
  inMemoryAccessToken = token;
}

export function clearAccessToken(): void {
  inMemoryAccessToken = null;
}

export function resetApiClientState(): void {
  inMemoryAccessToken = null;
  singleFlightRefresh = null;
  sessionHandlers = {};
}

interface RequestOptions {
  method?: 'GET' | 'POST' | 'PATCH' | 'PUT' | 'DELETE';
  body?: unknown;
  credentials?: RequestCredentials;
  skipAuthHeader?: boolean;
  skipRefreshRetry?: boolean;
  signal?: AbortSignal;
}

function defaultErrorCodeForStatus(status: number): string {
  switch (status) {
    case 400:
      return 'BAD_REQUEST';
    case 401:
      return 'AUTH_TOKEN_INVALID';
    case 403:
      return 'AUTH_INSUFFICIENT_ROLE';
    case 404:
      return 'NOT_FOUND';
    case 405:
      return 'METHOD_NOT_ALLOWED';
    case 409:
      return 'CONFLICT';
    case 422:
      return 'VALIDATION_ERROR';
    default:
      return status >= 500 ? 'INTERNAL_SERVER_ERROR' : 'UNKNOWN_ERROR';
  }
}

async function parseErrorResponse(response: Response): Promise<ApiError> {
  const fallbackCode = defaultErrorCodeForStatus(response.status);
  try {
    const data = (await response.json()) as Partial<ApiErrorResponse>;
    const errorCode =
      typeof data.error_code === 'string' && data.error_code.length > 0
        ? data.error_code
        : fallbackCode;
    const detail = typeof data.detail === 'string' ? data.detail : '';
    return new ApiError(response.status, errorCode, detail, data.errors);
  } catch {
    return new ApiError(response.status, fallbackCode, '');
  }
}

async function executeRefresh(): Promise<AuthTokenResponse> {
  if (singleFlightRefresh !== null) {
    return singleFlightRefresh;
  }

  const refreshTask = (async (): Promise<AuthTokenResponse> => {
    let response: Response;
    try {
      response = await fetch(`${API_BASE}/auth/refresh`, {
        method: 'POST',
        credentials: 'include',
        headers: {
          Accept: 'application/json',
        },
      });
    } catch {
      throw new ApiError(0, 'NETWORK_ERROR', '');
    }

    if (!response.ok) {
      inMemoryAccessToken = null;
      sessionHandlers.onExpired?.();
      throw await parseErrorResponse(response);
    }

    const data = (await response.json()) as AuthTokenResponse;
    inMemoryAccessToken = data.access_token;
    sessionHandlers.onRefreshed?.(data);
    return data;
  })();

  singleFlightRefresh = refreshTask;
  try {
    return await refreshTask;
  } finally {
    if (singleFlightRefresh === refreshTask) {
      singleFlightRefresh = null;
    }
  }
}

async function request<T>(
  path: string,
  options: RequestOptions = {},
  hasRetried = false
): Promise<T> {
  const method = options.method ?? 'GET';
  const headers = new Headers({
    Accept: 'application/json',
  });

  if (options.body !== undefined) {
    headers.set('Content-Type', 'application/json');
  }

  if (!options.skipAuthHeader && inMemoryAccessToken !== null) {
    headers.set('Authorization', `Bearer ${inMemoryAccessToken}`);
  }

  const credentials: RequestCredentials =
    options.credentials ?? (path.startsWith('/auth/') ? 'include' : 'same-origin');

  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      method,
      headers,
      credentials,
      body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
      signal: options.signal,
    });
  } catch (err) {
    if (err instanceof DOMException && err.name === 'AbortError') {
      throw err;
    }
    throw new ApiError(0, 'NETWORK_ERROR', '');
  }

  const normalizedPath = path.split('?')[0];
  if (
    response.status === 401 &&
    !hasRetried &&
    !options.skipRefreshRetry &&
    !AUTH_NO_RETRY_PATHS.has(normalizedPath)
  ) {
    await executeRefresh();
    return request<T>(path, options, true);
  }

  if (!response.ok) {
    throw await parseErrorResponse(response);
  }

  if (response.status === 204) {
    return undefined as T;
  }

  return (await response.json()) as T;
}

export const authApi = {
  async login(payload: LoginRequest): Promise<AuthTokenResponse> {
    const data = await request<AuthTokenResponse>('/auth/login', {
      method: 'POST',
      body: payload,
      credentials: 'include',
      skipAuthHeader: true,
      skipRefreshRetry: true,
    });
    inMemoryAccessToken = data.access_token;
    return data;
  },

  refresh(): Promise<AuthTokenResponse> {
    return executeRefresh();
  },

  async logout(): Promise<void> {
    try {
      await request<void>('/auth/logout', {
        method: 'POST',
        credentials: 'include',
        skipRefreshRetry: true,
      });
    } finally {
      inMemoryAccessToken = null;
    }
  },

  me(): Promise<CurrentUserResponse> {
    return request<CurrentUserResponse>('/auth/me', {
      method: 'GET',
    });
  },
};

export const usersApi = {
  list(params: UserListParams = {}, signal?: AbortSignal): Promise<UserListResponse> {
    const query = new URLSearchParams();
    if (params.limit !== undefined) {
      query.set('limit', String(params.limit));
    }
    if (params.offset !== undefined) {
      query.set('offset', String(params.offset));
    }
    if (params.role !== undefined) {
      query.set('role', params.role);
    }
    if (params.is_active !== undefined) {
      query.set('is_active', String(params.is_active));
    }
    if (params.search !== undefined && params.search.trim().length > 0) {
      query.set('search', params.search.trim());
    }
    const qs = query.toString();
    return request<UserListResponse>(qs ? `/users?${qs}` : '/users', {
      method: 'GET',
      signal,
    });
  },

  get(userId: string): Promise<UserResponse> {
    return request<UserResponse>(`/users/${encodeURIComponent(userId)}`, {
      method: 'GET',
    });
  },

  create(payload: UserCreateRequest): Promise<UserResponse> {
    return request<UserResponse>('/users', {
      method: 'POST',
      body: payload,
    });
  },

  update(userId: string, payload: UserUpdateRequest): Promise<UserResponse> {
    return request<UserResponse>(`/users/${encodeURIComponent(userId)}`, {
      method: 'PATCH',
      body: payload,
    });
  },

  deactivate(userId: string): Promise<UserResponse> {
    return request<UserResponse>(`/users/${encodeURIComponent(userId)}`, {
      method: 'DELETE',
    });
  },
};

export const tokensApi = {
  list(userId?: string, signal?: AbortSignal): Promise<PatListResponse> {
    const query = new URLSearchParams();
    if (userId) {
      query.set('user_id', userId);
    }
    const qs = query.toString();
    return request<PatListResponse>(qs ? `/tokens?${qs}` : '/tokens', {
      method: 'GET',
      signal,
    });
  },

  create(payload: PatCreateRequest): Promise<PatCreateResponse> {
    return request<PatCreateResponse>('/tokens', {
      method: 'POST',
      body: payload,
    });
  },

  revoke(tokenId: string): Promise<void> {
    return request<void>(`/tokens/${encodeURIComponent(tokenId)}`, {
      method: 'DELETE',
    });
  },
};

export const projectsApi = {
  list(params: ProjectListParams = {}, signal?: AbortSignal): Promise<ProjectListResponse> {
    const query = new URLSearchParams();
    if (params.limit !== undefined) {
      query.set('limit', String(params.limit));
    }
    if (params.offset !== undefined) {
      query.set('offset', String(params.offset));
    }
    if (params.search !== undefined && params.search.trim().length > 0) {
      query.set('search', params.search.trim());
    }
    const qs = query.toString();
    return request<ProjectListResponse>(qs ? `/projects?${qs}` : '/projects', {
      method: 'GET',
      signal,
    });
  },

  get(projectId: string, signal?: AbortSignal): Promise<ProjectDetailResponse> {
    return request<ProjectDetailResponse>(`/projects/${encodeURIComponent(projectId)}`, {
      method: 'GET',
      signal,
    });
  },

  create(payload: ProjectCreateRequest): Promise<ProjectDetailResponse> {
    return request<ProjectDetailResponse>('/projects', {
      method: 'POST',
      body: payload,
    });
  },

  update(projectId: string, payload: ProjectUpdateRequest): Promise<ProjectDetailResponse> {
    return request<ProjectDetailResponse>(`/projects/${encodeURIComponent(projectId)}`, {
      method: 'PATCH',
      body: payload,
    });
  },

  delete(projectId: string, deleteFiles = false): Promise<void> {
    const query = new URLSearchParams();
    if (deleteFiles) {
      query.set('delete_files', 'true');
    }
    const qs = query.toString();
    const base = `/projects/${encodeURIComponent(projectId)}`;
    return request<void>(qs ? `${base}?${qs}` : base, {
      method: 'DELETE',
    });
  },
};

export const credentialsApi = {
  list(params: CredentialListParams = {}, signal?: AbortSignal): Promise<CredentialListResponse> {
    const query = new URLSearchParams();
    if (params.limit !== undefined) {
      query.set('limit', String(params.limit));
    }
    if (params.offset !== undefined) {
      query.set('offset', String(params.offset));
    }
    if (params.project_id) {
      query.set('project_id', params.project_id);
    }
    if (params.global_only) {
      query.set('global_only', 'true');
    }
    if (params.kind) {
      query.set('kind', params.kind);
    }
    const qs = query.toString();
    return request<CredentialListResponse>(qs ? `/credentials?${qs}` : '/credentials', {
      method: 'GET',
      signal,
    });
  },

  get(credentialId: string, signal?: AbortSignal): Promise<CredentialResponse> {
    return request<CredentialResponse>(`/credentials/${encodeURIComponent(credentialId)}`, {
      method: 'GET',
      signal,
    });
  },

  create(payload: CredentialCreateRequest): Promise<CredentialResponse> {
    return request<CredentialResponse>('/credentials', {
      method: 'POST',
      body: payload,
    });
  },

  update(credentialId: string, payload: CredentialUpdateRequest): Promise<CredentialResponse> {
    return request<CredentialResponse>(`/credentials/${encodeURIComponent(credentialId)}`, {
      method: 'PATCH',
      body: payload,
    });
  },

  delete(credentialId: string): Promise<void> {
    return request<void>(`/credentials/${encodeURIComponent(credentialId)}`, {
      method: 'DELETE',
    });
  },
};

function appendInventoryPathQuery(base: string, inventoryPath?: string): string {
  if (!inventoryPath || inventoryPath.trim().length === 0) {
    return base;
  }
  const query = new URLSearchParams({ inventory_path: inventoryPath.trim() });
  return `${base}?${query.toString()}`;
}

export const inventoryApi = {
  getTopology(
    projectId: string,
    inventoryPath?: string,
    signal?: AbortSignal
  ): Promise<InventoryTopologyResponse> {
    const base = `/projects/${encodeURIComponent(projectId)}/inventory`;
    return request<InventoryTopologyResponse>(appendInventoryPathQuery(base, inventoryPath), {
      method: 'GET',
      signal,
    });
  },

  getHostVars(
    projectId: string,
    host: string,
    inventoryPath?: string,
    signal?: AbortSignal
  ): Promise<EffectiveVarsResponse> {
    const base = `/projects/${encodeURIComponent(projectId)}/inventory/hosts/${encodeURIComponent(host)}/vars`;
    return request<EffectiveVarsResponse>(appendInventoryPathQuery(base, inventoryPath), {
      method: 'GET',
      signal,
    });
  },

  getGroupVars(
    projectId: string,
    group: string,
    inventoryPath?: string,
    signal?: AbortSignal
  ): Promise<EffectiveVarsResponse> {
    const base = `/projects/${encodeURIComponent(projectId)}/inventory/groups/${encodeURIComponent(group)}/vars`;
    return request<EffectiveVarsResponse>(appendInventoryPathQuery(base, inventoryPath), {
      method: 'GET',
      signal,
    });
  },

  upsertGroup(
    projectId: string,
    payload: InventoryGroupUpsertRequest,
    inventoryPath?: string
  ): Promise<InventoryGroupMutationResponse> {
    const base = `/projects/${encodeURIComponent(projectId)}/inventory/groups`;
    return request<InventoryGroupMutationResponse>(appendInventoryPathQuery(base, inventoryPath), {
      method: 'POST',
      body: payload,
    });
  },

  deleteGroup(projectId: string, group: string, inventoryPath?: string): Promise<void> {
    const base = `/projects/${encodeURIComponent(projectId)}/inventory/groups/${encodeURIComponent(group)}`;
    return request<void>(appendInventoryPathQuery(base, inventoryPath), {
      method: 'DELETE',
    });
  },

  upsertHost(
    projectId: string,
    payload: InventoryHostUpsertRequest,
    inventoryPath?: string
  ): Promise<InventoryHostMutationResponse> {
    const base = `/projects/${encodeURIComponent(projectId)}/inventory/hosts`;
    return request<InventoryHostMutationResponse>(appendInventoryPathQuery(base, inventoryPath), {
      method: 'POST',
      body: payload,
    });
  },

  deleteHost(
    projectId: string,
    host: string,
    options: { group?: string; inventoryPath?: string } = {}
  ): Promise<void> {
    const query = new URLSearchParams();
    if (options.group) {
      query.set('group', options.group);
    }
    if (options.inventoryPath && options.inventoryPath.trim().length > 0) {
      query.set('inventory_path', options.inventoryPath.trim());
    }
    const qs = query.toString();
    const base = `/projects/${encodeURIComponent(projectId)}/inventory/hosts/${encodeURIComponent(host)}`;
    return request<void>(qs ? `${base}?${qs}` : base, {
      method: 'DELETE',
    });
  },

  getGroupVarsFile(
    projectId: string,
    group: string,
    signal?: AbortSignal
  ): Promise<InventoryVarsFileResponse> {
    return request<InventoryVarsFileResponse>(
      `/projects/${encodeURIComponent(projectId)}/inventory/group-vars/${encodeURIComponent(group)}`,
      {
        method: 'GET',
        signal,
      }
    );
  },

  putGroupVarsFile(
    projectId: string,
    group: string,
    payload: InventoryVarsFileWriteRequest
  ): Promise<InventoryVarsFileResponse> {
    return request<InventoryVarsFileResponse>(
      `/projects/${encodeURIComponent(projectId)}/inventory/group-vars/${encodeURIComponent(group)}`,
      {
        method: 'PUT',
        body: payload,
      }
    );
  },

  deleteGroupVarsFile(projectId: string, group: string): Promise<void> {
    return request<void>(
      `/projects/${encodeURIComponent(projectId)}/inventory/group-vars/${encodeURIComponent(group)}`,
      {
        method: 'DELETE',
      }
    );
  },

  getHostVarsFile(
    projectId: string,
    host: string,
    signal?: AbortSignal
  ): Promise<InventoryVarsFileResponse> {
    return request<InventoryVarsFileResponse>(
      `/projects/${encodeURIComponent(projectId)}/inventory/host-vars/${encodeURIComponent(host)}`,
      {
        method: 'GET',
        signal,
      }
    );
  },

  putHostVarsFile(
    projectId: string,
    host: string,
    payload: InventoryVarsFileWriteRequest
  ): Promise<InventoryVarsFileResponse> {
    return request<InventoryVarsFileResponse>(
      `/projects/${encodeURIComponent(projectId)}/inventory/host-vars/${encodeURIComponent(host)}`,
      {
        method: 'PUT',
        body: payload,
      }
    );
  },

  deleteHostVarsFile(projectId: string, host: string): Promise<void> {
    return request<void>(
      `/projects/${encodeURIComponent(projectId)}/inventory/host-vars/${encodeURIComponent(host)}`,
      {
        method: 'DELETE',
      }
    );
  },
};
