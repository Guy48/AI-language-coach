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

/** What each agent did, in order, with steps by the same agent kept together. */
export function Steps({ steps }: { steps: Step[] }) {
  const groups: { agent: string; steps: Step[] }[] = []
  for (const step of steps) {
    const last = groups.at(-1)
    if (last?.agent === step.agent) last.steps.push(step)
    else groups.push({ agent: step.agent, steps: [step] })
  }
  return (
    <ol className="max-w-prose space-y-5">
      {groups.map((group, index) => (
        <li key={index}>
          <h3>{AGENTS[group.agent] ?? group.agent}</h3>
          <ul className="space-y-1">
            {group.steps.map((step, number) => (
              <li key={number}>
                <span className="text-soft">{ACTIONS[step.action]}</span> {step.summary}
                {step.duration_ms >= 100 && (
                  <span className="text-soft"> ({(step.duration_ms / 1000).toFixed(1)} s)</span>
                )}
                <Detail detail={step.detail} />
              </li>
            ))}
          </ul>
        </li>
      ))}
    </ol>
  )
}

function Detail({ detail }: { detail: Step['detail'] }) {
  const lines = Object.entries(detail).filter(([, value]) => value !== '' && value !== null)
  if (lines.length === 0) return null
  return (
    <div className="border-l-2 border-rule pl-3 text-sm break-words whitespace-pre-line text-soft">
      {lines
        .map(([name, value]) => {
          const text = typeof value === 'object' ? JSON.stringify(value) : String(value)
          return `${name.replaceAll('_', ' ')}: ${text}`
        })
        .join('\n')}
    </div>
  )
}
