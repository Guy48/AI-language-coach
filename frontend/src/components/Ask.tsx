import { useState } from 'react'

import { useSearch } from '../api/queries'
import { Button } from './Button'
import { Papers } from './Papers'

/** Searches the knowledge base and shows each answer with the research behind it. */
export function Ask({ language }: { language: string }) {
  const [draft, setDraft] = useState('')
  const [question, setQuestion] = useState('')
  const search = useSearch(question, language)

  return (
    <section className="sheet space-y-6">
      <h2 className="text-2xl">Ask about grammar or how to learn</h2>
      <form
        className="flex max-w-prose gap-3"
        onSubmit={(event) => {
          event.preventDefault()
          setQuestion(draft.trim())
        }}
      >
        <input
          className="field min-w-0 flex-1"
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
      <ol className="max-w-prose space-y-6">
        {search.data?.map((passage) => (
          <li key={passage.key} className="space-y-2">
            <h3 className="text-lg">{passage.title}</h3>
            <p className="line-clamp-6 whitespace-pre-line">{passage.text}</p>
            <Papers sources={passage.sources} />
          </li>
        ))}
      </ol>
    </section>
  )
}
