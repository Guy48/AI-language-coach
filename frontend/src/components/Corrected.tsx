import type { ReactNode } from 'react'

import type { Fix } from '../api/queries'

/** The learner's words, with each correction written above the mistake like a teacher would. */
export function Corrected({
  text,
  fixes,
  language,
}: {
  text: string
  fixes: Pick<Fix, 'learner_text' | 'correction'>[]
  language: string
}) {
  return (
    <span className="corrected leading-loose whitespace-pre-wrap" lang={language}>
      {splitAtFixes(text, fixes)}
    </span>
  )
}

function splitAtFixes(
  text: string,
  fixes: Pick<Fix, 'learner_text' | 'correction'>[],
): ReactNode[] {
  // Each mistake is marked once, where it first appears and doesn't overlap another.
  const marks: { start: number; end: number; correction: string }[] = []
  for (const fix of fixes) {
    const start = findWords(text, fix.learner_text)
    const end = start + fix.learner_text.length
    if (start >= 0 && !marks.some((mark) => start < mark.end && mark.start < end)) {
      marks.push({ start, end, correction: fix.correction })
    }
  }
  marks.sort((a, b) => a.start - b.start)

  const parts: ReactNode[] = []
  let position = 0
  for (const { start, end, correction } of marks) {
    parts.push(text.slice(position, start))
    parts.push(
      <ruby key={start}>
        <del>{text.slice(start, end)}</del>
        <rt>{correction}</rt>
      </ruby>,
    )
    position = end
  }
  parts.push(text.slice(position))
  return parts
}

/** Where these words start, ignoring case. Never matches part of a longer word. */
function findWords(text: string, words: string): number {
  const escaped = words.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
  const whole = new RegExp(`(?<![\\p{L}\\p{N}])${escaped}(?![\\p{L}\\p{N}])`, 'iu')
  return text.search(whole)
}
