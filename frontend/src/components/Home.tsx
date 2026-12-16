import { useState } from 'react'

import { useSetLevel, type Language, type Learner } from '../api/queries'
import type { Page } from '../App'
import { Ask } from './Ask'
import { InstallLanguage } from './InstallLanguage'
import { LevelSelect } from './LevelSelect'
import { Practice } from './Practice'

/** Shows a page for the language that is being worked on. */
export function Home({
  learner,
  languages,
  page,
}: {
  learner: Learner
  languages: Language[]
  page: Page
}) {
  const [code, setCode] = useState(learner.languages[0].language)
  const setLevel = useSetLevel(learner.id)
  const language = languages.find((item) => item.code === code)!
  const level = learner.languages.find((item) => item.language === code)?.level ?? 'A1'

  function chooseLanguage(newCode: string) {
    const isNew = !learner.languages.some((item) => item.language === newCode)
    if (isNew) setLevel.mutate({ language: newCode, level: 'A1' })
    setCode(newCode)
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap gap-6">
        {languages.length > 1 && (
          <label className="flex items-center gap-2">
            <span className="font-bold">Language</span>
            <select
              className="field"
              value={code}
              onChange={(event) => chooseLanguage(event.target.value)}
            >
              {languages.map((item) => (
                <option key={item.code} value={item.code}>
                  {item.name}
                </option>
              ))}
            </select>
          </label>
        )}
        <LevelSelect
          value={level}
          onChange={(newLevel) => setLevel.mutate({ language: code, level: newLevel })}
        />
      </div>
      {!language.installed ? (
        <InstallLanguage language={language} />
      ) : page === 'ask' ? (
        <Ask language={code} />
      ) : (
        <Practice key={code} learnerId={learner.id} language={code} />
      )}
    </div>
  )
}
