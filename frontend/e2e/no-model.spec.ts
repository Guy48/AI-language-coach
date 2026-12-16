import { expect, test } from '@playwright/test'

test('without a model you can still set up, skip the test, practise and see progress', async ({
  page,
}) => {
  await page.goto('/')
  await page.getByLabel(/call you/).fill('Beto')
  await page.getByLabel(/Esperanto/).check()
  await page.getByRole('button', { name: 'Continue' }).click()
  await page.getByRole('button', { name: /Agree and download/ }).click()

  await page.getByRole('button', { name: 'Start grammar practice' }).click()
  await page.getByLabel(/A cat is big/).fill('Kato estas granda')
  await page.getByRole('button', { name: 'Check answers' }).click()
  await expect(page.getByText('You got 1 of 3 right.')).toBeVisible()
  await page.getByText('How this was made').click()
  await expect(page.getByText('used a backup').first()).toBeVisible()
  await page.getByRole('button', { name: 'Choose the next exercise' }).click()

  await page.getByRole('button', { name: 'Start conversation' }).click()
  await expect(page.getByRole('alert')).toContainText('needs a language model')

  await page.getByRole('link', { name: 'Progress' }).click()
  await expect(page.getByText('1 in total')).toBeVisible()
})
