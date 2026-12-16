import { useState } from 'react'

import { useProgress, type Language, type Progress } from '../api/queries'
import { Activity } from './Activity'
import { Button } from './Button'
import { StartingTest } from './StartingTest'

export function ProgressPage({ learnerId, language }: { learnerId: number; language: Language }) {
  const [testing, setTesting] = useState(false)
  const progress = useProgress(learnerId, language.code)

  if (testing) {
    return (
      <StartingTest learnerId={learnerId} language={language} onDone={() => setTesting(false)} />
    )
  }
  if (progress.isPending) return <p role="status">Loading your progress…</p>
  if (progress.isError) return <p role="alert">{progress.error.message}</p>

  const { level, words, grammar, recent, activity } = progress.data
  return (
    <section aria-label="Progress" className="sheet space-y-12">
      <div className="space-y-3">
        <h2 className="text-3xl">
          {level ? (
            <>
              Around <span className="highlighted">{level}</span> in {language.name}
            </>
          ) : (
            `Your progress in ${language.name}`
          )}
        </h2>
        <Button look="quiet" onClick={() => setTesting(true)}>
          {level ? 'Take the test again' : 'Find your level'}
        </Button>
      </div>

      <dl className="flex flex-wrap gap-x-12 gap-y-4">
        <Figure name="Words you know" value={words.known} />
        <Figure name="Words you’re learning" value={words.learning} />
        <Figure name="Ready to review" value={words.due} />
      </dl>

      <Activity days={activity} />

      <div className="space-y-3">
        <h3 className="text-xl">Grammar, weakest first</h3>
        {grammar.length === 0 ? (
          <p>Nothing yet. A Grammar practice or the test will fill this in.</p>
        ) : (
          <ul className="max-w-2xl space-y-2">
            {grammar.map((topic) => (
              <Mastery key={topic.key} topic={topic} />
            ))}
          </ul>
        )}
      </div>

      <div className="space-y-3">
        <h3 className="text-xl">Latest exercises</h3>
        {recent.length === 0 ? (
          <p>You haven’t done any yet.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full max-w-2xl text-left">
              <thead className="text-soft">
                <tr>
                  <th className="py-1 pr-4 font-normal">Exercise</th>
                  <th className="py-1 pr-4 font-normal">About</th>
                  <th className="py-1 pr-4 text-right font-normal">Score</th>
                  <th className="hidden py-1 text-right font-normal sm:table-cell">Day</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-rule tabular-nums">
                {recent.map((row) => (
                  <tr key={row.answered_at}>
                    <td className="py-2 pr-4">{row.exercise}</td>
                    <td className="py-2 pr-4">{row.focus || 'Your words'}</td>
                    <td className="py-2 pr-4 text-right">{Math.round(row.score * 100)}%</td>
                    <td className="hidden py-2 text-right whitespace-nowrap sm:table-cell">
                      {new Date(row.answered_at).toLocaleDateString(undefined, {
                        day: 'numeric',
                        month: 'short',
                      })}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </section>
  )
}

function Figure({ name, value }: { name: string; value: number }) {
  return (
    <div className="flex flex-col-reverse">
      <dt className="text-soft">{name}</dt>
      <dd className="text-4xl font-bold">{value.toLocaleString()}</dd>
    </div>
  )
}

function Mastery({ topic }: { topic: Progress['grammar'][number] }) {
  const percent = Math.round(topic.mastery * 100)
  return (
    <li className="grid grid-cols-[1fr_3rem] items-center gap-x-4 sm:grid-cols-[16rem_1fr_3rem]">
      <span className="col-span-2 sm:col-span-1">{topic.title}</span>
      <span
        role="meter"
        aria-label={topic.title}
        aria-valuenow={percent}
        aria-valuemin={0}
        aria-valuemax={100}
        className="block h-2 rounded-r-full bg-rule"
      >
        <span
          className="block h-full rounded-r-full bg-mark"
          style={{ width: `${percent}%` }}
        />
      </span>
      <span className="text-right tabular-nums">{percent}%</span>
    </li>
  )
}
