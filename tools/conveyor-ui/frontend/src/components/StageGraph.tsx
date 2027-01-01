import { useState } from 'react';
import { ArrowRight, CheckCircle2, ChevronDown, ChevronRight, CircleDot, Cpu, XCircle } from 'lucide-react';
import type { RunDetail, StageRecord } from '../types';
import { formatTime, formatTokens } from '../api';
import { StatusBadge } from './StatusBadge';

const PHASE_ORDER = ['Plan & Contract', 'Build', 'Quality Gates', 'Auto-Fix'];

function stageIcon(status: string) {
  if (status === 'COMPLETED') return <CheckCircle2 className="h-4 w-4 text-emerald-400 shrink-0" />;
  if (status === 'FAILED') return <XCircle className="h-4 w-4 text-rose-400 shrink-0" />;
  return <CircleDot className="h-4 w-4 text-sky-400 animate-pulse shrink-0" />;
}

export function StageGraph({ run }: { run: RunDetail }) {
  const [expandedStageId, setExpandedStageId] = useState<number | null>(null);

  // Group stages by phase bucket for visual pipeline diagram
  const grouped = new Map<string, StageRecord[]>();
  for (const s of run.stages) {
    const bucket = s.phase_name.startsWith('Auto-Fix')
      ? 'Auto-Fix'
      : s.phase_name.startsWith('Quality Gates')
      ? 'Quality Gates'
      : s.phase_name;
    const list = grouped.get(bucket) ?? [];
    list.push(s);
    grouped.set(bucket, list);
  }

  const orderedPhases = [
    ...PHASE_ORDER.filter((p) => grouped.has(p)),
    ...Array.from(grouped.keys()).filter((p) => !PHASE_ORDER.includes(p)),
  ];

  return (
    <div className="space-y-4">
      {/* Visual Horizontal Pipeline Graph */}
      <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
        <div className="mb-3 flex items-center justify-between">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
            Pipeline Stage Graph
          </h3>
          <span className="font-mono text-xs text-slate-400">
            Fix Attempts:{' '}
            <strong className={run.iteration >= run.max_iterations ? 'text-rose-300' : 'text-slate-100'}>
              {run.iteration}/{run.max_iterations}
            </strong>
          </span>
        </div>

        {orderedPhases.length === 0 ? (
          <p className="text-sm text-slate-500">No pipeline stages recorded yet.</p>
        ) : (
          <div className="flex flex-wrap items-stretch gap-2 overflow-x-auto pb-1">
            {orderedPhases.map((phaseName, idx) => {
              const phaseStages = grouped.get(phaseName) ?? [];
              const phaseTokens = phaseStages.reduce((acc, s) => acc + s.total_tokens, 0);
              const anyFailed = phaseStages.some((s) => s.status === 'FAILED');
              const allDone = phaseStages.every((s) => s.status === 'COMPLETED');
              const borderCls = anyFailed
                ? 'border-rose-500/50 bg-rose-950/20'
                : allDone
                ? 'border-emerald-500/40 bg-slate-950/70'
                : 'border-sky-500/40 bg-sky-950/20';

              return (
                <div key={phaseName} className="flex items-center gap-2">
                  <div className={`min-w-[190px] rounded-lg border p-3 ${borderCls}`}>
                    <div className="mb-2 flex items-center justify-between gap-2">
                      <span className="text-xs font-semibold text-slate-200">{phaseName}</span>
                      <span className="inline-flex items-center gap-1 font-mono text-[11px] text-slate-400">
                        <Cpu className="h-3 w-3" />
                        {formatTokens(phaseTokens)}
                      </span>
                    </div>
                    <div className="space-y-1.5">
                      {phaseStages.map((st) => (
                        <button
                          key={st.id}
                          type="button"
                          onClick={() => setExpandedStageId(expandedStageId === st.id ? null : st.id)}
                          className={`flex w-full items-center justify-between gap-2 rounded border px-2 py-1 text-left text-xs transition ${
                            expandedStageId === st.id
                              ? 'border-sky-400/60 bg-sky-500/10 text-sky-200'
                              : 'border-slate-800 bg-slate-900/90 text-slate-300 hover:border-slate-700'
                          }`}
                        >
                          <span className="flex items-center gap-1.5 truncate">
                            {stageIcon(st.status)}
                            <span className="truncate font-mono">{st.stage_name}</span>
                          </span>
                          <span className="font-mono text-[10px] text-slate-500">
                            #{st.iteration}
                          </span>
                        </button>
                      ))}
                    </div>
                  </div>
                  {idx < orderedPhases.length - 1 && (
                    <ArrowRight className="h-4 w-4 text-slate-600 shrink-0" />
                  )}
                </div>
              );
            })}

            {/* Final Terminal Node */}
            <div className="flex items-center gap-2">
              <ArrowRight className="h-4 w-4 text-slate-600 shrink-0" />
              <div className="flex min-w-[140px] flex-col items-center justify-center rounded-lg border border-slate-700 bg-slate-950/80 p-3 text-center">
                <span className="mb-1.5 text-[11px] uppercase tracking-wider text-slate-500">
                  Outcome
                </span>
                <StatusBadge status={run.status} />
              </div>
            </div>
          </div>
        )}
      </div>

      {/* Stage Execution Details & Subagent Outputs */}
      <div className="rounded-xl border border-slate-800 bg-slate-900/70">
        <div className="border-b border-slate-800 px-4 py-2.5">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
            Subagent Stages &amp; Outputs ({run.stages.length})
          </h3>
        </div>
        <div className="divide-y divide-slate-800/80">
          {run.stages.map((st) => {
            const isOpen = expandedStageId === st.id;
            return (
              <div key={st.id} className="px-4 py-2.5">
                <button
                  type="button"
                  onClick={() => setExpandedStageId(isOpen ? null : st.id)}
                  className="flex w-full items-center justify-between gap-3 text-left"
                >
                  <div className="flex items-center gap-2.5 min-w-0">
                    {isOpen ? (
                      <ChevronDown className="h-4 w-4 text-slate-500 shrink-0" />
                    ) : (
                      <ChevronRight className="h-4 w-4 text-slate-500 shrink-0" />
                    )}
                    {stageIcon(st.status)}
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-medium text-sm text-slate-100">
                          {st.agent_role || st.stage_name}
                        </span>
                        <span className="rounded bg-slate-800 px-1.5 py-0.5 font-mono text-[10px] text-slate-400">
                          {st.phase_name} · iter {st.iteration}
                        </span>
                      </div>
                      {st.summary && (
                        <p className="truncate text-xs text-slate-400 mt-0.5">{st.summary}</p>
                      )}
                    </div>
                  </div>
                  <div className="flex items-center gap-3 shrink-0 font-mono text-xs text-slate-400">
                    <span>{formatTokens(st.total_tokens)} tok</span>
                    <span className="text-slate-500">{formatTime(st.started_at)}</span>
                  </div>
                </button>

                {isOpen && (
                  <div className="mt-3 ml-6 space-y-2 rounded-lg border border-slate-800 bg-slate-950 p-3 text-xs">
                    <div className="flex flex-wrap gap-4 font-mono text-[11px] text-slate-400">
                      <span>Input: {formatTokens(st.input_tokens)}</span>
                      <span>Output: {formatTokens(st.output_tokens)}</span>
                      <span>Cache Read: {formatTokens(st.cache_read_tokens)}</span>
                      <span>Total: {formatTokens(st.total_tokens)}</span>
                      {st.agent_conversation_id && (
                        <span>Conv: {st.agent_conversation_id.slice(0, 12)}</span>
                      )}
                    </div>
                    {st.output ? (
                      <pre className="max-h-64 overflow-auto rounded bg-slate-900/90 p-2.5 font-mono text-[11px] text-slate-300">
                        {JSON.stringify(st.output, null, 2)}
                      </pre>
                    ) : (
                      <p className="text-slate-500">{st.summary || 'No structured JSON output recorded.'}</p>
                    )}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </div>

      {/* Shared Implementation Contract */}
      {run.contract && (
        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
          <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-400">
            Shared Implementation Contract
          </h3>
          <pre className="max-h-60 overflow-auto rounded-lg bg-slate-950 p-3 font-mono text-xs text-slate-300">
            {JSON.stringify(run.contract, null, 2)}
          </pre>
        </div>
      )}
    </div>
  );
}
