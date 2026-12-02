// Review flow: a family member confirms a detail a model suggested; it becomes a verified fact.
import { expect, test } from '@playwright/test'
import { expectAccessible, openFamily, openTab } from './helpers.js'

const escape = (text) => text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')

/** The verified-fact count on a memory's card in Memories. */
async function verifiedCount(page, title) {
  await openTab(page, /memories/i)
  const card = page
    .getByRole('region', { name: 'Memories' })
    .getByRole('button', { name: new RegExp(escape(title)) })
    .first()
  return Number((await card.getByTitle('Verified').first().innerText()).trim().split(/\s/)[0])
}

test('confirming an unverified detail shows it as verified in Memories', async ({ page }) => {
  await openFamily(page)
  await openTab(page, /review/i)
  const facts = page.getByRole('region', { name: 'Details the models suggested' }).getByRole('article')
  await expect(facts.first()).toBeVisible()
  const fact = facts.first()
  const title = (await fact.locator('.review__memory').innerText()).trim()
  const claim = (await fact.getByText(/thinks|mentions|read this/).innerText()).trim()
  const before = await verifiedCount(page, title)

  await openTab(page, /review/i)
  await page.getByLabel('Who is reviewing?').selectOption({ index: 1 })
  await expectAccessible(page)
  const same = page.getByRole('article', { name: claim })
  const queued = await same.count()
  await same.first().getByRole('button', { name: 'Confirm' }).click()
  await expect(page.getByText('Confirmed. It is now a verified fact.')).toBeVisible()
  await expect(same).toHaveCount(queued - 1) // it left the queue

  await expect.poll(() => verifiedCount(page, title)).toBe(before + 1)
})
