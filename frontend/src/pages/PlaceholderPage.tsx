import type { ComponentType } from 'react';
import { Link } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { FolderGit2, PlayCircle, Server, Workflow } from 'lucide-react';
import { Badge } from '../components/ui/Badge';
import { Card, CardContent } from '../components/ui/Card';

export type PlaceholderSection = 'projects' | 'inventory' | 'playbooks' | 'runs';

const SECTION_ICONS: Record<
  PlaceholderSection,
  ComponentType<{ className?: string; 'aria-hidden'?: boolean }>
> = {
  projects: FolderGit2,
  inventory: Server,
  playbooks: Workflow,
  runs: PlayCircle,
};

interface PlaceholderPageProps {
  section: PlaceholderSection;
}

export function PlaceholderPage({ section }: PlaceholderPageProps) {
  const { t } = useTranslation('common');
  const Icon = SECTION_ICONS[section];

  return (
    <div className="mx-auto flex max-w-2xl items-center justify-center py-12">
      <Card className="w-full">
        <CardContent className="flex flex-col items-center py-12 text-center space-y-4">
          <div className="flex h-14 w-14 items-center justify-center rounded-2xl border border-sky-500/30 bg-sky-500/10 text-sky-400">
            <Icon className="h-7 w-7" aria-hidden={true} />
          </div>
          <div className="flex items-center gap-2">
            <Badge variant="primary">{t('placeholders.comingSoonBadge')}</Badge>
            <Badge variant="outline">{t(`placeholders.${section}.epic`)}</Badge>
          </div>
          <h1 className="text-2xl font-bold tracking-tight text-white">
            {t(`placeholders.${section}.title`)}
          </h1>
          <p className="max-w-md text-sm leading-relaxed text-slate-400">
            {t(`placeholders.${section}.description`)}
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
