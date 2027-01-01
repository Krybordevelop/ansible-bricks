import { useEffect, useMemo, useState } from 'react';
import {
  Activity,
  ChevronDown,
  ChevronRight,
  Cpu,
  HardDrive,
  Pause,
  Play,
  Radio,
  Search,
  Server,
  Terminal,
} from 'lucide-react';
import type { ProcessItem, ProcessSnapshot } from '../types';
import { formatTime, formatTokens, formatUptime, getProcesses } from '../api';
import { StatusBadge } from './StatusBadge';

type SortKey = 'cpu_percent' | 'memory_mb' | 'uptime_seconds' | 'pid';

const CATEGORY_STYLES: Record<string, string> = {
  conveyor: 'bg-sky-500/15 text-sky-300 border-sky-500/40',
  agent: 'bg-violet-500/15 text-violet-300 border-violet-500/40',
  build_test: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/40',
  ansible: 'bg-amber-500/15 text-amber-300 border-amber-500/40',
  browser: 'bg-pink-500/15 text-pink-300 border-pink-500/40',
  git: 'bg-orange-500/15 text-orange-300 border-orange-500/40',
  other: 'bg-slate-700/30 text-slate-400 border-slate-700',
};

const CATEGORIES = ['all', 'conveyor', 'agent', 'build_test', 'ansible', 'browser', 'git', 'other'];

