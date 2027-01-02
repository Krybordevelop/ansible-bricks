import { useCallback, useEffect, useMemo, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import {
  FolderPlus,
  GitFork,
  Loader2,
  RefreshCw,
  Search,
  Server,
  ServerCog,
  Table2,
} from 'lucide-react';
import { useAuth } from '../hooks/useAuth';
import { useProjects } from '../hooks/useProjects';
import { inventoryApi } from '../lib/api-client';
import { getLocalizedErrorMessage } from '../lib/errors';
import { cn, hasMinRole } from '../lib/utils';
import type {
  InventoryGroupNode,
  InventoryHostNode,
  InventoryTopologyResponse,
} from '../types/api';
import { Alert } from '../components/ui/Alert';
import { Badge } from '../components/ui/Badge';
import { Button } from '../components/ui/Button';
import { Card, CardContent } from '../components/ui/Card';
import { Input } from '../components/ui/Input';
import { Select } from '../components/ui/Select';
import { useToast } from '../components/ui/ToastContext';
import { AddGroupModal } from '../components/inventory/AddGroupModal';
import { AddHostModal } from '../components/inventory/AddHostModal';
import { DeleteGroupModal } from '../components/inventory/DeleteGroupModal';
import { DeleteHostModal } from '../components/inventory/DeleteHostModal';
import { EffectiveVarsDrawer } from '../components/inventory/EffectiveVarsDrawer';
import {
  InventoryGraph,
  type InventoryTargetSelection,
} from '../components/inventory/InventoryGraph';
import { InventoryTable } from '../components/inventory/InventoryTable';

type InventoryViewMode = 'graph' | 'table';

export function InventoryPage() {
  const { t } = useTranslation(['inventory', 'common', 'errors']);
  const { projectId: routeProjectId } = useParams<{ projectId?: string }>();
  const { user } = useAuth();
  const {
    projects,
    activeProjectId,
    loading: projectsLoading,
    setActiveProjectId,
  } = useProjects();
  const { addToast } = useToast();

  const effectiveProjectId = routeProjectId ?? activeProjectId;
  const activeProject = useMemo(
    () => projects.find((proj) => proj.id === effectiveProjectId) ?? null,
    [projects, effectiveProjectId]
  );

  useEffect(() => {
    if (routeProjectId && routeProjectId !== activeProjectId) {
      setActiveProjectId(routeProjectId);
    }
  }, [routeProjectId, activeProjectId, setActiveProjectId]);

  const [viewMode, setViewMode] = useState<InventoryViewMode>('graph');
  const [search, setSearch] = useState('');
  const [groupFilter, setGroupFilter] = useState('all');

  const [topology, setTopology] = useState<InventoryTopologyResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [refreshTick, setRefreshTick] = useState(0);

  const [selectedTarget, setSelectedTarget] = useState<InventoryTargetSelection | null>(null);
  const [addGroupOpen, setAddGroupOpen] = useState(false);
  const [addHostOpen, setAddHostOpen] = useState(false);
  const [deletingGroup, setDeletingGroup] = useState<InventoryGroupNode | null>(null);
  const [deletingHost, setDeletingHost] = useState<InventoryHostNode | null>(null);

  const canEdit = user ? hasMinRole(user.role, 'operator') : false;

  const fetchTopology = useCallback(
    async (signal?: AbortSignal) => {
      if (!effectiveProjectId) {
        setTopology(null);
        setLoading(false);
        setError(null);
        return;
      }

      setLoading(true);
      setError(null);
      try {
        const res = await inventoryApi.getTopology(effectiveProjectId, undefined, signal);
        if (!signal?.aborted) {
          setTopology(res);
        }
      } catch (err) {
        if (err instanceof DOMException && err.name === 'AbortError') {
          return;
        }
        if (!signal?.aborted) {
          setTopology(null);
          setError(getLocalizedErrorMessage(err, t));
        }
      } finally {
        if (!signal?.aborted) {
          setLoading(false);
        }
      }
    },
    [effectiveProjectId, t]
  );

  useEffect(() => {
    setSelectedTarget(null);
    setGroupFilter('all');
  }, [effectiveProjectId]);

  useEffect(() => {
    const controller = new AbortController();
    void fetchTopology(controller.signal);
    return () => controller.abort();
  }, [fetchTopology, refreshTick]);

  const groupNames = useMemo(
    () => (topology ? topology.groups.map((g) => g.name).sort() : []),
    [topology]
  );

  const triggerRefresh = useCallback(() => {
    setRefreshTick((prev) => prev + 1);
  }, []);

  if (!effectiveProjectId) {
    if (projectsLoading) {
      return (
        <div
          role="status"
          aria-live="polite"
          className="flex items-center justify-center gap-3 rounded-2xl border border-slate-800 bg-slate-900/50 py-16 text-slate-400"
        >
          <Loader2 className="h-5 w-5 animate-spin text-sky-400" aria-hidden="true" />
          <span className="text-sm">{t('common:a11y.loading')}</span>
        </div>
      );
    }

    return (
      <div className="mx-auto flex max-w-2xl items-center justify-center py-12">
        <Card className="w-full">
          <CardContent className="flex flex-col items-center py-12 text-center space-y-4">
            <div className="flex h-14 w-14 items-center justify-center rounded-2xl border border-sky-500/30 bg-sky-500/10 text-sky-400">
              <Server className="h-7 w-7" aria-hidden="true" />
            </div>
            <h1 className="text-2xl font-bold tracking-tight text-white">
              {t('inventory:noProject.title')}
            </h1>
            <p className="max-w-md text-sm leading-relaxed text-slate-400">
              {t('inventory:noProject.description')}
            </p>
            <Link
              to="/projects"
              className="mt-2 inline-flex h-9 items-center justify-center rounded-lg bg-sky-500 px-4 text-sm font-semibold text-slate-950 transition-colors hover:bg-sky-400 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400"
            >
              {t('inventory:noProject.goToProjects')}
            </Link>
          </CardContent>
        </Card>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
        <div className="space-y-1.5">
          <div className="flex flex-wrap items-center gap-2.5">
            <h1 className="text-2xl font-bold tracking-tight text-white">
              {t('inventory:title')}
            </h1>
            {activeProject && <Badge variant="primary">{activeProject.name}</Badge>}
            {topology && (
              <>
                <Badge variant="outline">
                  {t('inventory:summary.groupsCount', { count: topology.groups.length })}
                </Badge>
                <Badge variant="outline">
                  {t('inventory:summary.hostsCount', { count: topology.hosts.length })}
                </Badge>
              </>
            )}
          </div>
          <p className="text-sm text-slate-400">{t('inventory:subtitle')}</p>
          {topology && (
            <p className="text-xs text-slate-400">
              {t('inventory:toolbar.inventoryPathLabel')}:{' '}
              <code className="rounded bg-slate-900 px-1.5 py-0.5 font-mono text-slate-200">
                {topology.inventory_path}
              </code>
            </p>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button
            variant="outline"
            size="sm"
            onClick={triggerRefresh}
            isLoading={loading}
            leftIcon={<RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />}
          >
            {t('inventory:toolbar.refresh')}
          </Button>

          {canEdit && (
            <>
              <Button
                variant="secondary"
                size="sm"
                onClick={() => setAddGroupOpen(true)}
                leftIcon={<FolderPlus className="h-3.5 w-3.5" aria-hidden="true" />}
              >
                {t('inventory:toolbar.addGroup')}
              </Button>
              <Button
                size="sm"
                onClick={() => setAddHostOpen(true)}
                leftIcon={<ServerCog className="h-3.5 w-3.5" aria-hidden="true" />}
              >
                {t('inventory:toolbar.addHost')}
              </Button>
            </>
          )}
        </div>
      </div>

      {!canEdit && <Alert variant="info">{t('inventory:readOnlyNotice')}</Alert>}

      {/* Toolbar: View toggle + search + group filter */}
      <div className="grid grid-cols-1 gap-3 rounded-2xl border border-slate-800/90 bg-slate-900/60 p-4 lg:grid-cols-12 lg:items-end">
        <div className="lg:col-span-4 space-y-1">
          <span className="block text-xs font-medium text-slate-400">
            {t('inventory:toolbar.viewModeLabel')}
          </span>
          <div className="inline-flex rounded-xl border border-slate-800 bg-slate-950/90 p-1">
            <button
              type="button"
              aria-pressed={viewMode === 'graph'}
              onClick={() => setViewMode('graph')}
              className={cn(
                'inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition-colors cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400',
                viewMode === 'graph'
                  ? 'bg-sky-500/20 text-sky-200 border border-sky-500/40'
                  : 'text-slate-400 hover:text-white border border-transparent'
              )}
            >
              <GitFork className="h-3.5 w-3.5" aria-hidden="true" />
              <span>{t('inventory:toolbar.graphView')}</span>
            </button>
            <button
              type="button"
              aria-pressed={viewMode === 'table'}
              onClick={() => setViewMode('table')}
              className={cn(
                'inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition-colors cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400',
                viewMode === 'table'
                  ? 'bg-sky-500/20 text-sky-200 border border-sky-500/40'
                  : 'text-slate-400 hover:text-white border border-transparent'
              )}
            >
              <Table2 className="h-3.5 w-3.5" aria-hidden="true" />
              <span>{t('inventory:toolbar.tableView')}</span>
            </button>
          </div>
        </div>

        <div className="lg:col-span-5 space-y-1">
          <label
            htmlFor="inventory-search"
            className="block text-xs font-medium text-slate-400"
          >
            {t('inventory:toolbar.searchLabel')}
          </label>
          <div className="relative">
            <Search
              className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-500"
              aria-hidden="true"
            />
            <Input
              id="inventory-search"
              type="search"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder={t('inventory:toolbar.searchPlaceholder')}
              className="pl-9"
            />
          </div>
        </div>

        <div className="lg:col-span-3 space-y-1">
          <label
            htmlFor="inventory-group-filter"
            className="block text-xs font-medium text-slate-400"
          >
            {t('inventory:toolbar.groupFilterLabel')}
          </label>
          <Select
            id="inventory-group-filter"
            value={groupFilter}
            onChange={(e) => setGroupFilter(e.target.value)}
          >
            <option value="all">{t('inventory:toolbar.allGroups')}</option>
            {groupNames.map((groupName) => (
              <option key={groupName} value={groupName}>
                {groupName}
              </option>
            ))}
          </Select>
        </div>
      </div>

      {error && (
        <Alert variant="danger">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <span>{error}</span>
            <Button variant="outline" size="sm" onClick={triggerRefresh}>
              {t('common:actions.retry')}
            </Button>
          </div>
        </Alert>
      )}

      {loading && !topology ? (
        <div
          role="status"
          aria-live="polite"
          className="flex items-center justify-center gap-3 rounded-2xl border border-slate-800 bg-slate-900/50 py-20 text-slate-400"
        >
          <Loader2 className="h-5 w-5 animate-spin text-sky-400" aria-hidden="true" />
          <span className="text-sm">{t('common:a11y.loading')}</span>
        </div>
      ) : topology ? (
        viewMode === 'graph' ? (
          <InventoryGraph
            topology={topology}
            search={search}
            groupFilter={groupFilter}
            selectedTarget={selectedTarget}
            onSelectTarget={setSelectedTarget}
          />
        ) : (
          <InventoryTable
            topology={topology}
            search={search}
            groupFilter={groupFilter}
            canEdit={canEdit}
            onInspect={setSelectedTarget}
            onDeleteGroup={setDeletingGroup}
            onDeleteHost={setDeletingHost}
          />
        )
      ) : null}

      {/* Effective Variables & YAML Vars Drawer */}
      <EffectiveVarsDrawer
        projectId={effectiveProjectId}
        target={selectedTarget}
        inventoryPath={topology?.inventory_path}
        canEdit={canEdit}
        onClose={() => setSelectedTarget(null)}
        onVarsMutated={triggerRefresh}
      />

      {/* Operator+ Modals */}
      {canEdit && (
        <>
          <AddGroupModal
            open={addGroupOpen}
            projectId={effectiveProjectId}
            inventoryPath={topology?.inventory_path}
            existingGroups={groupNames}
            onClose={() => setAddGroupOpen(false)}
            onSaved={(groupName) => {
              setAddGroupOpen(false);
              addToast(t('inventory:toasts.groupSaved', { name: groupName }), 'success');
              triggerRefresh();
            }}
          />

          <DeleteGroupModal
            projectId={effectiveProjectId}
            inventoryPath={topology?.inventory_path}
            group={deletingGroup}
            onClose={() => setDeletingGroup(null)}
            onDeleted={(groupName) => {
              setDeletingGroup(null);
              if (selectedTarget?.type === 'group' && selectedTarget.name === groupName) {
                setSelectedTarget(null);
              }
              addToast(t('inventory:toasts.groupDeleted', { name: groupName }), 'success');
              triggerRefresh();
            }}
          />

          <AddHostModal
            open={addHostOpen}
            projectId={effectiveProjectId}
            inventoryPath={topology?.inventory_path}
            existingGroups={groupNames}
            onClose={() => setAddHostOpen(false)}
            onSaved={(hostName) => {
              setAddHostOpen(false);
              addToast(t('inventory:toasts.hostSaved', { name: hostName }), 'success');
              triggerRefresh();
            }}
          />

          <DeleteHostModal
            projectId={effectiveProjectId}
            inventoryPath={topology?.inventory_path}
            host={deletingHost}
            onClose={() => setDeletingHost(null)}
            onDeleted={(hostName) => {
              setDeletingHost(null);
              if (selectedTarget?.type === 'host' && selectedTarget.name === hostName) {
                setSelectedTarget(null);
              }
              addToast(t('inventory:toasts.hostDeleted', { name: hostName }), 'success');
              triggerRefresh();
            }}
          />
        </>
      )}
    </div>
  );
}
