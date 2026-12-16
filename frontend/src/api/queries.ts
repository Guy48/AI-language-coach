import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { api } from './client'
import type { components } from './schema'

export type Language = components['schemas']['LanguageOut']
export type Learner = components['schemas']['LearnerOut']
export type Passage = components['schemas']['PassageOut']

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
