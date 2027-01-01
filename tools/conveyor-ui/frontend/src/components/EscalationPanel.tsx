import { useState } from 'react';
import { AlertOctagon, CheckCircle, RotateCcw, XOctagon } from 'lucide-react';
import type { RunDetail } from '../types';
import { formatTime, postApproval } from '../api';
import { StatusBadge } from './StatusBadge';

export function EscalationPanel({
  run,
  onUpdated,
}: {
  run: RunDetail;
  onUpdated: (updated: RunDetail) => void;
}) {
  const [guidance, setGuidance] = useState('');
  const [submitting, setSubmitting] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function handleAction(action: 'approve_override' | 'retry_with_guidance' | 'abort_run') {
    setSubmitting(action);
    setError(null);
    setFeedback(null);
    try {
      const res = await postApproval(run.id, action, guidance);
      onUpdated(res.run);
      setGuidance('');
      setFeedback(`Action "${action}" recorded. Run status is now ${res.run.status}.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to submit decision');
    } finally {
      setSubmitting(null);
    }
  }

  return (
    <div className="space-y-4">
      <div
        className={`rounded-xl border p-4 ${
          run.status === 'NEEDS_HUMAN'
            ? 'border-rose-500/50 bg-rose-950/20'
            : 'border-slate-800 bg-slate-900/70'
        }`}
      >
        <div className="flex items-start justify-between gap-3 mb-3">
          <div className="flex items-center gap-2">
            <AlertOctagon
              className={`h-5 w-5 ${
                run.status === 'NEEDS_HUMAN' ? 'text-rose-400' : 'text-slate-400'
              }`}
            />
            <div>
              <h3 className="text-sm font-semibold text-slate-100">
                Human Escalation &amp; Approval Controls
              </h3>
              <p className="text-xs text-slate-400">
                Override failing gates, inject human guidance for retry, or abort this Conveyor run.
              </p>
            </div>
          </div>
          <StatusBadge status={run.status} />
        </div>

        {run.escalation_reason && (
          <div className="mb-3 rounded-lg border border-rose-500/30 bg-slate-950/80 p-3 text-xs text-rose-200">
            <strong className="uppercase tracking-wider text-[10px] text-rose-400 block mb-1">
              Escalation Reason
            </strong>
            {run.escalation_reason}
          </div>
        )}

        <label className="block text-xs font-medium text-slate-300 mb-1.5" htmlFor="guidance-input">
          Human Guidance / Override Rationale
        </label>
        <textarea
          id="guidance-input"
          rows={3}
          value={guidance}
          onChange={(e) => setGuidance(e.target.value)}
          placeholder="Optional for override/abort; recommended for Retry with Guidance (e.g., 'Use os.O_NOFOLLOW on resolved parent fd in project_files.py')..."
          className="w-full rounded-lg border border-slate-700 bg-slate-950 p-2.5 text-xs text-slate-100 placeholder:text-slate-500 focus:border-sky-500 focus:outline-none"
        />

        {feedback && (
          <div className="mt-2.5 rounded-md border border-emerald-500/40 bg-emerald-950/30 px-3 py-2 text-xs text-emerald-200">
            {feedback}
          </div>
        )}
        {error && (
          <div className="mt-2.5 rounded-md border border-rose-500/40 bg-rose-950/30 px-3 py-2 text-xs text-rose-200">
            {error}
          </div>
        )}

        <div className="mt-3 flex flex-wrap gap-2">
          <button
            type="button"
            disabled={submitting !== null}
            onClick={() => handleAction('approve_override')}
            className="inline-flex items-center gap-1.5 rounded-lg border border-emerald-500/40 bg-emerald-600/20 px-3 py-1.5 text-xs font-semibold text-emerald-200 hover:bg-emerald-600/30 disabled:opacity-50"
          >
            <CheckCircle className="h-3.5 w-3.5" />
            {submitting === 'approve_override' ? 'Approving...' : 'Approve Override'}
          </button>

          <button
            type="button"
            disabled={submitting !== null}
            onClick={() => handleAction('retry_with_guidance')}
            className="inline-flex items-center gap-1.5 rounded-lg border border-sky-500/40 bg-sky-600/20 px-3 py-1.5 text-xs font-semibold text-sky-200 hover:bg-sky-600/30 disabled:opacity-50"
          >
            <RotateCcw className="h-3.5 w-3.5" />
            {submitting === 'retry_with_guidance' ? 'Queueing...' : 'Retry with Guidance'}
          </button>

          <button
            type="button"
            disabled={submitting !== null}
            onClick={() => handleAction('abort_run')}
            className="inline-flex items-center gap-1.5 rounded-lg border border-rose-500/40 bg-rose-600/20 px-3 py-1.5 text-xs font-semibold text-rose-200 hover:bg-rose-600/30 disabled:opacity-50"
          >
            <XOctagon className="h-3.5 w-3.5" />
            {submitting === 'abort_run' ? 'Aborting...' : 'Abort Run'}
          </button>
        </div>
      </div>

      {/* Approval Audit Trail */}
      <div className="rounded-xl border border-slate-800 bg-slate-900/70">
        <div className="border-b border-slate-800 px-4 py-2.5">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
            Escalation &amp; Approval Audit Trail ({run.approvals.length})
          </h3>
        </div>
        <div className="divide-y divide-slate-800/70">
          {run.approvals.length === 0 ? (
            <p className="p-4 text-xs text-slate-500">No escalations or approvals recorded for this run.</p>
          ) : (
            run.approvals.map((a) => (
              <div key={a.id} className="px-4 py-3 text-xs space-y-1">
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <span className="font-mono font-semibold text-slate-200">{a.action}</span>
                    <span className="text-slate-500">by {a.actor}</span>
                    {a.previous_status && a.new_status && (
                      <span className="font-mono text-[11px] text-slate-400">
                        ({a.previous_status} → {a.new_status})
                      </span>
                    )}
                  </div>
                  <span className="font-mono text-[11px] text-slate-500">
                    {formatTime(a.created_at)}
                  </span>
                </div>
                {a.guidance && <p className="text-slate-300">{a.guidance}</p>}
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
}
