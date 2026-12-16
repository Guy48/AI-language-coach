import { useState } from 'react'

import {
  useScoreTest,
  useStartingTest,
  type Language,
  type StartingTest as TestData,
} from '../api/queries'
import { Button } from './Button'

interface Props {
  learnerId: number
  language: Language
  onDone: () => void
}

/** A short test to find the learner's level: words first, then grammar. */
export function StartingTest(props: Props) {
  const { learnerId, language, onDone } = props
  const test = useStartingTest(learnerId, language.code)
  return (
    <section aria-label="Starting test" className="sheet space-y-8">
      {test.isPending && <p role="status">Preparing your test…</p>}
      {test.isError && (
        <>
          <p role="alert">{test.error.message}</p>
          <Button onClick={onDone}>Go back</Button>
        </>
      )}
      {test.data && <Parts {...props} test={test.data} />}
    </section>
  )
}

function Parts({ learnerId, language, onDone, test }: Props & { test: TestData }) {
  const [part, setPart] = useState<'words' | 'grammar'>('words')
  const [known, setKnown] = useState<ReadonlySet<string>>(new Set())
  const [choices, setChoices] = useState<Record<string, string | null>>({})
  const score = useScoreTest(learnerId, language.code)

  if (score.data) {
    const { level, lowest, highest } = score.data
    return (
      <div className="space-y-4">
        <h2 className="text-3xl">
          You’re around <span className="highlighted">{level}</span>
        </h2>
        <p className="max-w-prose">
          {lowest === highest
            ? 'Your words and your grammar point to the same level.'
            : `Your words and your grammar differ, somewhere between ${lowest} and ${highest}.`}{' '}
          This is an estimate from a short test, not an official result. Your practice will start
          from here.
        </p>
        <Button onClick={onDone}>Start practising</Button>
      </div>
    )
  }

  if (part === 'words') {
    return (
      <form
        className="space-y-6"
        onSubmit={(event) => {
          event.preventDefault()
          setPart('grammar')
        }}
      >
        <div className="space-y-2">
          <h2 className="text-2xl">Which of these words do you know?</h2>
          <p className="max-w-prose">
            Tick a word only if you know what it means. Some of them don’t exist, so don’t guess.
          </p>
        </div>
        <ul className="grid grid-cols-2 gap-x-6 gap-y-1 sm:grid-cols-4">
          {test.words.map((word) => (
            <li key={word}>
              <label className="flex items-center gap-3 py-1">
                <input
                  type="checkbox"
                  className="size-5 accent-ink"
                  checked={known.has(word)}
                  onChange={() => {
                    const changed = new Set(known)
                    if (!changed.delete(word)) changed.add(word)
                    setKnown(changed)
                  }}
                />
                <span lang={language.code} className={known.has(word) ? 'highlighted' : ''}>
                  {word}
                </span>
              </label>
            </li>
          ))}
        </ul>
        <div className="flex flex-wrap gap-4">
          <Button type="submit">Go on to grammar</Button>
          <Button look="quiet" onClick={onDone}>
            Stop the test
          </Button>
        </div>
      </form>
    )
  }

  const answered = Object.keys(choices).length
  return (
    <form
      className="space-y-8"
      onSubmit={(event) => {
        event.preventDefault()
        score.mutate({
          words: Object.fromEntries(test.words.map((word) => [word, known.has(word)])),
          choices,
        })
      }}
    >
      <h2 className="text-2xl">Which one is right?</h2>
      <ol className="space-y-6">
        {test.questions.map((question, index) => (
          <li key={question.key}>
            <span className="in-margin">{index + 1}</span>
            <fieldset className="flex flex-wrap gap-x-8 gap-y-1">
              <legend className={question.meaning ? '' : 'sr-only'}>
                {question.meaning ? `To say “${question.meaning}”` : `Question ${index + 1}`}
              </legend>
              {[...question.options, null].map((option) => (
                <label key={option ?? 'unsure'} className="flex items-center gap-2">
                  <input
                    type="radio"
                    name={question.key}
                    className="size-5 accent-ink"
                    checked={question.key in choices && choices[question.key] === option}
                    onChange={() => setChoices({ ...choices, [question.key]: option })}
                  />
                  {option === null ? (
                    <span className="text-soft">Not sure</span>
                  ) : (
                    <span lang={language.code}>{option}</span>
                  )}
                </label>
              ))}
            </fieldset>
          </li>
        ))}
      </ol>
      {score.isError && <p role="alert">{score.error.message}</p>}
      <div className="flex flex-wrap items-center gap-4">
        <Button type="submit" disabled={answered < test.questions.length || score.isPending}>
          See my level
        </Button>
        <span className="text-soft">
          {answered} of {test.questions.length} answered
        </span>
      </div>
    </form>
  )
}
