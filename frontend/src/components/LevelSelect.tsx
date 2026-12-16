import type { Level } from '../api/queries'

const LEVELS: Record<Level, string> = {
  A1: 'A1, just starting',
  A2: 'A2, simple everyday things',
  B1: 'B1, most everyday conversations',
  B2: 'B2, almost any topic',
}

export function LevelSelect({
  value,
  onChange,
}: {
  value: Level
  onChange: (level: Level) => void
}) {
  return (
    <label className="flex flex-wrap items-center gap-3">
      <span className="font-semibold">Your level</span>
      <select
        className="field"
        value={value}
        onChange={(event) => onChange(event.target.value as Level)}
      >
        {Object.entries(LEVELS).map(([level, description]) => (
          <option key={level} value={level}>
            {description}
          </option>
        ))}
      </select>
    </label>
  )
}
