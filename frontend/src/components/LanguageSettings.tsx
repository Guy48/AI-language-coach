import { useSetLevel, type Language, type Learner } from '../api/queries'
import { LevelSelect } from './LevelSelect'

/** Which language to work on, and at which level. */
export function LanguageSettings({
  learner,
  language,
  languages,
  onLanguage,
}: {
  learner: Learner
  language: Language
  languages: Language[]
  onLanguage: (code: string) => void
}) {
  const setLevel = useSetLevel(learner.id)
  const level = learner.languages.find((item) => item.language === language.code)?.level ?? 'A1'

  function choose(code: string) {
    const isNew = !learner.languages.some((item) => item.language === code)
    if (isNew) setLevel.mutate({ language: code, level: 'A1' })
    onLanguage(code)
  }

  return (
    <section aria-label="Language" className="flex flex-wrap gap-6">
      {languages.length > 1 && (
        <label className="flex items-center gap-3">
          <span className="font-semibold">Language</span>
          <select
            className="field"
            value={language.code}
            onChange={(event) => choose(event.target.value)}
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
        onChange={(value) => setLevel.mutate({ language: language.code, level: value })}
      />
    </section>
  )
}
