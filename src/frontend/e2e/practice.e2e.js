// Sessions view: Schedule (plan, cancel, Start now) and Progress (a recorded attempt shows up).
import { expect, test } from '@playwright/test'
import { expectAccessible, openFamily, openTab } from './helpers.js'

/** A datetime-local value three days ahead at 09:mm (local time). */
function planTime() {
  const d = new Date(Date.now() + 3 * 86400_000)
  const pad = (n) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T09:${pad(d.getMinutes())}`
}

test('Schedule: adding a session lists it, and it can be cancelled', async ({ page }) => {
  const note = `e2e plan ${Date.now()}`
  await openFamily(page)
  await openTab(page, /schedule/i)
  await expect(page.getByText('Suggested next session')).toBeVisible()
  await page.getByLabel('Date and time').fill(planTime())
  await page.getByLabel(/Note/).fill(note)
  await page.getByRole('button', { name: 'Add to the schedule' }).click()
  const row = page.getByRole('listitem').filter({ hasText: note })
  await expect(row).toBeVisible()
  await expectAccessible(page)
  await row.getByRole('button', { name: /^Cancel/ }).click()
  // Cancelled plans move to the collapsed "Done and cancelled" list.
  await page.getByText(/^Done and cancelled/).click()
  await expect(page.getByRole('listitem').filter({ hasText: note }).getByText('Cancelled')).toBeVisible()
})

test('Schedule: Start now opens a running session', async ({ page }) => {
  await openFamily(page)
  await openTab(page, /schedule/i)
  await page.getByRole('button', { name: 'Start now', exact: true }).click()
  const sessionTab = page.getByRole('navigation').getByRole('button', { name: /session/i })
  await expect(sessionTab).toHaveAttribute('aria-current', 'page')
  await expect(page.getByText('0 memories recorded this session')).toBeVisible()
  await expect(page.getByText(/Memory \d+ of \d+|Nothing more to revisit/)).toBeVisible()
  await page.getByRole('button', { name: 'End session' }).click()
})

test('Progress: a recorded attempt shows up in the latest session card', async ({ page }) => {
  await openFamily(page)
  await openTab(page, /session/i)
  await page.getByRole('radio', { name: 'Baseline' }).check()
  await page.getByRole('button', { name: 'Start a session' }).click()
  await expect(page.getByText(/Memory \d+ of \d+/)).toBeVisible()
  await page.getByRole('radio', { name: 'Remembered on their own' }).check()
  await page.getByRole('button', { name: 'Save and continue' }).click()
  await expect(page.getByText('1 memory recorded this session')).toBeVisible()

  await openTab(page, /progress/i) // leaving the Session view ends the session
  await expect(page.getByRole('article').first().getByText('1 memory practised')).toBeVisible()
  await expect(page.getByRole('img', { name: 'Recall support over practice sessions' })).toBeVisible()
  await expectAccessible(page)

  await page.getByRole('button', { name: /Last practised in session/ }).first().click()
  const sheet = page.getByRole('dialog')
  await expect(sheet.getByText(/Practised in the latest session|Practised \d+ sessions? ago/)).toBeVisible()
  await expectAccessible(page)
})
