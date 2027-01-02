import { Link } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import {
  ArrowRight,
  ExternalLink,
  FolderGit2,
  KeyRound,
  Lock,
  PlayCircle,
  Server,
  ShieldCheck,
  Users,
  Workflow,
} from 'lucide-react';
import { useAuth } from '../hooks/useAuth';
import { hasMinRole } from '../lib/utils';
import { Badge } from '../components/ui/Badge';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '../components/ui/Card';
import { RoleBadge } from '../components/ui/RoleBadge';

export function DashboardPage() {
  const { t } = useTranslation('common');
  const { user } = useAuth();

  if (!user) {
    return null;
  }

  const isAdmin = hasMinRole(user.role, 'admin');

  const upcomingModules = [
    { key: 'playbooks', to: '/playbooks', icon: Workflow },
    { key: 'runs', to: '/runs', icon: PlayCircle },
  ] as const;

  return (
    <div className="space-y-8">
      <div className="space-y-2">
        <div className="flex flex-wrap items-center gap-3">
          <h1 className="text-2xl font-bold tracking-tight text-white">
            {t('dashboard.welcome', { username: user.username })}
          </h1>
          <RoleBadge role={user.role} />
        </div>
        <p className="text-sm text-slate-400 max-w-2xl">{t('dashboard.subtitle')}</p>
      </div>

      {/* Role Summary Card */}
      <Card className="border-sky-500/20 bg-gradient-to-br from-slate-900/90 to-slate-900/60">
        <CardContent className="flex flex-col sm:flex-row sm:items-center gap-4 pt-6">
          <div className="flex h-12 w-12 shrink-0 items-center justify-center rounded-2xl border border-sky-500/30 bg-sky-500/10 text-sky-400">
            <ShieldCheck className="h-6 w-6" aria-hidden="true" />
          </div>
          <div className="space-y-1">
            <p className="text-xs font-semibold uppercase tracking-wider text-slate-400">
              {t('dashboard.roleCardTitle')}
            </p>
            <p className="text-sm text-slate-200 leading-relaxed">
              {t(`dashboard.roleSummary.${user.role}`)}
            </p>
          </div>
        </CardContent>
      </Card>

      {/* Quick Actions */}
      <section aria-labelledby="quick-actions-heading" className="space-y-4">
        <h2 id="quick-actions-heading" className="text-base font-semibold text-white">
          {t('dashboard.quickActionsTitle')}
        </h2>
        <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
          <Link
            to="/projects"
            className="group rounded-2xl border border-slate-800/90 bg-slate-900/70 p-5 transition-all hover:border-sky-500/40 hover:bg-slate-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400"
          >
            <div className="flex items-center justify-between">
              <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-sky-500/15 text-sky-400">
                <FolderGit2 className="h-5 w-5" aria-hidden="true" />
              </span>
              <ArrowRight
                className="h-4 w-4 text-slate-500 transition-transform group-hover:translate-x-0.5 group-hover:text-sky-400"
                aria-hidden="true"
              />
            </div>
            <h3 className="mt-4 text-sm font-semibold text-white">
              {t('dashboard.manageProjectsTitle')}
            </h3>
            <p className="mt-1 text-xs leading-relaxed text-slate-400">
              {t('dashboard.manageProjectsDesc')}
            </p>
          </Link>

          <Link
            to="/inventory"
            className="group rounded-2xl border border-slate-800/90 bg-slate-900/70 p-5 transition-all hover:border-emerald-500/40 hover:bg-slate-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400"
          >
            <div className="flex items-center justify-between">
              <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-emerald-500/15 text-emerald-300">
                <Server className="h-5 w-5" aria-hidden="true" />
              </span>
              <ArrowRight
                className="h-4 w-4 text-slate-500 transition-transform group-hover:translate-x-0.5 group-hover:text-emerald-300"
                aria-hidden="true"
              />
            </div>
            <h3 className="mt-4 text-sm font-semibold text-white">
              {t('dashboard.exploreInventoryTitle')}
            </h3>
            <p className="mt-1 text-xs leading-relaxed text-slate-400">
              {t('dashboard.exploreInventoryDesc')}
            </p>
          </Link>

          <Link
            to="/credentials"
            className="group rounded-2xl border border-slate-800/90 bg-slate-900/70 p-5 transition-all hover:border-amber-500/40 hover:bg-slate-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400"
          >
            <div className="flex items-center justify-between">
              <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-amber-500/15 text-amber-300">
                <Lock className="h-5 w-5" aria-hidden="true" />
              </span>
              <ArrowRight
                className="h-4 w-4 text-slate-500 transition-transform group-hover:translate-x-0.5 group-hover:text-amber-300"
                aria-hidden="true"
              />
            </div>
            <h3 className="mt-4 text-sm font-semibold text-white">
              {t('dashboard.manageCredentialsTitle')}
            </h3>
            <p className="mt-1 text-xs leading-relaxed text-slate-400">
              {t('dashboard.manageCredentialsDesc')}
            </p>
          </Link>

          <Link
            to="/settings/tokens"
            className="group rounded-2xl border border-slate-800/90 bg-slate-900/70 p-5 transition-all hover:border-sky-500/40 hover:bg-slate-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400"
          >
            <div className="flex items-center justify-between">
              <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-sky-500/15 text-sky-400">
                <KeyRound className="h-5 w-5" aria-hidden="true" />
              </span>
              <ArrowRight
                className="h-4 w-4 text-slate-500 transition-transform group-hover:translate-x-0.5 group-hover:text-sky-400"
                aria-hidden="true"
              />
            </div>
            <h3 className="mt-4 text-sm font-semibold text-white">
              {t('dashboard.manageTokensTitle')}
            </h3>
            <p className="mt-1 text-xs leading-relaxed text-slate-400">
              {t('dashboard.manageTokensDesc')}
            </p>
          </Link>

          {isAdmin && (
            <Link
              to="/users"
              className="group rounded-2xl border border-slate-800/90 bg-slate-900/70 p-5 transition-all hover:border-violet-500/40 hover:bg-slate-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400"
            >
              <div className="flex items-center justify-between">
                <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-violet-500/15 text-violet-300">
                  <Users className="h-5 w-5" aria-hidden="true" />
                </span>
                <ArrowRight
                  className="h-4 w-4 text-slate-500 transition-transform group-hover:translate-x-0.5 group-hover:text-violet-300"
                  aria-hidden="true"
                />
              </div>
              <h3 className="mt-4 text-sm font-semibold text-white">
                {t('dashboard.manageUsersTitle')}
              </h3>
              <p className="mt-1 text-xs leading-relaxed text-slate-400">
                {t('dashboard.manageUsersDesc')}
              </p>
            </Link>
          )}

          <a
            href="/api/v1/docs"
            target="_blank"
            rel="noopener noreferrer"
            className="group rounded-2xl border border-slate-800/90 bg-slate-900/70 p-5 transition-all hover:border-slate-700 hover:bg-slate-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400"
          >
            <div className="flex items-center justify-between">
              <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-slate-800 text-slate-300">
                <ExternalLink className="h-5 w-5" aria-hidden="true" />
              </span>
              <ArrowRight
                className="h-4 w-4 text-slate-500 transition-transform group-hover:translate-x-0.5 group-hover:text-slate-200"
                aria-hidden="true"
              />
            </div>
            <h3 className="mt-4 text-sm font-semibold text-white">
              {t('dashboard.apiDocsTitle')}
            </h3>
            <p className="mt-1 text-xs leading-relaxed text-slate-400">
              {t('dashboard.apiDocsDesc')}
            </p>
          </a>
        </div>
      </section>

      {/* Upcoming Modules */}
      <section aria-labelledby="roadmap-heading" className="space-y-4">
        <div className="flex items-center gap-2.5">
          <h2 id="roadmap-heading" className="text-base font-semibold text-white">
            {t('dashboard.roadmapTitle')}
          </h2>
          <Badge variant="outline">{t('dashboard.roadmapBadge')}</Badge>
        </div>

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          {upcomingModules.map((mod) => {
            const Icon = mod.icon;
            return (
              <Link
                key={mod.key}
                to={mod.to}
                className="rounded-2xl border border-slate-800/80 bg-slate-900/40 transition-colors hover:border-slate-700 hover:bg-slate-900/70 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400"
              >
                <Card className="border-0 bg-transparent shadow-none h-full">
                  <CardHeader className="pb-2">
                    <div className="flex items-center justify-between gap-2">
                      <Icon className="h-5 w-5 text-slate-400" aria-hidden="true" />
                      <Badge variant="default" className="text-[11px]">
                        {t(`placeholders.${mod.key}.epic`)}
                      </Badge>
                    </div>
                    <CardTitle className="pt-2 text-sm">
                      {t(`placeholders.${mod.key}.title`)}
                    </CardTitle>
                  </CardHeader>
                  <CardContent>
                    <CardDescription className="text-xs leading-relaxed">
                      {t(`placeholders.${mod.key}.description`)}
                    </CardDescription>
                  </CardContent>
                </Card>
              </Link>
            );
          })}
        </div>
      </section>
    </div>
  );
}
