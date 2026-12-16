import { useState } from 'react'

import { useLanguages, useLearners } from './api/queries'
import { Home } from './components/Home'
import { Welcome } from './components/Welcome'

const PAGES = { practise: 'Practise', ask: 'Ask' }
export type Page = keyof typeof PAGES

export default function App() {
  const [page, setPage] = useState<Page>('practise')
  const learners = useLearners()
  const languages = useLanguages()
  const learner = learners.data?.[0]

  return (
    <div className="mx-auto max-w-4xl px-4 pb-16">
      <header className="flex flex-wrap items-baseline gap-6 py-6">
        <h1 className="mr-auto text-xl">Language Coach</h1>
        {learner && (
          <nav aria-label="Pages" className="flex gap-6">
            {(Object.keys(PAGES) as Page[]).map((key) => (
              <button
                key={key}
                type="button"
                aria-current={key === page ? 'page' : undefined}
                className={key === page ? 'highlighted font-bold' : 'hover:underline'}
                onClick={() => setPage(key)}
              >
                {PAGES[key]}
              </button>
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
        ) : learner ? (
          <Home learner={learner} languages={languages.data} page={page} />
        ) : (
          <Welcome languages={languages.data} />
        )}
      </main>
    </div>
  )
}
