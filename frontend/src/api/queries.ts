import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { api } from './client'
import type { components } from './schema'

export type Language = components['schemas']['LanguageOut']
export type Learner = components['schemas']['LearnerOut']
export type Passage = components['schemas']['PassageOut']
export type ExerciseType = components['schemas']['ExerciseTypeOut']
export type Exercise = components['schemas']['ExerciseOut']
export type Run = components['schemas']['RunOut']
export type Step = components['schemas']['StepOut']
export type Verdict = components['schemas']['Verdict']
export type Fix = components['schemas']['Fix']
export type Result = components['schemas']['ResultOut']
export type Turn = components['schemas']['Turn']
export type StartingTest = components['schemas']['TestOut']
export type Estimate = components['schemas']['EstimateOut']
export type Progress = components['schemas']['ProgressOut']
export type Provider = components['schemas']['ProviderOut']
export type ModelSettings = components['schemas']['ModelSettingsOut']
export type AgentModel = components['schemas']['AgentOut']
export type AgentRole = components['schemas']['AgentRole']

/** Unwraps a reply, turning the server's explanation into the error message. */
async function unwrap<T>(request: Promise<{ data?: T; error?: unknown }>): Promise<T> {
  const { data, error } = await request
  if (data !== undefined) return data
  const detail = (error as { detail?: unknown } | undefined)?.detail
  throw new Error(typeof detail === 'string' ? detail : 'Something went wrong. Try again.')
}

export function useLearners() {
  return useQuery({ queryKey: ['learners'], queryFn: () => unwrap(api.GET('/api/learners')) })
}

export function useCreateLearner() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (body: { name: string; languages: string[] }) =>
      unwrap(api.POST('/api/learners', { body })),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['learners'] }),
  })
}

export function useAddLanguage(learnerId: number) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (language: string) =>
      unwrap(
        api.POST('/api/learners/{learner_id}/languages', {
          params: { path: { learner_id: learnerId } },
          body: { language },
        }),
      ),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['learners'] }),
  })
}

export function useLanguages() {
  return useQuery({
    queryKey: ['languages'],
    queryFn: () => unwrap(api.GET('/api/languages')),
    refetchInterval: (query) => (query.state.data?.some(isInstalling) ? 1000 : false),
  })
}

export function isInstalling(language: Language) {
  return language.installation?.state === 'running'
}

