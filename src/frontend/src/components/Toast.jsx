import { useCallback, useEffect, useRef, useState } from 'react'
import { ToastContext } from './toastContext.js'
import { Icon } from './Icon.jsx'

const TOAST_MS = 5000

/**
 * Short confirmations ("Saved") that do not need an answer. Wrap the app once; call
 * `useToast()(message, { tone: 'success' | 'neutral' | 'danger' })` anywhere below it.
 * Messages are announced politely by screen readers and leave after a few seconds;
 * errors that need action belong in an ErrorState, not a toast.
 */
export function ToastProvider({ children }) {
  const [toasts, setToasts] = useState([])
  const nextId = useRef(0)
  const timers = useRef(new Map())

  const dismiss = useCallback((id) => {
    clearTimeout(timers.current.get(id))
    timers.current.delete(id)
    setToasts((list) => list.filter((t) => t.id !== id))
  }, [])

  const toast = useCallback(
    (message, { tone = 'success' } = {}) => {
      const id = ++nextId.current
      setToasts((list) => [...list.slice(-2), { id, message, tone }]) // at most three on screen
      timers.current.set(
        id,
        setTimeout(() => dismiss(id), TOAST_MS),
      )
    },
    [dismiss],
  )

  useEffect(() => {
    const pending = timers.current
    return () => pending.forEach(clearTimeout)
  }, [])

  return (
    <ToastContext.Provider value={toast}>
      {children}
      <div className="toasts" role="status" aria-live="polite">
        {toasts.map((t) => (
          <div key={t.id} className={`toast toast--${t.tone}`}>
            <Icon name={t.tone === 'danger' ? 'alert' : 'check'} size={20} />
            <span>{t.message}</span>
            <button type="button" className="icon-btn icon-btn--small" onClick={() => dismiss(t.id)} aria-label="Dismiss">
              <Icon name="close" size={18} />
            </button>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  )
}
