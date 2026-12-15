import { render, screen } from '@testing-library/react'
import { expect, it, vi } from 'vitest'
import { api } from '../api.js'
import Footer from './Footer.jsx'

const run = (mock_models) => ({
  data_version: 'v1',
  git_commit: 'abc1234',
  models: { transcribe: 'whisper-1', vlm: 'vlm', embedding: 'bge', mock_models },
  counts: { photos: 3, audio: 1 },
})

it('says when the AI responses are recorded, and only then', async () => {
  vi.spyOn(api, 'latestRun').mockResolvedValueOnce(run('true')).mockResolvedValueOnce(run('false'))
  const { unmount } = render(<Footer />)
  expect(await screen.findByText(/Demo mode: .*recorded AI responses/)).toBeInTheDocument()
  unmount()
  render(<Footer />)
  expect(await screen.findByText('abc1234')).toBeInTheDocument()
  expect(screen.queryByText(/Demo mode/)).not.toBeInTheDocument()
})
