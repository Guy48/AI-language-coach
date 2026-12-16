import {
  useAnswer,
  type Exercise as ExerciseData,
  type ExerciseType,
  type Step,
} from '../api/queries'
import { Papers } from './Papers'
import { Questions } from './Questions'
import { Steps } from './Steps'

/** One exercise: the introduction, the questions, and what's behind it. */
export function Exercise({
  learnerId,
  exercise,
  type,
  steps,
  onDone,
}: {
  learnerId: number
  exercise: ExerciseData
  type: ExerciseType
  steps: Step[]
  onDone: () => void
}) {
  const answer = useAnswer(learnerId, exercise.id)

  return (
    <article className="sheet space-y-8">
      <header className="space-y-4">
        <h2 className="text-3xl">{type.name}</h2>
        {exercise.reason && <p className="max-w-prose">{exercise.reason}</p>}
        <p className="max-w-prose text-lg whitespace-pre-line">{exercise.intro}</p>
      </header>

      <Questions
        exercise={exercise}
        verdicts={answer.data?.verdicts}
        checking={answer.isPending}
        problem={answer.error?.message}
        onSubmit={answer.mutate}
        onDone={onDone}
      />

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
          <Steps steps={answer.data?.steps ?? steps} />
        </details>
      </div>
    </article>
  )
}
