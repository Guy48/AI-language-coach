import { useExerciseTypes, useMakeExercise, type ExerciseType } from '../api/queries'
import { useSaved } from '../saved'
import { Exercise } from './Exercise'

/** Pick an exercise, wait while it is made, then do it. */
export function Practice({ learnerId, language }: { learnerId: number; language: string }) {
  const types = useExerciseTypes()
  const make = useMakeExercise(learnerId)
  const [words] = useSaved('words', '5')
  const type = types.data?.find((item) => item.key === make.variables?.type)

  function start(type: string) {
    make.mutate({ language, type, words: Number(words) as 5 | 10 | 15 })
  }

  // `make.reset` goes back to the choice.
  if (type && !make.isIdle) {
    return (
      <div className="space-y-6">
        <button type="button" className="font-semibold text-soft hover:text-ink" onClick={make.reset}>
          <span aria-hidden>←</span> Choose another exercise
        </button>
        {make.isPending && <Loading />}
        {make.isError && (
          <Failure reason={make.error.message} onRetry={() => start(type.key)} />
        )}
        {make.data && (
          <Exercise
            learnerId={learnerId}
            exercise={make.data}
            type={type}
            onNext={() => start(type.key)}
            onLeave={make.reset}
          />
        )}
      </div>
    )
  }
  return (
    <section className="space-y-6">
      <h2 className="text-3xl">What would you like to practise?</h2>
      {types.isError && <p role="alert">{types.error.message}</p>}
      <ul className="space-y-4">
        {types.data?.map((item) => (
          <Choice key={item.key} type={item} onStart={() => start(item.key)} />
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

function Loading() {
  return (
    <div className="panel space-y-5 py-14 text-center">
      <p className="text-xl font-semibold">Making your exercise</p>
      <div
        role="progressbar"
        aria-label="Making your exercise"
        className="mx-auto h-3 max-w-md overflow-hidden rounded-full bg-line"
      >
        <div className="loading h-full rounded-full bg-brand" />
      </div>
    </div>
  )
}

function Failure({ reason, onRetry }: { reason: string; onRetry: () => void }) {
  return (
    <div role="alert" className="panel space-y-5">
      <h2 className="text-2xl">This exercise couldn’t be made</h2>
      <p>{reason}</p>
      <button type="button" className="button" onClick={onRetry}>
        Try again
      </button>
    </div>
  )
}
