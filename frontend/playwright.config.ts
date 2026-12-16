import { defineConfig, type PlaywrightTestConfig } from '@playwright/test'

type Server = Exclude<NonNullable<PlaywrightTestConfig['webServer']>, readonly unknown[]>

// Two copies of the app, one with a scripted model and one where every model call fails.
const copies: { name: string; api: number; web: number; env: Record<string, string> }[] = [
  { name: 'with-model', api: 8011, web: 4181, env: {} },
  { name: 'no-model', api: 8012, web: 4182, env: { E2E_NO_MODEL: '1' } },
]

export default defineConfig({
  testDir: './e2e',
  // Each test continues as the same learner, so they run in order.
  workers: 1,
  reporter: 'list',
  use: {
    // Uses a browser that is already installed. Set PW_CHANNEL=chrome on other systems.
    channel: process.env.PW_CHANNEL ?? 'msedge',
    screenshot: 'only-on-failure',
  },
  projects: copies.map(({ name, web }) => ({
    name,
    testMatch: `${name}.spec.ts`,
    use: { baseURL: `http://localhost:${web}` },
  })),
  webServer: copies.flatMap(({ api, web, env }): Server[] => [
    {
      command: 'uv run --project ../backend --directory ../backend python -m tests.e2e_server',
      url: `http://127.0.0.1:${api}/api/languages`,
      env: { ...env, E2E_PORT: String(api) },
      timeout: 60_000,
    },
    {
      // Tests the built app, so run `npm run build` first. `npm run e2e` does.
      command: `npx vite preview --port ${web} --strictPort --bypass-lock`,
      url: `http://localhost:${web}`,
      env: { COACH_API: `http://127.0.0.1:${api}` },
    },
  ]),
})
