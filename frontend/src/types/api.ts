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
