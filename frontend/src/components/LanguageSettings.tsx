import { useSetLevel, type Language, type Learner } from '../api/queries'
import { useSaved } from '../saved'
import { LevelSelect } from './LevelSelect'
import { Select } from './Select'

const WORDS = { 5: '5', 10: '10', 15: '15' }

/** Which language to work on, at which level, and how much at a time. */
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
  const [words, setWords] = useSaved('words', '5')
  const level = learner.languages.find((item) => item.language === language.code)?.level ?? 'A1'

  function choose(code: string) {
    const isNew = !learner.languages.some((item) => item.language === code)
    if (isNew) setLevel.mutate({ language: code, level: 'A1' })
    onLanguage(code)
  }

  return (
    <div className="panel flex flex-wrap gap-6">
      <Select
        label="Language"
        value={language.code}
        options={Object.fromEntries(languages.map((item) => [item.code, item.name]))}
        onChange={choose}
      />
      <LevelSelect
        value={level}
        onChange={(value) => setLevel.mutate({ language: language.code, level: value })}
      />
      <Select label="Words per review" value={words} options={WORDS} onChange={setWords} />
      {setLevel.isError && <p role="alert">{setLevel.error.message}</p>}
    </div>
  )
}
