import { expect, test } from '@playwright/test'

// The tests run in order. They all continue as the learner from the first one.

test('a failed download says why, and can be tried again', async ({ page }) => {
  await page.goto('/')
  await page.getByLabel(/call you/).fill('Beto')
  await page.getByLabel(/Esperanto/).check()
  await page.getByRole('button', { name: 'Continue' }).click()

  const problem = 'Couldn’t download the dictionary.'
  await page.route('**/api/languages', async (route) => {
    const response = await route.fetch()
    const languages = await response.json()
    languages[0].installation = { state: 'failed', step: problem }
    await route.fulfill({ response, json: languages })
  })
  await page.reload()
  await expect(page.getByRole('alert')).toHaveText(problem)

  await page.unroute('**/api/languages')
  await page.getByRole('button', { name: /Agree and download/ }).click()
  await expect(page.getByRole('link', { name: 'Start practising' })).toBeVisible()
  await expect(page.getByRole('alert')).toHaveCount(0)
})

test('without a model there is still an exercise', async ({ page }) => {
  await page.goto('/#practise')
  await page.getByRole('button', { name: 'Start grammar practice' }).click()
  await expect(page.getByText('it uses ready-made examples')).toBeVisible()
  await page.getByLabel(/A cat is big/).fill('Kato estas granda')
  await page.getByLabel(/Cats/).fill('La katoj')
  await page.getByRole('button', { name: 'Check answers' }).click()
  await expect(page.getByText('You got 1 of 2 right. 1 couldn’t be checked.')).toBeVisible()
  await page.getByText('How this was made', { exact: true }).click()
  await expect(page.getByText('used a backup').first()).toBeVisible()
})

test('without a model a question is answered with the closest notes', async ({ page }) => {
  await page.goto('/#ask')
  await page.getByLabel('Your question').fill('How do I make a noun plural?')
  await page.getByRole('button', { name: 'Ask', exact: true }).click()
  await expect(page.getByText('These notes are the closest:')).toBeVisible()
  await expect(page.getByText('Plural nouns')).toBeVisible()
})

test('a model that doesn’t work is explained, and changes nothing', async ({ page }) => {
  await page.goto('/')
  await expect(page.getByText('No AI model is set up yet')).toBeVisible()
  await page.getByRole('link', { name: 'Choose a model' }).click()
  await page.getByLabel('API key').fill('wrong')
  await page.getByRole('button', { name: 'Use this model' }).click()
  await expect(page.getByRole('alert')).toContainText('The model is switched off for this test.')
  await expect(page.getByText('Not ready, the key is missing')).toBeVisible()
})
