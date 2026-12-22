import { fireEvent, screen } from '@testing-library/react'
import { vi } from 'vitest'
import AgencyPage from './AgencyPage'
import { ownerAuth, renderWithApp } from '../../test-utils'
import { api } from '../../shared/api/client'

test('ranks clients and opens one', async () => {
  vi.spyOn(api, 'get').mockResolvedValue({ data: {
    summary: { critical: 1, attention: 0, setup: 0, healthy: 1 },
    clients: [
      { id: 7, name: 'Acme Ltd', level: 'critical', reasons: ['1 channel(s) need to be reconnected'], channels: 2, pending_approvals: 3 },
      { id: 8, name: 'Zed Co', level: 'healthy', reasons: [], channels: 1, pending_approvals: 0 }] } })
  const selectWorkspace = vi.fn()
  renderWithApp(<AgencyPage />, { auth: { ...ownerAuth, selectWorkspace } })
  expect(await screen.findByText('1 channel(s) need to be reconnected')).toBeTruthy()
  expect(screen.getAllByText('Critical')).toHaveLength(2) // in the summary and on the client
  expect(screen.getByText(/3 approval\(s\) waiting/)).toBeTruthy()
  const names = screen.getAllByRole('listitem').filter((li) => li.querySelector('strong')).map((li) => li.querySelector('strong').textContent)
  expect(names).toEqual(['Acme Ltd', 'Zed Co'])
  fireEvent.click(screen.getAllByRole('button', { name: 'Open' })[0])
  expect(selectWorkspace).toHaveBeenCalledWith(7)
})
