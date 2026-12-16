import { useState, type ComponentProps } from 'react'

import { useAnswer, type Verdict } from '../api/queries'
import { Button } from './Button'
import { Corrected } from './Corrected'
import type { AnswerProps } from './Exercise'

const GAP = '____'

/** Several short answers, marked in the margin once they're checked. */
export function Questions({ learnerId, exercise, onResult, onDone }: AnswerProps) {
  const [answers, setAnswers] = useState(() => exercise.tasks.map(() => ''))
  const submit = useAnswer(learnerId, exercise.id)
  const verdicts = submit.data?.verdicts
  const right = verdicts?.filter((verdict) => verdict.correct).length

  return (
    <form
      className="space-y-8"
      onSubmit={(event) => {
        event.preventDefault()
        submit.mutate(answers, { onSuccess: onResult })
      }}
    >
      <ol className="space-y-7">
        {exercise.tasks.map((task, index) => {
          const verdict = verdicts?.[index]
          const input = {
            lang: exercise.language,
            value: answers[index],
            onChange: (event) =>
              setAnswers(answers.map((old, i) => (i === index ? event.target.value : old))),
            maxLength: 1000,
            autoComplete: 'off',
            autoCapitalize: 'off',
            spellCheck: false,
          } satisfies ComponentProps<'input'>
          return (
            <li key={index}>
              <div className="in-margin">
                {verdict ? <Mark correct={verdict.correct} /> : <span>{index + 1}</span>}
              </div>
              {task.prompt.includes(GAP) ? (
                <GapSentence
                  prompt={task.prompt}
                  input={input}
                  answer={answers[index]}
                  verdict={verdict}
                />
              ) : (
                <label className="block space-y-2">
                  <span className="font-bold">{task.prompt}</span>
                  {verdict ? (
                    <span className="block">
                      <Answered
                        answer={answers[index]}
                        verdict={verdict}
                        language={exercise.language}
                      />
                    </span>
                  ) : (
                    <input {...input} className="field block w-full max-w-prose" />
                  )}
                </label>
              )}
              {task.hint && <p className="whitespace-pre-line text-soft">{task.hint}</p>}
              {verdict?.explanation && <p className="max-w-prose">{verdict.explanation}</p>}
            </li>
          )
        })}
      </ol>

      {submit.isPending && <p role="status">Checking your answers…</p>}
      {submit.isError && <p role="alert">{submit.error.message}</p>}
      {verdicts ? (
        <div className="flex flex-wrap items-center gap-6">
          <p role="status" className="text-xl font-bold">
            You got {right} of {verdicts.length} right.
          </p>
          <Button onClick={onDone}>Choose the next exercise</Button>
        </div>
      ) : (
        <Button type="submit" disabled={submit.isPending}>
          Check answers
        </Button>
      )}
    </form>
  )
}

/** A sentence with the gap filled in where it stands. */
function GapSentence({
  prompt,
  input,
  answer,
  verdict,
}: {
  prompt: string
  input: ComponentProps<'input'>
  answer: string
  verdict: Verdict | undefined
}) {
  const [before, after] = prompt.split(GAP)
  return (
    <p className="text-xl leading-loose" lang={input.lang}>
      {before}
      {verdict ? (
        <Answered answer={answer} verdict={verdict} language={input.lang ?? ''} />
      ) : (
        <input
          {...input}
          aria-label={`Missing word in: ${before}… ${after}`}
          className="gap"
          size={12}
        />
      )}
      {after}
    </p>
  )
}

/** The learner's answer, with the right one written above it if it needs correcting. */
function Answered({
  answer,
  verdict,
  language,
}: {
  answer: string
  verdict: Verdict
  language: string
}) {
  const { correct, expected } = verdict
  if (correct === null) {
    return (
      <span className="block">
        <span lang={language}>{answer}</span>
        <span className="block text-soft">
          Example answer: <span lang={language}>{expected}</span>
        </span>
      </span>
    )
  }
  if (correct) {
    return (
      <span lang={language} className="font-bold text-tick">
        {expected || answer}
      </span>
    )
  }
  if (!answer.trim()) {
    return (
      <span lang={language} className="font-bold text-pencil">
        {expected}
      </span>
    )
  }
  const fix = { learner_text: answer, correction: expected }
  return <Corrected text={answer} fixes={[fix]} language={language} />
}

const MARKS = {
  right: { sign: '✓', label: 'Correct', color: 'text-tick' },
  wrong: { sign: '✗', label: 'Not quite', color: 'text-pencil' },
  unsure: { sign: '?', label: 'Not checked', color: 'text-soft' },
}

/** The teacher's mark beside an answer. */
export function Mark({ correct }: { correct: boolean | null }) {
  const mark = MARKS[correct === null ? 'unsure' : correct ? 'right' : 'wrong']
  return (
    <span className={`text-2xl leading-none font-bold ${mark.color}`}>
      <span aria-hidden>{mark.sign}</span>
      <span className="sr-only">{mark.label}</span>
    </span>
  )
}
