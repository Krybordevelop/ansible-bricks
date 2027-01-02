import { useCallback, useEffect, useId, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { useTranslation } from 'react-i18next';
import {
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  FileCode2,
  FilePlus2,
  FolderTree,
  Layers,
  Loader2,
  Save,
  Search,
  Server,
  Trash2,
  X,
} from 'lucide-react';
import { inventoryApi } from '../../lib/api-client';
import { ApiError, getLocalizedErrorMessage } from '../../lib/errors';
import { cn } from '../../lib/utils';
import { formatVarsToYaml, validateYamlMapping } from '../../lib/yaml-validator';
import type {
  EffectiveVarsResponse,
  InventoryVarsFileResponse,
  VarSourceLayer,
} from '../../types/api';
import { Alert } from '../ui/Alert';
import { Badge, type BadgeVariant } from '../ui/Badge';
import { Button } from '../ui/Button';
import { Input } from '../ui/Input';
import { useToast } from '../ui/ToastContext';
import type { InventoryTargetSelection } from './InventoryGraph';

interface EffectiveVarsDrawerProps {
  projectId: string;
  target: InventoryTargetSelection | null;
  inventoryPath?: string;
  canEdit: boolean;
  onClose: () => void;
  onVarsMutated: () => void;
}

type DrawerTab = 'effective' | 'file';

const LAYER_BADGE_VARIANT: Record<VarSourceLayer, BadgeVariant> = {
  group_vars_all: 'default',
  inventory_all: 'outline',
  group_vars: 'primary',
  inventory_group: 'purple',
  inventory_host: 'warning',
  host_vars: 'success',
};

function formatVarValue(value: unknown): string {
  if (typeof value === 'string') {
    return value;
  }
  if (typeof value === 'number' || typeof value === 'boolean') {
    return String(value);
  }
  if (value === null) {
    return 'null';
  }
  try {
    return JSON.stringify(value, null, 2);
  } catch {
    return String(value);
  }
}

function isComplexValue(value: unknown): boolean {
  return value !== null && typeof value === 'object';
}

function targetHasDedicatedVarsFile(
  effective: EffectiveVarsResponse | null,
  target: InventoryTargetSelection
): boolean {
  if (!effective) {
    return false;
  }

  const matchesLayer = (layer: VarSourceLayer, entity: string | null): boolean => {
    if (target.type === 'host') {
      return layer === 'host_vars';
    }
    if (target.name === 'all') {
      return layer === 'group_vars_all' || (layer === 'group_vars' && entity === 'all');
    }
    return layer === 'group_vars' && entity === target.name;
  };

  for (const entry of effective.variables) {
    if (matchesLayer(entry.source_layer, entry.source_entity)) {
      return true;
    }
    for (const override of entry.overridden) {
      if (matchesLayer(override.source_layer, override.source_entity)) {
        return true;
      }
    }
  }
  return false;
}

export function EffectiveVarsDrawer({
  projectId,
  target,
  inventoryPath,
  canEdit,
  onClose,
  onVarsMutated,
}: EffectiveVarsDrawerProps) {
  const { t } = useTranslation(['inventory', 'common', 'errors']);
  const { addToast } = useToast();
  const titleId = useId();
  const closeButtonRef = useRef<HTMLButtonElement | null>(null);
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;

  const [activeTab, setActiveTab] = useState<DrawerTab>('effective');
  const [varsSearch, setVarsSearch] = useState('');
  const [expandedKeys, setExpandedKeys] = useState<Record<string, boolean>>({});

  const [effectiveData, setEffectiveData] = useState<EffectiveVarsResponse | null>(null);
  const [effectiveLoading, setEffectiveLoading] = useState(false);
  const [effectiveError, setEffectiveError] = useState<string | null>(null);

  const [varsFile, setVarsFile] = useState<InventoryVarsFileResponse | null>(null);
  const [varsFileChecked, setVarsFileChecked] = useState(false);
  const [varsFileLoading, setVarsFileLoading] = useState(false);
  const [varsFileError, setVarsFileError] = useState<string | null>(null);
  const [creatingNewFile, setCreatingNewFile] = useState(false);
  const [yamlText, setYamlText] = useState('');
  const [savingYaml, setSavingYaml] = useState(false);
  const [confirmDeleteOpen, setConfirmDeleteOpen] = useState(false);
  const [deletingFile, setDeletingFile] = useState(false);

  const targetType = target?.type ?? null;
  const targetName = target?.name ?? null;

  useEffect(() => {
    if (!targetType || !targetName) {
      return;
    }
    setActiveTab('effective');
    setVarsSearch('');
    setExpandedKeys({});
    setVarsFile(null);
    setVarsFileChecked(false);
    setVarsFileError(null);
    setCreatingNewFile(false);
    setYamlText('');
    setConfirmDeleteOpen(false);

    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    closeButtonRef.current?.focus();

    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.preventDefault();
        onCloseRef.current();
      }
    };
    document.addEventListener('keydown', onKeyDown);
    return () => {
      document.removeEventListener('keydown', onKeyDown);
      document.body.style.overflow = prevOverflow;
    };
  }, [targetType, targetName]);

  const fetchEffectiveVars = useCallback(
    async (signal?: AbortSignal) => {
      if (!targetType || !targetName) {
        return;
      }
      setEffectiveLoading(true);
      setEffectiveError(null);
      try {
        const res =
          targetType === 'host'
            ? await inventoryApi.getHostVars(projectId, targetName, inventoryPath, signal)
            : await inventoryApi.getGroupVars(projectId, targetName, inventoryPath, signal);
        if (!signal?.aborted) {
          setEffectiveData(res);
        }
      } catch (err) {
        if (err instanceof DOMException && err.name === 'AbortError') {
          return;
        }
        if (!signal?.aborted) {
          setEffectiveError(getLocalizedErrorMessage(err, t));
        }
      } finally {
        if (!signal?.aborted) {
          setEffectiveLoading(false);
        }
      }
    },
    [projectId, targetType, targetName, inventoryPath, t]
  );

  useEffect(() => {
    if (!targetType || !targetName) {
      setEffectiveData(null);
      return;
    }
    const controller = new AbortController();
    void fetchEffectiveVars(controller.signal);
    return () => controller.abort();
  }, [fetchEffectiveVars, targetType, targetName]);

  const loadVarsFile = useCallback(
    async (signal?: AbortSignal) => {
      if (!targetType || !targetName) {
        return;
      }
      setVarsFileLoading(true);
      setVarsFileError(null);
      try {
        const res =
          targetType === 'host'
            ? await inventoryApi.getHostVarsFile(projectId, targetName, signal)
            : await inventoryApi.getGroupVarsFile(projectId, targetName, signal);
        if (signal?.aborted) {
          return;
        }
        setVarsFile(res);
        setYamlText(res.raw_yaml ?? formatVarsToYaml(res.vars));
        setCreatingNewFile(false);
        setVarsFileChecked(true);
      } catch (err) {
        if (err instanceof DOMException && err.name === 'AbortError') {
          return;
        }
        if (err instanceof ApiError && err.errorCode === 'INVENTORY_VARS_NOT_FOUND') {
          setVarsFile(null);
          setYamlText('');
          setVarsFileChecked(true);
          return;
        }
        if (!signal?.aborted) {
          setVarsFileError(getLocalizedErrorMessage(err, t));
        }
      } finally {
        if (!signal?.aborted) {
          setVarsFileLoading(false);
        }
      }
    },
    [projectId, targetType, targetName, t]
  );

  useEffect(() => {
    if (activeTab !== 'file' || !target || varsFileChecked || effectiveLoading) {
      return;
    }

    if (targetHasDedicatedVarsFile(effectiveData, target)) {
      const controller = new AbortController();
      void loadVarsFile(controller.signal);
      return () => controller.abort();
    }

    // No dedicated vars file referenced in effective vars: show clean empty state without firing a 404.
    setVarsFile(null);
    setYamlText('');
    setVarsFileChecked(true);
  }, [activeTab, target, varsFileChecked, effectiveLoading, effectiveData, loadVarsFile]);

  const filteredVariables = useMemo(() => {
    const entries = effectiveData?.variables ?? [];
    const query = varsSearch.trim().toLowerCase();
    if (!query) {
      return entries;
    }
    return entries.filter(
      (entry) =>
        entry.key.toLowerCase().includes(query) ||
        entry.source_path.toLowerCase().includes(query) ||
        entry.source_layer.toLowerCase().includes(query) ||
        (entry.source_entity?.toLowerCase().includes(query) ?? false)
    );
  }, [effectiveData, varsSearch]);

  const yamlValidation = useMemo(() => validateYamlMapping(yamlText), [yamlText]);

  const handleSaveYaml = async () => {
    if (!target || !yamlValidation.ok) {
      return;
    }
    setVarsFileError(null);
    setSavingYaml(true);
    try {
      const saved =
        target.type === 'host'
          ? await inventoryApi.putHostVarsFile(projectId, target.name, {
              vars: yamlValidation.data,
            })
          : await inventoryApi.putGroupVarsFile(projectId, target.name, {
              vars: yamlValidation.data,
            });
      setVarsFile(saved);
      setYamlText(saved.raw_yaml ?? formatVarsToYaml(saved.vars));
      setCreatingNewFile(false);
      setVarsFileChecked(true);
      addToast(t('inventory:toasts.varsSaved', { path: saved.path }), 'success');
      await fetchEffectiveVars();
      onVarsMutated();
    } catch (err) {
      setVarsFileError(getLocalizedErrorMessage(err, t));
    } finally {
      setSavingYaml(false);
    }
  };

  const handleDeleteVarsFile = async () => {
    if (!target) {
      return;
    }
    setVarsFileError(null);
    setDeletingFile(true);
    try {
      if (target.type === 'host') {
        await inventoryApi.deleteHostVarsFile(projectId, target.name);
      } else {
        await inventoryApi.deleteGroupVarsFile(projectId, target.name);
      }
      setVarsFile(null);
      setYamlText('');
      setCreatingNewFile(false);
      setConfirmDeleteOpen(false);
      addToast(t('inventory:toasts.varsDeleted', { target: target.name }), 'success');
      await fetchEffectiveVars();
      onVarsMutated();
    } catch (err) {
      setVarsFileError(getLocalizedErrorMessage(err, t));
    } finally {
      setDeletingFile(false);
    }
  };

  if (!target) {
    return null;
  }

  const drawerTitle =
    target.type === 'host'
      ? t('inventory:drawer.titleHost', { name: target.name })
      : t('inventory:drawer.titleGroup', { name: target.name });

  const expectedFileTitle =
    target.type === 'host'
      ? t('inventory:varsEditor.titleHost', { name: target.name })
      : t('inventory:varsEditor.titleGroup', { name: target.name });

  const showEditor = varsFile !== null || creatingNewFile;
  const isDirectoryReadOnly = varsFile?.is_directory === true;

  return createPortal(
    <div className="fixed inset-0 z-50 flex justify-end" role="presentation">
      <div
        className="fixed inset-0 bg-slate-950/75 backdrop-blur-xs"
        aria-hidden="true"
        onClick={onClose}
      />

      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        className="relative z-10 flex h-full w-full max-w-2xl flex-col border-l border-slate-800 bg-slate-900 shadow-2xl"
      >
        {/* Header */}
        <div className="flex items-start justify-between gap-4 border-b border-slate-800 px-6 py-4">
          <div className="min-w-0 space-y-1.5">
            <div className="flex items-center gap-2">
              {target.type === 'host' ? (
                <Server className="h-4 w-4 text-emerald-400 shrink-0" aria-hidden="true" />
              ) : (
                <FolderTree className="h-4 w-4 text-sky-400 shrink-0" aria-hidden="true" />
              )}
              <h2 id={titleId} className="truncate font-mono text-base font-semibold text-white">
                {drawerTitle}
              </h2>
            </div>

            {effectiveData && (
              <div className="flex flex-wrap items-center gap-2 text-xs text-slate-400">
                <span>{t('inventory:drawer.inventoryPath')}:</span>
                <code className="rounded bg-slate-950 px-1.5 py-0.5 font-mono text-slate-200">
                  {effectiveData.inventory_path}
                </code>
              </div>
            )}
          </div>

          <button
            ref={closeButtonRef}
            type="button"
            onClick={onClose}
            aria-label={t('inventory:drawer.closeLabel')}
            className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-800 hover:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400 cursor-pointer shrink-0"
          >
            <X className="h-5 w-5" aria-hidden="true" />
          </button>
        </div>

        {/* Precedence group chain */}
        {effectiveData && effectiveData.group_chain.length > 0 && (
          <div className="border-b border-slate-800/80 bg-slate-950/50 px-6 py-3">
            <p className="mb-1.5 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
              {t('inventory:drawer.groupChain')}
            </p>
            <div className="flex flex-wrap items-center gap-1.5">
              {effectiveData.group_chain.map((groupName, idx) => (
                <span key={groupName} className="inline-flex items-center gap-1.5">
                  <Badge variant="outline" className="font-mono text-[11px]">
                    {groupName}
                  </Badge>
                  {idx < effectiveData.group_chain.length - 1 && (
                    <ChevronRight className="h-3.5 w-3.5 text-slate-500" aria-hidden="true" />
                  )}
                </span>
              ))}
            </div>
          </div>
        )}

        {/* Tabs */}
        <div
          role="tablist"
          aria-label={t('inventory:drawer.tabsLabel')}
          className="flex items-center gap-2 border-b border-slate-800 px-6 py-2.5 bg-slate-900/90"
        >
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === 'effective'}
            onClick={() => setActiveTab('effective')}
            className={cn(
              'inline-flex items-center gap-2 rounded-lg px-3 py-1.5 text-xs font-semibold transition-colors cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400',
              activeTab === 'effective'
                ? 'bg-sky-500/15 text-sky-200 border border-sky-500/35'
                : 'text-slate-400 hover:text-slate-100 border border-transparent'
            )}
          >
            <Layers className="h-3.5 w-3.5" aria-hidden="true" />
            <span>{t('inventory:drawer.tabs.effectiveVars')}</span>
          </button>

          <button
            type="button"
            role="tab"
            aria-selected={activeTab === 'file'}
            onClick={() => setActiveTab('file')}
            className={cn(
              'inline-flex items-center gap-2 rounded-lg px-3 py-1.5 text-xs font-semibold transition-colors cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400',
              activeTab === 'file'
                ? 'bg-emerald-500/15 text-emerald-200 border border-emerald-500/35'
                : 'text-slate-400 hover:text-slate-100 border border-transparent'
            )}
          >
            <FileCode2 className="h-3.5 w-3.5" aria-hidden="true" />
            <span>{t('inventory:drawer.tabs.varsFile')}</span>
          </button>
        </div>

        {/* Body */}
        <div className="flex-1 overflow-y-auto px-6 py-5 space-y-4">
          {activeTab === 'effective' ? (
            <>
              {effectiveError && <Alert variant="danger">{effectiveError}</Alert>}

              {effectiveLoading && !effectiveData ? (
                <div
                  role="status"
                  aria-live="polite"
                  className="flex items-center justify-center gap-2 py-16 text-slate-400"
                >
                  <Loader2 className="h-5 w-5 animate-spin text-sky-400" aria-hidden="true" />
                  <span className="text-sm">{t('common:a11y.loading')}</span>
                </div>
              ) : effectiveData ? (
                <>
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <div className="relative flex-1 min-w-[200px]">
                      <label htmlFor="drawer-vars-search" className="sr-only">
                        {t('inventory:drawer.searchVarsLabel')}
                      </label>
                      <Search
                        className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-500"
                        aria-hidden="true"
                      />
                      <Input
                        id="drawer-vars-search"
                        type="search"
                        value={varsSearch}
                        onChange={(e) => setVarsSearch(e.target.value)}
                        placeholder={t('inventory:drawer.searchVarsPlaceholder')}
                        className="pl-9 h-9 text-xs"
                      />
                    </div>
                    <Badge variant="outline">
                      {t('inventory:drawer.effectiveCount', {
                        count: effectiveData.variables.length,
                      })}
                    </Badge>
                  </div>

                  {effectiveData.variables.length === 0 ? (
                    <div className="rounded-xl border border-slate-800 bg-slate-950/60 py-10 px-4 text-center text-sm text-slate-400">
                      {t('inventory:drawer.noVars')}
                    </div>
                  ) : filteredVariables.length === 0 ? (
                    <div className="rounded-xl border border-slate-800 bg-slate-950/60 py-10 px-4 text-center text-sm text-slate-400">
                      {t('inventory:drawer.noVarsFiltered')}
                    </div>
                  ) : (
                    <ul className="space-y-3">
                      {filteredVariables.map((entry) => {
                        const isExpanded = Boolean(expandedKeys[entry.key]);
                        const formattedVal = formatVarValue(entry.value);
                        const complex = isComplexValue(entry.value);

                        return (
                          <li
                            key={entry.key}
                            className="rounded-xl border border-slate-800/90 bg-slate-950/75 p-4 space-y-2.5"
                          >
                            <div className="flex flex-wrap items-start justify-between gap-2">
                              <span className="font-mono text-sm font-semibold text-white break-all">
                                {entry.key}
                              </span>
                              <Badge variant={LAYER_BADGE_VARIANT[entry.source_layer]}>
                                {t(`inventory:drawer.layers.${entry.source_layer}`)}
                              </Badge>
                            </div>

                            {complex ? (
                              <pre className="overflow-x-auto rounded-lg border border-slate-800 bg-slate-900/90 p-2.5 font-mono text-xs text-emerald-200">
                                {formattedVal}
                              </pre>
                            ) : (
                              <div className="rounded-lg border border-slate-800 bg-slate-900/90 px-3 py-2 font-mono text-xs text-emerald-200 break-all">
                                {formattedVal}
                              </div>
                            )}

                            <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-[11px] text-slate-400">
                              <span>
                                {t('inventory:drawer.sourcePathLabel')}:{' '}
                                <code className="font-mono text-slate-300">
                                  {entry.source_path}
                                </code>
                              </span>
                              {entry.source_entity && (
                                <span>
                                  {t('inventory:drawer.sourceEntityLabel')}:{' '}
                                  <code className="font-mono text-slate-300">
                                    {entry.source_entity}
                                  </code>
                                </span>
                              )}
                            </div>

                            {entry.overridden.length > 0 && (
                              <div className="pt-1 border-t border-slate-800/70">
                                <button
                                  type="button"
                                  aria-expanded={isExpanded}
                                  onClick={() =>
                                    setExpandedKeys((prev) => ({
                                      ...prev,
                                      [entry.key]: !prev[entry.key],
                                    }))
                                  }
                                  className="inline-flex items-center gap-1.5 text-xs font-medium text-amber-300 hover:text-amber-200 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400 rounded cursor-pointer"
                                >
                                  {isExpanded ? (
                                    <ChevronDown className="h-3.5 w-3.5" aria-hidden="true" />
                                  ) : (
                                    <ChevronRight className="h-3.5 w-3.5" aria-hidden="true" />
                                  )}
                                  <span>
                                    {t('inventory:drawer.overriddenToggle', {
                                      count: entry.overridden.length,
                                    })}
                                  </span>
                                </button>

                                {isExpanded && (
                                  <ul className="mt-2.5 space-y-2 border-l-2 border-amber-500/30 pl-3">
                                    {entry.overridden.map((ov, idx) => (
                                      <li
                                        key={`${ov.source_layer}-${ov.source_path}-${idx}`}
                                        className="rounded-lg border border-slate-800/70 bg-slate-900/70 p-2.5 space-y-1.5"
                                      >
                                        <div className="flex flex-wrap items-center justify-between gap-2">
                                          <Badge variant={LAYER_BADGE_VARIANT[ov.source_layer]}>
                                            {t(`inventory:drawer.layers.${ov.source_layer}`)}
                                          </Badge>
                                          <code className="font-mono text-[11px] text-slate-400">
                                            {ov.source_path}
                                          </code>
                                        </div>
                                        <div className="font-mono text-xs text-slate-400 line-through break-all">
                                          {formatVarValue(ov.value)}
                                        </div>
                                      </li>
                                    ))}
                                  </ul>
                                )}
                              </div>
                            )}
                          </li>
                        );
                      })}
                    </ul>
                  )}
                </>
              ) : null}
            </>
          ) : (
            /* Vars YAML File Editor Tab */
            <div className="space-y-4">
              {varsFileError && <Alert variant="danger">{varsFileError}</Alert>}

              {varsFileLoading ? (
                <div
                  role="status"
                  aria-live="polite"
                  className="flex items-center justify-center gap-2 py-16 text-slate-400"
                >
                  <Loader2 className="h-5 w-5 animate-spin text-sky-400" aria-hidden="true" />
                  <span className="text-sm">{t('common:a11y.loading')}</span>
                </div>
              ) : !showEditor ? (
                <div className="flex flex-col items-center justify-center rounded-2xl border border-slate-800 bg-slate-950/60 py-12 px-6 text-center space-y-3">
                  <div className="flex h-11 w-11 items-center justify-center rounded-xl border border-slate-800 bg-slate-900 text-slate-400">
                    <FilePlus2 className="h-5 w-5" aria-hidden="true" />
                  </div>
                  <h3 className="text-sm font-semibold text-white">
                    {t('inventory:varsEditor.noFileTitle')}
                  </h3>
                  <p className="max-w-sm text-xs leading-relaxed text-slate-400">
                    {canEdit
                      ? t('inventory:varsEditor.noFileDescription', { target: target.name })
                      : t('inventory:varsEditor.noFileReadOnly', { target: target.name })}
                  </p>
                  {canEdit && (
                    <Button
                      size="sm"
                      onClick={() => {
                        setCreatingNewFile(true);
                        setYamlText('');
                      }}
                      leftIcon={<FilePlus2 className="h-3.5 w-3.5" aria-hidden="true" />}
                    >
                      {t('inventory:varsEditor.createFileAction')}
                    </Button>
                  )}
                </div>
              ) : (
                <>
                  <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-800 bg-slate-950/60 px-3.5 py-2.5 text-xs">
                    <div className="flex items-center gap-2 min-w-0">
                      <span className="text-slate-400">
                        {t('inventory:varsEditor.filePathLabel')}:
                      </span>
                      <code className="truncate font-mono text-slate-200">
                        {varsFile?.path ?? expectedFileTitle}
                      </code>
                    </div>

                    {!isDirectoryReadOnly && (
                      <div>
                        {yamlValidation.ok ? (
                          <Badge variant="success">
                            <CheckCircle2 className="h-3 w-3" aria-hidden="true" />
                            <span>{t('inventory:varsEditor.validYaml')}</span>
                          </Badge>
                        ) : (
                          <Badge variant="danger">{t('inventory:validation.yamlInvalid')}</Badge>
                        )}
                      </div>
                    )}
                  </div>

                  {isDirectoryReadOnly && varsFile && (
                    <Alert
                      variant="warning"
                      title={t('inventory:varsEditor.directoryReadOnlyTitle')}
                    >
                      <p>{t('inventory:varsEditor.directoryReadOnlyDescription')}</p>
                      {varsFile.source_paths.length > 0 && (
                        <div className="mt-2 space-y-1">
                          <p className="text-xs font-semibold">
                            {t('inventory:varsEditor.directorySourcesLabel')}:
                          </p>
                          <ul className="list-disc pl-4 font-mono text-xs space-y-0.5">
                            {varsFile.source_paths.map((sourcePath) => (
                              <li key={sourcePath}>{sourcePath}</li>
                            ))}
                          </ul>
                        </div>
                      )}
                    </Alert>
                  )}

                  {!canEdit && !isDirectoryReadOnly && (
                    <Alert variant="info">{t('inventory:varsEditor.readOnlyHint')}</Alert>
                  )}

                  <div className="space-y-1.5">
                    <label
                      htmlFor="vars-yaml-editor"
                      className="block text-xs font-medium text-slate-300"
                    >
                      {t('inventory:varsEditor.yamlLabel')}
                    </label>
                    <textarea
                      id="vars-yaml-editor"
                      rows={14}
                      value={yamlText}
                      readOnly={!canEdit || isDirectoryReadOnly}
                      spellCheck={false}
                      autoComplete="off"
                      autoCorrect="off"
                      autoCapitalize="off"
                      onChange={(e) => setYamlText(e.target.value)}
                      placeholder={t('inventory:varsEditor.yamlPlaceholder')}
                      className={cn(
                        'w-full rounded-xl border bg-slate-950 p-3.5 font-mono text-xs leading-relaxed text-slate-100 placeholder:text-slate-600 transition-colors',
                        'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400',
                        !yamlValidation.ok && !isDirectoryReadOnly
                          ? 'border-rose-500/80'
                          : 'border-slate-700/90',
                        (!canEdit || isDirectoryReadOnly) && 'opacity-80 cursor-default'
                      )}
                    />
                  </div>

                  {!isDirectoryReadOnly && !yamlValidation.ok && (
                    <Alert variant="danger">
                      {yamlValidation.reason === 'not_mapping'
                        ? t('inventory:varsEditor.mappingRequired')
                        : yamlValidation.line !== undefined && yamlValidation.col !== undefined
                          ? t('inventory:varsEditor.syntaxErrorWithPos', {
                              line: yamlValidation.line,
                              col: yamlValidation.col,
                              message: yamlValidation.message,
                            })
                          : t('inventory:varsEditor.syntaxError', {
                              message: yamlValidation.message,
                            })}
                    </Alert>
                  )}

                  {confirmDeleteOpen && varsFile && canEdit && !isDirectoryReadOnly && (
                    <Alert
                      variant="danger"
                      title={t('inventory:varsEditor.deleteFileConfirmTitle')}
                    >
                      <p>
                        {t('inventory:varsEditor.deleteFileConfirmDescription', {
                          path: varsFile.path,
                        })}
                      </p>
                      <div className="mt-3 flex items-center gap-2">
                        <Button
                          variant="danger"
                          size="sm"
                          onClick={handleDeleteVarsFile}
                          isLoading={deletingFile}
                        >
                          {deletingFile
                            ? t('inventory:varsEditor.deleteFileDeleting')
                            : t('inventory:varsEditor.deleteFileConfirmAction')}
                        </Button>
                        <Button
                          variant="outline"
                          size="sm"
                          onClick={() => setConfirmDeleteOpen(false)}
                          disabled={deletingFile}
                        >
                          {t('common:actions.cancel')}
                        </Button>
                      </div>
                    </Alert>
                  )}

                  {canEdit && !isDirectoryReadOnly && (
                    <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
                      <div>
                        {varsFile !== null && !confirmDeleteOpen && (
                          <Button
                            variant="ghost"
                            size="sm"
                            onClick={() => setConfirmDeleteOpen(true)}
                            leftIcon={<Trash2 className="h-3.5 w-3.5" aria-hidden="true" />}
                            className="text-rose-300 hover:bg-rose-500/15 hover:text-rose-200"
                          >
                            {t('inventory:varsEditor.deleteFileAction')}
                          </Button>
                        )}
                      </div>

                      <Button
                        onClick={handleSaveYaml}
                        disabled={!yamlValidation.ok || savingYaml}
                        isLoading={savingYaml}
                        leftIcon={<Save className="h-4 w-4" aria-hidden="true" />}
                      >
                        {savingYaml
                          ? t('inventory:varsEditor.savingAction')
                          : t('inventory:varsEditor.saveAction')}
                      </Button>
                    </div>
                  )}
                </>
              )}
            </div>
          )}
        </div>
      </div>
    </div>,
    document.body
  );
}
