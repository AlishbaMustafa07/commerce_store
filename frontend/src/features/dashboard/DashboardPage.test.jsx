import { fireEvent, screen, waitFor } from '@testing-library/react'
import { vi } from 'vitest'
import DashboardPage from './DashboardPage'
import { renderWithApp } from '../../test-utils'
import { api } from '../../shared/api/client'

test('shows grouped alerts and connection health, and marks alerts read', async () => {
  vi.spyOn(api, 'get').mockImplementation((url) => Promise.resolve({ data: { results: url === '/notifications/'
    ? [{ id: 1, kind: 'sync_failed', message: 'A stock update to shop failed', count: 3, read: false, updated_at: '2026-12-22T10:00:00Z' }]
    : [{ id: 1, name: 'shop.example.com', external_key: 'x', status: 'needs_attention', last_sync: null }] } }))
  const post = vi.spyOn(api, 'post').mockResolvedValue({ data: {} })
  renderWithApp(<DashboardPage />)
  expect(await screen.findByText(/A stock update to shop failed/)).toBeTruthy()
  expect(screen.getByText(/happened 3 times/)).toBeTruthy()
  expect(screen.getByText('Needs attention')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Mark all as read' }))
  await waitFor(() => expect(post).toHaveBeenCalledWith('/notifications/read-all/'))
})
