import { useExerciseTypes, useRun, useStartExercise } from '../api/queries'
import { Button } from './Button'
import { Exercise } from './Exercise'
import { Steps } from './Steps'

/** Pick an exercise, watch it being made, then do it. */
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
    return (
      <section className="sheet space-y-4">
        <h2 className="text-2xl">Making your exercise</h2>
        <p role="status">This takes a few seconds, or a few minutes with a local model.</p>
        <Steps steps={run.data?.steps ?? []} />
      </section>
    )
  }
  return (
    <section className="sheet space-y-6">
      <h2 className="text-2xl">Choose an exercise</h2>
      {problem && <p role="alert">{problem}</p>}
      <ul className="divide-y divide-rule">
        {types.data?.map((item) => (
          <li key={item.key} className="flex flex-wrap items-center gap-4 py-4">
            <div className="flex-1 basis-72">
              <h3 className="text-lg">{item.name}</h3>
              <p>{item.summary}</p>
              <p className="text-soft">
                {item.uses_agents ? 'Made for you by the agents.' : 'Ready at once, without AI.'}
              </p>
            </div>
            <Button onClick={() => start.mutate({ language, type: item.key })}>
              Start<span className="sr-only"> {item.name.toLowerCase()}</span>
            </Button>
          </li>
        ))}
      </ul>
    </section>
  )
}
