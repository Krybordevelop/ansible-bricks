import { Link } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { Compass } from 'lucide-react';
import { Badge } from '../components/ui/Badge';
import { Card, CardContent } from '../components/ui/Card';

export function NotFoundPage() {
  const { t } = useTranslation('common');

  return (
    <div className="mx-auto flex max-w-xl items-center justify-center py-16">
      <Card className="w-full">
        <CardContent className="flex flex-col items-center py-12 text-center space-y-4">
          <div className="flex h-14 w-14 items-center justify-center rounded-2xl border border-slate-700 bg-slate-800/80 text-slate-300">
            <Compass className="h-7 w-7" aria-hidden="true" />
          </div>
          <Badge variant="default">{t('notFound.badge')}</Badge>
          <h1 className="text-xl font-bold text-white">{t('notFound.title')}</h1>
          <p className="text-sm text-slate-400 max-w-md">{t('notFound.description')}</p>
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
