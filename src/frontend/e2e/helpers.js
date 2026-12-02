// Shared steps for the end-to-end tests. Selectors use roles and labels (what a screen reader
// announces), not CSS classes, so a restyle does not break them.
import { deflateSync, crc32 } from 'node:zlib'
import AxeBuilder from '@axe-core/playwright'
import { expect } from '@playwright/test'

export const FAMILY = 'fam-russo' // a synthetic seed family (data/synthetic/families)

/** Open the app and pick the family in the header. */
export async function openFamily(page, familyId = FAMILY) {
  await page.goto('/')
  await page.getByRole('combobox', { name: /^Family/ }).selectOption(familyId)
}

/**
 * Switch to a section by its name in the navigation (a regex, so small wording changes survive).
 * Sections belong to the Family or the Sessions view; if the name is not in the current view's
 * navigation, switch view first.
 */
export async function openTab(page, name) {
  const nav = page.getByRole('navigation')
  let tab = nav.getByRole('button', { name })
  if ((await tab.count()) === 0) {
    const other = page.getByRole('group', { name: 'View' }).getByRole('radio', { checked: false })
    await other.check()
    tab = nav.getByRole('button', { name })
  }
  await tab.click()
  await expect(tab).toHaveAttribute('aria-current', 'page')
}

/** WCAG 2.1 A/AA check of the current view with axe; fails on any violation. */
export async function expectAccessible(page) {
  // Views fade in on mount; axe would measure contrast mid-fade, so let finite animations end.
  await page.waitForFunction(() =>
    document.getAnimations().every((a) => a.playState !== 'running' || a.effect?.getTiming().iterations === Infinity),
  )
  const { violations } = await new AxeBuilder({ page })
    .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'])
    .analyze()
  const summary = violations.map((v) => `${v.impact} ${v.id}: ${v.help} (${v.nodes.length} nodes)`)
  expect(summary, 'axe accessibility violations').toEqual([])
}

/**
 * A synthetic 96x96 PNG of random coloured 12px blocks, different on every call, so each
 * upload is a new photo (no exact or perceptual duplicate). Never a real photo.
 */
export function syntheticPhoto(size = 96, block = 12) {
  const colours = Array.from({ length: (size / block) ** 2 }, () =>
    [0, 1, 2].map(() => Math.floor(Math.random() * 256)),
  )
  const rows = []
  for (let y = 0; y < size; y++) {
    const row = Buffer.alloc(1 + size * 3) // filter byte 0, then RGB
    for (let x = 0; x < size; x++) {
      const c = colours[Math.floor(y / block) * (size / block) + Math.floor(x / block)]
      row.set(c, 1 + x * 3)
    }
    rows.push(row)
  }
  const chunk = (type, data) => {
    const len = Buffer.alloc(4)
    len.writeUInt32BE(data.length)
    const body = Buffer.concat([Buffer.from(type), data])
    const crc = Buffer.alloc(4)
    crc.writeUInt32BE(crc32(body))
    return Buffer.concat([len, body, crc])
  }
  const ihdr = Buffer.alloc(13)
  ihdr.writeUInt32BE(size, 0)
  ihdr.writeUInt32BE(size, 4)
  ihdr.set([8, 2, 0, 0, 0], 8) // 8-bit RGB, no interlace
  const png = Buffer.concat([
    Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]),
    chunk('IHDR', ihdr),
    chunk('IDAT', deflateSync(Buffer.concat(rows))),
    chunk('IEND', Buffer.alloc(0)),
  ])
  return { name: 'e2e-photo.png', mimeType: 'image/png', buffer: png }
}

/** One second of silence as a 16 kHz mono WAV: a stand-in voice note (mock mode transcribes it). */
export function silentVoiceNote(seconds = 1, rate = 16000) {
  const data = Buffer.alloc(seconds * rate * 2)
  const header = Buffer.alloc(44)
  header.write('RIFF', 0)
  header.writeUInt32LE(36 + data.length, 4)
  header.write('WAVEfmt ', 8)
  header.writeUInt32LE(16, 16) // PCM chunk size
  header.writeUInt16LE(1, 20) // PCM
  header.writeUInt16LE(1, 22) // mono
  header.writeUInt32LE(rate, 24)
  header.writeUInt32LE(rate * 2, 28) // byte rate
  header.writeUInt16LE(2, 32) // block align
  header.writeUInt16LE(16, 34) // bits per sample
  header.write('data', 36)
  header.writeUInt32LE(data.length, 40)
  return { name: 'e2e-voice.wav', mimeType: 'audio/wav', buffer: Buffer.concat([header, data]) }
}
