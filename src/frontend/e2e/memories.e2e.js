// Browse and search: the family's memories render, and search shows the retrieved chunk text.
import { expect, test } from '@playwright/test'
import { expectAccessible, openFamily, openTab } from './helpers.js'

test('pick fam-russo and see its memories in the graph', async ({ page }) => {
  await openFamily(page)
  await openTab(page, /memories/i)
  const memories = page.getByRole('region', { name: 'Memories' })
  await expect(memories.getByRole('article').first()).toBeVisible()
  expect(await memories.getByRole('article').count()).toBeGreaterThan(1)
  await expect(memories.getByRole('heading', { level: 3 }).first()).not.toBeEmpty()
  await expectAccessible(page)
})

test('search returns a memory with its retrieved chunk text', async ({ page }) => {
  await openFamily(page)
  await openTab(page, /search/i)
  await page.getByLabel('Search query').fill('a wedding in the rain')
  await page.getByRole('main').getByRole('button', { name: 'Search', exact: true }).click()
  const first = page.getByRole('listitem').filter({ has: page.getByRole('heading', { level: 3 }) }).first()
  await expect(first).toBeVisible()
  await first.getByText('Retrieved chunk text').click()
  await expect(first.locator('pre')).toContainText('Title:')
  await expectAccessible(page)
})
