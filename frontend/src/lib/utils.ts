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
