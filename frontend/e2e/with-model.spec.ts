import { expect, test, type Page } from '@playwright/test'

// Set SHOTS to a folder to save a picture of every screen.
async function shot(page: Page, name: string) {
  if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/${name}.png`, fullPage: true })
}

async function start(page: Page, exercise: string) {
  await page.goto('/')
  await page.getByRole('button', { name: `Start ${exercise}` }).click()
}

test('a new learner chooses a language, agrees to the download and takes the test', async ({ page }) => {
  await page.goto('/')
  await page.getByLabel(/call you/).fill('Ana')
  await page.getByLabel(/Esperanto/).check()
  await shot(page, '01-welcome')
  await page.getByRole('button', { name: 'Continue' }).click()

  await expect(page.getByRole('heading', { name: 'Get the materials for Esperanto' })).toBeVisible()
  await shot(page, '02-permission')
  await page.getByRole('button', { name: /Agree and download/ }).click()

  await page.getByRole('button', { name: 'Take the test' }).click()
  await page.getByLabel('kato', { exact: true }).check()
  await shot(page, '03-test-words')
  await page.getByRole('button', { name: 'Go on to grammar' }).click()
  await page.getByLabel('Not sure').check()
  await page.getByRole('button', { name: 'See my level' }).click()
  await expect(page.getByRole('heading', { name: 'You’re around A1' })).toBeVisible()
  await shot(page, '04-level')
  await page.getByRole('button', { name: 'Start practising' }).click()
  await expect(page.getByRole('button', { name: 'Take the test' })).toBeHidden()
  await shot(page, '05-practise')
})

test('a word review is filled in inside the sentence', async ({ page }) => {
  await start(page, 'word review')
  const gaps = page.getByRole('textbox')
  await gaps.first().fill('estas')
  await shot(page, '06-word-review')
  await page.getByRole('button', { name: 'Check answers' }).click()
  await expect(page.getByText(/You got \d of \d right/)).toBeVisible()
  await shot(page, '07-word-review-checked')
})

test('a grammar practice shows corrections above the answer', async ({ page }) => {
  await start(page, 'grammar practice')
  await page.getByLabel(/A cat is big/).fill('kato estas granda')
  await page.getByLabel(/A house is big/).fill('la domo estas granda')
  await page.getByLabel(/Cats are big/).fill('kato estas granda')
  await page.getByRole('button', { name: 'Check answers' }).click()
  await expect(page.getByText('You got 2 of 3 right.')).toBeVisible()
  await expect(page.locator('ruby', { hasText: 'kato estas granda' }).locator('rt')).toHaveText(
    'Katoj estas granda',
  )
  await page.getByText('How this was made').click()
  await expect(page.getByRole('heading', { name: 'Retrieval agent' })).toBeVisible()
  await page.getByText('Why this works').click()
  await expect(page.getByRole('link', { name: 'Li & Sun (2024)' })).toBeVisible()
  await shot(page, '08-grammar-checked')
})

test('reading', async ({ page }) => {
  await start(page, 'read and understand')
  await expect(page.getByText('What size is the cat?')).toBeVisible()
  await page.getByLabel(/What size/).fill('big')
  await page.getByRole('button', { name: 'Check answers' }).click()
  await expect(page.getByText('You got 1 of 3 right.')).toBeVisible()
  await shot(page, '09-reading')
})

test('a conversation with goals, marked at the end', async ({ page }) => {
  await start(page, 'conversation')
  for (const message of ['Saluton! Mi volas du kato.', 'Ĉu la kato estas granda?']) {
    await page.getByRole('textbox').fill(message)
    await page.getByRole('button', { name: 'Send' }).click()
    await expect(page.getByText(message)).toBeVisible()
    await expect(page.getByRole('textbox')).toHaveValue('')
  }
  await shot(page, '10-conversation')
  await page.getByRole('button', { name: 'Finish and get feedback' }).click()
  await expect(page.getByText('You reached 1 of 2 goals.')).toBeVisible()
  await expect(page.locator('ruby rt')).toHaveText('du katoj')
  await shot(page, '11-conversation-feedback')
})

test('writing twice and comparing', async ({ page }) => {
  await start(page, 'write and improve')
  await page.getByRole('textbox').fill('Mi havas du kato. Kato estas granda. Domo estas granda.')
  await page.getByRole('button', { name: 'Get feedback' }).click()
  await expect(page.getByText('Now write it again')).toBeVisible()
  await shot(page, '12-writing-first')
  await page.getByRole('textbox').fill('Mi havas du katoj. Kato estas granda.')
  await page.getByRole('button', { name: 'Get feedback on version 2' }).click()
  await expect(page.getByText('You went from 1 mistake to no mistakes.')).toBeVisible()
  await shot(page, '13-writing-second')
})

test('progress adds up, and the back button works', async ({ page }) => {
  await page.goto('/')
  await page.getByRole('link', { name: 'Progress' }).click()
  await expect(page.getByRole('heading', { name: /Around A1 in Esperanto/ })).toBeVisible()
  await expect(page.getByText('6 in total')).toBeVisible()
  await expect(page.getByRole('meter', { name: 'Plural nouns' })).toBeVisible()
  await shot(page, '14-progress')
  await page.goBack()
  await expect(page.getByRole('link', { name: 'Practise' })).toHaveAttribute('aria-current', 'page')
})

test('settings change the model and the local-only switch explains itself', async ({ page }) => {
  await page.goto('/#settings')
  const learning = page.getByRole('listitem').filter({ hasText: 'Learning agent' })
  await learning.getByLabel('Provider').selectOption('ollama')
  await expect(learning.getByLabel('Model')).toHaveValue('qwen3.5:2b')
  await learning.getByRole('button', { name: 'Save', exact: true }).click()
  await expect(learning.getByRole('button', { name: 'Save', exact: true })).toBeDisabled()
  const localOnly = page.getByLabel(/Only use this computer/)
  await localOnly.click()
  await expect(localOnly).toBeChecked()
  await expect(page.getByText(/this model can’t be used/)).toHaveCount(3)
  await shot(page, '15-settings')
  await learning.getByRole('button', { name: 'Save for all' }).click()
  await expect(page.getByText(/this model can’t be used/)).toHaveCount(0)
  for (const provider of await page.getByLabel('Provider').all()) {
    await expect(provider).toHaveValue('ollama')
  }
  await localOnly.click()
  await expect(localOnly).not.toBeChecked()
})

test('it fits a phone, and has a dark theme', async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 740 })
  for (const name of ['practise', 'progress', 'ask', 'settings']) {
    await page.goto(`/#${name}`)
    await expect(page.locator('.sheet').first()).toBeVisible()
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    )
    expect(overflow, `${name} scrolls sideways`).toBe(0)
  }
  await page.goto('/#progress')
  await shot(page, '16-phone')
  await page.setViewportSize({ width: 1000, height: 800 })
  await page.emulateMedia({ colorScheme: 'dark' })
  await shot(page, '17-dark')
})
