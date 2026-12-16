import { useState } from 'react'

import type { Progress } from '../api/queries'

type Day = Progress['activity'][number]

const HEIGHT = 96

function name(day: string, style: 'short' | 'long') {
  // Read as a local day. `new Date('2026-12-16')` alone would mean midnight in London.
  return new Date(`${day}T00:00`).toLocaleDateString(undefined, {
    weekday: style,
    day: 'numeric',
    month: style,
  })
}

function count(day: Day) {
  return day.exercises === 1 ? '1 exercise' : `${day.exercises} exercises`
}

/** Exercises done on each of the last days. */
export function Activity({ days }: { days: Day[] }) {
  const [active, setActive] = useState<Day>()
  const most = Math.max(...days.map((day) => day.exercises))
  const total = days.reduce((sum, day) => sum + day.exercises, 0)
  const busiest = days.findLast((day) => day.exercises === most)

  return (
    <figure className="max-w-2xl space-y-2">
      <figcaption>
        <h3 className="text-xl">Exercises in the last {days.length} days</h3>
        {/* Fixed height, so the chart doesn't jump when a day is pointed at. */}
        <p className="min-h-7" aria-live="polite">
          {active ? (
            <>
              <strong>{count(active)}</strong> on {name(active.day, 'long')}
            </>
          ) : total === 0 ? (
            'None yet. Each one you finish shows up here.'
          ) : (
            `${total} in total`
          )}
        </p>
      </figcaption>

      <ol className="flex items-end border-b border-edge" style={{ height: HEIGHT + 28 }}>
        {days.map((day) => (
          <li key={day.day} className="flex-1">
            {/* The whole column reacts, since a day with nothing has no bar to aim at. */}
            <button
              type="button"
              className="group flex w-full flex-col items-center justify-end"
              style={{ height: HEIGHT + 28 }}
              aria-label={`${name(day.day, 'long')}: ${count(day)}`}
              onPointerEnter={() => setActive(day)}
              onPointerLeave={() => setActive(undefined)}
              onFocus={() => setActive(day)}
              onBlur={() => setActive(undefined)}
            >
              {day === busiest && most > 0 && <span aria-hidden>{day.exercises}</span>}
              <span
                className="w-5 max-w-[70%] rounded-t bg-mark group-hover:opacity-75"
                style={{ height: most ? (day.exercises / most) * HEIGHT : 0 }}
              />
            </button>
          </li>
        ))}
      </ol>
      <div className="flex justify-between text-soft" aria-hidden>
        <span>{name(days[0].day, 'short')}</span>
        <span>Today</span>
      </div>
    </figure>
  )
}
