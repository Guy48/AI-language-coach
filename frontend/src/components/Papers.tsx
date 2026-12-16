import type { Passage } from '../api/queries'

/** Links to the research papers behind something. */
export function Papers({ sources }: { sources: Passage['sources'] }) {
  if (sources.length === 0) return null
  return (
    <ul className="text-soft">
      {sources.map((source) => (
        <li key={source.id}>
          <a href={source.url} target="_blank" rel="noreferrer">
            {source.authors} ({source.year})
          </a>
          , {source.journal}
        </li>
      ))}
    </ul>
  )
}
