import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import {
  CheckCircle2,
  FolderGit2,
  FolderPlus,
  GitBranch,
  Loader2,
  Lock,
  Pencil,
  Search,
  Server,
  Trash2,
  XCircle,
} from 'lucide-react';
import { useAuth } from '../hooks/useAuth';
import { useProjects } from '../hooks/useProjects';
import { projectsApi } from '../lib/api-client';
import { getLocalizedErrorMessage } from '../lib/errors';
import { formatDateTime, hasMinRole } from '../lib/utils';
import type { ProjectDetailResponse, ProjectLayoutStatus, ProjectResponse } from '../types/api';
import { Alert } from '../components/ui/Alert';
import { Badge } from '../components/ui/Badge';
import { Button } from '../components/ui/Button';
import { Card, CardContent, CardFooter, CardHeader, CardTitle } from '../components/ui/Card';
import { Input } from '../components/ui/Input';
import { useToast } from '../components/ui/ToastContext';
import { CreateProjectModal } from '../components/projects/CreateProjectModal';
import { DeleteProjectModal } from '../components/projects/DeleteProjectModal';
import { EditProjectModal } from '../components/projects/EditProjectModal';

const LAYOUT_ITEMS: Array<{ key: keyof Omit<ProjectLayoutStatus, 'root_exists'> }> = [
  { key: 'ansible_cfg' },
  { key: 'inventory' },
  { key: 'group_vars' },
  { key: 'host_vars' },
  { key: 'playbooks' },
  { key: 'roles' },
];

function isLayoutHealthy(layout: ProjectLayoutStatus): boolean {
  return (
    layout.root_exists &&
    layout.ansible_cfg &&
    layout.inventory &&
    layout.group_vars &&
    layout.host_vars &&
    layout.playbooks &&
    layout.roles
  );
}

