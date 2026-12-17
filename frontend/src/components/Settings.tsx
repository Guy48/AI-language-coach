import { useState } from 'react'

import { useRename, type Language, type Learner } from '../api/queries'
import { InstallLanguage } from './InstallLanguage'
import { LanguageSettings } from './LanguageSettings'
import { ModelSettings } from './ModelSettings'
import { Select } from './Select'

const LOOKS = { auto: 'Same as this computer', light: 'Light', dark: 'Dark' }

/** Everything that can be changed, in one place. */
export function Settings({
  learner,
  language,
  languages,
  onLanguage,
  look,
  onLook,
}: {
  learner: Learner
  language: Language
  languages: Language[]
  onLanguage: (code: string) => void
  look: string
  onLook: (look: string) => void
}) {
  return (
    <div className="space-y-10">
      <section className="space-y-6">
        <h2 className="text-3xl">Language</h2>
        <LanguageSettings
          learner={learner}
          language={language}
          languages={languages}
          onLanguage={onLanguage}
        />
        {!language.installed && <InstallLanguage language={language} />}
      </section>
      <section className="space-y-6">
        <h2 className="text-3xl">You</h2>
        <div className="panel flex flex-wrap items-start gap-6">
          <NameForm learner={learner} />
          <Select label="Look" value={look} options={LOOKS} onChange={onLook} />
        </div>
      </section>
      <ModelSettings />
    </div>
  )
}

function NameForm({ learner }: { learner: Learner }) {
  const [name, setName] = useState(learner.name)
  const rename = useRename(learner.id)
  const isSame = name.trim() === learner.name

  return (
    <form
      className="space-y-1"
      onSubmit={(event) => {
        event.preventDefault()
        rename.mutate(name.trim())
      }}
    >
      <label htmlFor="name" className="block font-semibold">
        Your name
      </label>
      <div className="flex gap-3">
        <input
          id="name"
          className="field min-w-0"
          value={name}
          onChange={(event) => setName(event.target.value)}
          maxLength={100}
        />
        <button type="submit" className="button" disabled={!name.trim() || isSame}>
          Save<span className="sr-only"> name</span>
        </button>
      </div>
      {rename.isSuccess && isSame && <p role="status">Saved.</p>}
      {rename.isError && <p role="alert">{rename.error.message}</p>}
    </form>
  )
}
