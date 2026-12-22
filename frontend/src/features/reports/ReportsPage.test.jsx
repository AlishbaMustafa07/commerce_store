import { fireEvent, screen, waitFor } from '@testing-library/react'
import { vi } from 'vitest'
import ReportsPage from './ReportsPage'
import { renderWithApp } from '../../test-utils'
import { api } from '../../shared/api/client'

const profit = {
  currency: 'USD', warnings: ['Orders in GBP are left out because no exchange rate to USD is set.'],
  totals: { orders: 2, units: 3, revenue: '50.00', profit: '-4.00', fees_estimated: true },
  rows: [{ key: 'ebay', orders: 2, units: 3, revenue: '50.00', cost: '40.00', fees: '5.00', shipping: '4.00', refunds: '5.00', profit: '-4.00', fees_estimated: true }],
}

function mock() {
  vi.spyOn(api, 'get').mockImplementation((url) => {
    if (url === '/reports/profit/') return Promise.resolve({ data: profit })
    if (url === '/reports/products/') return Promise.resolve({ data: { slow_days: 60, loss_making: [{ sku: 'LOSS', title: 'Bad mug', profit: '-9.00' }], slow_moving: [], out_of_stock: [{ sku: 'GONE', title: 'Gone mug' }] } })
    if (url === '/fx-rates/') return Promise.resolve({ data: { results: [{ id: 1, currency: 'EUR', rate: '1.100000' }] } })
    return Promise.reject(new Error(url))
  })
}

test('shows profit with estimated fees marked, warnings, and product lists', async () => {
  mock()
  renderWithApp(<ReportsPage />)
  expect(await screen.findByText('Fees are estimated')).toBeTruthy()
  expect(screen.getByText(/\(est\.\)/)).toBeTruthy()
  expect(screen.getByText(/Orders in GBP are left out/)).toBeTruthy()
  expect(await screen.findByText(/LOSS · Bad mug/)).toBeTruthy()
  expect(screen.getByText(/GONE · Gone mug/)).toBeTruthy()
  expect(screen.getByText('1 EUR = 1.100000 USD')).toBeTruthy()
})

test('changing the grouping asks the server for it; a new exchange rate is saved', async () => {
  mock()
  const post = vi.spyOn(api, 'post').mockResolvedValue({ data: {} })
  renderWithApp(<ReportsPage />)
  await screen.findByText('Fees are estimated')
  fireEvent.click(screen.getByRole('button', { name: 'By SKU' }))
  await waitFor(() => expect(api.get).toHaveBeenCalledWith('/reports/profit/', { params: expect.objectContaining({ group_by: 'sku' }) }))
  fireEvent.change(screen.getByLabelText('Currency'), { target: { value: 'gbp' } })
  fireEvent.change(screen.getByLabelText('Rate'), { target: { value: '1.27' } })
  fireEvent.click(screen.getByRole('button', { name: 'Save rate' }))
  await waitFor(() => expect(post).toHaveBeenCalledWith('/fx-rates/', { currency: 'GBP', rate: '1.27' }))
})
