import { isInstalling, useAddLanguage, type Language, type Learner } from '../api/queries'
import { AskBox } from './AskBox'
import { Button } from './Button'
import { LanguageCard } from './LanguageCard'
import { Practice } from './Practice'

export function Home({ learner, languages }: { learner: Learner; languages: Language[] }) {
  const add = useAddLanguage(learner.id)
  const learning = new Set(learner.languages.map((row) => row.language))
  const mine = languages.filter((language) => learning.has(language.code))
  const others = languages.filter((language) => !learning.has(language.code))
  const ready = mine.filter((language) => language.installed)
  const busy = languages.some(isInstalling)

  return (
    <div className="space-y-8">
      <p>Hi, {learner.name}.</p>
      {ready.length > 0 && <Practice learnerId={learner.id} languages={ready} />}
      {mine
        .filter((language) => !language.installed || isInstalling(language))
        .map((language) => (
          <LanguageCard key={language.code} language={language} busy={busy} />
        ))}
      {others.length > 0 && (
        <section aria-label="Add a language" className="space-y-2">
          <h2 className="text-xl font-semibold">Add a language</h2>
          <div className="flex flex-wrap gap-2">
            {others.map((language) => (
              <Button
                key={language.code}
                disabled={add.isPending}
                onClick={() => add.mutate(language.code)}
              >
                {language.name}
              </Button>
            ))}
          </div>
          {add.isError && <p role="alert">{add.error.message}</p>}
        </section>
      )}
      {ready.length > 0 && <AskBox languages={ready.map((language) => language.code)} />}
    </div>
  )
}
