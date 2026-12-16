import { expect, test } from '@playwright/test'

test('without a model there is still an exercise', async ({ page }) => {
  await page.goto('/')
  await page.getByLabel(/call you/).fill('Beto')
  await page.getByLabel(/Esperanto/).check()
  await page.getByRole('button', { name: 'Continue' }).click()
  await page.getByRole('button', { name: /Agree and download/ }).click()

  await page.getByRole('link', { name: 'Start practising' }).click()
  await page.getByRole('button', { name: 'Start grammar practice' }).click()
  await expect(page.getByText('it uses ready-made examples')).toBeVisible()
  await page.getByLabel(/A cat is big/).fill('Kato estas granda')
  await page.getByLabel(/Cats/).fill('La katoj')
  await page.getByRole('button', { name: 'Check answers' }).click()
  await expect(page.getByText('You got 1 of 2 right. 1 couldn’t be checked.')).toBeVisible()
  await page.getByText('How this was made', { exact: true }).click()
  await expect(page.getByText('used a backup').first()).toBeVisible()
})
