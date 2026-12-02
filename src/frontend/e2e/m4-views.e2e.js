// Milestone 4 views that are still being built. Each test.fixme lists the intended steps; it
// is filled in once the view lands (Playwright reports these as skipped, not passed).
import { test } from '@playwright/test'

test.fixme('Ask: a question gets a grounded answer and a citation opens the memory', async () => {
  // openFamily -> openTab(/ask/i) -> type "Where was the wedding?" -> send
  // -> an answer appears with at least one citation link -> clicking it shows that memory
  // -> expectAccessible
})

test.fixme('Review: confirming an unverified fact shows it as verified', async () => {
  // openFamily -> openTab(/review/i) -> choose a reviewer from the family's people
  // -> Confirm the first unverified fact -> it leaves the list
  // -> openTab(/memories/i) -> that memory shows one more verified fact -> expectAccessible
})

test.fixme('Schedule: adding a session makes it appear in the list', async () => {
  // switch to the session/clinician view -> openTab(/schedule/i) -> pick a date -> Add
  // -> the new date is listed as scheduled -> expectAccessible
})

test.fixme('Progress: a recorded attempt shows up in the progress view', async () => {
  // run one baseline attempt (see session.e2e.js) -> openTab(/progress/i)
  // -> the latest session card shows 1 attempt -> expectAccessible
})
