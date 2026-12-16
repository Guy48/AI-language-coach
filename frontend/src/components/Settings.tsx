import { useState } from 'react'

import {
  useCheckModel,
  useModels,
  useModelSettings,
  useProviders,
  useSetAgentModel,
  useSetKey,
  useSetLocalOnly,
  type AgentModel,
  type AgentRole,
  type Provider,
} from '../api/queries'
import { Button } from './Button'

const AGENTS: Record<AgentRole, { name: string; job: string }> = {
  learning: { name: 'Learning agent', job: 'Decides what you practise next' },
  retrieval: { name: 'Retrieval agent', job: 'Finds grammar notes and research' },
  generation: { name: 'Generation agent', job: 'Writes exercises and chats with you' },
  evaluation: { name: 'Evaluation agent', job: 'Reads your answers and gives feedback' },
}

const PROBLEMS = {
  needs_key: 'Add a key for this provider below.',
  blocked_by_local_only: '“Only use this computer” is on, so this model can’t be used.',
}

const KEY_STATES: Record<Provider['key'], string> = {
  environment: 'Using the key from your environment variables.',
  stored: 'A key is saved.',
  sign_in: 'Signed in.',
  not_needed: 'Needs no key.',
  missing: 'No key yet.',
}

export function Settings() {
  const providers = useProviders()
  const settings = useModelSettings()
  const setLocalOnly = useSetLocalOnly()

  if (providers.isPending || settings.isPending) return <p role="status">Loading settings…</p>
  if (providers.isError || settings.isError) {
    return <p role="alert">{(providers.error ?? settings.error)?.message}</p>
  }

  return (
    <section aria-label="Settings" className="sheet space-y-12">
      <div className="space-y-6">
        <div className="space-y-2">
          <h2 className="text-2xl">AI models</h2>
          <p className="max-w-prose">
            Four agents make and check your exercises. Each can use a different model.
          </p>
        </div>

        <label className="flex items-start gap-3">
          <input
            type="checkbox"
            className="mt-1 size-5 shrink-0 accent-ink"
            checked={
              setLocalOnly.isPending ? setLocalOnly.variables : settings.data.local_only
            }
            disabled={setLocalOnly.isPending}
            onChange={(event) => setLocalOnly.mutate(event.target.checked)}
          />
          <span>
            <span className="font-bold">Only use this computer</span>
            <span className="block text-soft">
              Nothing you write goes to a cloud model. You need a model in Ollama or LM Studio.
            </span>
          </span>
        </label>

        <ul className="divide-y divide-rule">
          {(Object.keys(AGENTS) as AgentRole[]).map((role) => (
            <AgentRow
              // Starts afresh when the saved model changes, such as after "Save for all".
              key={`${role} ${settings.data.agents[role]!.provider} ${settings.data.agents[role]!.model}`}
              role={role}
              current={settings.data.agents[role]!}
              providers={providers.data}
            />
          ))}
        </ul>
      </div>

      <div className="space-y-4">
        <div className="space-y-2">
          <h2 className="text-2xl">Keys</h2>
          <p className="max-w-prose">
            Keys are kept in this computer’s credential manager and are never shown again.
          </p>
        </div>
        <ul className="divide-y divide-rule">
          {providers.data
            .filter((provider) => provider.cloud)
            .map((provider) => (
              <KeyRow key={provider.id} provider={provider} />
            ))}
        </ul>
      </div>
    </section>
  )
}

function AgentRow({
  role,
  current,
  providers,
}: {
  role: AgentRole
  current: AgentModel
  providers: Provider[]
}) {
  const save = useSetAgentModel()
  const check = useCheckModel()
  const [provider, setProvider] = useState(current.provider)
  const [model, setModel] = useState(current.model)
  const info = providers.find((item) => item.id === provider)
  const models = useModels(provider, info !== undefined && info.key !== 'missing')
  const changed = provider !== current.provider || model !== current.model
  const choice = { provider, model: model.trim(), effort: changed ? null : current.effort }

  function changeProvider(id: string) {
    setProvider(id)
    setModel(providers.find((item) => item.id === id)?.default_model ?? '')
    check.reset()
  }

  return (
    <li className="space-y-3 py-5">
      <div>
        <h3 className="text-lg">{AGENTS[role].name}</h3>
        <p className="text-soft">{AGENTS[role].job}</p>
      </div>
      <form
        className="flex flex-wrap items-end gap-3"
        onSubmit={(event) => {
          event.preventDefault()
          save.mutate({ agents: [role], choice })
        }}
      >
        <label>
          <span className="block">Provider</span>
          <select
            className="field"
            value={provider}
            onChange={(event) => changeProvider(event.target.value)}
          >
            {providers.map((item) => (
              <option key={item.id} value={item.id}>
                {item.label}
              </option>
            ))}
          </select>
        </label>
        <label className="min-w-48 flex-1">
          <span className="block">Model</span>
          <input
            className="field w-full"
            list={`models-${role}`}
            value={model}
            onChange={(event) => {
              setModel(event.target.value)
              check.reset()
            }}
            autoComplete="off"
            spellCheck={false}
          />
          <datalist id={`models-${role}`}>
            {models.data?.map((item) => (
              <option key={item.name} value={item.name}>
                {item.local ? 'On this computer' : 'In the cloud'}
              </option>
            ))}
          </datalist>
        </label>
        <Button type="submit" disabled={!changed || !model.trim() || save.isPending}>
          Save
        </Button>
        <Button
          look="quiet"
          disabled={!model.trim() || save.isPending}
          onClick={() => save.mutate({ agents: Object.keys(AGENTS) as AgentRole[], choice })}
        >
          Save for all
        </Button>
        <Button
          look="quiet"
          disabled={!model.trim() || check.isPending}
          onClick={() => check.mutate(choice)}
        >
          {check.isPending ? 'Trying it…' : 'Try it'}
        </Button>
      </form>
      {!changed && current.problem && <p role="alert">{PROBLEMS[current.problem]}</p>}
      {save.isError && <p role="alert">{save.error.message}</p>}
      {check.isError && <p role="alert">{check.error.message}</p>}
      {check.data && (
        <p role="status">
          It works. It answered in {(check.data.latency_ms / 1000).toFixed(1)} seconds.
        </p>
      )}
    </li>
  )
}

function KeyRow({ provider }: { provider: Provider }) {
  const [key, setKey] = useState('')
  const save = useSetKey(provider.id)
  return (
    <li className="space-y-3 py-5">
      <div>
        <h3 className="text-lg">{provider.label}</h3>
        <p className="text-soft">{KEY_STATES[provider.key]}</p>
      </div>
      {provider.key !== 'environment' && (
        <form
          className="flex flex-wrap items-end gap-3"
          onSubmit={(event) => {
            event.preventDefault()
            save.mutate(key.trim(), { onSuccess: () => setKey('') })
          }}
        >
          <label className="min-w-48 flex-1">
            <span className="block">
              {provider.key === 'stored' ? 'Replace the key' : 'API key'}
            </span>
            <input
              className="field w-full"
              type="password"
              value={key}
              onChange={(event) => setKey(event.target.value)}
              autoComplete="off"
            />
          </label>
          <Button type="submit" disabled={!key.trim() || save.isPending}>
            Save key
          </Button>
          {provider.key === 'stored' && (
            <Button look="quiet" disabled={save.isPending} onClick={() => save.mutate(null)}>
              Delete key
            </Button>
          )}
        </form>
      )}
      {save.isError && <p role="alert">{save.error.message}</p>}
    </li>
  )
}
