import { useState } from 'react'

import { useSearch, type Passage } from '../api/queries'
import { Button } from './Button'

/** Searches the knowledge base and shows each answer with the research behind it. */
export function AskBox({ languages }: { languages: string[] }) {
  const [draft, setDraft] = useState('')
  const [question, setQuestion] = useState('')
  const search = useSearch(question, languages)

  return (
    <section aria-label="Ask a question" className="space-y-4">
      <h2 className="text-xl font-semibold">Ask about grammar or how to learn</h2>
      <form
        className="flex gap-2"
        onSubmit={(event) => {
          event.preventDefault()
          setQuestion(draft.trim())
        }}
      >
        <input
          className="min-w-0 flex-1 rounded border border-neutral-500 px-3 py-2"
          aria-label="Your question"
          placeholder="Why should I test myself?"
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
          maxLength={500}
        />
        <Button type="submit" disabled={!draft.trim()}>
          Search
        </Button>
      </form>

      {search.isFetching && <p role="status">Searching…</p>}
      {search.isError && <p role="alert">{search.error.message}</p>}
      {search.data?.length === 0 && <p>Nothing matches that question.</p>}
      <ol className="space-y-5">
        {search.data?.map((passage) => (
          <Answer
            key={`${passage.collection}/${passage.language}/${passage.key}`}
            passage={passage}
          />
        ))}
      </ol>
    </section>
  )
}

function Answer({ passage }: { passage: Passage }) {
  const { title, text, sources } = passage
  return (
    <li className="space-y-2">
      <h3 className="font-semibold">{title}</h3>
      <p className="line-clamp-6 whitespace-pre-line">{text}</p>
      {sources.length > 0 && (
        <ul className="text-sm opacity-75">
          {sources.map((source) => (
            <li key={source.id}>
              <a className="underline" href={source.url} target="_blank" rel="noreferrer">
                {source.authors} ({source.year})
              </a>
              , {source.journal}
            </li>
          ))}
        </ul>
      )}
    </li>
  )
}
