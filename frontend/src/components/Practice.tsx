import { useState } from 'react'

import { useExerciseTypes, useRun, useStartRun, type Language } from '../api/queries'
import { Button } from './Button'
import { ExerciseView } from './ExerciseView'
import { Steps } from './Steps'

/** Pick an exercise, watch it being made, then do it. */
export function Practice({ learnerId, languages }: { learnerId: number; languages: Language[] }) {
  const [language, setLanguage] = useState(languages[0].code)
  const types = useExerciseTypes()
  const start = useStartRun(learnerId)
  const run = useRun(learnerId, start.data?.id)

  const type = types.data?.find((item) => item.key === start.variables?.type)
  const current = run.data ?? start.data

  if (start.isPending || current?.state === 'running') {
    return (
      <section aria-label="Practice" className="space-y-4">
        <h2 className="text-xl font-semibold">Making your exercise</h2>
        <p role="status">This takes a few seconds, or a few minutes with a local model.</p>
        <Steps steps={current?.steps ?? []} />
      </section>
    )
  }

  if (current?.state === 'done' && current.exercise && type) {
    return (
      <section aria-label="Practice">
        <ExerciseView
          key={current.exercise.id}
          learnerId={learnerId}
          exercise={current.exercise}
          type={type}
          steps={current.steps}
          onDone={start.reset}
        />
      </section>
    )
  }

  const problem = start.error?.message ?? run.error?.message ?? current?.error
  return (
    <section aria-label="Practice" className="space-y-4">
      <h2 className="text-xl font-semibold">Practise</h2>
      {languages.length > 1 && (
        <label className="flex items-center gap-2">
          Language
          <select
            className="rounded border border-neutral-500 px-2 py-1"
            value={language}
            onChange={(event) => setLanguage(event.target.value)}
          >
            {languages.map((item) => (
              <option key={item.code} value={item.code}>
                {item.name}
              </option>
            ))}
          </select>
        </label>
      )}
      {problem && <p role="alert">{problem}</p>}
      {types.isError && <p role="alert">{types.error.message}</p>}
      <ul className="grid gap-4 sm:grid-cols-2">
        {types.data?.map((item) => (
          <li key={item.key} className="space-y-3 rounded-lg border border-neutral-500 p-5">
            <h3 className="font-semibold">{item.name}</h3>
            <p>{item.summary}</p>
            <p className="text-sm opacity-75">
              {item.techniques.map((technique) => technique.name.split(' (')[0]).join(' · ')}
            </p>
            <Button onClick={() => start.mutate({ language, type: item.key })}>
              Start {item.name.toLowerCase()}
            </Button>
          </li>
        ))}
      </ul>
    </section>
  )
}
