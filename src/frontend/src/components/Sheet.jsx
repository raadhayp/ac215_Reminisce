import { useEffect, useId, useRef } from 'react'
import { Icon } from './Icon.jsx'

/**
 * A panel for detail that should not replace the page: a bottom sheet on phones, a side
 * panel from 1000px up (CSS decides). Built on the native <dialog>, which traps focus,
 * closes on Escape and makes the page behind it inert. Closing returns focus to the opener.
 * Render it only while open: `{item && <Sheet title=… onClose=…>…</Sheet>}`.
 */
export function Sheet({ title, onClose, children, footer }) {
  const ref = useRef(null)
  const titleId = useId()

  useEffect(() => {
    const dialog = ref.current
    const opener = document.activeElement
    // jsdom (tests) has no showModal; the open attribute is enough there.
    if (dialog.showModal && !dialog.open) dialog.showModal()
    else dialog.setAttribute('open', '')
    return () => {
      if (dialog.open && dialog.close) dialog.close()
      opener?.focus?.()
    }
  }, [])

  return (
    <dialog
      ref={ref}
      className="sheet"
      aria-labelledby={titleId}
      onCancel={(e) => {
        e.preventDefault() // let React unmount it, so state and focus stay in step
        onClose()
      }}
      onClick={(e) => e.target === ref.current && onClose()} // a tap on the backdrop
    >
      <div className="sheet__panel">
        <header className="sheet__head">
          <span className="sheet__grip" aria-hidden="true" />
          <h2 id={titleId}>{title}</h2>
          <button type="button" className="icon-btn" onClick={onClose} aria-label="Close">
            <Icon name="close" />
          </button>
        </header>
        {/* focusable so keyboard users can scroll long content */}
        <div className="sheet__body" tabIndex={0}>
          {children}
        </div>
        {footer && <footer className="sheet__foot">{footer}</footer>}
      </div>
    </dialog>
  )
}
