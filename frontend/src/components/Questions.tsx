import { useState } from 'react'

import type { Exercise, Verdict } from '../api/queries'
import { Button } from './Button'

const GAP = '____'

/** Short answers, marked in the margin once they're checked. */
export function Questions({
  exercise,
  verdicts,
  checking,
  problem,
  onSubmit,
  onDone,
}: {
  exercise: Exercise
  verdicts: Verdict[] | undefined
  checking: boolean
  problem: string | undefined
  onSubmit: (answers: string[]) => void
  onDone: () => void
}) {
  const [answers, setAnswers] = useState(() => exercise.tasks.map(() => ''))
  const right = verdicts?.filter((verdict) => verdict.correct).length

  return (
    <form
      className="space-y-8"
      onSubmit={(event) => {
        event.preventDefault()
        onSubmit(answers)
      }}
    >
      <ol className="space-y-7">
        {exercise.tasks.map((task, index) => {
          const verdict = verdicts?.[index]
          // Word reviews have a gap in the sentence. The others have the answer below.
          const [before, after] = task.prompt.split(GAP)
          const answer = verdict ? (
            <Corrected answer={answers[index]} verdict={verdict} />
          ) : (
            <input
              aria-label={task.prompt}
              className={after === undefined ? 'field block w-full max-w-prose' : 'gap'}
              value={answers[index]}
              onChange={(event) => setAnswers(answers.with(index, event.target.value))}
              maxLength={1000}
              autoComplete="off"
              spellCheck={false}
            />
          )
          return (
            <li key={index}>
              <div className="in-margin">
                {verdict ? <Mark correct={verdict.correct} /> : index + 1}
              </div>
              {after === undefined ? (
                <div className="space-y-2">
                  <p className="font-bold">{task.prompt}</p>
                  {answer}
                </div>
              ) : (
                <p className="text-xl leading-loose">
                  {before}
                  {answer}
                  {after}
                </p>
              )}
              {task.hint && <p className="whitespace-pre-line text-soft">{task.hint}</p>}
              {verdict?.explanation && <p className="max-w-prose">{verdict.explanation}</p>}
            </li>
          )
        })}
      </ol>

      {checking && <p role="status">Checking your answers…</p>}
      {problem && <p role="alert">{problem}</p>}
      {verdicts ? (
        <div className="flex flex-wrap items-center gap-6">
          <p role="status" className="text-xl font-bold">
            You got {right} of {verdicts.length} right.
          </p>
          <Button onClick={onDone}>Choose the next exercise</Button>
        </div>
      ) : (
        <Button type="submit" disabled={checking}>
          Check answers
        </Button>
      )}
    </form>
  )
}

/** The learner's answer. If it needs correcting, the right one is written above it. */
function Corrected({ answer, verdict }: { answer: string; verdict: Verdict }) {
  const { correct, expected } = verdict
  if (correct) return <span className="font-bold text-tick">{expected}</span>
  if (correct === null) return <span>{`${answer} (example answer: ${expected})`}</span>
  if (!answer.trim()) return <span className="font-bold text-pencil">{expected}</span>
  return (
    <ruby className="corrected">
      <del>{answer}</del>
      <rt>{expected}</rt>
    </ruby>
  )
}

const MARKS = {
  right: { sign: '✓', label: 'Correct', color: 'text-tick' },
  wrong: { sign: '✗', label: 'Not quite', color: 'text-pencil' },
  unsure: { sign: '?', label: 'Not checked', color: 'text-soft' },
}

function Mark({ correct }: { correct: boolean | null }) {
  const mark = MARKS[correct === null ? 'unsure' : correct ? 'right' : 'wrong']
  return (
    <span className={`text-2xl leading-none font-bold ${mark.color}`}>
      <span aria-hidden>{mark.sign}</span>
      <span className="sr-only">{mark.label}</span>
    </span>
  )
}
