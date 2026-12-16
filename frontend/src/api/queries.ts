import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import createClient from 'openapi-fetch'

import type { components, paths } from './schema'

type Schemas = components['schemas']
export type Language = Schemas['LanguageOut']
export type Learner = Schemas['LearnerOut']
export type Level = Schemas['LevelIn']['level']
export type Source = Schemas['SourceOut']
export type ExerciseType = Schemas['ExerciseTypeOut']
export type Exercise = Schemas['ExerciseOut']
export type Step = Schemas['StepOut']
export type Verdict = Schemas['Verdict']
export type Progress = Schemas['ProgressOut']

const api = createClient<paths>()

/** Returns the data, or throws the server's explanation. */
async function unwrap<T>(
  request: Promise<{ data?: T; error?: unknown; response: Response }>,
): Promise<T> {
  const { data, error, response } = await request
  if (response.ok) return data as T
  // There is no explanation when the server isn't running.
  const detail = (error as { detail?: unknown } | undefined)?.detail
  throw new Error(
    typeof detail === 'string' ? detail : 'The server had a problem. Check that it’s running.',
  )
}

export function useLearners() {
  return useQuery({ queryKey: ['learners'], queryFn: () => unwrap(api.GET('/api/learners')) })
}

export function useCreateLearner() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (body: Schemas['LearnerIn']) => unwrap(api.POST('/api/learners', { body })),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['learners'] }),
  })
}

/** Changes the level in a language, or starts learning it. */
export function useSetLevel(learnerId: number) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ language, level }: { language: string; level: Level }) =>
      unwrap(
        api.PUT('/api/learners/{learner_id}/languages/{language}', {
          params: { path: { learner_id: learnerId, language } },
          body: { level },
        }),
      ),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['learners'] }),
  })
}

export function useLanguages() {
  return useQuery({
    queryKey: ['languages'],
    queryFn: () => unwrap(api.GET('/api/languages')),
    // Follows an installation while it runs.
    refetchInterval: (query) =>
      query.state.data?.some((language) => language.installation?.state === 'running')
        ? 1000
        : false,
  })
}

/** Only call this after the user has seen the downloads and agreed to them. */
export function useInstallLanguage() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (code: string) =>
      unwrap(
        api.POST('/api/languages/{code}/install', {
          params: { path: { code } },
          body: { agreed: true },
        }),
      ),
    onSettled: () => queryClient.invalidateQueries({ queryKey: ['languages'] }),
  })
}

export function useProgress(learnerId: number, language: string) {
  return useQuery({
    queryKey: ['progress', language],
    queryFn: () =>
      unwrap(
        api.GET('/api/learners/{learner_id}/languages/{language}/progress', {
          params: { path: { learner_id: learnerId, language } },
        }),
      ),
  })
}

export function useAsk(learnerId: number, language: string) {
  return useMutation({
    mutationFn: (question: string) =>
      unwrap(
        api.POST('/api/learners/{learner_id}/questions', {
          params: { path: { learner_id: learnerId } },
          body: { language, question },
        }),
      ),
  })
}

export function useExerciseTypes() {
  return useQuery({
    queryKey: ['exercise-types'],
    queryFn: () => unwrap(api.GET('/api/exercise-types')),
  })
}

export function useStartExercise(learnerId: number) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (body: { language: string; type: string }) =>
      unwrap(
        api.POST('/api/learners/{learner_id}/exercises', {
          params: { path: { learner_id: learnerId } },
          body,
        }),
      ),
    onMutate: () => queryClient.removeQueries({ queryKey: ['run'] }),
  })
}

/** Follows an exercise while the agents make it. */
export function useRun(learnerId: number, enabled: boolean) {
  return useQuery({
    queryKey: ['run'],
    queryFn: () =>
      unwrap(
        api.GET('/api/learners/{learner_id}/run', {
          params: { path: { learner_id: learnerId } },
        }),
      ),
    enabled,
    refetchOnWindowFocus: false,
    refetchInterval: (query) => (query.state.data?.state === 'running' ? 700 : false),
  })
}

export function useAnswer(learnerId: number, exerciseId: number) {
  return useMutation({
    mutationFn: (answers: string[]) =>
      unwrap(
        api.POST('/api/learners/{learner_id}/exercises/{exercise_id}/answers', {
          params: { path: { learner_id: learnerId, exercise_id: exerciseId } },
          body: { answers },
        }),
      ),
  })
}
