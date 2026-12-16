import { useState } from 'react'

import { useAnswer, type Verdict } from '../api/queries'
import { Button } from './Button'
import { Corrected } from './Corrected'
import type { AnswerProps } from './Exercise'

interface Version {
  text: string
  verdict: Verdict
}

/** One longer text, written twice. The marked first version stays in view for the second. */
export function Writing({ learnerId, exercise, onResult, onDone }: AnswerProps) {
  const [text, setText] = useState('')
  const [versions, setVersions] = useState<Version[]>([])
  const submit = useAnswer(learnerId, exercise.id)
  const left = submit.data?.attempts_left
  const unchecked = submit.data?.score === null
  const example = versions.at(-1)?.verdict.expected

  function check() {
    submit.mutate([text], {
      onSuccess: (result) => {
        onResult(result)
        // A text that couldn't be checked can simply be sent again.
        if (result.score === null) return
        setVersions((old) => [...old, { text, verdict: result.verdicts[0] }])
        setText('')
      },
    })
  }

  return (
    <div className="space-y-8">
      {versions.map((version, index) => (
        <section key={index} className="space-y-3" aria-label={VERSION_NAMES[index]}>
          <h3 className="text-xl">{VERSION_NAMES[index]}</h3>
          <Corrected
            text={version.text}
            fixes={version.verdict.fixes}
            language={exercise.language}
          />
          <p className="max-w-prose">{version.verdict.explanation}</p>
          <Explanations verdict={version.verdict} />
        </section>
      ))}

      {left === 0 ? (
        <section className="space-y-4">
          <p role="status" className="text-xl font-bold">
            {compare(versions.map((version) => version.verdict.fixes.length))}
          </p>
          {example && (
            <details>
              <summary className="font-bold">See an example text</summary>
              <p lang={exercise.language} className="max-w-prose pt-2">
                {example}
              </p>
            </details>
          )}
          <Button onClick={onDone}>Choose the next exercise</Button>
        </section>
      ) : (
        <form
          className="space-y-4"
          onSubmit={(event) => {
            event.preventDefault()
            check()
          }}
        >
          <label className="block space-y-2">
            <span className="font-bold">
              {versions.length === 0
                ? exercise.tasks[0].prompt
                : 'Now write it again, without copying. Use what you just learned.'}
            </span>
            <textarea
              className="field block min-h-44 w-full max-w-prose"
              lang={exercise.language}
              value={text}
              onChange={(event) => setText(event.target.value)}
              maxLength={5000}
              spellCheck={false}
            />
          </label>
          {unchecked && <p role="alert">{submit.data?.verdicts[0].explanation}</p>}
          {submit.isError && <p role="alert">{submit.error.message}</p>}
          {submit.isPending && <p role="status">Reading your text…</p>}
          <div className="flex flex-wrap gap-4">
            <Button type="submit" disabled={!text.trim() || submit.isPending}>
              {versions.length === 0 ? 'Get feedback' : 'Get feedback on version 2'}
            </Button>
            {versions.length > 0 && (
              <Button look="quiet" onClick={onDone}>
                Stop here
              </Button>
            )}
          </div>
        </form>
      )}
    </div>
  )
}

const VERSION_NAMES = ['Your first version', 'Your second version']

function compare([first, second]: number[]) {
  const count = (n: number) => (n === 0 ? 'no mistakes' : n === 1 ? '1 mistake' : `${n} mistakes`)
  if (second < first) return `You went from ${count(first)} to ${count(second)}.`
  if (second === 0) return 'No mistakes in either version.'
  return `Your second version has ${count(second)}, and the first had ${count(first)}.`
}

/** Why each correction was made. */
export function Explanations({ verdict }: { verdict: Verdict }) {
  if (verdict.fixes.length === 0) return null
  return (
    <ul className="max-w-prose list-disc space-y-1 pl-5">
      {verdict.fixes.map((fix, index) => (
        <li key={index}>
          <span className="font-bold">{fix.correction}</span>: {fix.explanation}
        </li>
      ))}
    </ul>
  )
}
