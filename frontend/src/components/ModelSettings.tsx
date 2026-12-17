import { useState } from 'react'

import { useChooseModel, useModel, type ModelSettings as Settings } from '../api/queries'

/** Which AI model the agents use. It can be changed at any time. */
export function ModelSettings() {
  const model = useModel()
  return (
    <section className="space-y-6">
      <h2 className="text-3xl">AI model</h2>
      {model.isPending && <p role="status">Looking for models…</p>}
      {model.isError && <p role="alert">{model.error.message}</p>}
      {model.data && <ModelForm settings={model.data} />}
    </section>
  )
}

function ModelForm({ settings }: { settings: Settings }) {
  const { providers } = settings
  const [chosen, setChosen] = useState(settings.provider)
  const [model, setModel] = useState(settings.model)
  const [key, setKey] = useState('')
  const choose = useChooseModel()

  const find = (key: string) => providers.find((item) => item.key === key)
  const provider = find(chosen) ?? providers[0]

  function changeProvider(key: string) {
    setChosen(key)
    setModel(key === settings.provider ? settings.model : (find(key)?.models[0] ?? ''))
    setKey('')
    choose.reset()
  }

  return (
    <form
      className="panel space-y-7"
      onSubmit={(event) => {
        event.preventDefault()
        choose.mutate(
          { provider: provider.key, model, api_key: key },
          { onSuccess: () => setKey('') },
        )
      }}
    >
      <p className="text-lg">
        {settings.is_ready ? 'In use' : 'Not ready, the key is missing'}:{' '}
        <strong>{settings.model}</strong> from {find(settings.provider)?.name ?? settings.provider}
      </p>

      <label className="block space-y-1">
        <span className="font-semibold">Provider</span>
        <select
          className="field block w-full max-w-sm"
          value={provider.key}
          onChange={(event) => changeProvider(event.target.value)}
        >
          {providers.map((item) => (
            <option key={item.key} value={item.key}>
              {item.name}
            </option>
          ))}
        </select>
      </label>

      <div className="space-y-2">
        <label className="block space-y-1">
          <span className="font-semibold">Model</span>
          <input
            className="field block w-full max-w-sm"
            value={model}
            onChange={(event) => setModel(event.target.value)}
            autoComplete="off"
            spellCheck={false}
          />
        </label>
        <div className="flex flex-wrap gap-2">
          {provider.models.map((name) => (
            <button
              key={name}
              type="button"
              className="rounded-full bg-bg px-4 py-1.5 hover:text-brand"
              onClick={() => setModel(name)}
            >
              {name}
            </button>
          ))}
        </div>
        {!provider.needs_key && (
          <p className="text-soft">
            {provider.models.length > 0 ? (
              'These are the models on this computer. They are free and private, but slower.'
            ) : (
              <>
                No models found. Install and start{' '}
                <a className="link" href="https://ollama.com" target="_blank" rel="noreferrer">
                  Ollama
                </a>
                , then get a model with <code>ollama pull</code> and its name.
              </>
            )}
          </p>
        )}
      </div>

      {provider.needs_key && (
        <div className="space-y-1">
          <label className="block space-y-1">
            <span className="font-semibold">API key</span>
            <input
              type="password"
              className="field block w-full max-w-sm"
              value={key}
              onChange={(event) => setKey(event.target.value)}
              autoComplete="off"
            />
          </label>
          <p className="text-soft">
            {provider.has_key ? 'A key is saved. Leave this empty to keep it. ' : 'You need a key. '}
            <a className="link" href={provider.key_url} target="_blank" rel="noreferrer">
              Get one from {provider.name}
            </a>
          </p>
        </div>
      )}

      <div className="space-y-3">
        <button
          type="submit"
          className="button"
          disabled={choose.isPending || !model.trim() || (provider.needs_key && !provider.has_key && !key)}
        >
          Use this model
        </button>
        {choose.isPending && (
          <p role="status">
            Trying the model…{!provider.needs_key && ' Starting it can take a minute.'}
          </p>
        )}
        {choose.isError && (
          <p role="alert" className="break-words text-bad">
            This didn’t work, so nothing has changed. {choose.error.message}
          </p>
        )}
        {choose.isSuccess && (
          <p role="status" className="text-good">
            It works. Every agent uses it from now on.
          </p>
        )}
      </div>
    </form>
  )
}
