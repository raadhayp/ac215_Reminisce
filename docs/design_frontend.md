# Frontend design direction

Reminisce is used by two kinds of people: family members (often older adults) who share photos
and stories, usually on a phone, and a companion running a recall session at a table, often on
a tablet or laptop. Both need the screen to be calm, warm and easy to read, with large targets
and nothing that feels like a medical form.

**Idea: the family album on the kitchen table.** The interface is quiet linen paper and one
pine-green accent. The family's photos, shown as paper prints with a white border, a soft
shadow and a slight tilt, are the only vivid thing on screen. Everything else stays out of
their way.

## Tokens (`src/frontend/src/styles.css`, section 1)

All styling reads CSS custom properties; components never use raw colours.

| Group | Tokens | Notes |
|---|---|---|
| Colour roles | `--bg --surface --surface-2 --surface-3 --ink --ink-2 --ink-3 --line --line-strong --accent --accent-strong --accent-soft --on-accent --focus --danger --danger-bg` | One accent (pine `#2d5b48` light, sage `#8fc5a8` dark). `--line-strong` is the control border, at least 3:1 against surfaces. |
| Provenance | `--verified-* --unverified-* --conflict-*` (bg + ink) | Verified green, unverified stone, conflict amber; each pairing is AA at small size. |
| Themes | `@media (prefers-color-scheme: dark)` redefines every colour role | Dark is "evening, a dim living room": pine-charcoal, not black. Photo print borders stay paper-white in both. |
| Type | `--serif` (Newsreader) for headings and memory text, `--sans` (Atkinson Hyperlegible Next) for everything people read; `--text-xs … --text-2xl` on a 1.2 ratio | 18px base (`html { font-size: 112.5% }`); body measure about 64ch. Fonts are bundled with Fontsource, so no third-party requests. |
| Space | `--s-1 … --s-8` (4px rhythm in rem), `--gutter` (16 / 28 / 32–56px) | rem-based so spacing grows if the reader enlarges text. |
| Shape and depth | `--r-sm/md/lg/pill`, `--shadow-1/2/print` | Shadows always have offset and blur. |
| Targets | `--target: 48px` | Every control is at least 44px; most are 48–56px. |
| Motion | `--ease`, `--dur-1/2/3` | One authored moment: memory prints settle in, staggered. Sheets rise or slide in. Under `prefers-reduced-motion` every duration drops to ~0. |

## Layout

Mobile first, with breakpoints at 600px and 1000px.

- **Under 1000px (phones, tablets):** a header holds the brand, the family switcher (a native
  `<select>`, the most familiar control on a phone), the account button and a one-line
  "Remembering with …" summary. Under 600px the account button shows only its icon; the label
  stays for screen readers. Below that is the **role switch**. A fixed **bottom tab bar** (at most 5 items, icon
  and label, 68px tall plus the safe-area inset) holds the current role's sections. At 600px
  and up, the header fits on one row.
- **1000px and up (desktop):** the same header becomes a sticky 288px **side navigation**, and
  the nav turns into a vertical list. Content sits in a column up to 1120px wide. Memories adds
  a sticky people panel; Upload and Session use two columns.
- **Role switch:** *Family* (Upload, Review, Memories, Ask, Search) and *Sessions* (Session,
  Progress, Schedule). It is a choice of view, not a permission: who may see a family is
  decided by the API (sign-in and private families, below). Search stays under Family until
  Ask replaces it. The role, tab and family are kept in `localStorage`.
- **Family picker groups (M5):** the switcher lists the signed-in person's own families under
  "Your families" and the open demo families under "Sample families" (native `<optgroup>`s,
  from the `mine` flag of `GET /families`). A group with no families is left out, so a
  signed-out visitor sees only the samples.

## Account menu (Milestone 5)

`AccountMenu` (`src/frontend/src/components/AccountMenu.jsx`) is a quiet button in the header
that opens a `Sheet`:

- **Signed out:** "Sign in". The sheet says the sample families are open to everyone, and a
  `SegmentedControl` switches between *Sign in* and *Create account* (name, e-mail, password of
  at least 8 characters, with the right `autocomplete` values for password managers).
