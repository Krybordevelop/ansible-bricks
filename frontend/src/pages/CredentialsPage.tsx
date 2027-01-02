import { useCallback, useEffect, useMemo, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { KeyRound, Loader2, Lock, Pencil, Plus, ShieldCheck, Trash2 } from 'lucide-react';
import { useAuth } from '../hooks/useAuth';
import { useProjects } from '../hooks/useProjects';
import { credentialsApi } from '../lib/api-client';
import { getLocalizedErrorMessage } from '../lib/errors';
import { formatDateTime, hasMinRole } from '../lib/utils';
import type { CredentialKind, CredentialListParams, CredentialResponse } from '../types/api';
import { Alert } from '../components/ui/Alert';
import { Badge, type BadgeVariant } from '../components/ui/Badge';
import { Button } from '../components/ui/Button';
import { Select } from '../components/ui/Select';
import {
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableHeaderCell,
  TableRow,
} from '../components/ui/Table';
import { useToast } from '../components/ui/ToastContext';
import { CreateCredentialModal } from '../components/credentials/CreateCredentialModal';
import { DeleteCredentialModal } from '../components/credentials/DeleteCredentialModal';
import { EditCredentialModal } from '../components/credentials/EditCredentialModal';

type KindFilter = 'all' | CredentialKind;

const KIND_BADGE_VARIANT: Record<CredentialKind, BadgeVariant> = {
  ssh_key: 'primary',
  ssh_password: 'warning',
  become_password: 'purple',
  vault_password: 'success',
};

const CREDENTIAL_KINDS: CredentialKind[] = [
  'ssh_key',
  'ssh_password',
  'become_password',
  'vault_password',
];

export function CredentialsPage() {
  const { t, i18n } = useTranslation(['credentials', 'common', 'errors']);
  const { user } = useAuth();
  const { projects } = useProjects();
  const { addToast } = useToast();
  const [searchParams, setSearchParams] = useSearchParams();

  const initialProjectParam = searchParams.get('project_id');
  const [scopeFilter, setScopeFilter] = useState<string>(initialProjectParam || 'all');
  const [kindFilter, setKindFilter] = useState<KindFilter>('all');

  const [credentials, setCredentials] = useState<CredentialResponse[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [refreshTick, setRefreshTick] = useState(0);

  const [createOpen, setCreateOpen] = useState(false);
  const [editingCredential, setEditingCredential] = useState<CredentialResponse | null>(null);
  const [deletingCredential, setDeletingCredential] = useState<CredentialResponse | null>(null);

  const isAdmin = user ? hasMinRole(user.role, 'admin') : false;

  useEffect(() => {
    const paramProjectId = searchParams.get('project_id');
    if (paramProjectId) {
      setScopeFilter(paramProjectId);
    }
  }, [searchParams]);

  const projectNamesById = useMemo(() => {
    const map = new Map<string, string>();
    for (const proj of projects) {
      map.set(proj.id, proj.name);
    }
    return map;
  }, [projects]);

  const fetchCredentials = useCallback(
    async (signal?: AbortSignal) => {
      setLoading(true);
      setError(null);

      const params: CredentialListParams = { limit: 100, offset: 0 };
      if (scopeFilter === 'global') {
        params.global_only = true;
      } else if (scopeFilter !== 'all') {
        params.project_id = scopeFilter;
      }
      if (kindFilter !== 'all') {
        params.kind = kindFilter;
      }

      try {
        const res = await credentialsApi.list(params, signal);
        setCredentials(res.items);
        setTotal(res.total);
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
    [scopeFilter, kindFilter, t]
  );

  useEffect(() => {
    const controller = new AbortController();
    void fetchCredentials(controller.signal);
    return () => controller.abort();
  }, [fetchCredentials, refreshTick]);

  const handleScopeChange = (nextScope: string) => {
    setScopeFilter(nextScope);
    if (nextScope !== 'all' && nextScope !== 'global') {
      setSearchParams({ project_id: nextScope }, { replace: true });
    } else if (searchParams.has('project_id')) {
      setSearchParams({}, { replace: true });
    }
  };

  const clearFilters = () => {
    setScopeFilter('all');
    setKindFilter('all');
    if (searchParams.has('project_id')) {
      setSearchParams({}, { replace: true });
    }
  };

  const handleCreated = (created: CredentialResponse) => {
    setCreateOpen(false);
    addToast(t('credentials:toasts.created', { name: created.name }), 'success');
    setRefreshTick((prev) => prev + 1);
  };

  const handleUpdated = (updated: CredentialResponse) => {
    setEditingCredential(null);
    addToast(t('credentials:toasts.updated', { name: updated.name }), 'success');
    setRefreshTick((prev) => prev + 1);
  };

  const handleDeleted = (deleted: CredentialResponse) => {
    setDeletingCredential(null);
    addToast(t('credentials:toasts.deleted', { name: deleted.name }), 'success');
    setRefreshTick((prev) => prev + 1);
  };

  const hasFilters = scopeFilter !== 'all' || kindFilter !== 'all';
  const defaultModalProjectId =
    scopeFilter !== 'all' && scopeFilter !== 'global' ? scopeFilter : null;

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div className="space-y-1">
          <div className="flex items-center gap-3">
            <h1 className="text-2xl font-bold tracking-tight text-white">
              {t('credentials:title')}
            </h1>
            <Badge variant="outline">{t('credentials:totalCount', { count: total })}</Badge>
          </div>
          <p className="text-sm text-slate-400">{t('credentials:subtitle')}</p>
        </div>

        {isAdmin && (
          <Button
            onClick={() => setCreateOpen(true)}
            leftIcon={<Plus className="h-4 w-4" aria-hidden="true" />}
          >
            {t('credentials:actions.create')}
          </Button>
        )}
      </div>

      {!isAdmin && <Alert variant="info">{t('credentials:readOnlyNotice')}</Alert>}

      {/* Filters */}
      <div className="grid grid-cols-1 gap-3 rounded-2xl border border-slate-800/90 bg-slate-900/60 p-4 sm:grid-cols-12">
        <div className="sm:col-span-6 space-y-1">
          <label
            htmlFor="credentials-scope-filter"
            className="block text-xs font-medium text-slate-400"
          >
            {t('credentials:filters.projectLabel')}
          </label>
          <Select
            id="credentials-scope-filter"
            value={scopeFilter}
            onChange={(e) => handleScopeChange(e.target.value)}
          >
            <option value="all">{t('credentials:filters.allScopes')}</option>
            <option value="global">{t('credentials:filters.globalOnly')}</option>
            {projects.map((proj) => (
              <option key={proj.id} value={proj.id}>
                {proj.name}
              </option>
            ))}
          </Select>
        </div>

        <div className="sm:col-span-6 space-y-1">
          <label
            htmlFor="credentials-kind-filter"
            className="block text-xs font-medium text-slate-400"
          >
            {t('credentials:filters.kindLabel')}
          </label>
          <Select
            id="credentials-kind-filter"
            value={kindFilter}
            onChange={(e) => setKindFilter(e.target.value as KindFilter)}
          >
            <option value="all">{t('credentials:filters.allKinds')}</option>
            {CREDENTIAL_KINDS.map((kind) => (
              <option key={kind} value={kind}>
                {t(`credentials:kinds.${kind}`)}
              </option>
            ))}
          </Select>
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

      {loading && credentials.length === 0 ? (
        <div
          role="status"
          aria-live="polite"
          className="flex items-center justify-center gap-3 rounded-2xl border border-slate-800 bg-slate-900/50 py-16 text-slate-400"
        >
          <Loader2 className="h-5 w-5 animate-spin text-sky-400" aria-hidden="true" />
          <span className="text-sm">{t('common:a11y.loading')}</span>
        </div>
      ) : credentials.length === 0 ? (
        <div className="flex flex-col items-center justify-center rounded-2xl border border-slate-800 bg-slate-900/50 py-16 px-4 text-center space-y-3">
          <div className="flex h-12 w-12 items-center justify-center rounded-2xl border border-slate-800 bg-slate-900 text-slate-400">
            <KeyRound className="h-6 w-6" aria-hidden="true" />
          </div>
          <h2 className="text-base font-semibold text-white">{t('credentials:empty.title')}</h2>
          <p className="max-w-md text-sm text-slate-400">
            {hasFilters ? t('credentials:empty.filtered') : t('credentials:empty.description')}
          </p>
          {hasFilters && (
            <Button variant="outline" size="sm" onClick={clearFilters}>
              {t('common:actions.clearFilters')}
            </Button>
          )}
        </div>
      ) : (
        <TableContainer>
          <Table>
            <caption className="sr-only">{t('credentials:table.caption')}</caption>
            <TableHead>
              <tr>
                <TableHeaderCell>{t('credentials:table.name')}</TableHeaderCell>
                <TableHeaderCell>{t('credentials:table.kind')}</TableHeaderCell>
                <TableHeaderCell>{t('credentials:table.scope')}</TableHeaderCell>
                <TableHeaderCell>{t('credentials:table.username')}</TableHeaderCell>
                <TableHeaderCell>{t('credentials:table.secretStatus')}</TableHeaderCell>
                <TableHeaderCell>{t('credentials:table.updatedAt')}</TableHeaderCell>
                {isAdmin && (
                  <TableHeaderCell className="text-right">
                    {t('credentials:table.actions')}
                  </TableHeaderCell>
                )}
              </tr>
            </TableHead>
            <TableBody>
              {credentials.map((item) => {
                const scopeLabel = item.project_id
                  ? projectNamesById.get(item.project_id) ?? t('credentials:badges.unknownProject')
                  : t('credentials:badges.global');

                return (
                  <TableRow key={item.id}>
                    <TableCell className="font-medium text-white">{item.name}</TableCell>
                    <TableCell>
                      <Badge variant={KIND_BADGE_VARIANT[item.kind]}>
                        {t(`credentials:kinds.${item.kind}`)}
                      </Badge>
                    </TableCell>
                    <TableCell>
                      <Badge variant={item.project_id ? 'outline' : 'default'}>{scopeLabel}</Badge>
                    </TableCell>
                    <TableCell className="font-mono text-xs text-slate-300">
                      {item.username || (
                        <span className="font-sans text-slate-500">
                          {t('credentials:table.noUsername')}
                        </span>
                      )}
                    </TableCell>
                    <TableCell>
                      {item.has_secret ? (
                        <Badge variant="success">
                          <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
                          <span>{t('credentials:badges.encrypted')}</span>
                        </Badge>
                      ) : (
                        <Badge variant="danger">
                          <Lock className="h-3.5 w-3.5" aria-hidden="true" />
                          <span>{t('credentials:badges.missingSecret')}</span>
                        </Badge>
                      )}
                    </TableCell>
                    <TableCell className="text-xs text-slate-400 whitespace-nowrap">
                      {formatDateTime(item.updated_at, i18n.language)}
                    </TableCell>
                    {isAdmin && (
                      <TableCell className="text-right">
                        <div className="inline-flex items-center justify-end gap-2">
                          <Button
                            variant="outline"
                            size="sm"
                            onClick={() => setEditingCredential(item)}
                            leftIcon={<Pencil className="h-3.5 w-3.5" aria-hidden="true" />}
                          >
                            {t('credentials:actions.edit')}
                          </Button>
                          <Button
                            variant="ghost"
                            size="sm"
                            onClick={() => setDeletingCredential(item)}
                            leftIcon={<Trash2 className="h-3.5 w-3.5" aria-hidden="true" />}
                            className="text-rose-300 hover:bg-rose-500/15 hover:text-rose-200"
                          >
                            {t('credentials:actions.delete')}
                          </Button>
                        </div>
                      </TableCell>
                    )}
                  </TableRow>
                );
              })}
            </TableBody>
          </Table>
        </TableContainer>
      )}

      {isAdmin && (
        <>
          <CreateCredentialModal
            open={createOpen}
            projects={projects}
            defaultProjectId={defaultModalProjectId}
            onClose={() => setCreateOpen(false)}
            onCreated={handleCreated}
          />
          <EditCredentialModal
            credential={editingCredential}
            projects={projects}
            onClose={() => setEditingCredential(null)}
            onUpdated={handleUpdated}
          />
          <DeleteCredentialModal
            credential={deletingCredential}
            onClose={() => setDeletingCredential(null)}
            onDeleted={handleDeleted}
          />
        </>
      )}
    </div>
  );
}
