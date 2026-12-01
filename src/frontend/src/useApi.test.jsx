// @vitest-environment jsdom
// useApi: loading -> data or error, and reload() runs the loader again.
import { act, renderHook, waitFor } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { useApi } from './useApi.js'

describe('useApi', () => {
  it('starts loading, then exposes the data', async () => {
    const load = vi.fn().mockResolvedValue(['a'])
    const { result } = renderHook(() => useApi(load))
    expect(result.current.loading).toBe(true)
    await waitFor(() => expect(result.current.loading).toBe(false))
    expect(result.current.data).toEqual(['a'])
    expect(result.current.error).toBeNull()
  })

  it('exposes the error', async () => {
    const load = vi.fn().mockRejectedValue(new Error('boom'))
    const { result } = renderHook(() => useApi(load))
    await waitFor(() => expect(result.current.error?.message).toBe('boom'))
    expect(result.current.data).toBeNull()
  })

  it('reload() calls the loader again', async () => {
    const load = vi.fn().mockResolvedValueOnce(1).mockResolvedValueOnce(2)
    const { result } = renderHook(() => useApi(load))
    await waitFor(() => expect(result.current.data).toBe(1))
    act(() => result.current.reload())
    await waitFor(() => expect(result.current.data).toBe(2))
    expect(load).toHaveBeenCalledTimes(2)
  })
})
