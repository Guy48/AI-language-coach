import { useState } from 'react'

import { isInstalling, useAddLanguage, type Language, type Learner } from '../api/queries'
import type { Page } from '../pages'
import { Ask } from './Ask'
import { Button } from './Button'
import { InstallLanguage } from './InstallLanguage'
import { Practice } from './Practice'
import { ProgressPage } from './ProgressPage'
import { Settings } from './Settings'

const LANGUAGE_KEY = 'language'

/** Shows the chosen page for the language being worked on. */
export function Home({
  learner,
  languages,
  page,
}: {
  learner: Learner
  languages: Language[]
  page: Page
}) {
  const [chosen, setChosen] = useState(() => localStorage.getItem(LANGUAGE_KEY))
  const learning = new Set(learner.languages.map((row) => row.language))
  const mine = languages.filter((language) => learning.has(language.code))
  const current = mine.find((language) => language.code === chosen) ?? mine[0]

  function choose(code: string) {
    localStorage.setItem(LANGUAGE_KEY, code)
    setChosen(code)
  }

  if (page === 'settings') {
    return (
      <div className="space-y-4">
        <Settings />
        <AddLanguage
          learnerId={learner.id}
          languages={languages.filter((language) => !learning.has(language.code))}
          onAdded={choose}
        />
      </div>
    )
  }

  return (
    <div className="space-y-4">
      {mine.length > 1 && (
        <label className="flex items-center gap-2">
          Learning
          <select
            className="field py-1"
            value={current.code}
            onChange={(event) => choose(event.target.value)}
          >
            {mine.map((language) => (
              <option key={language.code} value={language.code}>
                {language.name}
              </option>
            ))}
          </select>
        </label>
      )}
      {!current.installed || isInstalling(current) ? (
        <InstallLanguage language={current} busy={languages.some(isInstalling)} />
      ) : page === 'progress' ? (
        <ProgressPage key={current.code} learnerId={learner.id} language={current} />
      ) : page === 'ask' ? (
        <Ask languages={[current.code]} />
      ) : (
        <Practice key={current.code} learner={learner} language={current} />
      )}
    </div>
  )
}

function AddLanguage({
  learnerId,
  languages,
  onAdded,
}: {
  learnerId: number
  languages: Language[]
  onAdded: (code: string) => void
}) {
  const add = useAddLanguage(learnerId)
  if (languages.length === 0) return null
  return (
    <section className="sheet space-y-3">
      <h2 className="text-xl">Learn another language</h2>
      <div className="flex flex-wrap gap-3">
        {languages.map((language) => (
          <Button
            key={language.code}
            look="quiet"
            disabled={add.isPending}
            onClick={() => add.mutate(language.code, { onSuccess: () => onAdded(language.code) })}
          >
            Add {language.name}
          </Button>
        ))}
      </div>
      {add.isError && <p role="alert">{add.error.message}</p>}
    </section>
  )
}
