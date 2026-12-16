import { isInstalling, useInstallLanguage, type Language } from '../api/queries'
import { Button } from './Button'

function formatSize(megabytes: number) {
  return megabytes < 1 ? 'under 1 MB' : `${Math.round(megabytes)} MB`
}

/** One language: asks permission to download it, shows the progress, then says it's ready. */
export function LanguageCard({ language, busy }: { language: Language; busy: boolean }) {
  const install = useInstallLanguage()
  const { installation } = language

  return (
    <section
      aria-label={language.name}
      className="space-y-4 rounded-lg border border-neutral-500 p-5"
    >
      <h2 className="text-xl font-semibold">{language.name}</h2>

      {isInstalling(language) && installation ? (
        <div className="space-y-2">
          <progress
            className="w-full"
            aria-label={`Setting up ${language.name}`}
            value={installation.fraction}
          />
          <p role="status">{installation.step}…</p>
          <p className="text-sm opacity-75">
            This takes a few minutes. Keep the app running until it’s done.
          </p>
        </div>
      ) : language.installed ? (
        <p>Ready to use.</p>
      ) : (
        <>
          <p>
            To teach you {language.name}, the app needs to download these materials and keep them on
            this computer.
          </p>
          <ul className="space-y-3 text-sm">
            {language.downloads.map((item) => (
              <li key={item.title}>
                <div className="flex justify-between gap-4 font-medium">
                  {item.title}
                  <span className="whitespace-nowrap">{formatSize(item.size_mb)}</span>
                </div>
                <div className="opacity-75">
                  {item.purpose}. From {item.source} (
                  <a className="underline" href={item.licence_url} target="_blank" rel="noreferrer">
                    {item.licence}
                  </a>
                  ).
                </div>
              </li>
            ))}
          </ul>
          {installation?.state === 'failed' && <p role="alert">{installation.step}</p>}
          {install.isError && <p role="alert">{install.error.message}</p>}
          <Button
            disabled={busy || install.isPending}
            onClick={() => install.mutate(language.code)}
          >
            Agree and download{' '}
            {formatSize(language.downloads.reduce((total, item) => total + item.size_mb, 0))}
          </Button>
        </>
      )}
    </section>
  )
}
