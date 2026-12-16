import { useInstallLanguage, type Language } from '../api/queries'

/** Asks permission to download a language's materials, then shows the progress. */
export function InstallLanguage({ language }: { language: Language }) {
  const install = useInstallLanguage()
  const { installation, downloads } = language
  const total = downloads.reduce((sum, item) => sum + item.size_mb, 0)

  if (installation?.state === 'running') {
    return (
      <section className="panel space-y-3">
        <h2 className="text-2xl">Setting up {language.name}</h2>
        <p role="status">{installation.step}…</p>
        <p className="text-soft">This takes a few minutes. Keep the app running until it’s done.</p>
      </section>
    )
  }

  return (
    <section className="panel space-y-6">
      <div className="space-y-2">
        <h2 className="text-2xl">Get the materials for {language.name}</h2>
        <p>The app needs to download these and keep them on this computer.</p>
      </div>
      <ul className="divide-y divide-line">
        {downloads.map((item) => (
          <li key={item.title} className="py-3">
            <div className="flex justify-between gap-4 font-semibold">
              {item.title}
              <span>{formatSize(item.size_mb)}</span>
            </div>
            <div className="text-soft">
              {item.purpose}. From {item.source} (<a className="link" href={item.licence_url}>{item.licence}</a>).
            </div>
          </li>
        ))}
      </ul>
      {installation?.state === 'failed' && <p role="alert">{installation.step}</p>}
      {install.isError && <p role="alert">{install.error.message}</p>}
      <button
        type="button"
        className="button"
        disabled={install.isPending}
        onClick={() => install.mutate(language.code)}
      >
        Agree and download {formatSize(total)}
      </button>
    </section>
  )
}

function formatSize(megabytes: number) {
  return megabytes < 1 ? 'under 1 MB' : `${Math.round(megabytes)} MB`
}
