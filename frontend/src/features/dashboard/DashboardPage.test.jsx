import { fireEvent, screen, waitFor } from '@testing-library/react'
import { vi } from 'vitest'
import DashboardPage from './DashboardPage'
import { renderWithApp } from '../../test-utils'
import { api } from '../../shared/api/client'

test('shows grouped alerts and connection health, and marks alerts read', async () => {
  const totals = { orders: 4, units: 9, revenue: '120.00', profit: '35.00', fees_estimated: false }
  vi.spyOn(api, 'get').mockImplementation((url) => {
    if (url === '/notifications/') return Promise.resolve({ data: { results: [{ id: 1, kind: 'sync_failed', message: 'A stock update to shop failed', count: 3, read: false, updated_at: '2026-12-22T10:00:00Z' }] } })
    if (url === '/channels/') return Promise.resolve({ data: { results: [{ id: 1, name: 'shop.example.com', external_key: 'x', status: 'needs_attention', last_sync: null }] } })
    if (url === '/reports/profit/') return Promise.resolve({ data: { totals, rows: [] } })
    if (url === '/reports/sales/') return Promise.resolve({ data: { totals, rows: [{ key: 'shopify', revenue: '120.00', orders: 4 }] } })
    if (url === '/reports/products/') return Promise.resolve({ data: { loss_making: [], slow_moving: [], out_of_stock: [{ sku: 'A' }] } })
    return Promise.resolve({ data: { count: 2, results: [] } })
  })
  const post = vi.spyOn(api, 'post').mockResolvedValue({ data: {} })
  renderWithApp(<DashboardPage />)
  expect(await screen.findByText(/A stock update to shop failed/)).toBeTruthy()
  expect(screen.getByText(/happened 3 times/)).toBeTruthy()
  expect(screen.getAllByText('Needs attention').length).toBeGreaterThan(0)
  expect(await screen.findByText('Products out of stock')).toBeTruthy()
  expect(await screen.findByText('Listing changes awaiting approval')).toBeTruthy()
  expect(await screen.findByText(/4 orders/)).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Mark all as read' }))
  await waitFor(() => expect(post).toHaveBeenCalledWith('/notifications/read-all/'))
})
