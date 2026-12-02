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

// Schedule and Progress are real flows now: see practice.e2e.js.
