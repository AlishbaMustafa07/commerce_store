import { fireEvent, screen, waitFor } from '@testing-library/react'
import { vi } from 'vitest'
import BulkPage from './BulkPage'
import { renderWithApp } from '../../test-utils'
import { api } from '../../shared/api/client'

const listings = [
  { id: 1, channel: 'ebay', status: 'draft', content: { title: 'Blue mug' } },
  { id: 2, channel: 'ebay', status: 'live', content: { title: 'Red mug' } },
]

function mockGet(extra = {}) {
  vi.spyOn(api, 'get').mockImplementation((url) => {
    if (url === '/listings/') return Promise.resolve({ data: { results: listings } })
    if (url === '/channels/') return Promise.resolve({ data: { results: [{ id: 5, channel: 'amazon', status: 'connected', name: 'My Amazon' }] } })
    if (extra[url]) return Promise.resolve({ data: extra[url] })
    return Promise.reject(new Error(url))
  })
}

test('runs an action on the selected listings and shows a result for each', async () => {
  mockGet({ '/jobs/9/': { status: 'done', total: 2, processed: 2, succeeded: 1, failed: 1, results: [
    { item: '#1 Blue mug (ebay)', status: 'ok', message: 'Sent to be published' }, { item: '#2 Red mug (ebay)', status: 'error', message: 'This listing is already live or being published.' }] } })
  const post = vi.spyOn(api, 'post').mockResolvedValue({ data: { job_id: 9, total: 2 } })
  vi.spyOn(window, 'confirm').mockReturnValue(true)
  renderWithApp(<BulkPage />)
  await screen.findByText('Blue mug')
  fireEvent.click(screen.getByRole('button', { name: 'Select all shown' }))
  fireEvent.click(screen.getByRole('button', { name: 'Run' }))
  await waitFor(() => expect(post).toHaveBeenCalledWith('/listings/bulk/', { action: 'publish', ids: [1, 2] }))
  expect(await screen.findByText('Sent to be published')).toBeTruthy()
  expect(screen.getByText('This listing is already live or being published.')).toBeTruthy()
  expect(screen.getByText('Done: 1 succeeded, 1 failed.')).toBeTruthy()
})

test('the copy preview shows what is missing before anything is created', async () => {
  mockGet()
  const post = vi.spyOn(api, 'post').mockResolvedValueOnce({ data: {
    summary: { ready: 0, needs_work: 1, skip: 0 },
    items: [{ product: 4, title: 'Blue mug', status: 'needs_work', flags: ['Check which Amazon attribute the option \'Flavour\' belongs to.'], problems: ['Choose an Amazon product type.'], variants: [{ sku: 'A1', price: '21.99' }] }] } })
    .mockResolvedValueOnce({ data: { job_id: 11, total: 1 } })
  renderWithApp(<BulkPage />)
  fireEvent.click(await screen.findByLabelText('Select Blue mug'))
  const previewBtn = screen.getByRole('button', { name: 'Preview' })
  expect(previewBtn.disabled).toBe(true)
  fireEvent.change(screen.getByLabelText('Copy to'), { target: { value: '5' } })
  fireEvent.click(previewBtn)
  expect(await screen.findByText('Choose an Amazon product type.')).toBeTruthy()
  expect(screen.getByText(/Nothing has been created yet/)).toBeTruthy()
  expect(post).toHaveBeenCalledWith('/listings/transfer/', { listings: [1], target_account: 5, preview: true })
  fireEvent.click(screen.getByRole('button', { name: 'Create drafts' }))
  await waitFor(() => expect(post).toHaveBeenLastCalledWith('/listings/transfer/', { listings: [1], target_account: 5, publish: false }))
})