export function ProcessWatchPanel({
  onSelectRun,
}: {
  onSelectRun?: (runId: string) => void;
}) {
  const [snapshot, setSnapshot] = useState<ProcessSnapshot | null>(null);
  const [scope, setScope] = useState<'workspace' | 'all'>('workspace');
  const [intervalSec, setIntervalSec] = useState<number>(2);
  const [paused, setPaused] = useState<boolean>(false);
  const [connected, setConnected] = useState<boolean>(false);
  const [category, setCategory] = useState<string>('all');
  const [search, setSearch] = useState<string>('');
  const [sortBy, setSortBy] = useState<SortKey>('cpu_percent');
  const [expandedPid, setExpandedPid] = useState<number | null>(null);

  useEffect(() => {
    let cancelled = false;
    getProcesses(scope)
      .then((snap) => {
        if (!cancelled) setSnapshot(snap);
      })
      .catch((err) => console.error('Failed to load initial process snapshot:', err));

    if (paused) {
      setConnected(false);
      return () => {
        cancelled = true;
      };
    }

    const url = `/api/processes/stream?scope=${encodeURIComponent(scope)}&interval=${intervalSec}`;
    const es = new EventSource(url);
    es.addEventListener('connected', () => setConnected(true));
    es.addEventListener('snapshot', (evt) => {
      try {
        const parsed = JSON.parse((evt as MessageEvent).data) as ProcessSnapshot;
        setSnapshot(parsed);
        setConnected(true);
      } catch {
        // ignore malformed frame
      }
    });
    es.onerror = () => setConnected(false);

    return () => {
      cancelled = true;
      es.close();
    };
  }, [scope, intervalSec, paused]);

  const filteredProcesses = useMemo(() => {
    if (!snapshot) return [];
    const q = search.trim().toLowerCase();
    const list = snapshot.processes.filter((p) => {
      if (category !== 'all' && p.category !== category) return false;
      if (
        q &&
        !p.name.toLowerCase().includes(q) &&
        !p.cmdline.toLowerCase().includes(q) &&
        !p.cwd.toLowerCase().includes(q) &&
        !String(p.pid).includes(q)
      ) {
        return false;
      }
      return true;
    });

    return [...list].sort((a: ProcessItem, b: ProcessItem) => {
      if (sortBy === 'pid') return a.pid - b.pid;
      return b[sortBy] - a[sortBy];
    });
  }, [snapshot, category, search, sortBy]);

  return (
    <div className="space-y-4">
      {/* Control Header */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-800 bg-slate-900/70 px-4 py-3">
        <div className="flex items-center gap-2.5">
          <Server className="h-4 w-4 text-sky-400" />
          <div>
            <div className="flex items-center gap-2">
              <h2 className="text-sm font-semibold text-slate-100">Real-Time Process Watch</h2>
              <span
                className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 font-mono text-[10px] ${
                  paused
                    ? 'bg-slate-800 text-slate-400'
                    : connected
                    ? 'bg-emerald-500/15 text-emerald-300'
                    : 'bg-amber-500/15 text-amber-300'
                }`}
              >
                <Radio className={`h-2.5 w-2.5 ${connected && !paused ? 'animate-pulse' : ''}`} />
                {paused ? 'PAUSED' : connected ? `LIVE ${intervalSec}s` : 'CONNECTING'}
              </span>
            </div>
            <p className="font-mono text-[11px] text-slate-500">
              Updated {formatTime(snapshot?.timestamp)} · Read-only monitor with secret redaction
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex rounded-lg border border-slate-800 bg-slate-950 p-0.5 text-xs">
            <button
              type="button"
              onClick={() => setScope('workspace')}
              className={`rounded-md px-2.5 py-1 font-medium transition ${
                scope === 'workspace'
                  ? 'bg-sky-500/20 text-sky-200'
                  : 'text-slate-400 hover:text-slate-200'
              }`}
            >
              Workspace &amp; Tools
            </button>
            <button
              type="button"
              onClick={() => setScope('all')}
              className={`rounded-md px-2.5 py-1 font-medium transition ${
                scope === 'all'
                  ? 'bg-sky-500/20 text-sky-200'
                  : 'text-slate-400 hover:text-slate-200'
              }`}
            >
              All Processes
            </button>
          </div>

          <select
            value={intervalSec}
            onChange={(e) => setIntervalSec(Number(e.target.value))}
            aria-label="Refresh interval"
            className="rounded-lg border border-slate-800 bg-slate-950 px-2 py-1.5 font-mono text-xs text-slate-200 focus:border-sky-500 focus:outline-none"
          >
            <option value={1}>1s tick</option>
            <option value={2}>2s tick</option>
            <option value={5}>5s tick</option>
          </select>

          <button
            type="button"
            onClick={() => setPaused((p) => !p)}
            className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-medium transition ${
              paused
                ? 'border-emerald-500/40 bg-emerald-500/15 text-emerald-200'
                : 'border-slate-700 bg-slate-950 text-slate-300 hover:text-white'
            }`}
          >
            {paused ? <Play className="h-3.5 w-3.5" /> : <Pause className="h-3.5 w-3.5" />}
            {paused ? 'Resume' : 'Pause'}
          </button>
        </div>
      </div>

      {/* Host Telemetry Cards */}
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-3.5">
          <div className="flex items-center justify-between text-xs text-slate-400 mb-1">
            <span className="inline-flex items-center gap-1.5">
              <Cpu className="h-3.5 w-3.5 text-sky-400" /> Host CPU
            </span>
            <span className="font-mono text-[11px]">{snapshot?.host.cpu_count ?? '—'} cores</span>
          </div>
          <div className="font-mono text-xl font-bold text-slate-100">
            {snapshot ? `${snapshot.host.cpu_percent.toFixed(1)}%` : '—'}
          </div>
          <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-slate-800">
            <div
              className="h-full rounded-full bg-sky-400 transition-all duration-300"
              style={{ width: `${Math.min(100, snapshot?.host.cpu_percent ?? 0)}%` }}
            />
          </div>
          {snapshot && snapshot.host.load_avg.length > 0 && (
            <div className="mt-1.5 font-mono text-[10px] text-slate-500">
              load avg: {snapshot.host.load_avg.join(' / ')}
            </div>
          )}
        </div>

        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-3.5">
          <div className="flex items-center justify-between text-xs text-slate-400 mb-1">
            <span className="inline-flex items-center gap-1.5">
              <HardDrive className="h-3.5 w-3.5 text-emerald-400" /> Host Memory
            </span>
            <span className="font-mono text-[11px]">
              {snapshot ? `${snapshot.host.memory_percent.toFixed(1)}%` : '—'}
            </span>
          </div>
          <div className="font-mono text-xl font-bold text-slate-100">
            {snapshot
              ? `${(snapshot.host.memory_used_mb / 1024).toFixed(1)} / ${(snapshot.host.memory_total_mb / 1024).toFixed(1)} GB`
              : '—'}
          </div>
          <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-slate-800">
            <div
              className="h-full rounded-full bg-emerald-400 transition-all duration-300"
              style={{ width: `${Math.min(100, snapshot?.host.memory_percent ?? 0)}%` }}
            />
          </div>
        </div>

        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-3.5">
          <div className="flex items-center justify-between text-xs text-slate-400 mb-1">
            <span className="inline-flex items-center gap-1.5">
              <Terminal className="h-3.5 w-3.5 text-violet-400" /> Watched Processes
            </span>
            <span className="font-mono text-[11px] text-sky-300">
              {snapshot?.summary.in_repo_count ?? 0} in repo
            </span>
          </div>
          <div className="font-mono text-xl font-bold text-slate-100">
            {snapshot?.summary.process_count ?? 0}
          </div>
          <div className="mt-1.5 font-mono text-[10px] text-slate-500">
            scope: {scope === 'workspace' ? 'workspace & dev tools' : 'all visible processes'}
          </div>
        </div>

        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-3.5">
          <div className="flex items-center justify-between text-xs text-slate-400 mb-1">
            <span className="inline-flex items-center gap-1.5">
              <Activity className="h-3.5 w-3.5 text-amber-400" /> Conveyor Activity
            </span>
            <span className="font-mono text-[11px]">
              {snapshot?.summary.active_stages_count ?? 0} running stages
            </span>
          </div>
          <div className="font-mono text-xl font-bold text-slate-100">
            {snapshot?.summary.active_runs_count ?? 0} active runs
          </div>
          <div className="mt-1.5 font-mono text-[10px] text-slate-500">
            RUNNING / FIX_LOOP / NEEDS_HUMAN
          </div>
        </div>
      </div>

      {/* Active Conveyor Runs & Stages */}
      {snapshot &&
        (snapshot.conveyor.active_runs.length > 0 || snapshot.conveyor.active_stages.length > 0) && (
          <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 space-y-3">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
              Active Conveyor Runs &amp; Subagent Stages
            </h3>
            <div className="grid grid-cols-1 gap-2.5 md:grid-cols-2">
              {snapshot.conveyor.active_runs.map((run) => (
                <button
                  key={run.id}
                  type="button"
                  onClick={() => onSelectRun?.(run.id)}
                  className="flex items-center justify-between gap-3 rounded-lg border border-slate-800 bg-slate-950/80 px-3.5 py-2.5 text-left transition hover:border-sky-500/50"
                >
                  <div className="min-w-0">
                    <div className="flex items-center gap-2">
                      <span className="font-mono text-xs font-bold text-sky-300">{run.task_id}</span>
                      <StatusBadge status={run.status} compact />
                      <span className="font-mono text-[10px] text-slate-500">
                        iter {run.iteration}/{run.max_iterations}
                      </span>
                    </div>
                    <div className="mt-1 truncate font-mono text-[11px] text-slate-400">
                      {run.current_phase || 'In progress'} · {run.branch_name}
                    </div>
                  </div>
                  <div className="shrink-0 text-right font-mono text-[11px] text-slate-400">
                    <div>{formatTokens(run.total_tokens)} tok</div>
                    <div className="text-slate-500">{formatTime(run.updated_at)}</div>
                  </div>
                </button>
              ))}
            </div>
          </div>
        )}

      {/* Live OS Processes Table */}
      <div className="rounded-xl border border-slate-800 bg-slate-900/70 overflow-hidden">
        <div className="flex flex-wrap items-center justify-between gap-2.5 border-b border-slate-800 px-4 py-3">
          <div className="flex flex-wrap items-center gap-1.5">
            {CATEGORIES.map((cat) => {
              const count =
                cat === 'all'
                  ? snapshot?.summary.process_count ?? 0
                  : snapshot?.summary.categories[cat] ?? 0;
              const active = category === cat;
              return (
                <button
                  key={cat}
                  type="button"
                  onClick={() => setCategory(cat)}
                  className={`rounded-md border px-2 py-0.5 font-mono text-[10px] font-semibold transition ${
                    active
                      ? 'border-sky-500/50 bg-sky-500/20 text-sky-200'
                      : 'border-slate-800 bg-slate-950 text-slate-400 hover:text-slate-200'
                  }`}
                >
                  {cat} <span className="text-slate-500">{count}</span>
                </button>
              );
            })}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <div className="relative">
              <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-500" />
              <input
                type="search"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Filter PID, command, path..."
                className="rounded-md border border-slate-700 bg-slate-950 pl-8 pr-2.5 py-1 text-xs text-slate-200 placeholder:text-slate-500 focus:border-sky-500 focus:outline-none"
              />
            </div>

            <select
              value={sortBy}
              onChange={(e) => setSortBy(e.target.value as SortKey)}
              aria-label="Sort processes by"
              className="rounded-md border border-slate-700 bg-slate-950 px-2 py-1 text-xs text-slate-200 focus:border-sky-500 focus:outline-none"
            >
              <option value="cpu_percent">Sort: CPU %</option>
              <option value="memory_mb">Sort: Memory</option>
              <option value="uptime_seconds">Sort: Uptime</option>
              <option value="pid">Sort: PID</option>
            </select>
          </div>
        </div>

        <div className="overflow-x-auto max-h-[520px] overflow-y-auto">
          <table className="w-full border-collapse text-left font-mono text-xs">
            <thead className="sticky top-0 z-10 bg-slate-950 text-[10px] uppercase tracking-wider text-slate-400 border-b border-slate-800">
              <tr>
                <th className="px-3 py-2 w-10"></th>
                <th className="px-3 py-2">PID</th>
                <th className="px-3 py-2">Process</th>
                <th className="px-3 py-2">Category</th>
                <th className="px-3 py-2">State</th>
                <th className="px-3 py-2 text-right">CPU %</th>
                <th className="px-3 py-2 text-right">Memory</th>
                <th className="px-3 py-2 text-right">Uptime</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {filteredProcesses.length === 0 ? (
                <tr>
                  <td colSpan={8} className="p-6 text-center text-slate-500">
                    No matching processes found.
                  </td>
                </tr>
              ) : (
                filteredProcesses.map((p) => {
                  const isOpen = expandedPid === p.pid;
                  return (
                    <tr
                      key={p.pid}
                      onClick={() => setExpandedPid(isOpen ? null : p.pid)}
                      className={`cursor-pointer transition ${
                        p.in_repo
                          ? 'bg-sky-950/15 hover:bg-sky-950/30'
                          : 'hover:bg-slate-800/40'
                      }`}
                    >
                      <td className="px-3 py-2 text-slate-500">
                        {isOpen ? (
                          <ChevronDown className="h-3.5 w-3.5" />
                        ) : (
                          <ChevronRight className="h-3.5 w-3.5" />
                        )}
                      </td>
                      <td className="px-3 py-2 text-slate-300">{p.pid}</td>
                      <td className="px-3 py-2 max-w-[380px]">
                        <div className="flex items-center gap-1.5">
                          <span className="font-semibold text-slate-100">{p.name}</span>
                          {p.in_repo && (
                            <span className="rounded bg-sky-500/20 px-1 py-0.2 text-[9px] font-bold text-sky-300">
                              REPO
                            </span>
                          )}
                        </div>
                        <div className="truncate text-[11px] text-slate-400">{p.cmdline}</div>
                        {isOpen && (
                          <div className="mt-2 space-y-1 rounded border border-slate-800 bg-slate-950 p-2 text-[11px] text-slate-300 whitespace-pre-wrap break-all">
                            <div>
                              <span className="text-slate-500">PPID:</span> {p.ppid}
                            </div>
                            {p.cwd && (
                              <div>
                                <span className="text-slate-500">CWD:</span> {p.cwd}
                              </div>
                            )}
                            <div>
                              <span className="text-slate-500">CMD:</span> {p.cmdline}
                            </div>
                          </div>
                        )}
                      </td>
                      <td className="px-3 py-2">
                        <span
                          className={`inline-flex rounded border px-1.5 py-0.5 text-[10px] ${
                            CATEGORY_STYLES[p.category] ?? CATEGORY_STYLES.other
                          }`}
                        >
                          {p.category}
                        </span>
                      </td>
                      <td className="px-3 py-2 text-slate-400">{p.status}</td>
                      <td
                        className={`px-3 py-2 text-right font-semibold ${
                          p.cpu_percent >= 50
                            ? 'text-rose-300'
                            : p.cpu_percent >= 10
                            ? 'text-amber-300'
                            : 'text-slate-200'
                        }`}
                      >
                        {p.cpu_percent.toFixed(1)}%
                      </td>
                      <td className="px-3 py-2 text-right text-slate-200">
                        {p.memory_mb.toFixed(1)} MB
                      </td>
                      <td className="px-3 py-2 text-right text-slate-400">
                        {formatUptime(p.uptime_seconds)}
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
