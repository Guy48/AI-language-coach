import { useState } from 'react'

import type { Exercise as ExerciseData, ExerciseType, Result, Step } from '../api/queries'
import { Conversation } from './Conversation'
import { Papers } from './Papers'
import { Questions } from './Questions'
import { Steps } from './Steps'
import { Writing } from './Writing'

export interface AnswerProps {
  learnerId: number
  exercise: ExerciseData
  onResult: (result: Result) => void
  /** Goes back to choosing an exercise. */
  onDone: () => void
}

const ANSWER_BY_STYLE = { questions: Questions, writing: Writing, conversation: Conversation }

/** One exercise: the introduction, a way to answer, and what's behind it. */
export function Exercise({
  type,
  steps,
  ...props
}: Omit<AnswerProps, 'onResult'> & { type: ExerciseType; steps: Step[] }) {
  const [result, setResult] = useState<Result>()
  const { exercise } = props
  const Answer = ANSWER_BY_STYLE[type.style]
  const isReading = type.key === 'reading'

  return (
    <article className="sheet space-y-8">
      <header className="space-y-4">
        <h2 className="text-3xl">{type.name}</h2>
        {exercise.reason && <p className="max-w-prose">{exercise.reason}</p>}
        <p
          lang={isReading ? exercise.language : undefined}
          className={`max-w-prose whitespace-pre-line ${isReading ? 'text-xl leading-relaxed' : 'text-lg'}`}
        >
          {exercise.intro}
        </p>
      </header>

      <Answer {...props} onResult={setResult} />

      <div className="space-y-4 border-t border-rule pt-6">
        <details>
          <summary className="font-bold">Why this works</summary>
          <div className="max-w-prose space-y-5 pt-4">
            {exercise.tip && (
              <div>
                <p>{exercise.tip}</p>
                <Papers sources={exercise.sources} />
              </div>
            )}
            {type.techniques.map((technique) => (
              <div key={technique.key}>
                <h3>{technique.name}</h3>
                <p>{technique.why}</p>
                <Papers sources={technique.sources} />
              </div>
            ))}
          </div>
        </details>
        <details>
          <summary className="font-bold">How this was made</summary>
          <div className="pt-4">
            <Steps steps={result?.steps ?? steps} />
          </div>
        </details>
      </div>
    </article>
  )
}
