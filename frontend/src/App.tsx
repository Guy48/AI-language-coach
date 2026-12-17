import { useLayoutEffect, useSyncExternalStore } from 'react'

import { useLanguages, useLearners } from './api/queries'
import { Ask } from './components/Ask'
import { Home } from './components/Home'
import { InstallLanguage } from './components/InstallLanguage'
import { Practice } from './components/Practice'
import { Settings } from './components/Settings'
import { Welcome } from './components/Welcome'
import { useSaved } from './saved'

const TABS = { home: 'Home', practise: 'Practise', ask: 'Ask', settings: 'Settings' }

/** The tab is part of the address, so the browser's back button works too. */
function useTab() {
  const hash = useSyncExternalStore(
    (onChange) => {
      window.addEventListener('hashchange', onChange)
      return () => window.removeEventListener('hashchange', onChange)
    },
    () => window.location.hash.slice(1),
  )
  return hash in TABS ? hash : 'home'
}

export default function App() {
  const tab = useTab()
  const learners = useLearners()
  const languages = useLanguages()
  const learner = learners.data?.[0]
  const [chosen, choose] = useSaved('language', '')
  const [look, setLook] = useSaved('look', 'auto')
  const learning = learner?.languages.map((item) => item.language) ?? []
  const code = learning.includes(chosen) ? chosen : learning[0]
  const language = languages.data?.find((item) => item.code === code)

  // index.css has the colours for each look.
  useLayoutEffect(() => {
    document.documentElement.dataset.look = look
  }, [look])

  return (
    <div className="mx-auto max-w-3xl px-4 pb-16">
      <header className="flex flex-wrap items-center justify-between gap-4 py-6">
        <h1 className="text-xl">Language Coach</h1>
        {learner && (
          <nav aria-label="Main" className="flex gap-1 rounded-full bg-surface p-1">
            {Object.entries(TABS).map(([key, name]) => (
              <a
                key={key}
                href={`#${key}`}
                aria-current={key === tab ? 'page' : undefined}
                className={`rounded-full px-3.5 py-2 font-semibold sm:px-5 ${
                  key === tab ? 'bg-brand text-on-brand' : 'text-soft hover:text-ink'
                }`}
              >
                {name}
              </a>
            ))}
          </nav>
        )}
      </header>
      <main>
        {learners.isPending || languages.isPending ? (
          <p role="status">Connecting to the server…</p>
        ) : !learners.data || !languages.data ? (
          <p role="alert">
            Can’t reach the server. Start it with <code>uv run coach serve</code> in the backend
            folder.
          </p>
        ) : !learner || !language ? (
          <Welcome languages={languages.data} />
        ) : tab === 'home' ? (
          <Home learner={learner} language={language} />
        ) : tab === 'settings' ? (
          <Settings
            learner={learner}
            language={language}
            languages={languages.data}
            onLanguage={choose}
            look={look}
            onLook={setLook}
          />
        ) : !language.installed ? (
          <InstallLanguage language={language} />
        ) : tab === 'practise' ? (
          <Practice learnerId={learner.id} language={language.code} />
        ) : (
          <Ask learnerId={learner.id} language={language.code} />
        )}
      </main>
    </div>
  )
}
