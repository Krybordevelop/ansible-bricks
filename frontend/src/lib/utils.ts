import { clsx, type ClassValue } from 'clsx';
import { twMerge } from 'tailwind-merge';
import type { PatResponse, PatStatus, UserRole } from '../types/api';

export function cn(...inputs: ClassValue[]): string {
  return twMerge(clsx(inputs));
}

export const ROLE_HIERARCHY: Record<UserRole, number> = {
  viewer: 10,
  operator: 20,
  admin: 30,
};

export function hasMinRole(userRole: UserRole, minimumRole: UserRole): boolean {
  return ROLE_HIERARCHY[userRole] >= ROLE_HIERARCHY[minimumRole];
}

export function getPatStatus(
  token: Pick<PatResponse, 'revoked_at' | 'expires_at'>,
  nowMs: number = Date.now()
): PatStatus {
  if (token.revoked_at !== null) {
    return 'revoked';
  }
  if (token.expires_at !== null) {
    const expiresMs = Date.parse(token.expires_at);
    if (!Number.isNaN(expiresMs) && expiresMs <= nowMs) {
      return 'expired';
    }
  }
  return 'active';
}

export function formatDateTime(iso: string | null, locale = 'en'): string | null {
  if (!iso) {
    return null;
  }
  const timestamp = Date.parse(iso);
  if (Number.isNaN(timestamp)) {
    return null;
  }
  return new Intl.DateTimeFormat(locale, {
    year: 'numeric',
    month: 'short',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  }).format(new Date(timestamp));
}

export function isSafeRedirectPath(path: unknown): path is string {
  if (typeof path !== 'string' || path.length === 0) {
    return false;
  }
  if (!path.startsWith('/') || path.startsWith('//') || path.startsWith('/\\')) {
    return false;
  }
  if (path === '/login' || path.startsWith('/login?') || path.startsWith('/login#')) {
    return false;
  }
  // Reject control characters or embedded protocol/backslash tricks
  for (let i = 0; i < path.length; i += 1) {
    const code = path.charCodeAt(i);
    if (code < 0x20 || code === 0x7f) {
      return false;
    }
  }
  return true;
}

export const USERNAME_REGEX = /^[a-zA-Z0-9._-]+$/;
export const EMAIL_REGEX = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
export const PROJECT_SLUG_REGEX = /^[a-z0-9](?:[a-z0-9-]{0,62}[a-z0-9])?$/;

const SCP_GIT_URL_REGEX =
  /^[a-zA-Z0-9._-]+@[a-zA-Z0-9](?:[a-zA-Z0-9.-]*[a-zA-Z0-9])?:[a-zA-Z0-9._/~-]+$/;
const ALLOWED_GIT_SCHEMES = new Set(['https:', 'http:', 'ssh:']);
const IDENTIFIER_REGEX = /^[A-Za-z0-9_][A-Za-z0-9_.-]*$/;

export function isValidProjectSlug(value: string): boolean {
  if (!value || value.length > 64 || value.includes('\0')) {
    return false;
  }
  return PROJECT_SLUG_REGEX.test(value);
}

export function slugifyProjectName(name: string): string {
  const normalized = name
    .toLowerCase()
    .trim()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '')
    .slice(0, 64)
    .replace(/-+$/g, '');
  return normalized;
}

export function isValidGitRemoteUrl(raw: string): boolean {
  const value = raw.trim();
  if (!value) {
    return true;
  }
  if (value.length > 512 || value.startsWith('-')) {
    return false;
  }
  for (let i = 0; i < value.length; i += 1) {
    const code = value.charCodeAt(i);
    if (code <= 0x20 || code === 0x7f) {
      return false;
    }
  }

  if (value.includes('://')) {
    try {
      const parsed = new URL(value);
      if (!ALLOWED_GIT_SCHEMES.has(parsed.protocol.toLowerCase())) {
        return false;
      }
      if (!parsed.hostname || parsed.hostname.startsWith('-')) {
        return false;
      }
      return true;
    } catch {
      return false;
    }
  }

  if (SCP_GIT_URL_REGEX.test(value)) {
    const colonIdx = value.indexOf(':');
    const repoPath = value.slice(colonIdx + 1);
    if (repoPath.startsWith('-') || repoPath.split('/').includes('..')) {
      return false;
    }
    return true;
  }

  return false;
}

export function isValidInventoryIdentifier(value: string, maxLength: number): boolean {
  if (!value || value.length > maxLength) {
    return false;
  }
  if (value.includes('\0') || value.includes('/') || value.includes('\\') || value.includes(':')) {
    return false;
  }
  if (value.includes('..')) {
    return false;
  }
  if (value.startsWith('-') || value.startsWith('.') || value.endsWith('.')) {
    return false;
  }
  if (value === '_meta') {
    return false;
  }
  for (let i = 0; i < value.length; i += 1) {
    const code = value.charCodeAt(i);
    if (code <= 0x20 || code === 0x7f) {
      return false;
    }
  }
  return IDENTIFIER_REGEX.test(value);
}

export function isValidGroupName(value: string): boolean {
  return isValidInventoryIdentifier(value, 128);
}

export function isValidHostName(value: string): boolean {
  return isValidInventoryIdentifier(value, 253);
}

export function getUserInitials(username: string): string {
  const cleaned = username.trim();
  if (!cleaned) {
    return '?';
  }
  const parts = cleaned.split(/[._\-\s]+/).filter(Boolean);
  if (parts.length >= 2) {
    return `${parts[0][0]}${parts[1][0]}`.toUpperCase();
  }
  return cleaned.slice(0, 2).toUpperCase();
}
