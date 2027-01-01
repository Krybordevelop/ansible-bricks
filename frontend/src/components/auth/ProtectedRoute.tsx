import type { ReactNode } from 'react';
import { Navigate, Outlet, useLocation } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { Loader2 } from 'lucide-react';
import { useAuth } from '../../hooks/useAuth';
import { hasMinRole } from '../../lib/utils';
import type { UserRole } from '../../types/api';
import { AccessDenied } from './AccessDenied';

interface ProtectedRouteProps {
  requiredRole?: UserRole;
  children?: ReactNode;
}

export function ProtectedRoute({ requiredRole, children }: ProtectedRouteProps) {
  const { status, user } = useAuth();
  const location = useLocation();
  const { t } = useTranslation('common');

  if (status === 'loading') {
    return (
      <div
        role="status"
        aria-live="polite"
        className="flex min-h-screen flex-col items-center justify-center gap-3 bg-slate-950 text-slate-300"
      >
        <Loader2 className="h-6 w-6 animate-spin text-sky-400" aria-hidden="true" />
        <p className="text-sm font-medium">{t('app.loadingSession')}</p>
      </div>
    );
  }

  if (status !== 'authenticated' || !user) {
    const redirectTarget = `${location.pathname}${location.search}${location.hash}`;
    return <Navigate to="/login" replace state={{ from: redirectTarget }} />;
  }

  if (requiredRole && !hasMinRole(user.role, requiredRole)) {
    return <AccessDenied requiredRole={requiredRole} />;
  }

  return children ? <>{children}</> : <Outlet />;
}
