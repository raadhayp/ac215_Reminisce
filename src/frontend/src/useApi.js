import { useCallback, useEffect, useState } from 'react'

// Load data for a component and expose { data, error, loading, reload }.
// `load` should be stable (wrap it in useCallback) so the effect only re-runs when it changes.
export function useApi(load) {
  const [state, setState] = useState({ data: null, error: null, loading: true })
  const [nonce, setNonce] = useState(0)

  useEffect(() => {
    let cancelled = false
    load()
      .then((data) => !cancelled && setState({ data, error: null, loading: false }))
      .catch((error) => !cancelled && setState({ data: null, error, loading: false }))
    return () => {
      cancelled = true
      setState((s) => ({ ...s, loading: true }))
    }
  }, [load, nonce])

  const reload = useCallback(() => setNonce((n) => n + 1), [])
  return { ...state, reload }
}
