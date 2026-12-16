import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, within } from '@testing-library/react'
import { beforeEach, expect, test, vi } from 'vitest'

import type { Language, Learner, Passage } from './api/queries'
import App from './App'

/** A small stand-in for the server that remembers what it was asked to do. */
let learners: Learner[]
let languages: Language[]
let passages: Passage[]
let requests: { path: string; body: unknown }[]

function makeLanguage(code: string, name: string, changes: Partial<Language> = {}): Language {
  const download = {
    title: `${name} dictionary`,
    purpose: 'Word meanings',
    url: 'https://example.com/dictionary',
    size_mb: 102.5,
    source: 'Wiktionary',
    licence: 'CC BY-SA 4.0',
    licence_url: 'https://example.com/licence',
  }
  return {
    code,
    name,
    native_name: name,
    installed: false,
    downloads: [download, { ...download, title: 'Word list', size_mb: 0.7 }],
    installation: null,
    ...changes,
  }
}

beforeEach(() => {
  learners = []
  languages = [makeLanguage('es', 'Spanish'), makeLanguage('fr', 'French')]
  passages = []
  requests = []
  vi.stubGlobal('fetch', async (request: Request) => {
    const { pathname: path } = new URL(request.url)
    if (request.method === 'POST') {
      const body = await request.json()
      requests.push({ path, body })
      if (path === '/api/learners') {
        const chosen = body.languages.map((language: string) => ({ language, cefr_level: null }))
        learners = [{ id: 1, name: body.name, languages: chosen }]
        return Response.json(learners[0], { status: 201 })
      }
      if (path === '/api/languages/es/install') {
        const installation = { state: 'running', step: 'Downloading', fraction: 0.4 } as const
        languages = [makeLanguage('es', 'Spanish', { installation }), languages[1]]
        return Response.json(languages[0], { status: 202 })
      }
    }
    if (path === '/api/exercise-types') return Response.json([])
    if (path === '/api/learners') return Response.json(learners)
    if (path === '/api/languages') return Response.json(languages)
    if (path === '/api/knowledge/search') return Response.json(passages)
    return Response.json({ detail: 'Not found' }, { status: 404 })
  })
})

function renderApp() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(
    <QueryClientProvider client={client}>
      <App />
    </QueryClientProvider>,
  )
}

function learning(...codes: string[]) {
  const rows = codes.map((language) => ({ language, cefr_level: null }))
  learners = [{ id: 1, name: 'Ana', languages: rows }]
}

test('a new learner chooses languages, and nothing downloads until they agree', async () => {
  renderApp()
  const next = await screen.findByRole('button', { name: 'Continue' })
  expect(next).toBeDisabled()
  fireEvent.change(screen.getByLabelText(/call you/), { target: { value: 'Ana' } })
  fireEvent.click(screen.getByLabelText(/Spanish/))
  fireEvent.click(screen.getByLabelText(/French/))
  fireEvent.click(next)

  const spanish = await screen.findByRole('region', { name: 'Spanish' })
  expect(screen.getByRole('region', { name: 'French' })).toBeInTheDocument()
  expect(spanish).toHaveTextContent('Spanish dictionary')
  expect(spanish).toHaveTextContent('CC BY-SA 4.0')
  expect(requests).toEqual([
    { path: '/api/learners', body: { name: 'Ana', languages: ['es', 'fr'] } },
  ])

  fireEvent.click(within(spanish).getByRole('button', { name: 'Agree and download 103 MB' }))
  expect(await screen.findByRole('progressbar')).toHaveAttribute('value', '0.4')
  expect(requests[1]).toEqual({ path: '/api/languages/es/install', body: { agreed: true } })
  // Only one language installs at a time.
  expect(screen.getByRole('button', { name: /Agree/ })).toBeDisabled()
})

test('a failed download says why and can be tried again', async () => {
  learning('es')
  const installation = { state: 'failed', step: 'Check your connection.', fraction: 0 } as const
  languages = [makeLanguage('es', 'Spanish', { installation })]
  renderApp()
  expect(await screen.findByRole('alert')).toHaveTextContent('Check your connection.')
  expect(screen.getByRole('button', { name: /Agree/ })).toBeEnabled()
})

test('an installed language can be searched, with links to the research', async () => {
  learning('es')
  languages = [makeLanguage('es', 'Spanish', { installed: true, downloads: [] })]
  passages = [
    {
      collection: 'techniques',
      language: '',
      key: 'active-recall',
      title: 'Active recall',
      text: 'Try to remember.',
      matched_text: 'Try to remember.',
      score: 1,
      sources: [
        {
          id: 'maie-2025',
          authors: 'Maie et al.',
          year: 2025,
          title: 'Cumulative Testing',
          journal: 'TESOL Quarterly',
          url: 'https://doi.org/10.1002/tesq.3391',
          note: '',
        },
      ],
    },
  ]
  renderApp()
  const box = await screen.findByLabelText('Your question')
  fireEvent.change(box, { target: { value: 'why test myself' } })
  fireEvent.click(screen.getByRole('button', { name: 'Search' }))
  expect(await screen.findByRole('link', { name: 'Maie et al. (2025)' })).toHaveAttribute(
    'href',
    'https://doi.org/10.1002/tesq.3391',
  )
})

test('explains how to start the server when it is unreachable', async () => {
  vi.stubGlobal('fetch', async () => {
    throw new TypeError('Failed to fetch')
  })
  renderApp()
  expect(await screen.findByRole('alert')).toHaveTextContent('uv run coach serve')
})
