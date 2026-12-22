import { fireEvent, screen, waitFor } from '@testing-library/react'
import { vi } from 'vitest'
import ApprovalsPage from './ApprovalsPage'
import { ownerAuth, renderWithApp } from '../../test-utils'
import { api } from '../../shared/api/client'

const approval = { id: 4, title: 'Blue mug', status: 'pending', requested_by_email: 'w@example.com', requested_at: '2026-12-20T10:00:00Z', note: 'Better keywords',
  live: { title: 'Old title' }, proposed: { title: 'New title' } }

test('shows the live and proposed text side by side and lets an approver approve', async () => {
  vi.spyOn(api, 'get').mockResolvedValue({ data: { results: [approval] } })
  const post = vi.spyOn(api, 'post').mockResolvedValue({ data: {} })
  renderWithApp(<ApprovalsPage />)
  expect(await screen.findByText('Old title')).toBeTruthy()
  expect(screen.getByText('New title')).toBeTruthy()
  expect(screen.getByText(/Proposed by w@example.com/)).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Approve' }))
  await waitFor(() => expect(post).toHaveBeenCalledWith('/approvals/4/approve/', { comment: '' }))
})

test('rejecting without a reason shows the server message; writers see no decision buttons', async () => {
  vi.spyOn(api, 'get').mockResolvedValue({ data: { results: [approval] } })
  vi.spyOn(api, 'post').mockRejectedValue({ response: { data: { comment: ['Say why, so the writer can fix it.'] } } })
  const { unmount } = renderWithApp(<ApprovalsPage />)
  fireEvent.click(await screen.findByRole('button', { name: 'Reject' }))
  expect(await screen.findByText(/Say why/)).toBeTruthy()
  unmount()
  renderWithApp(<ApprovalsPage />, { auth: { ...ownerAuth, role: 'writer', canEdit: false } })
  await screen.findByText('Old title')
  expect(screen.queryByRole('button', { name: 'Approve' })).toBeNull()
})
