import { expect, test, type Page } from '@playwright/test'

// Set SHOTS to a folder to save a picture of every screen.
async function shot(page: Page, name: string) {
  if (process.env.SHOTS) {
    await page.screenshot({ path: `${process.env.SHOTS}/${name}.png`, fullPage: true })
  }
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
  await expect(page.getByRole('heading', { name: 'Choose an exercise' })).toBeVisible()
  await shot(page, '3-exercises')
})

test('a word review is filled in inside the sentence', async ({ page }) => {
  await page.goto('/')
  await page.getByRole('button', { name: 'Start word review' }).click()
  await page.getByRole('textbox').first().fill('estas')
  await page.getByRole('button', { name: 'Check answers' }).click()
  await expect(page.getByText(/You got \d of \d right/)).toBeVisible()
})

test('a grammar practice is corrected, explained and shows how it was made', async ({ page }) => {
  await page.goto('/')
  await page.getByRole('button', { name: 'Start grammar practice' }).click()
  await page.getByLabel(/A cat is big/).fill('kato estas granda')
  await page.getByLabel(/A house is big/).fill('la domo estas granda')
  await page.getByLabel(/Cats are big/).fill('kato estas granda')
  await page.getByRole('button', { name: 'Check answers' }).click()
  await expect(page.getByText('You got 2 of 3 right.')).toBeVisible()
  await expect(page.locator('ruby rt')).toHaveText('Katoj estas granda')
  await shot(page, '4-grammar')

  await page.getByText('Why this works').click()
  await expect(page.getByRole('link', { name: 'Li & Sun (2024)' })).toBeVisible()
  await page.getByText('Why this works').click()
  await page.getByText('How this was made').click()
  await expect(page.getByRole('heading', { name: 'Retrieval agent' })).toBeVisible()
  await shot(page, '5-how-it-was-made')

  await page.getByRole('button', { name: 'Choose the next exercise' }).click()
  await page.getByRole('button', { name: 'Start read and understand' }).click()
  await expect(page.getByText('What size is the cat?')).toBeVisible()
})

test('the knowledge base answers questions, and the level can be changed', async ({ page }) => {
  await page.goto('/')
  await page.getByRole('button', { name: 'Ask' }).click()
  await page.getByLabel('Your question').fill('material at gradually separated time intervals')
  await page.getByRole('button', { name: 'Search' }).click()
  await expect(page.getByRole('heading', { name: /Spaced repetition/ })).toBeVisible()
  await shot(page, '6-ask')

  await page.getByLabel('Your level').selectOption('B1')
  await page.waitForResponse((response) => response.url().endsWith('/api/learners'))
  await page.reload()
  await expect(page.getByLabel('Your level')).toHaveValue('B1')
})
