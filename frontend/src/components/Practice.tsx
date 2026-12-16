import {
  useExerciseTypes,
  useRun,
  useStartExercise,
  type ExerciseType,
  type Step,
} from '../api/queries'
import { Exercise } from './Exercise'
import { ExitLink } from './ExitLink'

/** Pick an exercise, wait while it is made, then do it. */
export function Practice({ learnerId, language }: { learnerId: number; language: string }) {
  const types = useExerciseTypes()
  const start = useStartExercise(learnerId)
  const run = useRun(learnerId, start.isSuccess)
  const type = types.data?.find((item) => item.key === run.data?.exercise?.type)
  const problem =
    types.error?.message ?? start.error?.message ?? run.error?.message ?? run.data?.error

  if (start.isSuccess && run.data?.exercise && type) {
    return (
      <Exercise
        learnerId={learnerId}
        exercise={run.data.exercise}
        type={type}
        steps={run.data.steps}
        onDone={start.reset}
      />
    )
  }
  if (start.isPending || (start.isSuccess && !problem)) {
    return <Loading steps={run.data?.steps ?? []} />
  }
  return (
    <section className="space-y-6">
      <h2 className="text-3xl">What would you like to practise?</h2>
      {problem && <p role="alert">{problem}</p>}
      <ul className="space-y-4">
        {types.data?.map((item) => (
          <Choice
            key={item.key}
            type={item}
            onStart={() => start.mutate({ language, type: item.key })}
          />
        ))}
      </ul>
    </section>
  )
}

function Choice({ type, onStart }: { type: ExerciseType; onStart: () => void }) {
  return (
    <li
      data-exercise={type.key}
      className="flex flex-wrap items-center gap-x-8 gap-y-4 rounded-3xl bg-tint p-6 sm:p-8"
    >
      <div className="flex-1 basis-80 space-y-2">
        <h3 className="text-2xl text-accent">{type.name}</h3>
        <p>{type.summary}</p>
        <p className="text-sm">
          <strong>Why it works:</strong> {type.evidence}
          {type.source && (
            <>
              {' '}
              <a className="link" href={type.source.url} target="_blank" rel="noreferrer">
                {type.source.authors} ({type.source.year})
              </a>
            </>
          )}
        </p>
      </div>
      <button type="button" className="button" onClick={onStart}>
        Start<span className="sr-only"> {type.name.toLowerCase()}</span>
      </button>
    </li>
  )
}

/** The agents work in this order, which tells how far along the exercise is. */
const ORDER = ['learning', 'retrieval', 'generation', 'code']

function Loading({ steps }: { steps: Step[] }) {
  // The furthest step, because an agent sometimes has to write an exercise again.
  const furthest = Math.max(-1, ...steps.map((step) => ORDER.indexOf(step.agent)))
  const share = (furthest + 1.5) / (ORDER.length + 1)
  return (
    <section className="space-y-6">
      <ExitLink />
      <div className="panel space-y-5 py-14 text-center">
        <p className="text-xl font-semibold">Making your exercise</p>
        <div
          role="progressbar"
          aria-label="Making your exercise"
          aria-valuenow={Math.round(share * 100)}
          className="mx-auto h-3 max-w-md overflow-hidden rounded-full bg-line"
        >
          <div
            className="h-full rounded-full bg-brand transition-[width] duration-700 motion-reduce:transition-none"
            style={{ width: `${share * 100}%` }}
          />
        </div>
      </div>
    </section>
  )
}
