import { fireEvent, screen, waitFor } from '@testing-library/react'
import { vi } from 'vitest'
import StockPage from './StockPage'
import { renderWithApp } from '../../test-utils'
import { api } from '../../shared/api/client'

test('shows counts and adjusts one by the typed amount', async () => {
  vi.spyOn(api, 'get').mockResolvedValue({ data: { count: 2, results: [
    { variant_id: 5, sku: 'MUG-1', title: 'Mug', on_hand: 7, reserved: 0, available: 7 },
    { variant_id: 6, sku: 'CAP-1', title: 'Cap', on_hand: 0, reserved: 0, available: 0 }] } })
  const post = vi.spyOn(api, 'post').mockResolvedValue({ data: {} })
  renderWithApp(<StockPage />)
  expect(await screen.findByText('MUG-1')).toBeTruthy()
  fireEvent.change(screen.getByLabelText('Change MUG-1'), { target: { value: '-2' } })
  fireEvent.click(screen.getAllByRole('button', { name: 'Apply' })[0])
  await waitFor(() => expect(post).toHaveBeenCalledWith('/stock/adjust/', { variant: 5, change: -2 }))
})
