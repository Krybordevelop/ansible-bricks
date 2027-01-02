import { useState, type ChangeEvent, type ComponentType } from 'react';
import { matchPath, NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import {
  Blocks,
  ChevronLeft,
  ChevronRight,
  FolderGit2,
  KeyRound,
  LayoutDashboard,
  Lock,
  LogOut,
  Menu,
  PlayCircle,
  Server,
  Users,
  Workflow,
  X,
} from 'lucide-react';
import { useAuth } from '../../hooks/useAuth';
import { useProjects } from '../../hooks/useProjects';
import { cn, getUserInitials, hasMinRole } from '../../lib/utils';
import type { UserRole } from '../../types/api';
import { Button } from '../ui/Button';
import { RoleBadge } from '../ui/RoleBadge';

interface NavItemConfig {
  to: string;
  labelKey: string;
  icon: ComponentType<{ className?: string; 'aria-hidden'?: boolean }>;
  end?: boolean;
  minRole?: UserRole;
}

const WORKSPACE_ITEMS: NavItemConfig[] = [
  { to: '/', labelKey: 'nav.overview', icon: LayoutDashboard, end: true },
  { to: '/projects', labelKey: 'nav.projects', icon: FolderGit2 },
  { to: '/credentials', labelKey: 'nav.credentials', icon: Lock },
  { to: '/inventory', labelKey: 'nav.inventory', icon: Server },
  { to: '/playbooks', labelKey: 'nav.playbooks', icon: Workflow },
  { to: '/runs', labelKey: 'nav.runs', icon: PlayCircle },
];

const ADMIN_ITEMS: NavItemConfig[] = [
  { to: '/users', labelKey: 'nav.users', icon: Users, minRole: 'admin' },
];

const SETTINGS_ITEMS: NavItemConfig[] = [
  { to: '/settings/tokens', labelKey: 'nav.tokens', icon: KeyRound },
];

export function AppShell() {
  const { t } = useTranslation('common');
  const { user, logout } = useAuth();
  const { projects, activeProjectId, loading: projectsLoading, setActiveProjectId } = useProjects();
  const location = useLocation();
  const navigate = useNavigate();

  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [signingOut, setSigningOut] = useState(false);

  if (!user) {
    return null;
  }

  const visibleAdminItems = ADMIN_ITEMS.filter(
    (item) => !item.minRole || hasMinRole(user.role, item.minRole)
  );

  const handleSignOut = async () => {
    setSigningOut(true);
    try {
      await logout();
      navigate('/login', { replace: true });
    } finally {
      setSigningOut(false);
    }
  };

  const handleProjectChange = (event: ChangeEvent<HTMLSelectElement>) => {
    const nextProjectId = event.target.value;
    if (!nextProjectId) {
      return;
    }
    setActiveProjectId(nextProjectId);
    if (matchPath('/projects/:projectId/inventory', location.pathname)) {
      navigate(`/projects/${encodeURIComponent(nextProjectId)}/inventory`);
    }
  };

  const switcherDisabled = projectsLoading || projects.length === 0;

  const renderNavSection = (
    sectionLabelKey: string,
    items: NavItemConfig[],
    isCompact: boolean,
    onNavigate?: () => void
  ) => (
    <div className="space-y-1">
      {!isCompact && (
        <p className="px-3 pb-1 pt-2 text-[11px] font-semibold uppercase tracking-wider text-slate-500">
          {t(sectionLabelKey)}
        </p>
      )}
      <ul className="space-y-1">
        {items.map((item) => {
          const Icon = item.icon;
          const label = t(item.labelKey);
          return (
            <li key={item.to}>
              <NavLink
                to={item.to}
                end={item.end}
                onClick={onNavigate}
                title={isCompact ? label : undefined}
                aria-label={isCompact ? label : undefined}
                className={({ isActive }) =>
                  cn(
                    'group flex items-center gap-3 rounded-xl px-3 py-2 text-sm font-medium transition-colors',
                    'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400',
                    isCompact && 'justify-center px-2',
                    isActive
                      ? 'bg-sky-500/15 text-sky-200 border border-sky-500/30 shadow-xs'
                      : 'text-slate-300 border border-transparent hover:bg-slate-800/70 hover:text-white'
                  )
                }
              >
                <Icon className="h-4 w-4 shrink-0" aria-hidden={true} />
                {!isCompact && <span className="truncate">{label}</span>}
              </NavLink>
            </li>
          );
        })}
      </ul>
    </div>
  );

  const sidebarContent = (isCompact: boolean, onNavigate?: () => void) => (
    <div className="flex h-full flex-col">
      <div
        className={cn(
          'flex h-16 items-center border-b border-slate-800/80 px-4',
          isCompact ? 'justify-center' : 'justify-between'
        )}
      >
        <NavLink
          to="/"
          onClick={onNavigate}
          className="flex items-center gap-2.5 rounded-lg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400"
        >
          <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-sky-500/15 border border-sky-500/40 text-sky-400">
            <Blocks className="h-5 w-5" aria-hidden="true" />
          </span>
          {!isCompact && (
            <span className="text-base font-bold tracking-tight text-white">
              {t('app.name')}
            </span>
          )}
        </NavLink>
      </div>

      <nav
        aria-label={t('a11y.mainNav')}
        className="flex-1 space-y-4 overflow-y-auto px-3 py-4"
      >
        {renderNavSection('nav.sectionWorkspace', WORKSPACE_ITEMS, isCompact, onNavigate)}
        {visibleAdminItems.length > 0 &&
          renderNavSection('nav.sectionAdmin', visibleAdminItems, isCompact, onNavigate)}
        {renderNavSection('nav.sectionSettings', SETTINGS_ITEMS, isCompact, onNavigate)}
      </nav>
    </div>
  );

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100 flex">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-50 focus:rounded-lg focus:bg-sky-500 focus:px-4 focus:py-2 focus:text-sm focus:font-semibold focus:text-slate-950 focus:outline-none focus:ring-2 focus:ring-white"
      >
        {t('a11y.skipToContent')}
      </a>

      {/* Desktop Sidebar */}
      <aside
        className={cn(
          'hidden md:flex md:flex-col md:shrink-0 border-r border-slate-800/80 bg-slate-900/90 transition-[width] duration-200 relative',
          collapsed ? 'w-[4.5rem]' : 'w-64'
        )}
      >
        {sidebarContent(collapsed)}
        <div className="border-t border-slate-800/80 p-3 flex justify-end">
          <button
            type="button"
            onClick={() => setCollapsed((prev) => !prev)}
            aria-expanded={!collapsed}
            aria-label={collapsed ? t('a11y.expandSidebar') : t('a11y.collapseSidebar')}
            title={collapsed ? t('a11y.expandSidebar') : t('a11y.collapseSidebar')}
            className="flex h-8 w-8 items-center justify-center rounded-lg border border-slate-800 bg-slate-950/70 text-slate-400 hover:bg-slate-800 hover:text-slate-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400 cursor-pointer"
          >
            {collapsed ? (
              <ChevronRight className="h-4 w-4" aria-hidden="true" />
            ) : (
              <ChevronLeft className="h-4 w-4" aria-hidden="true" />
            )}
          </button>
        </div>
      </aside>

      {/* Mobile Drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-40 flex md:hidden" role="presentation">
          <div
            className="fixed inset-0 bg-slate-950/80 backdrop-blur-xs"
            aria-hidden="true"
            onClick={() => setMobileOpen(false)}
          />
          <aside className="relative z-10 flex w-64 max-w-[80vw] flex-col border-r border-slate-800 bg-slate-900 shadow-2xl">
            <button
              type="button"
              onClick={() => setMobileOpen(false)}
              aria-label={t('a11y.closeSidebar')}
              className="absolute right-3 top-4 rounded-lg p-1.5 text-slate-400 hover:bg-slate-800 hover:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400 cursor-pointer"
            >
              <X className="h-5 w-5" aria-hidden="true" />
            </button>
            {sidebarContent(false, () => setMobileOpen(false))}
          </aside>
        </div>
      )}

      {/* Main Column */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-16 shrink-0 items-center justify-between gap-4 border-b border-slate-800/80 bg-slate-950/85 px-4 sm:px-6 backdrop-blur-md">
          <div className="flex items-center gap-3 min-w-0">
            <button
              type="button"
              onClick={() => setMobileOpen(true)}
              aria-label={t('a11y.openSidebar')}
              aria-expanded={mobileOpen}
              className="inline-flex h-9 w-9 items-center justify-center rounded-lg border border-slate-800 bg-slate-900 text-slate-300 hover:bg-slate-800 hover:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400 md:hidden cursor-pointer"
            >
              <Menu className="h-5 w-5" aria-hidden="true" />
            </button>

            {/* Active Project Switcher */}
            <div className="flex items-center gap-2 rounded-xl border border-slate-800/90 bg-slate-900/80 px-3 py-1.5">
              <FolderGit2 className="h-4 w-4 text-sky-400 shrink-0" aria-hidden="true" />
              <label htmlFor="active-project-switcher" className="sr-only">
                {t('header.projectSwitcherLabel')}
              </label>
              <select
                id="active-project-switcher"
                value={activeProjectId ?? ''}
                disabled={switcherDisabled}
                onChange={handleProjectChange}
                aria-label={t('header.projectSwitcherLabel')}
                className="bg-slate-900 text-xs font-medium text-slate-100 outline-none focus-visible:ring-2 focus-visible:ring-sky-400 rounded-md disabled:cursor-not-allowed disabled:text-slate-400 max-w-[14rem] truncate cursor-pointer"
              >
                {projectsLoading && projects.length === 0 ? (
                  <option value="">{t('header.projectSwitcherLoading')}</option>
                ) : projects.length === 0 ? (
                  <option value="">{t('header.projectSwitcherEmpty')}</option>
                ) : (
                  projects.map((project) => (
                    <option key={project.id} value={project.id}>
                      {project.name}
                    </option>
                  ))
                )}
              </select>
            </div>
          </div>

          {/* Current User & Sign Out */}
          <div className="flex items-center gap-3 shrink-0">
            <div
              className="flex items-center gap-2.5 rounded-xl border border-slate-800/90 bg-slate-900/70 px-3 py-1.5"
              title={`${user.username} (${user.email})`}
            >
              <span
                aria-hidden="true"
                className="flex h-7 w-7 items-center justify-center rounded-lg bg-sky-500/20 text-xs font-semibold text-sky-300"
              >
                {getUserInitials(user.username)}
              </span>
              <div className="hidden sm:flex flex-col leading-tight">
                <span className="sr-only">{t('header.signedInAs')}</span>
                <span className="text-xs font-semibold text-slate-100 max-w-[10rem] truncate">
                  {user.username}
                </span>
                <span className="text-[11px] text-slate-400 max-w-[10rem] truncate">
                  {user.email}
                </span>
              </div>
              <RoleBadge role={user.role} />
            </div>

            <Button
              variant="ghost"
              size="sm"
              onClick={handleSignOut}
              isLoading={signingOut}
              leftIcon={<LogOut className="h-4 w-4" aria-hidden="true" />}
              aria-label={t('header.signOut')}
            >
              <span className="hidden sm:inline">
                {signingOut ? t('header.signingOut') : t('header.signOut')}
              </span>
            </Button>
          </div>
        </header>

        <main
          id="main-content"
          tabIndex={-1}
          className="flex-1 px-4 py-6 sm:px-8 sm:py-8 outline-none max-w-7xl w-full mx-auto"
        >
          <Outlet />
        </main>
      </div>
    </div>
  );
}
