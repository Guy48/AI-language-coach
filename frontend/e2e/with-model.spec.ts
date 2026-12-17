import { expect, test, type Page } from '@playwright/test'

// Set SHOTS to a folder to save a picture of every screen.
async function shot(page: Page, name: string) {
  if (process.env.SHOTS) {
    await page.screenshot({ path: `${process.env.SHOTS}/${name}.png`, fullPage: true })
  }
}

function tab(page: Page, name: string) {
  return page.getByRole('navigation').getByRole('link', { name })
}

test('a new learner chooses a language and agrees to the download', async ({ page }) => {
  await page.goto('/')
  await page.getByLabel(/call you/).fill('Ana')
  await page.getByLabel(/Esperanto/).check()
  await shot(page, '1-welcome')
  await page.getByRole('button', { name: 'Continue' }).click()

  await expect(page.getByRole('heading', { name: 'Get the materials for Esperanto' })).toBeVisible()
  await shot(page, '2-permission')
  await page.getByRole('button', { name: /Agree and download/ }).click()
  await expect(page.getByText('Ready for your first Esperanto exercise?')).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Saluton, Ana!' })).toBeVisible()
})

test('the chosen language is remembered, and needs its own download', async ({ page }) => {
  await page.goto('/')
  await page.getByRole('combobox', { name: 'Language' }).selectOption('Ido')
  await expect(page.getByRole('heading', { name: 'Get the materials for Ido' })).toBeVisible()
  await page.reload()
  await expect(page.getByRole('heading', { name: 'Get the materials for Ido' })).toBeVisible()
  await page.getByRole('combobox', { name: 'Language' }).selectOption('Esperanto')
  await expect(page.getByRole('link', { name: 'Start practising' })).toBeVisible()
})

test('every exercise says why it works, and can be left again', async ({ page }) => {
  await page.goto('/')
  await page.getByRole('link', { name: 'Start practising' }).click()
  await expect(page.getByText('Why it works:')).toHaveCount(3)
  await expect(page.getByRole('link', { name: 'Kim & Webb (2022)' })).toBeVisible()
  await shot(page, '3-practise')

  await page.getByRole('button', { name: 'Start word review' }).click()
  await page.getByRole('textbox').first().fill('estas')
  await page.getByRole('link', { name: 'Back to home' }).click()
  await expect(page.getByRole('heading', { name: 'Saluton, Ana!' })).toBeVisible()
  await page.goBack()
  await expect(page.getByRole('button', { name: 'Start word review' })).toBeVisible()
})

test('a grammar practice is corrected, explained and shows how it was made', async ({ page }) => {
  await page.goto('/#practise')
  // Slowed down, to see the loading screen.
  await page.route('**/run', async (route) => {
    await new Promise((resolve) => setTimeout(resolve, 1000))
    await route.continue()
  })
  await page.getByRole('button', { name: 'Start grammar practice' }).click()
  await expect(page.getByRole('progressbar')).toBeVisible()
  await expect(page.getByText('coach_')).toHaveCount(0)
  await shot(page, '4-loading')

  const check = page.getByRole('button', { name: 'Check answers' })
  await expect(check).toBeDisabled()
  await page.getByLabel(/A cat is big/).fill('kato estas granda')
  await page.getByLabel(/A cat is big/).press('Enter')
  await expect(page.getByLabel(/A house is big/)).toBeFocused()
  await expect(page.getByText('Empty answers count as wrong.')).toBeVisible()
  await page.getByLabel(/A house is big/).fill('la domo estas granda')
  await page.getByLabel(/Cats are big/).fill('kato estas granda')
  await page.getByRole('button', { name: 'Check answers' }).click()
  await expect(page.getByText('You got 2 of 3 right.')).toBeVisible()
  await expect(page.locator('ruby rt')).toHaveText('Katoj estas granda')
  await shot(page, '5-grammar')
  await page.getByText('How this was made').click()
  await expect(page.getByRole('heading', { name: 'Retrieval agent' })).toBeVisible()
  await shot(page, '6-how-it-was-made')

  await page.getByRole('button', { name: 'Next exercise' }).click()
  await page.getByRole('button', { name: 'Start read and understand' }).click()
  await expect(page.getByText('What size is the cat?')).toBeVisible()
})

