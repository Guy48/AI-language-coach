import { useState } from 'react'

import { useAnswer, useSay } from '../api/queries'
import { Button } from './Button'
import { Corrected } from './Corrected'
import type { AnswerProps } from './Exercise'
import { Mark } from './Questions'
import { Explanations } from './Writing'

/** A chat with goals to reach. Mistakes are only marked afterwards, so the talk keeps going. */
export function Conversation({ learnerId, exercise, onResult, onDone }: AnswerProps) {
  const [text, setText] = useState('')
  const say = useSay(learnerId, exercise.id)
  const finish = useAnswer(learnerId, exercise.id)
  // Kept here so the chat stays in view while the next reply is on its way.
  const [chat, setChat] = useState<typeof say.data>()

  const turns = chat?.turns ?? []
  const verdict = finish.data?.score === null ? undefined : finish.data?.verdicts[0]
  const problem = say.error?.message ?? finish.error?.message
  const isOver = chat?.turns_left === 0

  return (
    <div className="space-y-8">
      <section className="space-y-2" aria-label="Goals">
        <h3 className="text-lg">Your goals</h3>
        <ul className="space-y-1">
          {exercise.tasks.map((task, index) => (
            <li key={index}>
              {verdict && (
                <span className="in-margin">
                  <Mark correct={verdict.goals_reached.includes(index + 1)} />
                </span>
              )}
              {task.prompt}
            </li>
          ))}
        </ul>
      </section>

      <ol aria-label="Conversation" className="max-w-prose space-y-4">
        {turns.map((turn, index) => (
          <li
            key={index}
            className={turn.speaker === 'learner' ? 'ml-12 border-l-4 border-mark pl-4' : 'mr-12'}
          >
            <span className="block text-soft">{turn.speaker === 'learner' ? 'You' : 'Them'}</span>
            <Corrected
              text={turn.text}
              fixes={turn.speaker === 'learner' ? (verdict?.fixes ?? []) : []}
              language={exercise.language}
            />
          </li>
        ))}
        {say.isPending && (
          <li role="status" className="text-soft">
            Writing a reply…
          </li>
        )}
      </ol>

      {problem && <p role="alert">{problem}</p>}
      {finish.data?.score === null && <p role="alert">{finish.data.verdicts[0].explanation}</p>}

      {verdict ? (
        <section className="space-y-4">
          <p role="status" className="text-xl font-bold">
            You reached {verdict.goals_reached.length} of {exercise.tasks.length} goals.
          </p>
          <p className="max-w-prose">{verdict.explanation}</p>
          <Explanations verdict={verdict} />
          <Button onClick={onDone}>Choose the next exercise</Button>
        </section>
      ) : (
        <form
          className="space-y-4"
          onSubmit={(event) => {
            event.preventDefault()
            say.mutate(text.trim(), {
              onSuccess: (updated) => {
                setChat(updated)
                setText('')
              },
            })
          }}
        >
          <label className="block space-y-2">
            <span className="font-bold">
              {turns.length === 0 ? 'You start. Say hello.' : 'Your turn'}
            </span>
            <input
              className="field block w-full max-w-prose"
              lang={exercise.language}
              value={text}
              onChange={(event) => setText(event.target.value)}
              disabled={isOver}
              maxLength={1000}
              autoComplete="off"
              spellCheck={false}
            />
          </label>
          {isOver && <p>That’s enough for one conversation. Finish it to get your feedback.</p>}
          <div className="flex flex-wrap gap-4">
            <Button type="submit" disabled={!text.trim() || say.isPending || isOver}>
              Send
            </Button>
            <Button
              look="quiet"
              disabled={turns.length === 0 || say.isPending || finish.isPending}
              onClick={() => finish.mutate([], { onSuccess: onResult })}
            >
              {finish.isPending ? 'Reading the conversation…' : 'Finish and get feedback'}
            </Button>
          </div>
        </form>
      )}
    </div>
  )
}
