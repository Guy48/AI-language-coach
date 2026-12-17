import { useModel, useProgress, type Language, type Learner, type Progress } from '../api/queries'
import { InstallLanguage } from './InstallLanguage'
import { LanguageSettings } from './LanguageSettings'

/** Greets the learner and shows how it's going. */
export function Home({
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
  const progress = useProgress(learner.id, language.code)
  const model = useModel()

  return (
    <div className="space-y-10">
      <section className="space-y-5 rounded-3xl bg-hero p-8 text-white sm:p-10">
        <h2 lang={language.code} className="text-5xl font-extrabold sm:text-6xl">
          {language.greeting.replace('{name}', learner.name)}
        </h2>
        {language.installed && progress.data && (
          <>
            <p className="text-lg">{nextStep(progress.data, language.name)}</p>
            <a
              href="#practise"
              className="inline-flex min-h-12 items-center rounded-full bg-white px-6 font-bold text-[#1c1a38]"
            >
              Start practising
            </a>
          </>
        )}
      </section>

      {model.data?.is_ready === false && (
        <p className="panel">
          No AI model is set up yet, so exercises use ready-made examples.{' '}
          <a href="#settings" className="link font-semibold">
            Choose a model
          </a>
        </p>
      )}
      {!language.installed && <InstallLanguage language={language} />}
      {progress.isError && <p role="alert">{progress.error.message}</p>}
      {progress.data && progress.data.exercises > 0 && <Statistics progress={progress.data} />}

      <LanguageSettings
        learner={learner}
        language={language}
        languages={languages}
        onLanguage={onLanguage}
      />
    </div>
  )
}

function nextStep(progress: Progress, language: string) {
  if (progress.exercises === 0) return `Ready for your first ${language} exercise?`
  if (progress.words_due > 0) return `Words waiting for a review: ${progress.words_due}.`
  return 'You’re up to date. What would you like to practise?'
}

function Statistics({ progress }: { progress: Progress }) {
  return (
    <>
      <dl className="grid grid-cols-2 gap-6 sm:grid-cols-4">
        <Number label="Exercises done" value={progress.exercises} color="text-brand" />
        <Number
          label="Average score"
          value={formatShare(progress.average_score ?? 0)}
          color="text-reading"
        />
        <Number label="Words learning" value={progress.words_learning} color="text-words" />
        <Number label="Words to review" value={progress.words_due} color="text-grammar" />
      </dl>

      <section className="panel space-y-4">
        <h3 className="text-xl">Your last seven days</h3>
        <ol className="grid grid-cols-7 gap-2 text-center">
          {progress.week.map(({ day, exercises }) => (
            <li key={day} className="space-y-1">
              <div
                className={`mx-auto grid size-10 place-items-center rounded-full font-bold ${
                  exercises ? 'bg-brand text-on-brand' : 'border-2 border-line text-soft'
                }`}
              >
                {exercises || <span className="sr-only">0</span>}
              </div>
              <div className="text-sm text-soft">
                {new Date(`${day}T12:00`).toLocaleDateString('en', { weekday: 'short' })}
              </div>
            </li>
          ))}
        </ol>
      </section>

      {progress.grammar.length > 0 && (
        <section className="panel space-y-4">
          <h3 className="text-xl">Your grammar, weakest first</h3>
          <ul className="space-y-4">
            {progress.grammar.slice(0, 5).map(({ title, mastery }) => (
              <li key={title} className="space-y-1">
                <div className="flex justify-between gap-4">
                  {title}
                  <span className="text-soft">{formatShare(mastery)}</span>
                </div>
                <div aria-hidden className="h-2 rounded-full bg-line">
                  <div
                    className="h-full rounded-full bg-grammar"
                    style={{ width: formatShare(mastery) }}
                  />
                </div>
              </li>
            ))}
          </ul>
        </section>
      )}
    </>
  )
}

function Number({ label, value, color }: { label: string; value: number | string; color: string }) {
  return (
    <div className="flex flex-col-reverse">
      <dt className="text-soft">{label}</dt>
      <dd className={`text-4xl font-extrabold ${color}`}>{value}</dd>
    </div>
  )
}

function formatShare(share: number) {
  return `${Math.round(share * 100)}%`
}
