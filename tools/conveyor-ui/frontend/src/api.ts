import type { EventItem, HealthResponse, RunDetail, RunsResponse } from './types';

async function fetchJson<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, init);
  if (!res.ok) {
    const text = await res.text();
    throw new Error(`HTTP ${res.status}: ${text || res.statusText}`);
  }
  return (await res.json()) as T;
}

export function getHealth(): Promise<HealthResponse> {
  return fetchJson<HealthResponse>('/api/health');
}

export function listRuns(params?: { status?: string; search?: string }): Promise<RunsResponse> {
  const qs = new URLSearchParams();
  if (params?.status && params.status !== 'ALL') qs.set('status', params.status);
  if (params?.search) qs.set('search', params.search);
  const query = qs.toString();
  return fetchJson<RunsResponse>(`/api/runs${query ? `?${query}` : ''}`);
}

export function getRunDetail(runId: string): Promise<RunDetail> {
  return fetchJson<RunDetail>(`/api/runs/${encodeURIComponent(runId)}`);
}

export function getRunEvents(runId: string | null): Promise<{ events: EventItem[] }> {
  const url = runId
    ? `/api/runs/${encodeURIComponent(runId)}/events?limit=300`
    : '/api/events?limit=300';
  return fetchJson<{ events: EventItem[] }>(url);
}

export function postApproval(
  runId: string,
  action: 'approve_override' | 'retry_with_guidance' | 'abort_run',
  guidance?: string
): Promise<{ ok: boolean; action: string; run: RunDetail }> {
  return fetchJson<{ ok: boolean; action: string; run: RunDetail }>(
    `/api/runs/${encodeURIComponent(runId)}/approve`,
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        action,
        guidance: guidance?.trim() || null,
        actor: 'human',
      }),
    }
  );
}

export function formatTokens(n: number): string {
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(2)}M`;
  if (n >= 1_000) return `${(n / 1_000).toFixed(1)}k`;
  return String(n);
}

export function formatTime(iso: string | null | undefined): string {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });
}
