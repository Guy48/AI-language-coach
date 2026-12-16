import type { Step } from '../api/queries'

const AGENTS: Record<string, string> = {
  learning: 'Learning agent',
  retrieval: 'Retrieval agent',
  generation: 'Generation agent',
  evaluation: 'Evaluation agent',
  code: 'App',
}

const ACTIONS: Record<Step['action'], string> = {
  model: 'asked a model',
  tool: 'used a tool',
  decision: 'decided',
  check: 'checked',
  backup: 'used a backup',
}

/** What each agent did, in order. */
export function Steps({ steps }: { steps: Step[] }) {
  return (
    <ol className="space-y-2 text-sm">
      {steps.map((step, index) => (
        <li key={index} className="border-l-2 border-neutral-500 pl-3">
          <div>
            <span className="font-medium">{AGENTS[step.agent] ?? step.agent}</span>{' '}
            <span className="opacity-75">{ACTIONS[step.action]}:</span> {step.summary}
            {step.duration_ms >= 100 && (
              <span className="opacity-75"> ({(step.duration_ms / 1000).toFixed(1)} s)</span>
            )}
          </div>
          <Detail detail={step.detail} />
        </li>
      ))}
    </ol>
  )
}

function Detail({ detail }: { detail: Step['detail'] }) {
  const lines = Object.entries(detail).filter(([, value]) => value !== '' && value !== null)
  if (lines.length === 0) return null
  return (
    <div className="break-words whitespace-pre-line opacity-75">
      {lines
        .map(([name, value]) => {
          const text = typeof value === 'object' ? JSON.stringify(value) : String(value)
          return `${name.replaceAll('_', ' ')}: ${text}`
        })
        .join('\n')}
    </div>
  )
}
