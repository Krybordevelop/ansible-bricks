import { useCallback, useEffect, useState } from 'react';
import {
  Activity,
  AlertOctagon,
  Cpu,
  GitBranch,
  Inbox,
  Layers,
  RefreshCw,
  Search,
  Server,
  ShieldCheck,
  Terminal,
} from 'lucide-react';
import type { EventItem, HealthResponse, RunDetail, RunSummary } from './types';
import { formatTime, formatTokens, getHealth, getRunDetail, getRunEvents, listRuns } from './api';
import { StatusBadge } from './components/StatusBadge';
import { StageGraph } from './components/StageGraph';
import { GatesPanel } from './components/GatesPanel';
import { EventStreamPanel } from './components/EventStreamPanel';
import { EscalationPanel } from './components/EscalationPanel';
import { ProcessWatchPanel } from './components/ProcessWatchPanel';

const STATUS_FILTERS = ['ALL', 'RUNNING', 'FIX_LOOP', 'NEEDS_HUMAN', 'PR_READY', 'MERGED', 'FAILED'];
type DetailTab = 'pipeline' | 'gates' | 'logs' | 'escalation' | 'processes';

export function App() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [runs, setRuns] = useState<RunSummary[]>([]);
  const [counts, setCounts] = useState<Record<string, number>>({});
  const [statusFilter, setStatusFilter] = useState<string>('ALL');
  const [search, setSearch] = useState<string>('');
  const [selectedRunId, setSelectedRunId] = useState<string | null>(null);
  const [runDetail, setRunDetail] = useState<RunDetail | null>(null);
  const [events, setEvents] = useState<EventItem[]>([]);
  const [sseConnected, setSseConnected] = useState<boolean>(false);
  const [activeTab, setActiveTab] = useState<DetailTab>('pipeline');
  const [loading, setLoading] = useState<boolean>(false);

  const refreshRuns = useCallback(async () => {
    setLoading(true);
    try {
      const [h, r] = await Promise.all([
        getHealth(),
        listRuns({ status: statusFilter, search: search.trim() || undefined }),
      ]);
      setHealth(h);
      setRuns(r.runs);
      setCounts(r.counts);
      setSelectedRunId((prev) => {
        if (prev && r.runs.some((x) => x.id === prev)) return prev;
        return r.runs[0]?.id ?? null;
      });
    } catch (err) {
      console.error('Failed to refresh Conveyor runs:', err);
    } finally {
      setLoading(false);
    }
  }, [statusFilter, search]);

  useEffect(() => {
    refreshRuns();
  }, [refreshRuns]);

  useEffect(() => {
    if (!selectedRunId) {
      setRunDetail(null);
      return;
    }
    let cancelled = false;
    getRunDetail(selectedRunId)
      .then((detail) => {
        if (!cancelled) setRunDetail(detail);
      })
      .catch((err) => console.error('Failed to load run detail:', err));
    return () => {
      cancelled = true;
    };
  }, [selectedRunId]);

  // Initial event history + Live SSE subscription
  useEffect(() => {
    let es: EventSource | null = null;
    let cancelled = false;

    getRunEvents(null)
      .then((res) => {
        if (cancelled) return;
        setEvents(res.events);
        const lastId = res.events.length > 0 ? res.events[res.events.length - 1].id : 0;
        es = new EventSource(`/api/events/stream?last_id=${lastId}`);
        es.addEventListener('connected', () => setSseConnected(true));
        es.addEventListener('log', (evt) => {
          try {
            const parsed = JSON.parse((evt as MessageEvent).data) as EventItem;
            setEvents((prev) => (prev.some((p) => p.id === parsed.id) ? prev : [...prev.slice(-499), parsed]));
            // Refresh runs automatically when workflow/approval events arrive
            if (parsed.source === 'workflow' || parsed.source === 'human') {
              refreshRuns();
            }
          } catch {
            // ignore malformed frame
          }
        });
        es.onerror = () => setSseConnected(false);
      })
      .catch((err) => console.error('Failed to load events:', err));

    return () => {
      cancelled = true;
      es?.close();
    };
  }, [refreshRuns]);

  const needsHumanCount = counts.NEEDS_HUMAN ?? 0;

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100 flex flex-col">
      {/* Compact Top Navigation Bar */}
      <header className="sticky top-0 z-20 border-b border-slate-800 bg-slate-950/90 backdrop-blur px-4 py-2.5">
        <div className="mx-auto flex max-w-[1600px] items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-sky-500/15 border border-sky-500/40 text-sky-400">
              <Activity className="h-4 w-4" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <h1 className="text-sm font-bold tracking-tight text-slate-100">
                  Ansiblete Conveyor Debug UI
                </h1>
                <span className="rounded bg-slate-800 px-1.5 py-0.5 font-mono text-[10px] text-slate-400">
                  :8765 · isolated
                </span>
              </div>
              <p className="text-[11px] text-slate-500 font-mono truncate max-w-md">
                {health ? health.db_path : 'Connecting to .conveyor/state.db...'}
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2.5">
            <button
              type="button"
              onClick={() => setActiveTab('processes')}
              className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-medium transition ${
                activeTab === 'processes'
                  ? 'border-sky-500/50 bg-sky-500/20 text-sky-200'
                  : 'border-slate-800 bg-slate-900 text-slate-300 hover:border-slate-700 hover:text-white'
              }`}
            >
              <Server className="h-3.5 w-3.5 text-sky-400" />
              Process Watch
            </button>

            <button
              type="button"
              onClick={() => {
                setStatusFilter('NEEDS_HUMAN');
                setActiveTab('escalation');
              }}
              className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-medium transition ${
                needsHumanCount > 0
                  ? 'border-rose-500/50 bg-rose-500/15 text-rose-200 hover:bg-rose-500/25'
                  : 'border-slate-800 bg-slate-900 text-slate-400 hover:text-slate-200'
              }`}
            >
              <Inbox className="h-3.5 w-3.5" />
              Escalation Inbox
              <span className="rounded-full bg-slate-950/70 px-1.5 py-0.2 font-mono text-[11px]">
                {needsHumanCount}
              </span>
            </button>

            <button
              type="button"
              onClick={refreshRuns}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-800 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-300 hover:border-slate-700 hover:text-white"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
              Refresh
            </button>
          </div>
        </div>
      </header>

      {/* Main Split Workspace */}
      <div className="mx-auto grid w-full max-w-[1600px] flex-1 grid-cols-1 gap-4 p-4 lg:grid-cols-[360px_1fr]">
        {/* Left Rail: Filterable Runs Dashboard */}
        <aside className="flex flex-col rounded-xl border border-slate-800 bg-slate-900/60 overflow-hidden">
          <div className="border-b border-slate-800 p-3 space-y-2.5">
            <div className="relative">
              <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-500" />
              <input
                type="search"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search task ID, branch, run..."
                className="w-full rounded-lg border border-slate-800 bg-slate-950 pl-8 pr-3 py-1.5 text-xs text-slate-100 placeholder:text-slate-500 focus:border-sky-500 focus:outline-none"
              />
            </div>

            <div className="flex flex-wrap gap-1">
              {STATUS_FILTERS.map((st) => {
                const count = st === 'ALL' ? Object.values(counts).reduce((a, b) => a + b, 0) : counts[st] ?? 0;
                const active = statusFilter === st;
                return (
                  <button
                    key={st}
                    type="button"
                    onClick={() => setStatusFilter(st)}
                    className={`rounded-md px-2 py-1 font-mono text-[10px] font-semibold transition ${
                      active
                        ? 'bg-sky-500/20 text-sky-200 border border-sky-500/50'
                        : 'bg-slate-950/80 text-slate-400 border border-slate-800 hover:text-slate-200'
                    }`}
                  >
                    {st} <span className="text-slate-500">{count}</span>
                  </button>
                );
              })}
            </div>
          </div>

          <div className="flex-1 divide-y divide-slate-800/70 overflow-y-auto max-h-[calc(100vh-220px)]">
            {runs.length === 0 ? (
              <div className="p-6 text-center text-xs text-slate-500">
                No runs found for filter <span className="font-mono">{statusFilter}</span>.
              </div>
            ) : (
              runs.map((r) => {
                const isSelected = r.id === selectedRunId;
                return (
                  <button
                    key={r.id}
                    type="button"
                    onClick={() => setSelectedRunId(r.id)}
                    className={`w-full p-3 text-left transition ${
                      isSelected
                        ? 'bg-sky-500/10 border-l-2 border-l-sky-400'
                        : 'hover:bg-slate-800/40 border-l-2 border-l-transparent'
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2 mb-1">
                      <span className="font-mono text-xs font-bold text-slate-100">{r.task_id}</span>
                      <StatusBadge status={r.status} compact />
                    </div>
                    <p className="line-clamp-2 text-xs text-slate-400 mb-2">{r.task_description}</p>
                    <div className="flex flex-wrap items-center justify-between gap-2 font-mono text-[10px] text-slate-500">
                      <span className="inline-flex items-center gap-1 truncate max-w-[170px]">
                        <GitBranch className="h-3 w-3 shrink-0" />
                        <span className="truncate">{r.branch_name}</span>
                      </span>
                      <span>
                        iter {r.iteration}/{r.max_iterations} · {formatTokens(r.total_tokens)} tok
                      </span>
                    </div>
                    {Object.keys(r.gate_summary).length > 0 && (
                      <div className="mt-2 flex flex-wrap gap-1">
                        {Object.entries(r.gate_summary).map(([gate, st]) => (
                          <span
                            key={gate}
                            className={`rounded px-1.5 py-0.2 font-mono text-[9px] ${
                              st === 'PASS'
                                ? 'bg-emerald-500/15 text-emerald-300'
                                : 'bg-rose-500/15 text-rose-300'
                            }`}
                          >
                            {gate}:{st}
                          </span>
                        ))}
                      </div>
                    )}
                  </button>
                );
              })
            )}
          </div>
        </aside>

        {/* Right Main Area: Run Detail + Tabs */}
        <main className="space-y-4 min-w-0">
          {runDetail ? (
            <>
              {/* Run Header Summary Card */}
              <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2 mb-1">
                      <span className="font-mono text-sm font-bold text-sky-300">
                        {runDetail.task_id}
                      </span>
                      <StatusBadge status={runDetail.status} />
                      <span className="rounded bg-slate-800 px-2 py-0.5 font-mono text-[11px] text-slate-300">
                        scope: {runDetail.scope}
                      </span>
                      <span className="font-mono text-[11px] text-slate-500">{runDetail.id}</span>
                    </div>
                    <p className="text-sm text-slate-200">{runDetail.task_description}</p>
                  </div>

                  <div className="flex flex-wrap gap-3 font-mono text-xs">
                    <div className="rounded-lg border border-slate-800 bg-slate-950 px-3 py-1.5">
                      <div className="text-[10px] text-slate-500 uppercase">Fix Attempts</div>
                      <div className="font-bold text-slate-100">
                        {runDetail.iteration}/{runDetail.max_iterations}
                      </div>
                    </div>
                    <div className="rounded-lg border border-slate-800 bg-slate-950 px-3 py-1.5">
                      <div className="text-[10px] text-slate-500 uppercase flex items-center gap-1">
                        <Cpu className="h-3 w-3" /> Total Tokens
                      </div>
                      <div className="font-bold text-slate-100">
                        {formatTokens(runDetail.total_tokens)}
                      </div>
                    </div>
                    <div className="rounded-lg border border-slate-800 bg-slate-950 px-3 py-1.5">
                      <div className="text-[10px] text-slate-500 uppercase">Updated</div>
                      <div className="font-bold text-slate-100">{formatTime(runDetail.updated_at)}</div>
                    </div>
                  </div>
                </div>

                <div className="mt-3 flex flex-wrap items-center gap-4 border-t border-slate-800/80 pt-2.5 font-mono text-[11px] text-slate-400">
                  <span className="inline-flex items-center gap-1.5">
                    <GitBranch className="h-3.5 w-3.5 text-slate-500" />
                    {runDetail.branch_name}
                  </span>
                  <span>Phase: {runDetail.current_phase || '—'}</span>
                  <span>
                    In: {formatTokens(runDetail.input_tokens)} · Out:{' '}
                    {formatTokens(runDetail.output_tokens)} · Cache:{' '}
                    {formatTokens(runDetail.cache_read_tokens)}
                  </span>
                </div>
              </div>

              {/* Tab Navigation */}
              <div className="flex flex-wrap items-center gap-1.5 border-b border-slate-800 pb-2">
                {[
                  { id: 'pipeline', label: 'Pipeline & Stages', icon: Layers },
                  { id: 'gates', label: 'Quality Gates & Artifacts', icon: ShieldCheck },
                  { id: 'logs', label: 'Live Event Stream', icon: Terminal },
                  { id: 'processes', label: 'Process Watch', icon: Server },
                  {
                    id: 'escalation',
                    label:
                      runDetail.status === 'NEEDS_HUMAN'
                        ? 'Escalation Action Required'
                        : 'Escalation / Approvals',
                    icon: AlertOctagon,
                  },
                ].map((tab) => {
                  const Icon = tab.icon;
                  const active = activeTab === tab.id;
                  const urgent = tab.id === 'escalation' && runDetail.status === 'NEEDS_HUMAN';
                  return (
                    <button
                      key={tab.id}
                      type="button"
                      onClick={() => setActiveTab(tab.id as DetailTab)}
                      className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium transition ${
                        active
                          ? 'bg-sky-500/20 text-sky-200 border border-sky-500/40'
                          : urgent
                          ? 'bg-rose-500/15 text-rose-200 border border-rose-500/40 hover:bg-rose-500/25'
                          : 'text-slate-400 border border-transparent hover:bg-slate-900 hover:text-slate-200'
                      }`}
                    >
                      <Icon className="h-3.5 w-3.5" />
                      {tab.label}
                    </button>
                  );
                })}
              </div>

              {/* Active Tab View */}
              {activeTab === 'pipeline' && <StageGraph run={runDetail} />}
              {activeTab === 'gates' && <GatesPanel run={runDetail} />}
              {activeTab === 'logs' && (
                <EventStreamPanel
                  events={events}
                  sseConnected={sseConnected}
                  scopeRunId={runDetail.id}
                />
              )}
              {activeTab === 'processes' && (
                <ProcessWatchPanel
                  onSelectRun={(id) => {
                    setSelectedRunId(id);
                    setActiveTab('pipeline');
                  }}
                />
              )}
              {activeTab === 'escalation' && (
                <EscalationPanel
                  run={runDetail}
                  onUpdated={(updated) => {
                    setRunDetail(updated);
                    refreshRuns();
                  }}
                />
              )}
            </>
          ) : activeTab === 'processes' ? (
            <ProcessWatchPanel
              onSelectRun={(id) => {
                setSelectedRunId(id);
                setActiveTab('pipeline');
              }}
            />
          ) : (
            <div className="space-y-4">
              <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-8 text-center">
                <p className="text-sm text-slate-300">Select a Conveyor run on the left to inspect its pipeline, gate verdicts, and escalations.</p>
              </div>
              <EventStreamPanel events={events} sseConnected={sseConnected} scopeRunId={null} />
            </div>
          )}
        </main>
      </div>
    </div>
  );
}
