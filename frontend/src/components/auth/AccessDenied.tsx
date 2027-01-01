import { Link } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { ShieldAlert } from 'lucide-react';
import type { UserRole } from '../../types/api';
import { Badge } from '../ui/Badge';
import { Card, CardContent } from '../ui/Card';

interface AccessDeniedProps {
  requiredRole: UserRole;
}

export function AccessDenied({ requiredRole }: AccessDeniedProps) {
  const { t } = useTranslation('common');

  return (
    <div className="mx-auto flex max-w-xl items-center justify-center py-16">
      <Card className="w-full border-rose-500/25">
        <CardContent className="flex flex-col items-center py-10 text-center space-y-4">
          <div className="flex h-14 w-14 items-center justify-center rounded-2xl border border-rose-500/30 bg-rose-500/10 text-rose-400">
            <ShieldAlert className="h-7 w-7" aria-hidden="true" />
          </div>
          <Badge variant="danger">{t('accessDenied.badge')}</Badge>
          <div className="space-y-2">
            <h1 className="text-xl font-semibold text-white">{t('accessDenied.title')}</h1>
            <p className="text-sm text-slate-400 max-w-md">{t('accessDenied.description')}</p>
          </div>
          <p className="text-xs font-medium text-slate-300">
            {t('accessDenied.requiredRole', { role: t(`roles.${requiredRole}`) })}
          </p>
          <Link
            to="/"
            className="mt-2 inline-flex h-9 items-center justify-center rounded-lg border border-slate-700 bg-slate-800 px-4 text-sm font-medium text-slate-100 transition-colors hover:bg-slate-700 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400"
          >
            {t('actions.backToOverview')}
          </Link>
        </CardContent>
      </Card>
    </div>
  );
}
