import { createContext, useContext } from 'react'

export const ToastContext = createContext(() => {})

/** Returns `toast(message, { tone })` from the nearest <ToastProvider> (a no-op without one). */
export const useToast = () => useContext(ToastContext)
