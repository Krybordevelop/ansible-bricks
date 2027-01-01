import { useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Ban, KeyRound, Loader2, Plus } from 'lucide-react';
import { useAuth } from '../hooks/useAuth';
import { tokensApi } from '../lib/api-client';
import { getLocalizedErrorMessage } from '../lib/errors';
import { formatDateTime, getPatStatus } from '../lib/utils';
import type { PatCreateResponse, PatResponse, PatStatus } from '../types/api';
import { Alert } from '../components/ui/Alert';
import { Badge, type BadgeVariant } from '../components/ui/Badge';
import { Button } from '../components/ui/Button';
import { RoleBadge } from '../components/ui/RoleBadge';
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
import { CreateTokenModal } from '../components/tokens/CreateTokenModal';
import { OneTimeSecretDialog } from '../components/tokens/OneTimeSecretDialog';
import { RevokeTokenModal } from '../components/tokens/RevokeTokenModal';

const STATUS_BADGE_VARIANT: Record<PatStatus, BadgeVariant> = {
  active: 'success',
  expired: 'warning',
  revoked: 'danger',
};

export function TokensPage() {
  const { t, i18n } = useTranslation(['tokens', 'common', 'errors']);
  const { user } = useAuth();
  const { addToast } = useToast();

  const [tokens, setTokens] = useState<PatResponse[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [refreshTick, setRefreshTick] = useState(0);

  const [createOpen, setCreateOpen] = useState(false);
  const [oneTimeSecret, setOneTimeSecret] = useState<string | null>(null);
  const [revokingToken, setRevokingToken] = useState<PatResponse | null>(null);

  const fetchTokens = useCallback(
    async (signal?: AbortSignal) => {
      setLoading(true);
      setError(null);
      try {
        const res = await tokensApi.list(undefined, signal);
        setTokens(res.items);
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
    [t]
  );

  useEffect(() => {
    const controller = new AbortController();
    void fetchTokens(controller.signal);
    return () => controller.abort();
  }, [fetchTokens, refreshTick]);

  const handleCreated = (created: PatCreateResponse) => {
    setCreateOpen(false);
    setOneTimeSecret(created.token);
    addToast(t('tokens:toasts.created', { name: created.name }), 'success');
    setRefreshTick((prev) => prev + 1);
  };

  const handleAcknowledgeSecret = () => {
    setOneTimeSecret(null);
  };

  const handleRevoked = (revoked: PatResponse) => {
    setRevokingToken(null);
    addToast(t('tokens:toasts.revoked', { name: revoked.name }), 'success');
    setRefreshTick((prev) => prev + 1);
  };

  if (!user) {
    return null;
  }

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div className="space-y-1">
          <div className="flex items-center gap-3">
            <h1 className="text-2xl font-bold tracking-tight text-white">
              {t('tokens:page.title')}
            </h1>
            <Badge variant="outline">{t('tokens:page.totalCount', { count: total })}</Badge>
          </div>
          <p className="text-sm text-slate-400">{t('tokens:page.subtitle')}</p>
        </div>

        <Button
          onClick={() => setCreateOpen(true)}
          leftIcon={<Plus className="h-4 w-4" aria-hidden="true" />}
        >
          {t('tokens:page.createButton')}
        </Button>
      </div>

      {/* Role Scope Info */}
      <Alert variant="info">
        {t('tokens:page.roleScopeNotice', { role: t(`common:roles.${user.role}`) })}
      </Alert>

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
      {loading && tokens.length === 0 ? (
        <div
          role="status"
          aria-live="polite"
          className="flex items-center justify-center gap-3 rounded-2xl border border-slate-800 bg-slate-900/50 py-16 text-slate-400"
        >
          <Loader2 className="h-5 w-5 animate-spin text-sky-400" aria-hidden="true" />
          <span className="text-sm">{t('common:a11y.loading')}</span>
        </div>
      ) : tokens.length === 0 ? (
        <div className="flex flex-col items-center justify-center rounded-2xl border border-slate-800 bg-slate-900/50 py-16 px-4 text-center space-y-3">
          <div className="flex h-12 w-12 items-center justify-center rounded-2xl border border-slate-800 bg-slate-900 text-slate-400">
            <KeyRound className="h-6 w-6" aria-hidden="true" />
          </div>
          <h2 className="text-base font-semibold text-white">{t('tokens:table.emptyTitle')}</h2>
          <p className="max-w-md text-sm text-slate-400">{t('tokens:table.emptyDescription')}</p>
        </div>
      ) : (
        <TableContainer>
          <Table>
            <caption className="sr-only">{t('tokens:table.caption')}</caption>
            <TableHead>
              <tr>
                <TableHeaderCell>{t('tokens:table.columns.name')}</TableHeaderCell>
                <TableHeaderCell>{t('tokens:table.columns.prefix')}</TableHeaderCell>
                <TableHeaderCell>{t('tokens:table.columns.roleScope')}</TableHeaderCell>
                <TableHeaderCell>{t('tokens:table.columns.status')}</TableHeaderCell>
                <TableHeaderCell>{t('tokens:table.columns.createdAt')}</TableHeaderCell>
                <TableHeaderCell>{t('tokens:table.columns.lastUsedAt')}</TableHeaderCell>
                <TableHeaderCell>{t('tokens:table.columns.expiresAt')}</TableHeaderCell>
                <TableHeaderCell className="text-right">
                  {t('tokens:table.columns.actions')}
                </TableHeaderCell>
              </tr>
            </TableHead>
            <TableBody>
              {tokens.map((token) => {
                const status = getPatStatus(token);
                const isRevoked = status === 'revoked';
                const createdLabel = formatDateTime(token.created_at, i18n.language);
                const lastUsedLabel =
                  formatDateTime(token.last_used_at, i18n.language) ??
                  t('tokens:table.neverUsed');
                const expiresLabel =
                  formatDateTime(token.expires_at, i18n.language) ??
                  t('tokens:table.neverExpires');

                return (
                  <TableRow key={token.id}>
                    <TableCell className="font-medium text-white">{token.name}</TableCell>
                    <TableCell>
                      <code className="rounded-md border border-slate-800 bg-slate-950/90 px-2 py-1 font-mono text-xs text-sky-300">
                        {token.token_prefix}
                      </code>
                    </TableCell>
                    <TableCell>
                      <RoleBadge role={user.role} />
                    </TableCell>
                    <TableCell>
                      <Badge variant={STATUS_BADGE_VARIANT[status]}>
                        {t(`common:status.${status}`)}
                      </Badge>
                    </TableCell>
                    <TableCell className="text-xs text-slate-400 whitespace-nowrap">
                      {createdLabel}
                    </TableCell>
                    <TableCell className="text-xs text-slate-400 whitespace-nowrap">
                      {lastUsedLabel}
                    </TableCell>
                    <TableCell className="text-xs text-slate-400 whitespace-nowrap">
                      {expiresLabel}
                    </TableCell>
                    <TableCell className="text-right">
                      <Button
                        variant="ghost"
                        size="sm"
                        disabled={isRevoked}
                        onClick={() => setRevokingToken(token)}
                        leftIcon={<Ban className="h-3.5 w-3.5" aria-hidden="true" />}
                        className="text-rose-300 hover:bg-rose-500/15 hover:text-rose-200 disabled:text-slate-500"
                      >
                        {isRevoked
                          ? t('tokens:table.revokedDisabledLabel')
                          : t('tokens:table.revokeAction')}
                      </Button>
                    </TableCell>
                  </TableRow>
                );
              })}
            </TableBody>
          </Table>
        </TableContainer>
      )}

      <CreateTokenModal
        open={createOpen}
        onClose={() => setCreateOpen(false)}
        onCreated={handleCreated}
      />

      <OneTimeSecretDialog
        tokenSecret={oneTimeSecret}
        onAcknowledge={handleAcknowledgeSecret}
      />

      <RevokeTokenModal
        token={revokingToken}
        onClose={() => setRevokingToken(null)}
        onRevoked={handleRevoked}
      />
    </div>
  );
}
