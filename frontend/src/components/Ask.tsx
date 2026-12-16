import { useState } from 'react'

import { useAsk } from '../api/queries'
import { Papers } from './Papers'

const EXAMPLES = [
  'How do I say how old I am?',
  'How do I say no?',
  'Does reading really help me learn words?',
]

/** Questions answered by a model, but only from the app's own notes and research. */
export function Ask({ learnerId, language }: { learnerId: number; language: string }) {
  const [question, setQuestion] = useState('')
  const ask = useAsk(learnerId, language)

  function send(text: string) {
    setQuestion(text)
    ask.mutate(text)
  }

  return (
    <section className="space-y-6">
      <div className="space-y-2">
        <h2 className="text-3xl">Ask about grammar or learning</h2>
        <p className="text-soft">
          The answer comes only from the app’s grammar notes and research papers, and shows which
          ones it used.
        </p>
      </div>
      <form
        className="flex gap-3"
        onSubmit={(event) => {
          event.preventDefault()
          send(question.trim())
        }}
      >
        <input
          className="field min-w-0 flex-1"
          aria-label="Your question"
          value={question}
          onChange={(event) => setQuestion(event.target.value)}
          maxLength={500}
        />
        <button type="submit" className="button" disabled={!question.trim() || ask.isPending}>
          Ask
        </button>
      </form>

      {ask.isIdle && (
        <div className="flex flex-wrap gap-2">
          {EXAMPLES.map((example) => (
            <button
              key={example}
              type="button"
              className="rounded-full bg-surface px-4 py-2 hover:text-brand"
              onClick={() => send(example)}
            >
              {example}
            </button>
          ))}
        </div>
      )}
      {ask.isPending && <p role="status">Looking it up…</p>}
      {ask.isError && <p role="alert">{ask.error.message}</p>}
      {ask.data && (
        <div className="panel space-y-5">
          <p className="text-lg">
            {ask.data.answer || 'No model could answer right now. These notes are the closest:'}
          </p>
          {ask.data.passages.length > 0 && (
            <div className="space-y-2">
              {ask.data.answer && <h3 className="text-soft">Based on</h3>}
              {ask.data.passages.map((passage) => (
                <details key={passage.key}>
                  <summary className="font-semibold">{passage.title}</summary>
                  <div className="space-y-2 py-2 pl-4">
                    <p className="whitespace-pre-line">{passage.text}</p>
                    <Papers sources={passage.sources} />
                  </div>
                </details>
              ))}
            </div>
          )}
        </div>
      )}
    </section>
  )
}
