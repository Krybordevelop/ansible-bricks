export type UserRole = 'admin' | 'operator' | 'viewer';

export type AuthMethod = 'jwt' | 'pat';

export interface UserResponse {
  id: string;
  username: string;
  email: string;
  role: UserRole;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface CurrentUserResponse extends UserResponse {
  auth_method: AuthMethod;
}

export interface UserListResponse {
  items: UserResponse[];
  total: number;
}

export interface UserListParams {
  limit?: number;
  offset?: number;
  role?: UserRole;
  is_active?: boolean;
  search?: string;
}

export interface UserCreateRequest {
  username: string;
  email: string;
  password: string;
  role: UserRole;
  is_active?: boolean;
}

export interface UserUpdateRequest {
  email?: string;
  role?: UserRole;
  is_active?: boolean;
  password?: string;
}

export interface LoginRequest {
  identifier: string;
  password: string;
}

export interface AuthTokenResponse {
  access_token: string;
  token_type: 'bearer';
  expires_in: number;
  user: UserResponse;
}

export interface PatResponse {
  id: string;
  user_id: string;
  name: string;
  token_prefix: string;
  expires_at: string | null;
  last_used_at: string | null;
  revoked_at: string | null;
  created_at: string;
}

export interface PatCreateRequest {
  name: string;
  expires_in_days?: number | null;
}

export interface PatCreateResponse extends PatResponse {
  token: string;
}

export interface PatListResponse {
  items: PatResponse[];
  total: number;
}

export type PatStatus = 'active' | 'revoked' | 'expired';

export interface ValidationErrorItem {
  loc: Array<string | number>;
  msg: string;
  type: string;
}

export interface ApiErrorResponse {
  error_code: string;
  detail: string;
  errors?: ValidationErrorItem[];
}

export interface HealthResponse {
  status: string;
  service: string;
  version: string;
}

export interface AuditLogResponse {
  id: string;
  actor_user_id: string | null;
  actor_token_id: string | null;
  action: string;
  resource_type: string;
  resource_id: string | null;
  metadata_json: Record<string, unknown> | null;
  ip_address: string | null;
  created_at: string;
}

export interface AuditLogListResponse {
  items: AuditLogResponse[];
  total: number;
}

// --- Projects ---

export interface ProjectLayoutStatus {
  root_exists: boolean;
  ansible_cfg: boolean;
  inventory: boolean;
  group_vars: boolean;
  host_vars: boolean;
  playbooks: boolean;
  roles: boolean;
}

export interface ProjectResponse {
  id: string;
  slug: string;
  name: string;
  description: string | null;
  default_inventory: string | null;
  git_remote_url: string | null;
  created_by: string | null;
  created_at: string;
  updated_at: string;
}

export interface ProjectDetailResponse extends ProjectResponse {
  layout: ProjectLayoutStatus;
}

export interface ProjectListResponse {
  items: ProjectResponse[];
  total: number;
}

export interface ProjectListParams {
  limit?: number;
  offset?: number;
  search?: string;
}

export interface ProjectCreateRequest {
  slug: string;
  name: string;
  description?: string | null;
  default_inventory?: string | null;
  git_remote_url?: string | null;
}

export interface ProjectUpdateRequest {
  name?: string;
  description?: string | null;
  default_inventory?: string | null;
  git_remote_url?: string | null;
}

// --- Credentials ---

export type CredentialKind =
  | 'ssh_key'
  | 'ssh_password'
  | 'become_password'
  | 'vault_password';

export interface CredentialResponse {
  id: string;
  project_id: string | null;
  name: string;
  kind: CredentialKind;
  username: string | null;
  has_secret: boolean;
  created_by: string | null;
  created_at: string;
  updated_at: string;
}

export interface CredentialListResponse {
  items: CredentialResponse[];
  total: number;
}

export interface CredentialListParams {
  limit?: number;
  offset?: number;
  project_id?: string;
  global_only?: boolean;
  kind?: CredentialKind;
}

export interface CredentialCreateRequest {
  project_id?: string | null;
  name: string;
  kind: CredentialKind;
  username?: string | null;
  secret: string;
}

export interface CredentialUpdateRequest {
  project_id?: string | null;
  name?: string;
  username?: string | null;
  secret?: string;
}

// --- Inventory ---

export type VarSourceLayer =
  | 'group_vars_all'
  | 'inventory_all'
  | 'group_vars'
  | 'inventory_group'
  | 'inventory_host'
  | 'host_vars';

export interface InventoryGroupNode {
  name: string;
  children: string[];
  hosts: string[];
  vars: Record<string, unknown>;
  parent_groups: string[];
}

export interface InventoryHostNode {
  name: string;
  groups: string[];
  vars: Record<string, unknown>;
}

export interface InventoryEdge {
  source: string;
  target: string;
  kind: 'group_child' | 'group_host';
}

export interface InventoryTopologyResponse {
  inventory_path: string;
  groups: InventoryGroupNode[];
  hosts: InventoryHostNode[];
  edges: InventoryEdge[];
}

export interface VarOverrideEntry {
  value: unknown;
  source_layer: VarSourceLayer;
  source_path: string;
  source_entity: string | null;
}

export interface VariableProvenanceEntry {
  key: string;
  value: unknown;
  source_layer: VarSourceLayer;
  source_path: string;
  source_entity: string | null;
  overridden: VarOverrideEntry[];
}

export interface EffectiveVarsResponse {
  target: string;
  target_type: 'host' | 'group';
  inventory_path: string;
  group_chain: string[];
  effective_vars: Record<string, unknown>;
  variables: VariableProvenanceEntry[];
}

export interface InventoryGroupUpsertRequest {
  name: string;
  parent_group?: string | null;
  vars?: Record<string, unknown> | null;
  replace_vars?: boolean;
}

export interface InventoryGroupMutationResponse {
  inventory_path: string;
  name: string;
  parent_group: string | null;
  vars: Record<string, unknown>;
  created: boolean;
}

export interface InventoryHostUpsertRequest {
  name: string;
  group?: string;
  vars?: Record<string, unknown> | null;
  replace_vars?: boolean;
}

export interface InventoryHostMutationResponse {
  inventory_path: string;
  name: string;
  group: string;
  vars: Record<string, unknown>;
  created: boolean;
}

export interface InventoryVarsFileWriteRequest {
  vars: Record<string, unknown>;
}

export interface InventoryVarsFileResponse {
  target: string;
  scope: 'group' | 'host';
  path: string;
  vars: Record<string, unknown>;
  raw_yaml: string | null;
  is_directory: boolean;
  source_paths: string[];
  created: boolean | null;
}
