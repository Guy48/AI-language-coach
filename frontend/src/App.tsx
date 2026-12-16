import { useLanguages, useLearners } from './api/queries'
import { Home } from './components/Home'
import { Welcome } from './components/Welcome'

function Content() {
  const learners = useLearners()
  const languages = useLanguages()

  if (learners.isPending || languages.isPending) {
    return <p role="status">Connecting to the server…</p>
  }
  if (!learners.data || !languages.data) {
    return (
      <p role="alert">
        Can’t reach the server. Start it with <code>uv run coach serve</code> in the backend folder.
      </p>
    )
  }
  const learner = learners.data[0]
  return learner ? (
    <Home learner={learner} languages={languages.data} />
  ) : (
    <Welcome languages={languages.data} />
  )
}

export default function App() {
  return (
    <main className="mx-auto max-w-2xl space-y-6 p-8">
      <h1 className="text-3xl font-semibold">Language Coach</h1>
      <Content />
    </main>
  )
}
