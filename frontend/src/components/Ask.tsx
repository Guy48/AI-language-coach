import { useState } from 'react'

import { useSearch, type Passage } from '../api/queries'
import { Button } from './Button'
import { Papers } from './Papers'

/** Searches the knowledge base and shows each answer with the research behind it. */
export function Ask({ languages }: { languages: string[] }) {
  const [draft, setDraft] = useState('')
  const [question, setQuestion] = useState('')
  const search = useSearch(question, languages)

  return (
    <section aria-label="Ask" className="sheet space-y-6">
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
      {search.data?.length === 0 && <p>Nothing matches that question. Try other words.</p>}
      <ol className="max-w-prose space-y-6">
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
      <h3 className="text-lg">{title}</h3>
      <p className="line-clamp-6 whitespace-pre-line">{text}</p>
      <Papers sources={sources} />
    </li>
  )
}
