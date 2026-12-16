import { useState } from 'react'

import { useCreateLearner, type Language, type Level } from '../api/queries'
import { LevelSelect } from './LevelSelect'

export function Welcome({ languages }: { languages: Language[] }) {
  const [name, setName] = useState('')
  const [chosen, setChosen] = useState<string[]>([])
  const [level, setLevel] = useState<Level>('A1')
  const create = useCreateLearner()

  function toggle(code: string) {
    setChosen(chosen.includes(code) ? chosen.filter((other) => other !== code) : [...chosen, code])
  }

  return (
    <form
      className="panel space-y-8"
      onSubmit={(event) => {
        event.preventDefault()
        create.mutate({ name: name.trim(), languages: chosen, level })
      }}
    >
      <div className="space-y-3">
        <h2 className="text-4xl">Practice built on research</h2>
        <p>
          AI agents make exercises for you, based on methods with evidence behind them. You’ll
          always see why an exercise works and how it was made.
        </p>
      </div>

      <label className="block space-y-1">
        <span className="font-semibold">What should we call you?</span>
        <input
          className="field block w-full max-w-sm"
          value={name}
          onChange={(event) => setName(event.target.value)}
          maxLength={100}
        />
      </label>

      <fieldset className="space-y-2">
        <legend className="font-semibold">What do you want to learn?</legend>
        {languages.map((language) => (
          <label key={language.code} className="flex items-center gap-3">
            <input
              type="checkbox"
              className="size-5 accent-brand"
              checked={chosen.includes(language.code)}
              onChange={() => toggle(language.code)}
            />
            {language.name}
            <span lang={language.code} className="text-soft">
              {language.native_name}
            </span>
          </label>
        ))}
      </fieldset>

      <LevelSelect value={level} onChange={setLevel} />

      {create.isError && <p role="alert">{create.error.message}</p>}
      <button
        type="submit"
        className="button"
        disabled={!name.trim() || chosen.length === 0 || create.isPending}
      >
        Continue
      </button>
    </form>
  )
}
