// Recall sessions: the baseline flow end to end, and the adaptive cue's model note.
import { expect, test } from '@playwright/test'
import { expectAccessible, openFamily, openTab } from './helpers.js'

async function startSession(page, mode) {
  await openFamily(page)
  await openTab(page, /session/i)
  await page.getByRole('radio', { name: mode }).check()
  await page.getByRole('button', { name: 'Start a session' }).click()
  await expect(page.getByText(/Memory \d+ of \d+/)).toBeVisible()
}

test('baseline session: start, reveal a hint, record the outcome, get the next cue', async ({ page }) => {
  await startSession(page, 'Baseline')
  await expectAccessible(page)
  await page.getByRole('button', { name: 'Show the next hint' }).click()
  await expect(page.getByText('Hint 1')).toBeVisible()
  await page.getByRole('radio', { name: 'Remembered with a hint' }).check()
  await page.getByRole('radio', { name: 'medium' }).check()
  await page.getByRole('button', { name: 'Save and continue' }).click()
  await expect(page.getByText('1 memory recorded this session')).toBeVisible()
  // The next cue (or the "nothing more" state if the family has a single memory).
  await expect(page.getByText(/Memory \d+ of \d+|Nothing more to revisit/)).toBeVisible()
  await page.getByRole('button', { name: 'End session' }).click()
  await expect(page.getByRole('button', { name: 'Start a session' })).toBeVisible()
})

test('adaptive session shows the predicted chance or the fallback notice', async ({ page }) => {
  await startSession(page, 'Adaptive')
  await expect(page.getByText(/Predicted chance of remembering unaided: \d+%|Recall model unavailable/)).toBeVisible()
  await page.getByRole('button', { name: 'End session' }).click()
})
