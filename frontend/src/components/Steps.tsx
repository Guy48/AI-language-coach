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
    <ol className="space-y-1 pt-2">
      {steps.map((step, index) => (
        <li key={index}>
          {step.agent !== steps[index - 1]?.agent && (
            <h3 className="pt-3">{AGENTS[step.agent]}</h3>
          )}
          <span className="text-soft">{ACTIONS[step.action]}</span> {step.summary}
          {step.duration_ms >= 100 && (
            <span className="text-soft"> ({(step.duration_ms / 1000).toFixed(1)} s)</span>
          )}
          <Detail detail={step.detail} />
        </li>
      ))}
    </ol>
  )
}

function Detail({ detail }: { detail: Step['detail'] }) {
  const lines = Object.entries(detail).filter(([, value]) => value)
  if (lines.length === 0) return null
  return (
    <div className="border-l-2 border-line pl-3 text-sm break-words whitespace-pre-line text-soft">
      {lines.map(([name, value]) => `${name.replaceAll('_', ' ')}: ${toText(value)}`).join('\n')}
    </div>
  )
}

/** Lists a tool's arguments as plain text. */
function toText(value: unknown): string {
  if (typeof value === 'string') return value
  if (value === null || typeof value !== 'object' || Array.isArray(value)) {
    return JSON.stringify(value)
  }
  return Object.entries(value)
    .map(([name, item]) => `${name} = ${toText(item)}`)
    .join(', ')
}