test('the home screen shows the progress, and the level can be changed', async ({ page }) => {
  await page.goto('/')
  await expect(page.getByText('Exercises done')).toBeVisible()
  await expect(page.getByText('67%')).toBeVisible()
  await expect(page.getByText('Plural nouns')).toBeVisible()
  await shot(page, '7-home')
  await page.emulateMedia({ colorScheme: 'dark' })
  await shot(page, '8-home-dark')
  await page.setViewportSize({ width: 390, height: 844 })
  await shot(page, '9-home-phone')

  await page.getByLabel('Your level').selectOption('B1')
  await page.waitForResponse((response) => response.url().endsWith('/api/learners'))
  await page.reload()
  await expect(page.getByLabel('Your level')).toHaveValue('B1')
})

test('a word review is graded, and says when another form is needed', async ({ page }) => {
  // The test before this one chose B1. Every word in this tiny language is A1.
  await page.goto('/')
  const saved = page.waitForResponse((response) => response.request().method() === 'PUT')
  await page.getByLabel('Your level').selectOption('A1')
  await saved

  await page.getByRole('link', { name: 'Start practising' }).click()
  await page.getByRole('button', { name: 'Start word review' }).click()
  const gaps = page.getByRole('textbox')
  await expect(gaps).toHaveCount(3)
  await expect(page.getByText('New word: kato = cat')).toBeVisible()
  await gaps.nth(0).fill('estas')
  await gaps.nth(1).fill('katoj')
  await gaps.nth(2).fill('domo')
  await page.getByRole('button', { name: 'Check answers' }).click()
  await expect(page.getByText('You got 1 of 3 right.')).toBeVisible()
  await expect(page.locator('form').getByText('needs another form of it')).toHaveCount(1)
  await expect(page.locator('ruby rt')).toHaveText(['Kato', 'granda'])

  await page.getByRole('link', { name: 'Back to home' }).last().click()
  await expect(page.getByText('Words learning').locator('..')).toContainText('3')
})

test('a question is answered from the notes', async ({ page }) => {
  await page.goto('/')
  await tab(page, 'Ask').click()
  await shot(page, '10-ask')
  await page.getByLabel('Your question').fill('How do I say cats?')
  await page.getByRole('button', { name: 'Ask', exact: true }).click()
  await expect(page.getByText('Add -j to the noun.')).toBeVisible()
  await page.getByText('Plural nouns').click()
  await expect(page.getByText('Add -j to make a noun plural.')).toBeVisible()
  await shot(page, '11-answer')
})

test('a server that isn’t running is reported at the start', async ({ page }) => {
  await page.route('**/api/**', (route) => route.abort())
  await page.goto('/')
  await expect(page.getByText('Connecting to the server')).toBeVisible()
  // The page tries a few times before it gives up.
  await expect(page.getByRole('alert')).toContainText('Can’t reach the server', { timeout: 15_000 })
})

test('a stopped server is reported, and the answers are kept', async ({ page }) => {
  await page.goto('/#practise')
  await page.getByRole('button', { name: 'Start grammar practice' }).click()
  await page.getByLabel(/A cat is big/).fill('Kato estas granda')
  const stopped = { status: 500, body: '' }
  await page.route('**/api/**', (route) => route.fulfill(stopped))
  await page.getByRole('button', { name: 'Check answers' }).click()
  await expect(page.getByRole('alert')).toContainText('Check that it’s running')

  await page.unroute('**/api/**')
  await page.getByRole('button', { name: 'Check answers' }).click()
  await expect(page.getByText('You got 1 of 3 right.')).toBeVisible()
})

test('the progress bar never goes back when a draft is rejected', async ({ page }) => {
  const agents = ['learning', 'retrieval', 'generation', 'code', 'generation', 'generation']
  let seen = 0
  await page.route('**/run', (route) => {
    seen = Math.min(seen + 1, agents.length)
    const steps = agents.slice(0, seen).map((agent) => ({
      agent,
      action: 'check',
      summary: '',
      detail: {},
      duration_ms: 0,
    }))
    return route.fulfill({ json: { state: 'running', exercise: null, error: '', steps } })
  })
  await page.goto('/#practise')
  await page.getByRole('button', { name: 'Start grammar practice' }).click()
  await expect.poll(() => seen).toBe(agents.length)
  await expect(page.getByRole('progressbar')).toHaveAttribute('aria-valuenow', '90')
})