- **Signed in:** the person's name. The sheet lists their families with their role (owner or
  member), a form to create a **private family** (its name and whose memories it holds), a form
  to **add someone** by e-mail to the family on screen (shown only to its owner; the hint says
  they need an account first, and the toast does not say whether they had one), and **Sign
  out**.

After signing in or out, or creating a family, the app reloads the account and the family list;
a new family opens straight away, and signing out drops a private family from the screen.
Errors appear inline under the form (`role="alert"`). The session itself is an HttpOnly cookie
the page never reads; `GET /auth/me` answering `null` means signed out, and the sample families
work either way.
- `viewport-fit=cover` with `env(safe-area-inset-*)` padding everywhere, so content clears
  notches and the home indicator. There is no horizontal scroll at 360px (checked at 375, 768
  and 1440).

## Components (`src/frontend/src/components/`)

| Component | Use |
|---|---|
| `Button` | variants primary / secondary / quiet / danger, sizes md / lg; `busy` + `busyLabel` disable it and say what is happening |
| `Card` | one surface for one thing (`tone="raised"` or `"sunken"`); never nested |
| `PageHeader` | the title, lede and optional actions at the top of every view |
| `Badge`, `FactBadge` | status labels; `FactBadge` keeps the verified / unverified / conflict meaning, with a different icon shape for each (tick, dashed ring, warning) so colour is never the only signal |
| `Field` | label + one control + hint + error, wired with `id`, `aria-describedby` and `aria-invalid` |
| `SegmentedControl` | one-of-few choices on native radios (arrow keys work); `row` bar or `stack` of large options |
| `AccountMenu` | sign in, create an account, create a private family, add a member, sign out (above) |
| `Sheet` | detail on top of the page: a bottom sheet on phones, a right-hand panel on desktop. Native `<dialog>` (focus trap, Escape, inert background); focus returns to the opener |
| `ToastProvider` / `useToast` | short confirmations ("Saved"), announced politely, gone after 5 seconds |
| `Skeleton` | placeholder shapes while lists load, so the layout does not jump |
| `States`: `Loading`, `ErrorState`, `Empty`, `ComingSoon`, `Async` | every data view's loading / error (with retry) / empty states; `Async` picks the right one for a `useApi()` result |
| `Icon` | one hand-drawn icon set (24px grid, 1.75 stroke), no icon library |
| `VoiceRecorder`, `useObjectUrlRef`, `audioExtension` | recording and local previews: object URLs are created once per file and revoked, a recording in progress is stopped on unmount, and the file extension comes from the recorder's real MIME type |

No UI framework or component library is used: plain CSS with custom properties covers
everything here, and keeps every line explainable.

## Accessibility

- Landmarks: `header` (banner), `nav` labelled by role, `main#main`, plus a skip link. Each
  view has an `h2`, and the current section is marked with `aria-current="page"`.
- A visible 3px focus ring in the accent colour on every control, including the custom radios,
  the photo drop zone and the file pickers (via `:has(:focus-visible)`).
- Every control has a label. Hints and errors are attached with `aria-describedby`. Status
  changes (loading, upload progress, toasts, session count) are in polite live regions;
  errors use `role="alert"`.
- Contrast: WCAG AA for text and 3:1 for control borders in both themes. axe (WCAG 2.1 A/AA)
  reports **0 violations** on every view, plus the open sheet, search results and a session
  cue, in light and dark, at phone and desktop sizes. The E2E suite now enforces the
  `color-contrast` rule.
- Copy is plain and sentence case, and talks about practice and recall support only: no
  clinical or diagnostic wording.

## Installable app

`public/manifest.webmanifest` (name, standalone display, theme `#2d5b48`), 192/512px PNG
icons (the 512px one is also maskable), an SVG icon, an `apple-touch-icon` and a per-theme
`theme-color`. Together these let "Add to Home Screen" work. There is no service worker or
offline mode (not built; it would need care so a private family's data is not left cached on a
shared device).
