import { fireEvent, screen, waitFor } from '@testing-library/react'
import { vi } from 'vitest'
import ActivityPage from './ActivityPage'
import { ownerAuth, renderWithApp } from '../../test-utils'
import { api } from '../../shared/api/client'

test('shows who did what and filters by kind of action', async () => {
  const get = vi.spyOn(api, 'get').mockImplementation((url) => Promise.resolve({ data: url.includes('members')
    ? [{ user_id: 7, email: 'ann@x.com', role: 'manager' }]
    : { count: 1, results: [{ id: 1, user_email: 'ann@x.com', summary: 'Edited a listing', target_type: 'Listing', target_id: '5', changed: ['title'], created_at: '2026-12-22T10:00:00Z' }] } }))
  renderWithApp(<ActivityPage />)
  expect(await screen.findByText('Edited a listing')).toBeTruthy()
  expect(screen.getByText(/changed title/)).toBeTruthy()
  fireEvent.change(screen.getByLabelText('What'), { target: { value: 'approval' } })
  await waitFor(() => expect(get).toHaveBeenCalledWith('/activity/', { params: expect.objectContaining({ action: 'approval' }) }))
})

test('a writer is told it is not for them and nothing is requested', () => {
  const get = vi.spyOn(api, 'get').mockResolvedValue({ data: {} })
  renderWithApp(<ActivityPage />, { auth: { ...ownerAuth, role: 'writer', canEdit: false } })
  expect(screen.getByText(/Only an Owner, Admin or Manager/)).toBeTruthy()
  expect(get).not.toHaveBeenCalled()
})
