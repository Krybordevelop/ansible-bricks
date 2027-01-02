import { parseDocument, stringify } from 'yaml';

export type YamlValidationResult =
  | {
      ok: true;
      data: Record<string, unknown>;
    }
  | {
      ok: false;
      reason: 'syntax';
      message: string;
      line?: number;
      col?: number;
    }
  | {
      ok: false;
      reason: 'not_mapping';
    };

export function validateYamlMapping(rawYaml: string): YamlValidationResult {
  if (rawYaml.trim().length === 0) {
    return { ok: true, data: {} };
  }

  const doc = parseDocument(rawYaml, { prettyErrors: true });
  if (doc.errors.length > 0) {
    const firstError = doc.errors[0];
    const startPos = firstError.linePos?.[0];
    return {
      ok: false,
      reason: 'syntax',
      message: firstError.message,
      line: startPos?.line,
      col: startPos?.col,
    };
  }

  const parsed: unknown = doc.toJS();
  if (parsed === null || parsed === undefined) {
    return { ok: true, data: {} };
  }

  if (typeof parsed !== 'object' || Array.isArray(parsed)) {
    return { ok: false, reason: 'not_mapping' };
  }

  return { ok: true, data: parsed as Record<string, unknown> };
}

export function formatVarsToYaml(vars: Record<string, unknown>): string {
  if (Object.keys(vars).length === 0) {
    return '';
  }
  return stringify(vars);
}
