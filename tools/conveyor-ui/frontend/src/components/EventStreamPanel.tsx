import { useMemo, useState } from 'react';
import { Radio, Search, Terminal } from 'lucide-react';
import type { EventItem } from '../types';
import { formatTime } from '../api';

const LEVEL_COLORS: Record<string, string> = {
  error: 'text-rose-400 bg-rose-500/10 border-rose-500/30',
  warn: 'text-amber-300 bg-amber-500/10 border-amber-500/30',
  info: 'text-sky-300 bg-sky-500/10 border-sky-500/30',
  debug: 'text-slate-400 bg-slate-800 border-slate-700',
};

export function EventStreamPanel({
  events,
  sseConnected,
  scopeRunId,
}: {
  events: EventItem[];
  sseConnected: boolean;
  scopeRunId: string | null;
}) {
  const [levelFilter, setLevelFilter] = useState<string>('all');
  const [sourceFilter, setSourceFilter] = useState<string>('all');
  const [query, setQuery] = useState<string>('');

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return events.filter((ev) => {
      if (scopeRunId && ev.run_id !== scopeRunId) return false;
      if (levelFilter !== 'all' && ev.level !== levelFilter) return false;
      if (sourceFilter !== 'all' && !ev.source.startsWith(sourceFilter)) return false;
      if (
        q &&
        !ev.message.toLowerCase().includes(q) &&
        !(ev.tool_name || '').toLowerCase().includes(q) &&
        !ev.event_type.toLowerCase().includes(q)
      ) {
        return false;
      }
      return true;
    });
  }, [events, scopeRunId, levelFilter, sourceFilter, query]);

  return (
    <div className="rounded-xl border border-slate-800 bg-slate-900/70 flex flex-col overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 px-4 py-2.5">
        <div className="flex items-center gap-2">
          <Terminal className="h-4 w-4 text-sky-400" />
          <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-300">
            Live Telemetry Stream ({filtered.length})
          </h3>
          <span
            className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] font-mono ${
              sseConnected
                ? 'bg-emerald-500/15 text-emerald-300'
                : 'bg-amber-500/15 text-amber-300'
            }`}
          >
            <Radio className="h-2.5 w-2.5" />
            {sseConnected ? 'SSE LIVE' : 'RECONNECTING'}
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="relative">
            <Search className="pointer-events-none absolute left-2 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-500" />
            <input
              type="search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Filter logs..."
              className="rounded-md border border-slate-700 bg-slate-950 pl-7 pr-2.5 py-1 text-xs text-slate-200 placeholder:text-slate-500 focus:border-sky-500 focus:outline-none"
            />
          </div>
          <select
            value={levelFilter}
            onChange={(e) => setLevelFilter(e.target.value)}
            aria-label="Filter by log level"
            className="rounded-md border border-slate-700 bg-slate-950 px-2 py-1 text-xs text-slate-200 focus:border-sky-500 focus:outline-none"
          >
            <option value="all">All levels</option>
            <option value="info">Info</option>
            <option value="warn">Warn</option>
            <option value="error">Error</option>
          </select>
          <select
            value={sourceFilter}
            onChange={(e) => setSourceFilter(e.target.value)}
            aria-label="Filter by event source"
            className="rounded-md border border-slate-700 bg-slate-950 px-2 py-1 text-xs text-slate-200 focus:border-sky-500 focus:outline-none"
          >
            <option value="all">All sources</option>
            <option value="workflow">Workflow</option>
            <option value="hook">Hooks</option>
            <option value="human">Human</option>
          </select>
        </div>
      </div>

      <div className="max-h-[460px] overflow-y-auto divide-y divide-slate-800/60 bg-slate-950/90 font-mono text-xs">
        {filtered.length === 0 ? (
          <div className="p-6 text-center text-slate-500">No telemetry events match the active filter.</div>
        ) : (
          filtered.map((ev) => (
            <div key={ev.id} className="flex items-start gap-2.5 px-3.5 py-2 hover:bg-slate-900/60">
              <span className="shrink-0 text-[11px] text-slate-500 w-[68px]">
                {formatTime(ev.created_at)}
              </span>
              <span
                className={`shrink-0 rounded border px-1.5 py-0.2 text-[10px] uppercase ${
                  LEVEL_COLORS[ev.level] ?? LEVEL_COLORS.info
                }`}
              >
                {ev.level}
              </span>
              <span className="shrink-0 rounded bg-slate-800/90 px-1.5 py-0.2 text-[10px] text-slate-400">
                {ev.source}
              </span>
              <span className="text-slate-200 break-words min-w-0 flex-1">{ev.message}</span>
            </div>
          ))
        )}
      </div>
    </div>
  );
}
