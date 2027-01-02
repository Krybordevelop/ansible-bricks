import { describe, expect, it } from 'vitest';
import i18n from '../i18n';
import errorsEn from '../locales/en/errors.json';
import projectsEn from '../locales/en/projects.json';
import credentialsEn from '../locales/en/credentials.json';
import inventoryEn from '../locales/en/inventory.json';
import { ApiError, KNOWN_ERROR_CODES, getLocalizedErrorMessage } from '../lib/errors';
import {
  getPatStatus,
  hasMinRole,
  isSafeRedirectPath,
  isValidGitRemoteUrl,
  isValidGroupName,
  isValidHostName,
  isValidProjectSlug,
} from '../lib/utils';
import { validateYamlMapping } from '../lib/yaml-validator';

describe('i18n error code parity and utility guards', () => {
  it('defines non-empty English translations for every backend and client error code', () => {
    const codeEntries = errorsEn.codes as Record<string, string>;
    for (const code of KNOWN_ERROR_CODES) {
      expect(codeEntries[code], `Missing translation for ${code}`).toBeTruthy();
      expect(typeof codeEntries[code]).toBe('string');
      expect(codeEntries[code].trim().length).toBeGreaterThan(0);
    }
  });

  it('registers projects, credentials, and inventory namespaces in i18next', () => {
    expect(i18n.t('projects:title')).toBe(projectsEn.title);
    expect(i18n.t('credentials:title')).toBe(credentialsEn.title);
    expect(i18n.t('inventory:title')).toBe(inventoryEn.title);
  });

  it('maps ApiError error_code values cleanly via i18next including E2 codes', () => {
    const conflictErr = new ApiError(409, 'USER_CONFLICT', 'Raw backend text');
    expect(getLocalizedErrorMessage(conflictErr, i18n.t)).toBe(errorsEn.codes.USER_CONFLICT);

    const selfErr = new ApiError(400, 'USER_SELF_ACTION_FORBIDDEN', 'Raw backend text');
    expect(getLocalizedErrorMessage(selfErr, i18n.t)).toBe(
      errorsEn.codes.USER_SELF_ACTION_FORBIDDEN
    );

    const slugErr = new ApiError(409, 'PROJECT_SLUG_CONFLICT', 'Raw');
    expect(getLocalizedErrorMessage(slugErr, i18n.t)).toBe(errorsEn.codes.PROJECT_SLUG_CONFLICT);

    const reservedErr = new ApiError(400, 'INVENTORY_RESERVED_GROUP', 'Raw');
    expect(getLocalizedErrorMessage(reservedErr, i18n.t)).toBe(
      errorsEn.codes.INVENTORY_RESERVED_GROUP
    );

    const credErr = new ApiError(500, 'CREDENTIAL_ENCRYPTION_NOT_CONFIGURED', 'Raw');
    expect(getLocalizedErrorMessage(credErr, i18n.t)).toBe(
      errorsEn.codes.CREDENTIAL_ENCRYPTION_NOT_CONFIGURED
    );

    const unknownErr = new Error('unexpected');
    expect(getLocalizedErrorMessage(unknownErr, i18n.t)).toBe(errorsEn.codes.UNKNOWN_ERROR);
  });

  it('validates project slugs, git URLs, and Ansible identifiers matching backend rules', () => {
    expect(isValidProjectSlug('prod-infra')).toBe(true);
    expect(isValidProjectSlug('a')).toBe(true);
    expect(isValidProjectSlug('Prod-Infra')).toBe(false);
    expect(isValidProjectSlug('-bad')).toBe(false);
    expect(isValidProjectSlug('bad-')).toBe(false);

    expect(isValidGitRemoteUrl('')).toBe(true);
    expect(isValidGitRemoteUrl('https://github.com/org/repo.git')).toBe(true);
    expect(isValidGitRemoteUrl('git@github.com:org/repo.git')).toBe(true);
    expect(isValidGitRemoteUrl('javascript:alert(1)')).toBe(false);
    expect(isValidGitRemoteUrl('-uext::evil')).toBe(false);

    expect(isValidGroupName('webservers')).toBe(true);
    expect(isValidGroupName('_meta')).toBe(false);
    expect(isValidGroupName('../escape')).toBe(false);
    expect(isValidHostName('web-01.prod.internal')).toBe(true);
    expect(isValidHostName('-leading-dash')).toBe(false);
  });

  it('validates YAML mappings with eemeli/yaml', () => {
    expect(validateYamlMapping('')).toEqual({ ok: true, data: {} });
    expect(validateYamlMapping('http_port: 8080\nssl: true\n')).toEqual({
      ok: true,
      data: { http_port: 8080, ssl: true },
    });
    expect(validateYamlMapping('- item1\n- item2\n')).toEqual({
      ok: false,
      reason: 'not_mapping',
    });
    const invalid = validateYamlMapping('http_port: [unclosed');
    expect(invalid.ok).toBe(false);
    if (!invalid.ok) {
      expect(invalid.reason).toBe('syntax');
    }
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
