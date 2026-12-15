import { useQuery } from '@tanstack/react-query'

import { api } from './api/client'

function ServerStatus() {
  const health = useQuery({
    queryKey: ['health'],
    queryFn: async () => {
      const { data } = await api.GET('/api/health')
      if (!data) throw new Error('The server did not answer')
      return data
    },
  })

  if (health.isPending) return <p role="status">Connecting to the server…</p>
  if (health.isError) {
    return (
      <p role="alert">
        Can’t reach the server. Start it with <code>uv run coach serve</code> in the backend folder.
      </p>
    )
  }
  return <p role="status">Connected to server {health.data.version}</p>
}

export default function App() {
  return (
    <main className="mx-auto max-w-2xl space-y-4 p-8">
      <h1 className="text-3xl font-semibold">Language Coach</h1>
      <ServerStatus />
    </main>
  )
}
