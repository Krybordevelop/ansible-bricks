import type { TFunction } from 'i18next';
import type { ValidationErrorItem } from '../types/api';

export const KNOWN_ERROR_CODES = [
  'AUTH_INVALID_CREDENTIALS',
  'AUTH_TOKEN_MISSING',
  'AUTH_TOKEN_INVALID',
  'AUTH_TOKEN_EXPIRED',
  'AUTH_REFRESH_MISSING',
  'AUTH_REFRESH_INVALID',
  'AUTH_REFRESH_EXPIRED',
  'AUTH_REFRESH_REUSED',
  'AUTH_USER_INACTIVE',
  'AUTH_INSUFFICIENT_ROLE',
  'PAT_INVALID',
  'PAT_EXPIRED',
  'PAT_REVOKED',
  'PAT_NOT_FOUND',
  'PAT_FORBIDDEN',
  'USER_NOT_FOUND',
  'USER_CONFLICT',
  'USER_SELF_ACTION_FORBIDDEN',
  'PROJECT_NOT_FOUND',
  'PROJECT_SLUG_CONFLICT',
  'PROJECT_INVALID_SLUG',
  'PROJECT_PATH_INVALID',
  'PROJECT_PATH_TRAVERSAL',
  'PROJECT_FILE_NOT_FOUND',
  'PROJECT_FILE_TOO_LARGE',
  'PROJECT_FILE_INVALID_ENCODING',
  'PROJECT_FILE_CONFLICT',
  'PROJECT_FS_ERROR',
  'CREDENTIAL_NOT_FOUND',
  'CREDENTIAL_ENCRYPTION_NOT_CONFIGURED',
  'CREDENTIAL_DECRYPTION_FAILED',
  'INVENTORY_NOT_FOUND',
  'INVENTORY_INVALID_IDENTIFIER',
  'INVENTORY_INVALID_YAML',
  'INVENTORY_PARSE_FAILED',
  'INVENTORY_TIMEOUT',
  'INVENTORY_EXECUTION_FAILED',
  'INVENTORY_GROUP_NOT_FOUND',
  'INVENTORY_HOST_NOT_FOUND',
  'INVENTORY_RESERVED_GROUP',
  'INVENTORY_CYCLE_DETECTED',
  'INVENTORY_VARS_NOT_FOUND',
  'VALIDATION_ERROR',
  'INTERNAL_SERVER_ERROR',
  'BAD_REQUEST',
  'NOT_FOUND',
  'METHOD_NOT_ALLOWED',
  'CONFLICT',
  'NETWORK_ERROR',
  'UNKNOWN_ERROR',
] as const;

export type KnownErrorCode = (typeof KNOWN_ERROR_CODES)[number];

const KNOWN_ERROR_CODE_SET = new Set<string>(KNOWN_ERROR_CODES);

export class ApiError extends Error {
  public readonly status: number;
  public readonly errorCode: string;
  public readonly detail: string;
  public readonly errors?: ValidationErrorItem[];

  constructor(
    status: number,
    errorCode: string,
    detail: string,
    errors?: ValidationErrorItem[]
  ) {
    super(detail || errorCode);
    this.name = 'ApiError';
    this.status = status;
    this.errorCode = errorCode;
    this.detail = detail;
    this.errors = errors;
  }
}

export function isKnownErrorCode(code: string): code is KnownErrorCode {
  return KNOWN_ERROR_CODE_SET.has(code);
}

export function getLocalizedErrorMessage(error: unknown, t: TFunction): string {
  if (error instanceof ApiError) {
    if (isKnownErrorCode(error.errorCode)) {
      return t(`errors:codes.${error.errorCode}`);
    }
    if (error.status === 0) {
      return t('errors:codes.NETWORK_ERROR');
    }
    if (error.status === 400) {
      return t('errors:codes.BAD_REQUEST');
    }
    if (error.status === 403) {
      return t('errors:codes.AUTH_INSUFFICIENT_ROLE');
    }
    if (error.status === 404) {
      return t('errors:codes.NOT_FOUND');
    }
    if (error.status === 409) {
      return t('errors:codes.CONFLICT');
    }
    if (error.status === 422) {
      return t('errors:codes.VALIDATION_ERROR');
    }
    if (error.status >= 500) {
      return t('errors:codes.INTERNAL_SERVER_ERROR');
    }
    return t('errors:codes.UNKNOWN_ERROR');
  }

  return t('errors:codes.UNKNOWN_ERROR');
}
