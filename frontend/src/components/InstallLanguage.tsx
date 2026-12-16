import { isInstalling, useInstallLanguage, type Language } from '../api/queries'
import { Button } from './Button'

function formatSize(megabytes: number) {
  return megabytes < 1 ? 'under 1 MB' : `${Math.round(megabytes)} MB`
}

/** Asks permission to download a language's materials, then shows the progress. */
export function InstallLanguage({ language, busy }: { language: Language; busy: boolean }) {
  const install = useInstallLanguage()
  const { installation } = language

  if (isInstalling(language) && installation) {
    return (
      <section aria-label={language.name} className="sheet space-y-3">
        <h2 className="text-2xl">Setting up {language.name}</h2>
        <progress
          className="h-3 w-full accent-mark"
          aria-label={`Setting up ${language.name}`}
          value={installation.fraction}
        />
        <p role="status">{installation.step}…</p>
        <p className="text-soft">
          This takes a few minutes. Keep the app running until it’s done.
        </p>
      </section>
    )
  }

  return (
    <section aria-label={language.name} className="sheet space-y-6">
      <div className="space-y-2">
        <h2 className="text-2xl">Get the materials for {language.name}</h2>
        <p className="max-w-prose">
          To teach you {language.name}, the app needs to download these and keep them on this
          computer.
        </p>
      </div>
      <ul className="max-w-prose divide-y divide-rule">
        {language.downloads.map((item) => (
          <li key={item.title} className="py-3">
            <div className="flex justify-between gap-4 font-bold">
              {item.title}
              <span className="whitespace-nowrap">{formatSize(item.size_mb)}</span>
            </div>
            <div className="text-soft">
              {item.purpose}. From {item.source} (
              <a href={item.licence_url} target="_blank" rel="noreferrer">
                {item.licence}
              </a>
              ).
            </div>
          </li>
        ))}
      </ul>
      {installation?.state === 'failed' && <p role="alert">{installation.step}</p>}
      {install.isError && <p role="alert">{install.error.message}</p>}
      <Button disabled={busy || install.isPending} onClick={() => install.mutate(language.code)}>
        Agree and download{' '}
        {formatSize(language.downloads.reduce((total, item) => total + item.size_mb, 0))}
      </Button>
    </section>
  )
}
