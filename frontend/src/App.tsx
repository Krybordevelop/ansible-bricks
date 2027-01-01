import { useTranslation } from 'react-i18next';

export function App() {
  const { t } = useTranslation();

  return (
    <main className="min-h-screen bg-slate-950 text-slate-100 flex items-center justify-center p-6">
      <section className="w-full max-w-xl rounded-2xl border border-slate-800 bg-slate-900/70 p-8 shadow-xl space-y-6">
        <header className="space-y-2">
          <span className="inline-flex items-center rounded-full border border-emerald-500/40 bg-emerald-500/10 px-3 py-1 text-xs font-medium text-emerald-300">
            {t('app.badge')}
          </span>
          <h1 className="text-3xl font-bold tracking-tight text-white">{t('app.name')}</h1>
          <p className="text-sm text-slate-400">{t('app.tagline')}</p>
        </header>

        <p className="text-sm text-slate-300 leading-relaxed">{t('app.description')}</p>

        <ul className="grid grid-cols-1 gap-2 sm:grid-cols-3 text-xs font-mono text-slate-300">
          <li className="rounded-lg border border-slate-800 bg-slate-950/70 px-3 py-2">
            {t('app.stack.backend')}
          </li>
          <li className="rounded-lg border border-slate-800 bg-slate-950/70 px-3 py-2">
            {t('app.stack.frontend')}
          </li>
          <li className="rounded-lg border border-slate-800 bg-slate-950/70 px-3 py-2">
            {t('app.stack.i18n')}
          </li>
        </ul>

        <footer>
          <a
            href="/api/v1/docs"
            className="inline-flex items-center rounded-lg border border-sky-500/40 bg-sky-500/15 px-4 py-2 text-xs font-semibold text-sky-200 hover:bg-sky-500/25 focus:outline-none focus:ring-2 focus:ring-sky-400"
          >
            {t('app.docsLink')}
          </a>
        </footer>
      </section>
    </main>
  );
}
