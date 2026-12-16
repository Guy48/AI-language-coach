import { useState } from 'react'

import { useAnswer, type Exercise, type ExerciseType, type Step, type Verdict } from '../api/queries'
import { Button } from './Button'
import { Steps } from './Steps'

interface Props {
  learnerId: number
  exercise: Exercise
  type: ExerciseType
  /** How the exercise was made. */
  steps: Step[]
  onDone: () => void
}

/** One exercise: the introduction, the tasks, then the feedback. */
export function ExerciseView({ learnerId, exercise, type, steps, onDone }: Props) {
  const [answers, setAnswers] = useState(() => exercise.tasks.map(() => ''))
  const submit = useAnswer(learnerId, exercise.id)
  const verdicts = submit.data?.verdicts

  return (
    <div className="space-y-6">
      <div className="space-y-3">
        <h2 className="text-xl font-semibold">{type.name}</h2>
        {exercise.reason && <p>{exercise.reason}</p>}
        <p className="rounded bg-neutral-500/15 p-4 whitespace-pre-line">{exercise.intro}</p>
      </div>

      <form
        className="space-y-6"
        onSubmit={(event) => {
          event.preventDefault()
          submit.mutate(answers)
        }}
      >
        <ol className="space-y-5">
          {exercise.tasks.map((task, index) => (
            <li key={index} className="space-y-1">
              <label className="block space-y-1">
                <span className="font-medium">{task.prompt}</span>
                {task.hint && (
                  <span className="block text-sm whitespace-pre-line opacity-75">{task.hint}</span>
                )}
                <input
                  className="block w-full rounded border border-neutral-500 px-3 py-2"
                  lang={exercise.language}
                  value={answers[index]}
                  onChange={(event) =>
                    setAnswers(answers.map((old, i) => (i === index ? event.target.value : old)))
                  }
                  readOnly={verdicts !== undefined}
                  maxLength={1000}
                  autoComplete="off"
                  autoCapitalize="off"
                  spellCheck={false}
                />
              </label>
              {verdicts && <Feedback verdict={verdicts[index]} language={exercise.language} />}
            </li>
          ))}
        </ol>

        {submit.isPending && <p role="status">Checking your answers…</p>}
        {submit.isError && <p role="alert">{submit.error.message}</p>}
        {verdicts ? (
          <Score verdicts={verdicts} />
        ) : (
          <Button type="submit" disabled={submit.isPending}>
            Check answers
          </Button>
        )}
      </form>

      {verdicts && <Button onClick={onDone}>Practise again</Button>}

      <details className="space-y-3">
        <summary className="cursor-pointer font-medium">Why this works</summary>
        {exercise.tip && (
          <p>
            {exercise.tip}{' '}
            {exercise.sources.map((source) => (
              <a
                key={source.id}
                className="mr-2 underline"
                href={source.url}
                target="_blank"
                rel="noreferrer"
              >
                {source.authors} ({source.year})
              </a>
            ))}
          </p>
        )}
        {type.techniques.map((technique) => (
          <div key={technique.key} className="space-y-1 text-sm">
            <h3 className="font-medium">{technique.name}</h3>
            <p>{technique.why}</p>
            <p className="opacity-75">
              {technique.sources.map((source) => (
                <a
                  key={source.id}
                  className="mr-3 underline"
                  href={source.url}
                  target="_blank"
                  rel="noreferrer"
                >
                  {source.authors} ({source.year})
                </a>
              ))}
            </p>
          </div>
        ))}
      </details>

      <details className="space-y-3">
        <summary className="cursor-pointer font-medium">How this was made</summary>
        <Steps steps={submit.data?.steps ?? steps} />
      </details>
    </div>
  )
}

function Feedback({ verdict, language }: { verdict: Verdict; language: string }) {
  const { correct, expected, explanation } = verdict
  return (
    <p className="text-sm">
      <span className="font-semibold">
        {correct === null ? '? Not checked.' : correct ? '✓ Correct.' : '✗ Not quite.'}
      </span>{' '}
      {!correct && (
        <>
          {correct === null ? 'Example answer: ' : 'Answer: '}
          <span lang={language} className="font-medium">
            {expected}
          </span>
          .{' '}
        </>
      )}
      {explanation}
    </p>
  )
}

function Score({ verdicts }: { verdicts: Verdict[] }) {
  const right = verdicts.filter((verdict) => verdict.correct).length
  return (
    <p role="status" className="text-lg font-semibold">
      You got {right} of {verdicts.length} right.
    </p>
  )
}
