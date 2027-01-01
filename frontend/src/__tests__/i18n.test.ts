import { describe, expect, it } from 'vitest';
import i18n from '../i18n';
import errorsEn from '../locales/en/errors.json';
import { ApiError, KNOWN_ERROR_CODES, getLocalizedErrorMessage } from '../lib/errors';
import { getPatStatus, hasMinRole, isSafeRedirectPath } from '../lib/utils';

describe('i18n error code parity and utility guards', () => {
  it('defines non-empty English translations for every backend and client error code', () => {
    const codeEntries = errorsEn.codes as Record<string, string>;
    for (const code of KNOWN_ERROR_CODES) {
      expect(codeEntries[code], `Missing translation for ${code}`).toBeTruthy();
      expect(typeof codeEntries[code]).toBe('string');
      expect(codeEntries[code].trim().length).toBeGreaterThan(0);
    }
  });

  it('maps ApiError error_code values cleanly via i18next', () => {
    const conflictErr = new ApiError(409, 'USER_CONFLICT', 'Raw backend text');
    expect(getLocalizedErrorMessage(conflictErr, i18n.t)).toBe(errorsEn.codes.USER_CONFLICT);

    const selfErr = new ApiError(400, 'USER_SELF_ACTION_FORBIDDEN', 'Raw backend text');
    expect(getLocalizedErrorMessage(selfErr, i18n.t)).toBe(
      errorsEn.codes.USER_SELF_ACTION_FORBIDDEN
    );

    const unknownErr = new Error('unexpected');
    expect(getLocalizedErrorMessage(unknownErr, i18n.t)).toBe(errorsEn.codes.UNKNOWN_ERROR);
  });

  it('validates safe relative redirect paths against open redirects', () => {
    expect(isSafeRedirectPath('/')).toBe(true);
    expect(isSafeRedirectPath('/users')).toBe(true);
    expect(isSafeRedirectPath('/settings/tokens?tab=1')).toBe(true);

    expect(isSafeRedirectPath('')).toBe(false);
    expect(isSafeRedirectPath(null)).toBe(false);
    expect(isSafeRedirectPath('/login')).toBe(false);
    expect(isSafeRedirectPath('/login?next=/')).toBe(false);
    expect(isSafeRedirectPath('//evil.example.com')).toBe(false);
    expect(isSafeRedirectPath('https://evil.example.com')).toBe(false);
    expect(isSafeRedirectPath('/\\evil.example.com')).toBe(false);
  });

  it('derives PAT status accurately for active, expired, and revoked tokens', () => {
    const now = Date.parse('2026-06-01T12:00:00Z');
    expect(
      getPatStatus({ revoked_at: '2026-05-01T00:00:00Z', expires_at: null }, now)
    ).toBe('revoked');
    expect(
      getPatStatus({ revoked_at: null, expires_at: '2026-05-01T00:00:00Z' }, now)
    ).toBe('expired');
    expect(
      getPatStatus({ revoked_at: null, expires_at: '2026-07-01T00:00:00Z' }, now)
    ).toBe('active');
    expect(getPatStatus({ revoked_at: null, expires_at: null }, now)).toBe('active');
  });

  it('enforces RBAC role hierarchy matching backend weights', () => {
    expect(hasMinRole('admin', 'admin')).toBe(true);
    expect(hasMinRole('admin', 'operator')).toBe(true);
    expect(hasMinRole('admin', 'viewer')).toBe(true);
    expect(hasMinRole('operator', 'admin')).toBe(false);
    expect(hasMinRole('operator', 'operator')).toBe(true);
    expect(hasMinRole('operator', 'viewer')).toBe(true);
    expect(hasMinRole('viewer', 'admin')).toBe(false);
    expect(hasMinRole('viewer', 'operator')).toBe(false);
    expect(hasMinRole('viewer', 'viewer')).toBe(true);
  });
});
