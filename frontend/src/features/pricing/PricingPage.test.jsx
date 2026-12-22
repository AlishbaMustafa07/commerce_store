import { fireEvent, screen, waitFor } from '@testing-library/react'
import { vi } from 'vitest'
import PricingPage from './PricingPage'
import { ownerAuth, renderWithApp } from '../../test-utils'
import { api } from '../../shared/api/client'

const rule = { id: 3, channel_account: 2, channel: 'amazon', sku: null, adjustment: 'percent', adjustment_value: '10.00', rounding: '99', minimum: '15.00', effective_minimum: '15.00', maximum: '40.00', repricer_enabled: true }
const change = { id: 1, sku: 'A1', channel: 'amazon', old_price: '20.00', new_price: '15.00', source: 'repricer', reason: 'Lowest competing price is 12.00', user_email: null, created_at: '2026-12-22T10:00:00Z' }

const job = { status: 'done', total: 2, processed: 2, succeeded: 1, failed: 1, results: [
  { item: 'A1', status: 'ok', message: '20.00 → 21.99' }, { item: 'A2', status: 'error', message: 'This variant has no master price.' }] }

function mockApi({ paused = false } = {}) {
  vi.spyOn(api, 'get').mockImplementation((url) => {
    if (url === '/channels/') return Promise.resolve({ data: { results: [{ id: 2, channel: 'amazon', name: 'My Amazon', external_key: 'k' }] } })
    if (url === '/price-rules/') return Promise.resolve({ data: { results: [rule] } })
    if (url === '/price-changes/') return Promise.resolve({ data: { results: [change] } })
    if (url === '/repricer/pause/') return Promise.resolve({ data: { paused } })
    if (url === '/jobs/7/') return Promise.resolve({ data: job })
    return Promise.reject(new Error(url))
  })
}

test('shows rules, the price log with reasons, and the repricer state', async () => {
  mockApi()
  renderWithApp(<PricingPage />)
  expect(await screen.findByText(/Master price \+10.00%/)).toBeTruthy()
  expect(screen.getByText(/minimum 15.00/)).toBeTruthy()
  expect(screen.getByText('Repricer on')).toBeTruthy()
  expect(await screen.findByText(/Lowest competing price is 12.00/)).toBeTruthy()
  expect(await screen.findByText('Running')).toBeTruthy()
})

test('one button pauses all repricing', async () => {
  mockApi()
  const post = vi.spyOn(api, 'post').mockResolvedValue({ data: { paused: true } })
  renderWithApp(<PricingPage />)
  fireEvent.click(await screen.findByRole('button', { name: 'Pause all repricing' }))
  await waitFor(() => expect(post).toHaveBeenCalledWith('/repricer/pause/', { paused: true }))
  expect(await screen.findByRole('button', { name: 'Resume all repricing' })).toBeTruthy()
})

test('a new rule is sent with its limits and shows the server message when refused', async () => {
  mockApi()
  const post = vi.spyOn(api, 'post').mockRejectedValueOnce({ response: { data: { minimum: ['Set a minimum price (or fees and margin) before turning the repricer on.'] } } })
  renderWithApp(<PricingPage />)
  fireEvent.click(await screen.findByRole('button', { name: 'New rule' }))
  await screen.findByText('Amazon · My Amazon')
  fireEvent.change(screen.getByLabelText('Channel'), { target: { value: '2' } })
  fireEvent.click(screen.getByLabelText('Reprice automatically on Amazon'))
  fireEvent.click(screen.getByRole('button', { name: 'Save rule' }))
  expect(await screen.findByText(/Set a minimum price/)).toBeTruthy()
  expect(post.mock.calls[0][1]).toMatchObject({ channel_account: 2, repricer_enabled: true, minimum: null })
})

test('applying a rule shows a result for every listing', async () => {
  mockApi()
  vi.spyOn(api, 'post').mockResolvedValue({ data: { job_id: 7 } })
  renderWithApp(<PricingPage />)
  fireEvent.click(await screen.findByRole('button', { name: 'Apply to listings' }))
  expect(await screen.findByText('Done: 1 succeeded, 1 failed.')).toBeTruthy()
  expect(screen.getByText('This variant has no master price.')).toBeTruthy()
  expect(screen.getByText('20.00 → 21.99')).toBeTruthy()
})

test('viewers cannot change anything', async () => {
  mockApi()
  renderWithApp(<PricingPage />, { auth: { ...ownerAuth, canEdit: false, role: 'viewer' } })
  await screen.findByText(/Master price/)
  expect(screen.queryByRole('button', { name: 'New rule' })).toBeNull()
  expect(screen.queryByRole('button', { name: 'Pause all repricing' })).toBeNull()
  expect(screen.queryByLabelText('Price file')).toBeNull()
})
