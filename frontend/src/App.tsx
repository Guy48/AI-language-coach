import { useSyncExternalStore } from 'react'

import { useLanguages, useLearners } from './api/queries'
import { Home } from './components/Home'
import { Welcome } from './components/Welcome'
import { PAGES, type Page } from './pages'

/** The page lives in the address, so the back button works. */
function usePage(): Page {
  const hash = useSyncExternalStore(
    (onChange) => {
      window.addEventListener('hashchange', onChange)
      return () => window.removeEventListener('hashchange', onChange)
    },
    () => window.location.hash.slice(1),
  )
  return hash in PAGES ? (hash as Page) : 'practise'
}

export default function App() {
  const page = usePage()
  const learners = useLearners()
  const languages = useLanguages()
  const learner = learners.data?.[0]

  return (
    <div className="mx-auto max-w-4xl px-4 pb-16">
      <header className="flex flex-wrap items-baseline gap-x-8 gap-y-2 py-6">
        <h1 className="mr-auto text-xl">Language Coach</h1>
        {learner && (
          <nav aria-label="Pages">
            <ul className="flex flex-wrap gap-x-6">
              {Object.entries(PAGES).map(([key, name]) => (
                <li key={key}>
                  <a
                    href={`#${key}`}
                    aria-current={key === page ? 'page' : undefined}
                    className={key === page ? 'highlighted font-bold no-underline' : 'no-underline hover:underline'}
                  >
                    {name}
                  </a>
                </li>
              ))}
            </ul>
          </nav>
        )}
      </header>
      <main>
        {learners.isPending || languages.isPending ? (
          <p role="status">Connecting to the server…</p>
        ) : !learners.data || !languages.data ? (
          <p role="alert" className="sheet">
            Can’t reach the server. Start it with <code>uv run coach serve</code> in the backend
            folder.
          </p>
        ) : learner ? (
          <Home learner={learner} languages={languages.data} page={page} />
        ) : (
          <Welcome languages={languages.data} />
        )}
      </main>
    </div>
  )
}
