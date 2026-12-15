import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import { expect, test, vi } from 'vitest'

import App from './App'

function renderApp() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(
    <QueryClientProvider client={client}>
      <App />
    </QueryClientProvider>,
  )
}

test('shows the server version once connected', async () => {
  vi.stubGlobal('fetch', async () => Response.json({ status: 'ok', version: '1.2.3' }))
  renderApp()
  expect(await screen.findByText('Connected to server 1.2.3')).toBeInTheDocument()
})

test('explains how to start the server when it is unreachable', async () => {
  vi.stubGlobal('fetch', async () => {
    throw new TypeError('Failed to fetch')
  })
  renderApp()
  expect(await screen.findByRole('alert')).toHaveTextContent('uv run coach serve')
})

test('treats a proxy error as unreachable', async () => {
  vi.stubGlobal('fetch', async () => new Response('', { status: 502 }))
  renderApp()
  expect(await screen.findByRole('alert')).toBeInTheDocument()
})
