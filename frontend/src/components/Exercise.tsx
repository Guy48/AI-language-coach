import {
  useAnswer,
  type Exercise as ExerciseData,
  type ExerciseType,
  type Step,
} from '../api/queries'
import { ExitLink } from './ExitLink'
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
  const isReadyMade = steps.some((step) => step.action === 'backup' && step.agent === 'code')

  return (
    <article data-exercise={type.key} className="space-y-6">
      <ExitLink />
      <header className="space-y-4 rounded-3xl bg-tint p-6 sm:p-8">
        <h2 className="text-3xl text-accent">{type.name}</h2>
        {exercise.reason && <p>{exercise.reason}</p>}
        {isReadyMade && (
          <p className="text-sm">
            The AI model couldn’t write this one, so it uses ready-made examples. “How this was
            made” says why.
          </p>
        )}
        <p className="text-lg font-medium whitespace-pre-line">{exercise.intro}</p>
      </header>

      <Questions
        exercise={exercise}
        verdicts={answer.data?.verdicts}
        checking={answer.isPending}
        problem={answer.error?.message}
        onSubmit={answer.mutate}
        onDone={onDone}
      />

      <div className="space-y-4 px-2">
        <details>
          <summary className="font-semibold">Why this works</summary>
          <div className="space-y-5 pt-4">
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
          <summary className="font-semibold">How this was made</summary>
          <Steps steps={answer.data?.steps ?? steps} />
        </details>
      </div>
    </article>
  )
}