export function useInstallLanguage() {
  const queryClient = useQueryClient()
  return useMutation({
    // Only call this after the user has seen the list of downloads and agreed to it.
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

export function useSearch(question: string, languages: string[]) {
  return useQuery({
    queryKey: ['search', question, languages],
    queryFn: () =>
      unwrap(
        api.GET('/api/knowledge/search', {
          params: { query: { q: question, language: languages, limit: 3 } },
        }),
      ),
    enabled: question !== '',
    staleTime: Infinity,
  })
}

export function useExerciseTypes() {
  return useQuery({
    queryKey: ['exercise-types'],
    queryFn: () => unwrap(api.GET('/api/exercise-types')),
    staleTime: Infinity,
  })
}

export function useStartRun(learnerId: number) {
  return useMutation({
    mutationFn: (body: { language: string; type: string }) =>
      unwrap(
        api.POST('/api/learners/{learner_id}/exercises', {
          params: { path: { learner_id: learnerId } },
          body,
        }),
      ),
  })
}

/** Follows an exercise while the agents make it. */
export function useRun(learnerId: number, runId: string | undefined) {
  return useQuery({
    queryKey: ['run', runId],
    queryFn: () =>
      unwrap(
        api.GET('/api/learners/{learner_id}/runs/{run_id}', {
          params: { path: { learner_id: learnerId, run_id: runId ?? '' } },
        }),
      ),
    enabled: runId !== undefined,
    staleTime: Infinity,
    refetchInterval: (query) => {
      const state = query.state.data?.state
      return query.state.error || (state && state !== 'running') ? false : 700
    },
  })
}

export function useAnswer(learnerId: number, exerciseId: number) {
  const queryClient = useQueryClient()
  return useMutation({
    /** Send no answers for a conversation, which the server already has. */
    mutationFn: (answers: string[]) =>
      unwrap(
        api.POST('/api/learners/{learner_id}/exercises/{exercise_id}/answers', {
          params: { path: { learner_id: learnerId, exercise_id: exerciseId } },
          body: { answers },
        }),
      ),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['progress'] }),
  })
}

export function useSay(learnerId: number, exerciseId: number) {
  return useMutation({
    mutationFn: (text: string) =>
      unwrap(
        api.POST('/api/learners/{learner_id}/exercises/{exercise_id}/chat', {
          params: { path: { learner_id: learnerId, exercise_id: exerciseId } },
          body: { text },
        }),
      ),
  })
}

export function useProgress(learnerId: number, language: string) {
  return useQuery({
    queryKey: ['progress', learnerId, language],
    queryFn: () =>
      unwrap(
        api.GET('/api/learners/{learner_id}/languages/{language}/progress', {
          params: { path: { learner_id: learnerId, language } },
        }),
      ),
  })
}

/** Every test is different, so one is kept until it's finished. */
export function useStartingTest(learnerId: number, language: string) {
  return useQuery({
    queryKey: ['test', learnerId, language],
    queryFn: () =>
      unwrap(
        api.GET('/api/learners/{learner_id}/languages/{language}/test', {
          params: { path: { learner_id: learnerId, language } },
        }),
      ),
    staleTime: Infinity,
    gcTime: 0,
    refetchOnWindowFocus: false,
  })
}

export function useScoreTest(learnerId: number, language: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (body: components['schemas']['TestIn']) =>
      unwrap(
        api.POST('/api/learners/{learner_id}/languages/{language}/test', {
          params: { path: { learner_id: learnerId, language } },
          body,
        }),
      ),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['progress'] })
      void queryClient.invalidateQueries({ queryKey: ['learners'] })
    },
  })
}

export function useProviders() {
  return useQuery({ queryKey: ['providers'], queryFn: () => unwrap(api.GET('/api/providers')) })
}

export function useModels(providerId: string, enabled: boolean) {
  return useQuery({
    queryKey: ['models', providerId],
    queryFn: () =>
      unwrap(
        api.GET('/api/providers/{provider_id}/models', {
          params: { path: { provider_id: providerId } },
        }),
      ),
    enabled,
    retry: false,
    staleTime: 60_000,
  })
}

export function useModelSettings() {
  return useQuery({
    queryKey: ['model-settings'],
    queryFn: () => unwrap(api.GET('/api/settings/models')),
  })
}

export function useSetAgentModel() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async ({ agents, choice }: { agents: AgentRole[]; choice: ModelChoice }) => {
      for (const agent of agents) {
        await unwrap(
          api.PUT('/api/settings/models/agents/{agent}', {
            params: { path: { agent } },
            body: choice,
          }),
        )
      }
    },
    onSettled: () => queryClient.invalidateQueries({ queryKey: ['model-settings'] }),
  })
}

export type ModelChoice = components['schemas']['ChoiceIn']

export function useSetLocalOnly() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (enabled: boolean) =>
      unwrap(api.PUT('/api/settings/models/local-only', { body: { enabled } })),
    onSuccess: (settings) => queryClient.setQueryData(['model-settings'], settings),
  })
}

/** Saves a key, or deletes the stored one when the key is null. */
export function useSetKey(providerId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (key: string | null) => {
      const params = { path: { provider_id: providerId } }
      const { error } = key
        ? await api.PUT('/api/providers/{provider_id}/key', { params, body: { key } })
        : await api.DELETE('/api/providers/{provider_id}/key', { params })
      if (error) throw new Error('The key couldn’t be saved.')
    },
    onSuccess: () =>
      Promise.all(
        ['providers', 'models', 'model-settings'].map((key) =>
          queryClient.invalidateQueries({ queryKey: [key] }),
        ),
      ),
  })
}

export function useCheckModel() {
  return useMutation({
    mutationFn: (body: ModelChoice) => unwrap(api.POST('/api/models/check', { body })),
  })
}
