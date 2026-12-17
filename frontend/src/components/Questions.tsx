import { useState, type KeyboardEvent } from 'react'

import type { Exercise, Verdict } from '../api/queries'

const GAP = '____'

/** Enter goes to the next answer. On its own it would send the form, with the rest still empty. */
function goToNext(event: KeyboardEvent<HTMLInputElement>) {
  if (event.key !== 'Enter') return
  event.preventDefault()
  const fields = [...event.currentTarget.form!.elements] as HTMLElement[]
  fields[fields.indexOf(event.currentTarget) + 1]?.focus()
}

/** Short answers, each marked once they're checked. */
export function Questions({
  exercise,
  verdicts,
  checking,
  problem,
  onSubmit,
  onNext,
  onLeave,
}: {
  exercise: Exercise
  verdicts: Verdict[] | undefined
  checking: boolean
  problem: string | undefined
  onSubmit: (answers: string[]) => void
  onNext: () => void
  onLeave: () => void
}) {
  const [answers, setAnswers] = useState(() => exercise.tasks.map(() => ''))
  const empty = answers.filter((answer) => !answer.trim()).length

  return (
    <form
      className="panel space-y-8"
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
              className={after === undefined ? 'field block w-full' : 'gap'}
              value={answers[index]}
              onChange={(event) => setAnswers(answers.with(index, event.target.value))}
              onKeyDown={goToNext}
              maxLength={1000}
              autoComplete="off"
              spellCheck={false}
            />
          )
          return (
            <li key={index} className="grid grid-cols-[2rem_1fr] gap-2">
              <div className="font-bold text-soft">
                {verdict ? <Mark correct={verdict.correct} /> : index + 1}
              </div>
              <div className="space-y-2">
                {after === undefined ? (
                  <>
                    <p className="font-semibold">{task.prompt}</p>
                    <div className={verdict && 'pt-2'}>{answer}</div>
                  </>
                ) : (
                  <p className="text-xl">
                    {before}
                    {answer}
                    {after}
                  </p>
                )}
                {task.hint && <p className="whitespace-pre-line text-soft">{task.hint}</p>}
                {verdict?.explanation && <p>{verdict.explanation}</p>}
              </div>
            </li>
          )
        })}
      </ol>

      {checking && <p role="status">Checking your answers…</p>}
      {problem && <p role="alert">{problem}</p>}
      {verdicts ? (
        <div className="flex flex-wrap items-center gap-x-6 gap-y-4">
          <p role="status" className="mr-auto text-xl font-bold">
            {describeResult(verdicts)}
          </p>
          <button type="button" className="link font-semibold" onClick={onLeave}>
            Choose another exercise
          </button>
          <button type="button" className="button" onClick={onNext}>
            Next exercise
          </button>
        </div>
      ) : (
        <div className="flex flex-wrap items-center gap-x-6 gap-y-3">
          <button
            type="submit"
            className="button"
            disabled={checking || empty === answers.length}
          >
            Check answers
          </button>
          {empty > 0 && <p className="text-soft">Empty answers count as wrong.</p>}
        </div>
      )}
    </form>
  )
}

function describeResult(verdicts: Verdict[]) {
  const judged = verdicts.filter((verdict) => verdict.correct !== null)
  const right = judged.filter((verdict) => verdict.correct).length
  const unsure = verdicts.length - judged.length
  if (judged.length === 0) return 'These answers couldn’t be checked. Compare them yourself.'
  const result = `You got ${right} of ${judged.length} right.`
  return unsure > 0 ? `${result} ${unsure} couldn’t be checked.` : result
}

/** The learner's answer. If it needs correcting, the right one is written above it. */
function Corrected({ answer, verdict }: { answer: string; verdict: Verdict }) {
  const { correct, expected } = verdict
  if (correct) return <span className="font-bold text-good">{expected}</span>
  if (correct === null) return <span>{`${answer} (example answer: ${expected})`}</span>
  if (!answer.trim()) return <span className="font-bold text-bad">{expected}</span>
  return (
    <ruby className="corrected">
      <del>{answer}</del>
      <rt>{expected}</rt>
    </ruby>
  )
}

const MARKS = {
  right: { sign: '✓', label: 'Correct', color: 'text-good' },
  wrong: { sign: '✗', label: 'Not quite', color: 'text-bad' },
  unsure: { sign: '?', label: 'Not checked', color: 'text-soft' },
}

function Mark({ correct }: { correct: boolean | null }) {
  const mark = MARKS[correct === null ? 'unsure' : correct ? 'right' : 'wrong']
  return (
    <span className={`text-xl ${mark.color}`}>
      <span aria-hidden>{mark.sign}</span>
      <span className="sr-only">{mark.label}</span>
    </span>
  )
}
