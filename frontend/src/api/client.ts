import createClient from 'openapi-fetch'

import type { paths } from './schema'

export const api = createClient<paths>({
  baseUrl: window.location.origin,
  // Looked up on each call so tests can replace it.
  fetch: (request) => globalThis.fetch(request),
})
