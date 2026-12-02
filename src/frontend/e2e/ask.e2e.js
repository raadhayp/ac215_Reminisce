// Ask: a suggested question gets a grounded answer in mock mode, and a citation opens the memory.
import { expect, test } from '@playwright/test'
import SUGGESTIONS from '../src/tabs/askSuggestions.json' with { type: 'json' }
import { FAMILY, expectAccessible, openFamily, openTab } from './helpers.js'

test('a suggested question gets a grounded answer and a citation opens the memory', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' }) // axe must not measure a card mid-fade
  await openFamily(page)
  await openTab(page, /ask/i)
  const question = SUGGESTIONS[FAMILY][0]
  await page.getByRole('button', { name: question, exact: true }).click()

  const answer = page.getByRole('article', { name: 'Answer' })
  await expect(answer).toBeVisible()
  await expect(answer.getByText("From your family's memories")).toBeVisible()
  const citations = answer.getByRole('listitem').getByRole('button')
  expect(await citations.count()).toBeGreaterThan(0)
  await expectAccessible(page)

  const title = (await citations.first().innerText()).trim()
  await citations.first().click()
  const sheet = page.getByRole('dialog', { name: title })
  await expect(sheet).toBeVisible()
  await expect(sheet.getByText('what the family told us')).toBeVisible()
  await expectAccessible(page)
  await sheet.getByRole('button', { name: 'Close' }).click()
  await expect(sheet).toBeHidden()
})

test('a question about nothing in the memories says no memory was found', async ({ page }) => {
  await openFamily(page)
  await openTab(page, /ask/i)
  await page.getByRole('textbox', { name: 'Your question' }).fill('How do I fix a flat bicycle tire?')
  await page.getByRole('textbox', { name: 'Your question' }).press('Enter')
  const answer = page.getByRole('article', { name: 'Answer' })
  await expect(answer.getByText('No memory found')).toBeVisible()
  await expect(answer).toContainText("I don't have a memory about that yet.")
})
