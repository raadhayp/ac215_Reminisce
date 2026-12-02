// Contributor flow: upload a synthetic photo + voice note, wait for processing, see the memory.
import { expect, test } from '@playwright/test'
import { expectAccessible, openFamily, openTab, silentVoiceNote, syntheticPhoto } from './helpers.js'

test('upload a photo and voice note; it is processed and appears in the graph', async ({ page }) => {
  await openFamily(page)
  await openTab(page, /memories/i)
  const memories = page.getByRole('region', { name: 'Memories' }).getByRole('article')
  await expect(memories.first()).toBeVisible()
  const before = await memories.count()

  await openTab(page, /upload/i)
  await expectAccessible(page)
  await page.getByLabel('Photo').setInputFiles(syntheticPhoto())
  await page.getByLabel('or choose an audio file').setInputFiles(silentVoiceNote())
  await page.getByLabel('Your name').fill('E2E Tester')
  await page.getByLabel('Relationship').fill('test contributor')
  await page.getByLabel(/What is this memory/).fill(
    'An automated test memory: a picnic of coloured squares by an imaginary lake, written by the end-to-end suite.',
  )
  await page.getByLabel(/short caption/i).fill('Test picnic')
  const add = page.getByRole('button', { name: 'Add to the family memories' })
  await expect(add).toBeDisabled() // no permission given yet
  await page.getByRole('checkbox', { name: /Keep and use this memory/ }).check()
  await page.getByRole('button', { name: 'Add to the family memories' }).click()

  await expect(page.getByRole('heading', { name: 'Thank you for sharing this memory' })).toBeVisible()
  await expect(page.getByText('Memory added.')).toBeVisible({ timeout: 90_000 })
  await page.getByRole('button', { name: /See it in Memories/ }).click()
  await expect(memories).toHaveCount(before + 1)
})
