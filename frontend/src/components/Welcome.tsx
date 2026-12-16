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
      className="space-y-6"
      onSubmit={(event) => {
        event.preventDefault()
        create.mutate({ name: name.trim(), languages: chosen })
      }}
    >
      <label className="block space-y-1">
        <span className="font-medium">What should we call you?</span>
        <input
          className="block w-full rounded border border-neutral-500 px-3 py-2"
          value={name}
          onChange={(event) => setName(event.target.value)}
          maxLength={100}
          autoComplete="given-name"
        />
      </label>

      <fieldset className="space-y-2">
        <legend className="font-medium">What do you want to learn?</legend>
        <p className="text-sm opacity-75">Pick one or more. You can add others later.</p>
        {languages.map((language) => (
          <label
            key={language.code}
            className="flex items-center gap-3 rounded border border-neutral-500 px-3 py-2"
          >
            <input
              type="checkbox"
              checked={chosen.includes(language.code)}
              onChange={() => toggle(language.code)}
            />
            {language.name}
            <span lang={language.code} className="opacity-75">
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