export function ProjectsPage() {
  const { t, i18n } = useTranslation(['projects', 'common', 'errors']);
  const { user } = useAuth();
  const {
    activeProjectId,
    setActiveProjectId,
    upsertProjectInState,
    removeProjectFromState,
  } = useProjects();
  const { addToast } = useToast();

  const [projects, setProjects] = useState<ProjectResponse[]>([]);
  const [layoutsById, setLayoutsById] = useState<Record<string, ProjectLayoutStatus>>({});
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [search, setSearch] = useState('');
  const [refreshTick, setRefreshTick] = useState(0);

  const [createOpen, setCreateOpen] = useState(false);
  const [editingProject, setEditingProject] = useState<ProjectResponse | null>(null);
  const [deletingProject, setDeletingProject] = useState<ProjectResponse | null>(null);

  const isAdmin = user ? hasMinRole(user.role, 'admin') : false;

  const fetchProjects = useCallback(
    async (signal?: AbortSignal) => {
      setLoading(true);
      setError(null);
      try {
        const res = await projectsApi.list(
          { limit: 100, offset: 0, search: search.trim() || undefined },
          signal
        );
        if (signal?.aborted) {
          return;
        }
        setProjects(res.items);
        setTotal(res.total);

        if (res.items.length > 0) {
          const detailResults = await Promise.allSettled(
            res.items.map((item) => projectsApi.get(item.id, signal))
          );
          if (signal?.aborted) {
            return;
          }
          const nextLayouts: Record<string, ProjectLayoutStatus> = {};
          for (const result of detailResults) {
            if (result.status === 'fulfilled') {
              nextLayouts[result.value.id] = result.value.layout;
            }
          }
          setLayoutsById((prev) => ({ ...prev, ...nextLayouts }));
        }
      } catch (err) {
        if (err instanceof DOMException && err.name === 'AbortError') {
          return;
        }
        setError(getLocalizedErrorMessage(err, t));
      } finally {
        if (!signal?.aborted) {
          setLoading(false);
        }
      }
    },
    [search, t]
  );

  useEffect(() => {
    const controller = new AbortController();
    void fetchProjects(controller.signal);
    return () => controller.abort();
  }, [fetchProjects, refreshTick]);

  const handleCreated = (created: ProjectDetailResponse) => {
    setCreateOpen(false);
    upsertProjectInState(created);
    setLayoutsById((prev) => ({ ...prev, [created.id]: created.layout }));
    addToast(t('projects:toasts.created', { name: created.name }), 'success');
    setRefreshTick((prev) => prev + 1);
  };

  const handleUpdated = (updated: ProjectDetailResponse) => {
    setEditingProject(null);
    upsertProjectInState(updated);
    setLayoutsById((prev) => ({ ...prev, [updated.id]: updated.layout }));
    addToast(t('projects:toasts.updated', { name: updated.name }), 'success');
    setRefreshTick((prev) => prev + 1);
  };

  const handleDeleted = (deleted: ProjectResponse) => {
    setDeletingProject(null);
    removeProjectFromState(deleted.id);
    addToast(t('projects:toasts.deleted', { name: deleted.name }), 'success');
    setRefreshTick((prev) => prev + 1);
  };

  const handleSetActive = (project: ProjectResponse) => {
    setActiveProjectId(project.id);
    addToast(t('projects:toasts.activated', { name: project.name }), 'info');
  };

  const hasSearch = search.trim().length > 0;

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div className="space-y-1">
          <div className="flex items-center gap-3">
            <h1 className="text-2xl font-bold tracking-tight text-white">{t('projects:title')}</h1>
            <Badge variant="outline">{t('projects:totalCount', { count: total })}</Badge>
          </div>
          <p className="text-sm text-slate-400">{t('projects:subtitle')}</p>
        </div>

        {isAdmin && (
          <Button
            onClick={() => setCreateOpen(true)}
            leftIcon={<FolderPlus className="h-4 w-4" aria-hidden="true" />}
          >
            {t('projects:actions.create')}
          </Button>
        )}
      </div>

      {!isAdmin && <Alert variant="info">{t('projects:readOnlyNotice')}</Alert>}

      {/* Search Bar */}
      <div className="rounded-2xl border border-slate-800/90 bg-slate-900/60 p-4">
        <div className="max-w-md space-y-1">
          <label htmlFor="projects-search" className="block text-xs font-medium text-slate-400">
            {t('projects:searchLabel')}
          </label>
          <div className="relative">
            <Search
              className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-500"
              aria-hidden="true"
            />
            <Input
              id="projects-search"
              type="search"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder={t('projects:searchPlaceholder')}
              className="pl-9"
            />
          </div>
        </div>
      </div>

      {error && (
        <Alert variant="danger">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <span>{error}</span>
            <Button
              variant="outline"
              size="sm"
              onClick={() => setRefreshTick((prev) => prev + 1)}
            >
              {t('common:actions.retry')}
            </Button>
          </div>
        </Alert>
      )}

      {loading && projects.length === 0 ? (
        <div
          role="status"
          aria-live="polite"
          className="flex items-center justify-center gap-3 rounded-2xl border border-slate-800 bg-slate-900/50 py-16 text-slate-400"
        >
          <Loader2 className="h-5 w-5 animate-spin text-sky-400" aria-hidden="true" />
          <span className="text-sm">{t('common:a11y.loading')}</span>
        </div>
      ) : projects.length === 0 ? (
        <div className="flex flex-col items-center justify-center rounded-2xl border border-slate-800 bg-slate-900/50 py-16 px-4 text-center space-y-3">
          <div className="flex h-12 w-12 items-center justify-center rounded-2xl border border-slate-800 bg-slate-900 text-slate-400">
            <FolderGit2 className="h-6 w-6" aria-hidden="true" />
          </div>
          <h2 className="text-base font-semibold text-white">{t('projects:empty.title')}</h2>
          <p className="max-w-md text-sm text-slate-400">
            {hasSearch ? t('projects:empty.filtered') : t('projects:empty.description')}
          </p>
          {hasSearch && (
            <Button variant="outline" size="sm" onClick={() => setSearch('')}>
              {t('common:actions.clearFilters')}
            </Button>
          )}
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
          {projects.map((project) => {
            const layout = layoutsById[project.id];
            const healthy = layout ? isLayoutHealthy(layout) : null;
            const isActive = activeProjectId === project.id;
            const updatedLabel = formatDateTime(project.updated_at, i18n.language);

            return (
              <Card
                key={project.id}
                className={isActive ? 'border-sky-500/45 bg-slate-900/85' : undefined}
              >
                <CardHeader className="pb-3">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="min-w-0 space-y-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <CardTitle className="text-lg text-white">{project.name}</CardTitle>
                        <Badge variant="outline" className="font-mono text-[11px]">
                          {project.slug}
                        </Badge>
                        {isActive && (
                          <Badge variant="primary">{t('projects:badges.active')}</Badge>
                        )}
                      </div>
                      <p className="text-sm text-slate-400">
                        {project.description || t('projects:fields.noDescription')}
                      </p>
                    </div>

                    {healthy === true ? (
                      <Badge variant="success">{t('projects:badges.layoutHealthy')}</Badge>
                    ) : healthy === false ? (
                      <Badge variant="warning">{t('projects:badges.layoutIncomplete')}</Badge>
                    ) : (
                      <Badge variant="default">{t('projects:badges.layoutLoading')}</Badge>
                    )}
                  </div>
                </CardHeader>

                <CardContent className="space-y-4">
                  <dl className="grid grid-cols-1 gap-2 text-xs sm:grid-cols-2">
                    <div className="rounded-xl border border-slate-800/80 bg-slate-950/60 px-3 py-2">
                      <dt className="text-slate-400">{t('projects:fields.defaultInventory')}</dt>
                      <dd className="mt-0.5 font-mono text-slate-200 truncate">
                        {project.default_inventory || t('projects:fields.defaultInventoryNone')}
                      </dd>
                    </div>
                    <div className="rounded-xl border border-slate-800/80 bg-slate-950/60 px-3 py-2">
                      <dt className="flex items-center gap-1 text-slate-400">
                        <GitBranch className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                        <span>{t('projects:fields.gitRemoteUrl')}</span>
                      </dt>
                      <dd className="mt-0.5 font-mono text-slate-200 truncate">
                        {project.git_remote_url || t('projects:fields.defaultInventoryNone')}
                      </dd>
                    </div>
                  </dl>

                  {/* Layout Checklist */}
                  {layout && (
                    <div className="space-y-1.5">
                      <p className="text-xs font-medium text-slate-400">
                        {t('projects:layout.title')}
                      </p>
                      <div className="flex flex-wrap gap-1.5">
                        {LAYOUT_ITEMS.map(({ key }) => {
                          const present = layout[key];
                          const label = t(`projects:layout.${key}`);
                          const statusText = present
                            ? t('projects:layout.present')
                            : t('projects:layout.missing');
                          return (
                            <span
                              key={key}
                              title={`${label}: ${statusText}`}
                              className={
                                present
                                  ? 'inline-flex items-center gap-1 rounded-md border border-emerald-500/30 bg-emerald-500/10 px-2 py-0.5 font-mono text-[11px] text-emerald-300'
                                  : 'inline-flex items-center gap-1 rounded-md border border-amber-500/30 bg-amber-500/10 px-2 py-0.5 font-mono text-[11px] text-amber-300'
                              }
                            >
                              {present ? (
                                <CheckCircle2 className="h-3 w-3 shrink-0" aria-hidden="true" />
                              ) : (
                                <XCircle className="h-3 w-3 shrink-0" aria-hidden="true" />
                              )}
                              <span>{label}</span>
                            </span>
                          );
                        })}
                      </div>
                    </div>
                  )}

                  {updatedLabel && (
                    <p className="text-[11px] text-slate-500">
                      {t('projects:fields.updatedAt', { date: updatedLabel })}
                    </p>
                  )}
                </CardContent>

                <CardFooter className="flex-wrap justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <Link
                      to={`/projects/${encodeURIComponent(project.id)}/inventory`}
                      onClick={() => setActiveProjectId(project.id)}
                      className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-sky-500/40 bg-sky-500/15 px-3 text-xs font-semibold text-sky-200 transition-colors hover:bg-sky-500/25 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400"
                    >
                      <Server className="h-3.5 w-3.5" aria-hidden="true" />
                      <span>{t('projects:actions.openInventory')}</span>
                    </Link>

                    <Link
                      to={`/credentials?project_id=${encodeURIComponent(project.id)}`}
                      className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800/80 px-3 text-xs font-medium text-slate-200 transition-colors hover:bg-slate-700 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400"
                    >
                      <Lock className="h-3.5 w-3.5" aria-hidden="true" />
                      <span>{t('projects:actions.viewCredentials')}</span>
                    </Link>

                    {!isActive && (
                      <Button
                        variant="ghost"
                        size="sm"
                        onClick={() => handleSetActive(project)}
                      >
                        {t('projects:actions.setActive')}
                      </Button>
                    )}
                  </div>

                  {isAdmin && (
                    <div className="flex items-center gap-1.5">
                      <Button
                        variant="outline"
                        size="sm"
                        onClick={() => setEditingProject(project)}
                        leftIcon={<Pencil className="h-3.5 w-3.5" aria-hidden="true" />}
                      >
                        {t('projects:actions.edit')}
                      </Button>
                      <Button
                        variant="ghost"
                        size="sm"
                        onClick={() => setDeletingProject(project)}
                        leftIcon={<Trash2 className="h-3.5 w-3.5" aria-hidden="true" />}
                        className="text-rose-300 hover:bg-rose-500/15 hover:text-rose-200"
                      >
                        {t('projects:actions.delete')}
                      </Button>
                    </div>
                  )}
                </CardFooter>
              </Card>
            );
          })}
        </div>
      )}

      {isAdmin && (
        <>
          <CreateProjectModal
            open={createOpen}
            onClose={() => setCreateOpen(false)}
            onCreated={handleCreated}
          />
          <EditProjectModal
            project={editingProject}
            onClose={() => setEditingProject(null)}
            onUpdated={handleUpdated}
          />
          <DeleteProjectModal
            project={deletingProject}
            onClose={() => setDeletingProject(null)}
            onDeleted={handleDeleted}
          />
        </>
      )}
    </div>
  );
}
