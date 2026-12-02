// Milestone 4 views that are still being built. Each test.fixme lists the intended steps; it
// is filled in once the view lands (Playwright reports these as skipped, not passed).
import { test } from '@playwright/test'

test.fixme('Schedule: adding a session makes it appear in the list', async () => {
  // switch to the session/clinician view -> openTab(/schedule/i) -> pick a date -> Add
  // -> the new date is listed as scheduled -> expectAccessible
})

test.fixme('Progress: a recorded attempt shows up in the progress view', async () => {
  // run one baseline attempt (see session.e2e.js) -> openTab(/progress/i)
  // -> the latest session card shows 1 attempt -> expectAccessible
})
