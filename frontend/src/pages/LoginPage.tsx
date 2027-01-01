import { useState, type FormEvent } from 'react';
import { Navigate, useLocation, useNavigate } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { Blocks, Eye, EyeOff, Lock } from 'lucide-react';
import { useAuth } from '../hooks/useAuth';
import { getLocalizedErrorMessage } from '../lib/errors';
import { isSafeRedirectPath } from '../lib/utils';
import { Alert } from '../components/ui/Alert';
import { Button } from '../components/ui/Button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '../components/ui/Card';
import { Input } from '../components/ui/Input';

interface LoginLocationState {
  from?: unknown;
}

export function LoginPage() {
  const { t } = useTranslation(['auth', 'common', 'errors']);
  const { status, login } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();

  const [identifier, setIdentifier] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [fieldErrors, setFieldErrors] = useState<{ identifier?: string; password?: string }>({});
  const [apiError, setApiError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const locationState = location.state as LoginLocationState | null;
  const redirectTarget = isSafeRedirectPath(locationState?.from) ? locationState.from : '/';

  if (status === 'authenticated') {
    return <Navigate to={redirectTarget} replace />;
  }

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setApiError(null);

    const nextErrors: { identifier?: string; password?: string } = {};
    if (!identifier.trim()) {
      nextErrors.identifier = t('auth:login.validation.identifierRequired');
    }
    if (!password) {
      nextErrors.password = t('auth:login.validation.passwordRequired');
    }

    if (Object.keys(nextErrors).length > 0) {
      setFieldErrors(nextErrors);
      return;
    }

    setFieldErrors({});
    setSubmitting(true);

    try {
      await login({
        identifier: identifier.trim(),
        password,
      });
      navigate(redirectTarget, { replace: true });
    } catch (err) {
      setApiError(getLocalizedErrorMessage(err, t));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <main className="min-h-screen bg-slate-950 text-slate-100 flex flex-col items-center justify-center p-6 relative overflow-hidden">
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-0 bg-[radial-gradient(circle_at_top,_rgba(14,165,233,0.12),_transparent_55%)]"
      />

      <div className="relative z-10 w-full max-w-md space-y-6">
        <div className="flex flex-col items-center text-center space-y-3">
          <div className="flex h-12 w-12 items-center justify-center rounded-2xl border border-sky-500/40 bg-sky-500/15 text-sky-400 shadow-lg shadow-sky-950/50">
            <Blocks className="h-6 w-6" aria-hidden="true" />
          </div>
          <div className="space-y-1">
            <h1 className="text-2xl font-bold tracking-tight text-white">
              {t('common:app.name')}
            </h1>
            <p className="text-sm text-slate-400">{t('common:app.tagline')}</p>
          </div>
        </div>

        <Card className="border-slate-800 bg-slate-900/85 backdrop-blur-sm">
          <CardHeader>
            <CardTitle className="text-lg">{t('auth:login.title')}</CardTitle>
            <CardDescription>{t('auth:login.subtitle')}</CardDescription>
          </CardHeader>

          <CardContent>
            <form onSubmit={handleSubmit} noValidate className="space-y-4">
              {apiError && <Alert variant="danger">{apiError}</Alert>}

              <div className="space-y-1.5">
                <label
                  htmlFor="login-identifier"
                  className="block text-sm font-medium text-slate-200"
                >
                  {t('auth:login.identifierLabel')}
                </label>
                <Input
                  id="login-identifier"
                  name="identifier"
                  type="text"
                  autoComplete="username"
                  autoFocus
                  value={identifier}
                  onChange={(e) => {
                    setIdentifier(e.target.value);
                    if (fieldErrors.identifier) {
                      setFieldErrors((prev) => ({ ...prev, identifier: undefined }));
                    }
                  }}
                  placeholder={t('auth:login.identifierPlaceholder')}
                  hasError={Boolean(fieldErrors.identifier)}
                  aria-describedby={fieldErrors.identifier ? 'login-identifier-error' : undefined}
                />
                {fieldErrors.identifier && (
                  <p id="login-identifier-error" role="alert" className="text-xs text-rose-400">
                    {fieldErrors.identifier}
                  </p>
                )}
              </div>

              <div className="space-y-1.5">
                <label
                  htmlFor="login-password"
                  className="block text-sm font-medium text-slate-200"
                >
                  {t('auth:login.passwordLabel')}
                </label>
                <div className="relative">
                  <Input
                    id="login-password"
                    name="password"
                    type={showPassword ? 'text' : 'password'}
                    autoComplete="current-password"
                    value={password}
                    onChange={(e) => {
                      setPassword(e.target.value);
                      if (fieldErrors.password) {
                        setFieldErrors((prev) => ({ ...prev, password: undefined }));
                      }
                    }}
                    placeholder={t('auth:login.passwordPlaceholder')}
                    hasError={Boolean(fieldErrors.password)}
                    aria-describedby={fieldErrors.password ? 'login-password-error' : undefined}
                    className="pr-10"
                  />
                  <button
                    type="button"
                    onClick={() => setShowPassword((prev) => !prev)}
                    aria-label={
                      showPassword ? t('auth:login.hidePassword') : t('auth:login.showPassword')
                    }
                    aria-pressed={showPassword}
                    className="absolute right-2.5 top-1/2 -translate-y-1/2 rounded-md p-1 text-slate-400 hover:bg-slate-800 hover:text-slate-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400 cursor-pointer"
                  >
                    {showPassword ? (
                      <EyeOff className="h-4 w-4" aria-hidden="true" />
                    ) : (
                      <Eye className="h-4 w-4" aria-hidden="true" />
                    )}
                  </button>
                </div>
                {fieldErrors.password && (
                  <p id="login-password-error" role="alert" className="text-xs text-rose-400">
                    {fieldErrors.password}
                  </p>
                )}
              </div>

              <Button
                type="submit"
                size="lg"
                isLoading={submitting}
                className="w-full mt-2"
              >
                {submitting ? t('auth:login.submitting') : t('auth:login.submit')}
              </Button>
            </form>

            <div className="mt-5 flex items-start gap-2 rounded-xl border border-slate-800/80 bg-slate-950/60 px-3.5 py-2.5 text-xs text-slate-400">
              <Lock className="mt-0.5 h-3.5 w-3.5 shrink-0 text-slate-500" aria-hidden="true" />
              <p>{t('auth:login.sessionNotice')}</p>
            </div>
          </CardContent>
        </Card>
      </div>
    </main>
  );
}
