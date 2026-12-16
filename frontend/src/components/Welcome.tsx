import { useState } from 'react'

import { useCreateLearner, type Language } from '../api/queries'
import { Button } from './Button'

export function Welcome({ languages }: { languages: Language[] }) {
  const [name, setName] = useState('')
  const [chosen, setChosen] = useState<string[]>([])
  const create = useCreateLearner()

  function toggle(code: string) {
    setChosen((codes) =>
      codes.includes(code) ? codes.filter((other) => other !== code) : [...codes, code],
    )
  }

  return (
    <form
      className="sheet space-y-8"
      onSubmit={(event) => {
        event.preventDefault()
        create.mutate({ name: name.trim(), languages: chosen })
      }}
    >
      <div className="space-y-2">
        <h2 className="text-3xl">Practice built on research</h2>
        <p className="max-w-prose">
          Five kinds of exercise, each based on methods with evidence behind them. You’ll always see
          why an exercise works and how it was made.
        </p>
      </div>

      <label className="block space-y-1">
        <span className="font-bold">What should we call you?</span>
        <input
          className="field block w-full max-w-sm"
          value={name}
          onChange={(event) => setName(event.target.value)}
          maxLength={100}
          autoComplete="given-name"
        />
      </label>

      <fieldset className="space-y-2">
        <legend className="font-bold">What do you want to learn?</legend>
        <p className="text-soft">Pick one or more. You can add others later.</p>
        {languages.map((language) => (
          <label key={language.code} className="flex items-center gap-3 py-1">
            <input
              type="checkbox"
              className="size-5 accent-ink"
              checked={chosen.includes(language.code)}
              onChange={() => toggle(language.code)}
            />
            <span className={chosen.includes(language.code) ? 'highlighted' : ''}>
              {language.name}
            </span>
            <span lang={language.code} className="text-soft">
              {language.native_name}
            </span>
          </label>
        ))}
      </fieldset>

      {create.isError && <p role="alert">{create.error.message}</p>}
      <Button type="submit" disabled={!name.trim() || chosen.length === 0 || create.isPending}>
        Continue
      </Button>
    </form>
  )
}
