import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, within } from '@testing-library/react'
import { beforeEach, expect, test, vi } from 'vitest'

import type { ExerciseType, Language, Run, Step, Verdict } from '../api/queries'
import { Practice } from './Practice'

const source = {
  id: 'li-sun-2024',
  authors: 'Li & Sun',
  year: 2024,
  title: 'Explicit instruction',
  journal: 'Foreign Language Annals',
  url: 'https://doi.org/10.1111/flan.12726',
  note: '',
}
const type: ExerciseType = {
  key: 'grammar_practice',
  name: 'Grammar practice',
  summary: 'Read a rule, then translate.',
  uses_agents: true,
  techniques: [
    {
      number: 8,
      key: 'explicit-instruction',
      name: 'Explicit instruction (direct grammar teaching)',
      what: 'Explain the rule.',
      why: 'Rules help.',
      sources: [source],
    },
  ],
}
const spanish: Language = {
  code: 'es',
  name: 'Spanish',
  native_name: 'Español',
  installed: true,
  downloads: [],
  installation: null,
}

function step(agent: string, action: Step['action'], summary: string, detail = {}): Step {
  return { agent, action, summary, detail, duration_ms: 1500 }
}

const running: Run = {
  id: 'run-1',
  state: 'running',
  steps: [step('learning', 'model', 'Choosing a topic')],
  exercise: null,
  error: null,
}
const done: Run = {
  ...running,
  state: 'done',
  steps: [...running.steps, step('code', 'check', 'The exercise passed every check')],
  exercise: {
    id: 7,
    type: 'grammar_practice',
    language: 'es',
    intro: 'Use estar for places.',
    reason: 'Ser and estar is a good next step.',
    tasks: [
      { prompt: 'Translate: I am in Madrid', hint: '' },
      { prompt: 'Translate: I am tired', hint: '' },
      { prompt: 'Translate: She is here', hint: '' },
    ],
    tip: 'Clear rules help.',
    sources: [source],
  },
}
const verdicts: Verdict[] = [
  verdict(false, 'estoy en Madrid', 'Use estar for places.'),
  verdict(true, 'Estoy cansado', ''),
  verdict(null, 'Está aquí', 'This couldn’t be checked.'),
]

function verdict(correct: boolean | null, expected: string, explanation: string): Verdict {
  return { correct, expected, explanation, category: 'grammar', recall: null }
}

let runs: Run[]
let requests: { path: string; body: unknown }[]

beforeEach(() => {
  runs = [running, done]
  requests = []
  vi.stubGlobal('fetch', async (request: Request) => {
    const { pathname: path } = new URL(request.url)
    if (request.method === 'POST') requests.push({ path, body: await request.json() })
    if (path === '/api/exercise-types') return Response.json([type])
    if (path === '/api/learners/1/exercises') return Response.json(runs[0], { status: 202 })
    if (path === '/api/learners/1/runs/run-1') return Response.json(runs[runs.length - 1])
    if (path === '/api/learners/1/exercises/7/answers') {
      const steps = [...done.steps, step('evaluation', 'model', 'Grading 2 answers')]
      return Response.json({ verdicts, steps })
    }
    return Response.json({ detail: 'Not found' }, { status: 404 })
  })
})

function renderPractice(languages = [spanish]) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(
    <QueryClientProvider client={client}>
      <Practice learnerId={1} languages={languages} />
    </QueryClientProvider>,
  )
}

test('a practice from choosing to feedback', async () => {
  renderPractice()
  fireEvent.click(await screen.findByRole('button', { name: 'Start grammar practice' }))
  expect(await screen.findByText(/Choosing a topic/)).toBeInTheDocument()
  expect(requests[0].body).toEqual({ language: 'es', type: 'grammar_practice' })

  fireEvent.change(await screen.findByLabelText(/I am in Madrid/), {
    target: { value: 'soy en Madrid' },
  })
  fireEvent.change(screen.getByLabelText(/I am tired/), { target: { value: 'Estoy cansado' } })
  fireEvent.click(screen.getByRole('button', { name: 'Check answers' }))

  expect(await screen.findByText('You got 1 of 3 right.')).toBeInTheDocument()
  expect(requests[1].body).toEqual({ answers: ['soy en Madrid', 'Estoy cansado', ''] })
  const [wrong, right, unchecked] = screen
    .getAllByRole('listitem')
    .filter((item) => within(item).queryByRole('textbox'))
  expect(wrong).toHaveTextContent('Not quite. Answer: estoy en Madrid')
  expect(right).toHaveTextContent('Correct.')
  expect(right).not.toHaveTextContent('Answer:')
  expect(unchecked).toHaveTextContent('Not checked. Example answer: Está aquí')
  expect(screen.getByText(/Grading 2 answers/)).toBeInTheDocument()
  expect(screen.getAllByRole('link', { name: 'Li & Sun (2024)', hidden: true })[0]).toHaveAttribute(
    'href',
    source.url,
  )

  fireEvent.click(screen.getByRole('button', { name: 'Practise again' }))
  expect(await screen.findByRole('button', { name: 'Start grammar practice' })).toBeEnabled()
})

test('a failed run explains itself and can be tried again', async () => {
  runs = [{ ...running, state: 'failed', error: 'There are no words to review yet.' }]
  renderPractice()
  fireEvent.click(await screen.findByRole('button', { name: 'Start grammar practice' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('no words to review')
  expect(screen.getByRole('button', { name: 'Start grammar practice' })).toBeEnabled()
})

test('the language can be chosen when there are several', async () => {
  renderPractice([spanish, { ...spanish, code: 'fr', name: 'French' }])
  fireEvent.change(await screen.findByLabelText('Language'), { target: { value: 'fr' } })
  fireEvent.click(await screen.findByRole('button', { name: 'Start grammar practice' }))
  await screen.findByText(/Choosing a topic/)
  expect(requests[0].body).toEqual({ language: 'fr', type: 'grammar_practice' })
})
