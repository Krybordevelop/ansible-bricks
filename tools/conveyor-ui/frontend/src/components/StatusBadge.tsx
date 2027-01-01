import type { RunStatus } from '../types';

const STATUS_STYLES: Record<string, string> = {
  RUNNING: 'bg-sky-500/15 text-sky-300 border-sky-500/40',
  FIX_LOOP: 'bg-amber-500/15 text-amber-300 border-amber-500/40',
  NEEDS_HUMAN: 'bg-rose-500/15 text-rose-300 border-rose-500/50 animate-pulse',
  PR_READY: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/40',
  MERGED: 'bg-violet-500/15 text-violet-300 border-violet-500/40',
  FAILED: 'bg-red-500/15 text-red-300 border-red-500/40',
  ABORTED: 'bg-slate-600/20 text-slate-400 border-slate-600/50',
  PASS: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/40',
  FAIL: 'bg-rose-500/15 text-rose-300 border-rose-500/40',
  COMPLETED: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/40',
  PENDING: 'bg-slate-700/30 text-slate-400 border-slate-700',
  SKIPPED: 'bg-slate-700/30 text-slate-400 border-slate-700',
};

export function StatusBadge({
  status,
  compact = false,
}: {
  status: RunStatus | string;
  compact?: boolean;
}) {
  const cls = STATUS_STYLES[status] ?? 'bg-slate-700/30 text-slate-300 border-slate-600';
  return (
    <span
      className={`inline-flex items-center rounded-md border font-mono font-semibold tracking-tight ${
        compact ? 'px-1.5 py-0.5 text-[10px]' : 'px-2 py-0.5 text-xs'
      } ${cls}`}
    >
      {status}
    </span>
  );
}
