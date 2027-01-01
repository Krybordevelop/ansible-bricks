import { useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Loader2, Pencil, Search, UserPlus, UserX, Users as UsersIcon } from 'lucide-react';
import { useAuth } from '../hooks/useAuth';
import { usersApi } from '../lib/api-client';
import { getLocalizedErrorMessage } from '../lib/errors';
import { formatDateTime } from '../lib/utils';
import type { UserListParams, UserResponse, UserRole } from '../types/api';
import { Alert } from '../components/ui/Alert';
import { Badge } from '../components/ui/Badge';
import { Button } from '../components/ui/Button';
import { Input } from '../components/ui/Input';
import { RoleBadge } from '../components/ui/RoleBadge';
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
import { CreateUserModal } from '../components/users/CreateUserModal';
import { DeactivateUserModal } from '../components/users/DeactivateUserModal';
import { EditUserModal } from '../components/users/EditUserModal';

type RoleFilter = 'all' | UserRole;
type StatusFilter = 'all' | 'active' | 'inactive';

export function UsersPage() {
  const { t, i18n } = useTranslation(['users', 'common', 'errors']);
  const { user: currentUser, updateCurrentUser } = useAuth();
  const { addToast } = useToast();

  const [users, setUsers] = useState<UserResponse[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [search, setSearch] = useState('');
  const [roleFilter, setRoleFilter] = useState<RoleFilter>('all');
  const [statusFilter, setStatusFilter] = useState<StatusFilter>('all');
  const [refreshTick, setRefreshTick] = useState(0);

  const [createOpen, setCreateOpen] = useState(false);
  const [editingUser, setEditingUser] = useState<UserResponse | null>(null);
  const [deactivatingUser, setDeactivatingUser] = useState<UserResponse | null>(null);

  const hasFilters = search.trim().length > 0 || roleFilter !== 'all' || statusFilter !== 'all';

  const fetchUsers = useCallback(
    async (signal?: AbortSignal) => {
      setLoading(true);
      setError(null);

      const params: UserListParams = { limit: 100, offset: 0 };
      if (search.trim().length > 0) {
        params.search = search.trim();
      }
      if (roleFilter !== 'all') {
        params.role = roleFilter;
      }
      if (statusFilter === 'active') {
        params.is_active = true;
      } else if (statusFilter === 'inactive') {
        params.is_active = false;
      }

      try {
        const res = await usersApi.list(params, signal);
        setUsers(res.items);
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
    [search, roleFilter, statusFilter, t]
  );

  useEffect(() => {
    const controller = new AbortController();
    void fetchUsers(controller.signal);
    return () => controller.abort();
  }, [fetchUsers, refreshTick]);

  const clearFilters = () => {
    setSearch('');
    setRoleFilter('all');
    setStatusFilter('all');
  };

  const handleCreated = (created: UserResponse) => {
    setCreateOpen(false);
    addToast(t('users:toasts.created', { username: created.username }), 'success');
    setRefreshTick((prev) => prev + 1);
  };

  const handleUpdated = (updated: UserResponse) => {
    setEditingUser(null);
    updateCurrentUser(updated);
    addToast(t('users:toasts.updated', { username: updated.username }), 'success');
    setRefreshTick((prev) => prev + 1);
  };

  const handleDeactivated = (deactivated: UserResponse) => {
    setDeactivatingUser(null);
    addToast(t('users:toasts.deactivated', { username: deactivated.username }), 'success');
    setRefreshTick((prev) => prev + 1);
  };

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div className="space-y-1">
          <div className="flex items-center gap-3">
            <h1 className="text-2xl font-bold tracking-tight text-white">
              {t('users:page.title')}
            </h1>
            <Badge variant="outline">{t('users:page.totalCount', { count: total })}</Badge>
          </div>
          <p className="text-sm text-slate-400">{t('users:page.subtitle')}</p>
        </div>

        <Button
          onClick={() => setCreateOpen(true)}
          leftIcon={<UserPlus className="h-4 w-4" aria-hidden="true" />}
        >
          {t('users:page.createButton')}
        </Button>
      </div>

      {/* Filters */}
      <div className="grid grid-cols-1 gap-3 rounded-2xl border border-slate-800/90 bg-slate-900/60 p-4 sm:grid-cols-12">
        <div className="sm:col-span-6 space-y-1">
          <label htmlFor="users-search" className="block text-xs font-medium text-slate-400">
            {t('users:filters.searchLabel')}
          </label>
          <div className="relative">
            <Search
              className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-500"
              aria-hidden="true"
            />
            <Input
              id="users-search"
              type="search"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder={t('users:filters.searchPlaceholder')}
              className="pl-9"
            />
          </div>
        </div>

        <div className="sm:col-span-3 space-y-1">
          <label htmlFor="users-role-filter" className="block text-xs font-medium text-slate-400">
            {t('users:filters.roleLabel')}
          </label>
          <Select
            id="users-role-filter"
            value={roleFilter}
            onChange={(e) => setRoleFilter(e.target.value as RoleFilter)}
          >
            <option value="all">{t('users:filters.roleAll')}</option>
            <option value="admin">{t('common:roles.admin')}</option>
            <option value="operator">{t('common:roles.operator')}</option>
            <option value="viewer">{t('common:roles.viewer')}</option>
          </Select>
        </div>

        <div className="sm:col-span-3 space-y-1">
          <label htmlFor="users-status-filter" className="block text-xs font-medium text-slate-400">
            {t('users:filters.statusLabel')}
          </label>
          <Select
            id="users-status-filter"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value as StatusFilter)}
          >
            <option value="all">{t('users:filters.statusAll')}</option>
            <option value="active">{t('users:filters.statusActive')}</option>
            <option value="inactive">{t('users:filters.statusInactive')}</option>
          </Select>
        </div>
      </div>

      {/* Error State */}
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

      {/* Table / Empty / Loading */}
      {loading && users.length === 0 ? (
        <div
          role="status"
          aria-live="polite"
          className="flex items-center justify-center gap-3 rounded-2xl border border-slate-800 bg-slate-900/50 py-16 text-slate-400"
        >
          <Loader2 className="h-5 w-5 animate-spin text-sky-400" aria-hidden="true" />
          <span className="text-sm">{t('common:a11y.loading')}</span>
        </div>
      ) : users.length === 0 ? (
        <div className="flex flex-col items-center justify-center rounded-2xl border border-slate-800 bg-slate-900/50 py-16 px-4 text-center space-y-3">
          <div className="flex h-12 w-12 items-center justify-center rounded-2xl border border-slate-800 bg-slate-900 text-slate-400">
            <UsersIcon className="h-6 w-6" aria-hidden="true" />
          </div>
          <h2 className="text-base font-semibold text-white">{t('users:table.emptyTitle')}</h2>
          <p className="max-w-md text-sm text-slate-400">{t('users:table.emptyDescription')}</p>
          {hasFilters && (
            <Button variant="outline" size="sm" onClick={clearFilters}>
              {t('common:actions.clearFilters')}
            </Button>
          )}
        </div>
      ) : (
        <TableContainer>
          <Table>
            <caption className="sr-only">{t('users:table.caption')}</caption>
            <TableHead>
              <tr>
                <TableHeaderCell>{t('users:table.columns.username')}</TableHeaderCell>
                <TableHeaderCell>{t('users:table.columns.email')}</TableHeaderCell>
                <TableHeaderCell>{t('users:table.columns.role')}</TableHeaderCell>
                <TableHeaderCell>{t('users:table.columns.status')}</TableHeaderCell>
                <TableHeaderCell>{t('users:table.columns.createdAt')}</TableHeaderCell>
                <TableHeaderCell className="text-right">
                  {t('users:table.columns.actions')}
                </TableHeaderCell>
              </tr>
            </TableHead>
            <TableBody>
              {users.map((item) => {
                const isSelf = currentUser?.id === item.id;
                const deactivateDisabled = isSelf || !item.is_active;
                const deactivateTitle = isSelf
                  ? t('users:table.selfDeactivateTooltip')
                  : !item.is_active
                    ? t('users:table.alreadyInactiveTooltip')
                    : undefined;

                return (
                  <TableRow key={item.id}>
                    <TableCell>
                      <div className="flex items-center gap-2">
                        <span className="font-medium text-white">{item.username}</span>
                        {isSelf && (
                          <Badge variant="primary">{t('users:table.currentUserBadge')}</Badge>
                        )}
                      </div>
                    </TableCell>
                    <TableCell className="text-slate-300">{item.email}</TableCell>
                    <TableCell>
                      <RoleBadge role={item.role} />
                    </TableCell>
                    <TableCell>
                      <Badge variant={item.is_active ? 'success' : 'danger'}>
                        {item.is_active
                          ? t('common:status.active')
                          : t('common:status.inactive')}
                      </Badge>
                    </TableCell>
                    <TableCell className="text-xs text-slate-400 whitespace-nowrap">
                      {formatDateTime(item.created_at, i18n.language)}
                    </TableCell>
                    <TableCell className="text-right">
                      <div className="inline-flex items-center justify-end gap-2">
                        <Button
                          variant="outline"
                          size="sm"
                          onClick={() => setEditingUser(item)}
                          leftIcon={<Pencil className="h-3.5 w-3.5" aria-hidden="true" />}
                        >
                          {t('users:table.editAction')}
                        </Button>
                        <Button
                          variant="ghost"
                          size="sm"
                          disabled={deactivateDisabled}
                          title={deactivateTitle}
                          onClick={() => setDeactivatingUser(item)}
                          leftIcon={<UserX className="h-3.5 w-3.5" aria-hidden="true" />}
                          className="text-rose-300 hover:bg-rose-500/15 hover:text-rose-200 disabled:text-slate-500"
                        >
                          {t('users:table.deactivateAction')}
                        </Button>
                      </div>
                    </TableCell>
                  </TableRow>
                );
              })}
            </TableBody>
          </Table>
        </TableContainer>
      )}

      <CreateUserModal
        open={createOpen}
        onClose={() => setCreateOpen(false)}
        onCreated={handleCreated}
      />

      <EditUserModal
        user={editingUser}
        isSelf={editingUser !== null && editingUser.id === currentUser?.id}
        onClose={() => setEditingUser(null)}
        onUpdated={handleUpdated}
      />

      <DeactivateUserModal
        user={deactivatingUser}
        onClose={() => setDeactivatingUser(null)}
        onDeactivated={handleDeactivated}
      />
    </div>
  );
}
