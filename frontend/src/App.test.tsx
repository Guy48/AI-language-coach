// What the browser tests in e2e/ can't easily set up. They cover the normal use of every page.
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import { expect, test, vi } from 'vitest'

import type { Language } from './api/queries'
import App from './App'
import { Corrected } from './components/Corrected'

const SPANISH: Language = {
  code: 'es',
  name: 'Spanish',
  native_name: 'Español',
  installed: false,
  downloads: [],
  installation: null,
}

function renderApp(languages: Language[]) {
  vi.stubGlobal('fetch', async (request: Request) => {
    const { pathname: path } = new URL(request.url)
    if (path === '/api/languages') return Response.json(languages)
    const learning = languages.map(({ code }) => ({ language: code, cefr_level: null }))
    return Response.json([{ id: 1, name: 'Ana', languages: learning }])
  })
  renderWithClient()
}

function renderWithClient() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(
    <QueryClientProvider client={client}>
      <App />
    </QueryClientProvider>,
  )
}

test('explains how to start the server when it is unreachable', async () => {
  vi.stubGlobal('fetch', async () => {
    throw new TypeError('Failed to fetch')
  })
  renderWithClient()
  expect(await screen.findByRole('alert')).toHaveTextContent('uv run coach serve')
})

test('a failed download says why and can be tried again', async () => {
  const installation = { state: 'failed', step: 'Check your connection.', fraction: 0 } as const
  renderApp([{ ...SPANISH, installation }])
  expect(await screen.findByRole('alert')).toHaveTextContent('Check your connection.')
  expect(screen.getByRole('button', { name: /Agree/ })).toBeEnabled()
})

test('several languages can be switched between', async () => {
  renderApp([SPANISH, { ...SPANISH, code: 'fr', name: 'French' }])
  expect(await screen.findByRole('combobox', { name: 'Learning' })).toHaveValue('es')
  expect(screen.getByRole('heading', { name: /materials for Spanish/ })).toBeInTheDocument()
})

/** Shows marked words as [wrong→right]. */
function mark(text: string, ...fixes: [string, string][]) {
  const { container } = render(
    <Corrected
      text={text}
      fixes={fixes.map(([learner_text, correction]) => ({ learner_text, correction }))}
      language="es"
    />,
  )
  for (const ruby of container.querySelectorAll('ruby')) {
    const [wrong, right] = [ruby.querySelector('del'), ruby.querySelector('rt')]
    ruby.replaceWith(`[${wrong?.textContent}→${right?.textContent}]`)
  }
  return container.textContent
}

test.each([
  ['Yo soy en casa.', [['soy', 'estoy']], 'Yo [soy→estoy] en casa.'],
  ['Soy en casa.', [['soy', 'estoy']], '[Soy→estoy] en casa.'],
  ['Dos perros y un perro.', [['perro', 'gato']], 'Dos perros y un [perro→gato].'],
  ['El año es más.', [['año', 'mes']], 'El [año→mes] es más.'],
  ['La casa está (rota).', [['(rota)', 'limpia']], 'La casa está [(rota)→limpia].'],
  ['a b c', [['a b', 'x'], ['b c', 'y']], '[a b→x] c'],
  ['Todo bien.', [['mal', 'bien']], 'Todo bien.'],
] as [string, [string, string][], string][])('marks mistakes in %j', (text, fixes, expected) => {
  expect(mark(text, ...fixes)).toBe(expected)
})
