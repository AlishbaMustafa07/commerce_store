import { fireEvent, screen, waitFor } from '@testing-library/react'
import { vi } from 'vitest'
import OrdersPage from './OrdersPage'
import { ownerAuth, renderWithApp } from '../../test-utils'
import { api } from '../../shared/api/client'

const order = (over) => ({
  id: 1, channel: 'shopify', account_name: 'demo', channel_order_id: 'gid://1', number: '#1001', status: 'new',
  ordered_at: '2026-12-20T10:00:00Z', total: '30.00', currency: 'USD', shipments: [],
  lines: [{ id: 1, sku: 'MUG-1', quantity: 2, price: '15.00', tax: '0' }], ...over,
})

test('lists orders from every channel and sends tracking from the detail row', async () => {
  const get = vi.spyOn(api, 'get').mockResolvedValue({ data: { count: 1, results: [order()] } })
  const post = vi.spyOn(api, 'post').mockResolvedValue({ data: {} })
  renderWithApp(<OrdersPage />)
  fireEvent.click(await screen.findByText('#1001'))
  expect(screen.getByText(/MUG-1/)).toBeTruthy()
  fireEvent.change(screen.getByLabelText('Carrier'), { target: { value: 'UPS' } })
  fireEvent.change(screen.getByLabelText('Tracking number'), { target: { value: '1Z999' } })
  fireEvent.click(screen.getByRole('button', { name: 'Send tracking' }))
  await waitFor(() => expect(post).toHaveBeenCalledWith('/orders/1/tracking/', { carrier: 'UPS', tracking: '1Z999' }))
  fireEvent.change(screen.getByLabelText('Status filter'), { target: { value: 'shipped' } })
  await waitFor(() => expect(get).toHaveBeenCalledWith('/orders/', { params: { page: 1, status: 'shipped', channel: '', q: '' } }))
})

test('oversold orders are flagged; cancelled ones cannot get tracking; viewers cannot add it', async () => {
  vi.spyOn(api, 'get').mockResolvedValue({ data: { count: 2, results: [order({ status: 'oversold' }), order({ id: 2, number: '#1002', status: 'cancelled' })] } })
  const { unmount } = renderWithApp(<OrdersPage />)
  fireEvent.click(await screen.findByText('#1001'))
  expect(screen.getByRole('alert').textContent).toContain('without enough stock')
  fireEvent.click(screen.getByText('#1002'))
  expect(screen.queryByRole('button', { name: 'Send tracking' })).toBeNull()  // cancelled: nothing to ship
  fireEvent.click(screen.getByText('#1001'))
  expect(screen.getAllByRole('button', { name: 'Send tracking' }).length).toBe(1)
  unmount()
  renderWithApp(<OrdersPage />, { auth: { ...ownerAuth, canEdit: false, role: 'viewer' } })
  fireEvent.click(await screen.findByText('#1001'))
  expect(screen.queryByRole('button', { name: 'Send tracking' })).toBeNull()
})
