import { useEffect, useRef, useState } from 'react';
import { AlertTriangle, Code2, Image as ImageIcon, Layout, ShieldAlert, X } from 'lucide-react';
import type { ArtifactRecord, GateVerdict, RunDetail } from '../types';
import { formatTime } from '../api';
import { StatusBadge } from './StatusBadge';

const GATE_META: Record<string, { label: string; icon: typeof Code2 }> = {
  'code-review': { label: 'Code Review', icon: Code2 },
  security: { label: 'Security Audit', icon: ShieldAlert },
  'ui-review': { label: 'UI, E2E & i18n Review', icon: Layout },
};

export function GatesPanel({ run }: { run: RunDetail }) {
  const [selectedArtifact, setSelectedArtifact] = useState<ArtifactRecord | null>(null);
  const dialogRef = useRef<HTMLDialogElement | null>(null);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (selectedArtifact && !dialog.open) {
      dialog.showModal();
    } else if (!selectedArtifact && dialog.open) {
      dialog.close();
    }
  }, [selectedArtifact]);

  const latestEntries = ['code-review', 'security', 'ui-review'].map((key) => ({
    key,
    meta: GATE_META[key],
    verdict: run.latest_verdicts[key] as GateVerdict | undefined,
  }));

  return (
    <div className="space-y-4">
      {/* Latest Verdict Summary Cards */}
      <div className="grid grid-cols-1 gap-3 lg:grid-cols-3">
        {latestEntries.map(({ key, meta, verdict }) => {
          const Icon = meta.icon;
          return (
            <div
              key={key}
              className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 flex flex-col justify-between"
            >
              <div>
                <div className="flex items-center justify-between gap-2 mb-2">
                  <div className="flex items-center gap-2 text-slate-200 font-medium text-sm">
                    <Icon className="h-4 w-4 text-sky-400" />
                    <span>{meta.label}</span>
                  </div>
                  <StatusBadge status={verdict ? verdict.status : 'SKIPPED'} compact />
                </div>
                <p className="text-xs text-slate-400 leading-relaxed">
                  {verdict ? verdict.summary : 'Not required for this run scope.'}
                </p>
              </div>
              {verdict && (
                <div className="mt-3 flex items-center justify-between border-t border-slate-800/80 pt-2 font-mono text-[11px] text-slate-400">
                  <span>iter #{verdict.iteration}</span>
                  <div className="flex gap-3">
                    <span className={verdict.blockers.length > 0 ? 'text-rose-300 font-semibold' : ''}>
                      {verdict.blockers.length} blockers
                    </span>
                    <span className={verdict.warnings.length > 0 ? 'text-amber-300' : ''}>
                      {verdict.warnings.length} warnings
                    </span>
                  </div>
                </div>
              )}
            </div>
          );
        })}
      </div>

      {/* Detailed Gate Verdicts & Blockers */}
      <div className="rounded-xl border border-slate-800 bg-slate-900/70">
        <div className="border-b border-slate-800 px-4 py-2.5">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
            Verdict History &amp; Blockers ({run.gate_verdicts.length})
          </h3>
        </div>
        <div className="divide-y divide-slate-800/80">
          {run.gate_verdicts.length === 0 ? (
            <p className="p-4 text-sm text-slate-500">No gate verdicts recorded yet.</p>
          ) : (
            run.gate_verdicts.map((v) => (
              <div key={v.id} className="p-4 space-y-2.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <StatusBadge status={v.status} compact />
                    <span className="font-mono text-xs font-semibold text-slate-200">
                      {v.gate_name}
                    </span>
                    <span className="rounded bg-slate-800 px-1.5 py-0.5 font-mono text-[10px] text-slate-400">
                      iteration {v.iteration}
                    </span>
                  </div>
                  <span className="font-mono text-[11px] text-slate-500">
                    {formatTime(v.created_at)}
                  </span>
                </div>
                <p className="text-xs text-slate-300">{v.summary}</p>

                {v.blockers.length > 0 && (
                  <div className="space-y-1.5">
                    {v.blockers.map((b, i) => (
                      <div
                        key={`${b.id}-${i}`}
                        className="rounded-lg border border-rose-500/30 bg-rose-950/20 p-3 text-xs"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2 mb-1">
                          <span className="font-semibold text-rose-200">
                            [{b.id}] {b.title}
                          </span>
                          <span className="rounded bg-rose-500/20 px-1.5 py-0.5 font-mono text-[10px] text-rose-200">
                            owner: {b.owner}
                          </span>
                        </div>
                        <div className="font-mono text-[11px] text-sky-300 mb-1">
                          {b.file}
                          {b.line ? `:${b.line}` : ''}
                        </div>
                        <p className="text-slate-300">{b.details}</p>
                      </div>
                    ))}
                  </div>
                )}

                {v.warnings.length > 0 && (
                  <div className="space-y-1">
                    {v.warnings.map((w, i) => (
                      <div
                        key={`${w.file}-${i}`}
                        className="flex items-start gap-2 rounded-md border border-amber-500/25 bg-amber-950/15 px-3 py-2 text-xs text-amber-200/90"
                      >
                        <AlertTriangle className="h-3.5 w-3.5 text-amber-400 shrink-0 mt-0.5" />
                        <div>
                          <span className="font-mono text-[11px] text-amber-300">
                            {w.file}
                            {w.line ? `:${w.line}` : ''}:{' '}
                          </span>
                          <span>{w.message}</span>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            ))
          )}
        </div>
      </div>

      {/* Playwright Screenshots & Artifact Viewer */}
      <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
        <div className="mb-3 flex items-center gap-2">
          <ImageIcon className="h-4 w-4 text-sky-400" />
          <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
            Playwright Screenshots &amp; Gate Artifacts ({run.artifacts.length})
          </h3>
        </div>
        {run.artifacts.length === 0 ? (
          <p className="text-xs text-slate-500">No screenshot or report artifacts captured for this run.</p>
        ) : (
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {run.artifacts.map((art) => {
              const url = `/api/artifacts/${encodeURI(art.rel_path)}`;
              const isImg = art.mime_type.startsWith('image/');
              return (
                <button
                  key={art.id}
                  type="button"
                  onClick={() => setSelectedArtifact(art)}
                  className="group overflow-hidden rounded-lg border border-slate-800 bg-slate-950 text-left transition hover:border-sky-500/60"
                >
                  {isImg ? (
                    <div className="aspect-video w-full overflow-hidden bg-slate-900">
                      <img
                        src={url}
                        alt={art.label}
                        className="h-full w-full object-cover transition group-hover:scale-[1.02]"
                      />
                    </div>
                  ) : (
                    <div className="flex aspect-video items-center justify-center bg-slate-900 font-mono text-xs text-slate-400">
                      {art.mime_type}
                    </div>
                  )}
                  <div className="p-2.5">
                    <div className="truncate font-mono text-xs text-slate-200">{art.label}</div>
                    <div className="mt-0.5 flex items-center justify-between text-[10px] text-slate-500">
                      <span>{art.gate_name || art.kind}</span>
                      <span>{(art.size_bytes / 1024).toFixed(1)} KB</span>
                    </div>
                  </div>
                </button>
              );
            })}
          </div>
        )}
      </div>

      {/* Native <dialog> Artifact Lightbox */}
      <dialog
        ref={dialogRef}
        onClose={() => setSelectedArtifact(null)}
        className="m-auto max-h-[90vh] max-w-5xl rounded-xl border border-slate-700 bg-slate-950 p-0 text-slate-100 shadow-2xl"
      >
        {selectedArtifact && (
          <div className="flex flex-col">
            <div className="flex items-center justify-between border-b border-slate-800 px-4 py-3">
              <div>
                <div className="font-mono text-sm font-semibold text-slate-100">
                  {selectedArtifact.label}
                </div>
                <div className="font-mono text-xs text-slate-400">
                  .conveyor/artifacts/{selectedArtifact.rel_path}
                </div>
              </div>
              <button
                type="button"
                onClick={() => setSelectedArtifact(null)}
                className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-800 hover:text-slate-100"
                aria-label="Close artifact viewer"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <div className="overflow-auto p-4 bg-slate-900/50">
              {selectedArtifact.mime_type.startsWith('image/') ? (
                <img
                  src={`/api/artifacts/${encodeURI(selectedArtifact.rel_path)}`}
                  alt={selectedArtifact.label}
                  className="max-h-[72vh] w-auto mx-auto rounded-lg border border-slate-800"
                />
              ) : (
                <a
                  href={`/api/artifacts/${encodeURI(selectedArtifact.rel_path)}`}
                  target="_blank"
                  rel="noreferrer"
                  className="text-sm text-sky-400 underline"
                >
                  Open artifact in new tab
                </a>
              )}
            </div>
          </div>
        )}
      </dialog>
    </div>
  );
}
