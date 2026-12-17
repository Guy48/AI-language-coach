import type { Level } from '../api/queries'
import { Select } from './Select'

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
  return <Select label="Your level" value={value} options={LEVELS} onChange={onChange} />
}
