import type { Source } from '../api/queries'

/** Links to the research papers behind something. */
export function Papers({ sources }: { sources: Source[] }) {
  return (
    <ul className="text-soft">
      {sources.map((source) => (
        <li key={source.id}>
          <a className="link" href={source.url} target="_blank" rel="noreferrer">
            {source.authors} ({source.year})
          </a>
          , {source.journal}
        </li>
      ))}
    </ul>
  )
}
