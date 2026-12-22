import { fireEvent, screen } from '@testing-library/react'
import { vi } from 'vitest'
import AdminPage from './AdminPage'
import { renderWithApp } from '../../test-utils'
import { api } from '../../shared/api/client'

test('staff see customers, failed jobs and connection problems', async () => {
  vi.spyOn(api, 'get').mockImplementation((url) => {
    if (url === '/admin/customers/') return Promise.resolve({ data: { results: [{ id: 3, name: 'Acme', owner: 'o@acme.com', plan: 'Starter', status: 'active', channels: 2, members: 3, connection_problems: 1, support_access: true }] } })
    if (url === '/admin/failed-jobs/') return Promise.resolve({ data: { results: [{ id: 1, type: 'publish', channel: 'amazon', workspace: 'Acme', attempts: 7, error: 'Access denied', updated_at: '2026-12-22T10:00:00Z' }] } })
    return Promise.reject(new Error(url))
  })
  renderWithApp(<AdminPage />)
  expect(await screen.findByText('Acme')).toBeTruthy()
  expect(screen.getByText('1 connection problem(s)')).toBeTruthy()
  expect(screen.getByText('Support access on')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Failed jobs' }))
  expect(await screen.findByText('Access denied')).toBeTruthy()
})

test('a customer who opens this page gets no data, only a clear message', async () => {
  vi.spyOn(api, 'get').mockRejectedValue({ response: { status: 403, data: { detail: 'You do not have permission.' } } })
  renderWithApp(<AdminPage />)
  expect(await screen.findByText('This area is for platform staff only.')).toBeTruthy()
})
