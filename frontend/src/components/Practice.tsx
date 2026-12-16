import { useState } from 'react'

import {
  useExerciseTypes,
  useProgress,
  useRun,
  useStartRun,
  type ExerciseType,
  type Language,
  type Learner,
  type Run,
} from '../api/queries'
import { Button } from './Button'
import { Exercise } from './Exercise'
import { StartingTest } from './StartingTest'
import { Steps } from './Steps'

/** Pick an exercise, watch it being made, then do it. */
export function Practice({ learner, language }: { learner: Learner; language: Language }) {
  const [testing, setTesting] = useState(false)
  const types = useExerciseTypes()
  const progress = useProgress(learner.id, language.code)
  const start = useStartRun(learner.id)
  const run = useRun(learner.id, start.data?.id)

  const type = types.data?.find((item) => item.key === start.variables?.type)
  const current = run.data ?? start.data

  if (testing) {
    return (
      <StartingTest
        learnerId={learner.id}
        language={language}
        onDone={() => setTesting(false)}
      />
    )
  }
  if (start.isPending || current?.state === 'running') {
    return <Making steps={current?.steps ?? []} />
  }
  if (current?.state === 'done' && current.exercise && type) {
    return (
      <Exercise
        key={current.exercise.id}
        learnerId={learner.id}
        exercise={current.exercise}
        type={type}
        steps={current.steps}
        onDone={start.reset}
      />
    )
  }

  const problem = start.error?.message ?? run.error?.message ?? current?.error
  const suggestion = progress.data?.suggestion
  const suggested = types.data?.find((item) => item.key === suggestion?.type)
  const begin = (key: string) => start.mutate({ language: language.code, type: key })

  return (
    <section aria-label="Practise" className="sheet space-y-10">
      {problem && <p role="alert">{problem}</p>}
      {types.isError && <p role="alert">{types.error.message}</p>}
      {progress.isError && <p role="alert">{progress.error.message}</p>}

      {progress.data?.level === null && (
        <div className="space-y-3">
          <h2 className="text-2xl">Find your level in {language.name}</h2>
          <p className="max-w-prose">
            A test of about 5 minutes, so you don’t start with words you already know. You can skip
            it and begin at A1.
          </p>
          <Button onClick={() => setTesting(true)}>Take the test</Button>
        </div>
      )}

      {suggested && suggestion && (
        <div className="space-y-3">
          <h2 className="text-3xl">
            <span className="highlighted">{suggested.name}</span>
          </h2>
          <p className="max-w-prose">
            {suggestion.reason} {suggested.summary}
          </p>
          <Button onClick={() => begin(suggested.key)}>Start {suggested.name.toLowerCase()}</Button>
        </div>
      )}

      <div className="space-y-2">
        <h2 className="text-xl">{suggested ? 'Or choose another' : 'Choose an exercise'}</h2>
        <p className="text-soft">AI agents make most of these for you, which takes a moment.</p>
        <ul className="divide-y divide-rule">
          {types.data
            ?.filter((item) => item.key !== suggested?.key)
            .map((item) => <Choice key={item.key} type={item} onStart={() => begin(item.key)} />)}
        </ul>
      </div>
    </section>
  )
}

function Choice({ type, onStart }: { type: ExerciseType; onStart: () => void }) {
  return (
    <li className="flex flex-wrap items-center gap-x-6 gap-y-2 py-4">
      <div className="min-w-0 flex-1 basis-72">
        <h3 className="text-lg">{type.name}</h3>
        <p>{type.summary}</p>
        {!type.uses_agents && <p className="text-soft">Ready at once, without AI.</p>}
      </div>
      <Button look="quiet" onClick={onStart}>
        Start<span className="sr-only"> {type.name.toLowerCase()}</span>
      </Button>
    </li>
  )
}

function Making({ steps }: { steps: Run['steps'] }) {
  return (
    <section aria-label="Practise" className="sheet space-y-4">
      <h2 className="text-2xl">Making your exercise</h2>
      <p role="status">This takes a few seconds, or a few minutes with a local model.</p>
      <Steps steps={steps} />
    </section>
  )
}
