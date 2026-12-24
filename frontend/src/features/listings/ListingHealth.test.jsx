import { fireEvent, screen, waitFor } from '@testing-library/react'
import { vi } from 'vitest'
import ListingHealth from './ListingHealth'
import { renderWithApp } from '../../test-utils'
import { api } from '../../shared/api/client'

const listing = { id: 5, status: 'error', publish_at: null, auto_relist: false }

test('explains in plain words why a listing is not live and what to do', async () => {
  vi.spyOn(api, 'get').mockResolvedValue({ data: { live: false, status: 'error', headline: 'The brand needs approval.', reasons: [
    { code: 'gated', severity: 'blocker', message: 'The brand needs approval.', fix: 'Apply for approval in the seller account.', source: 'channel', channel_message: 'Brand not authorised' }] } })
  renderWithApp(<ListingHealth listing={listing} canEdit />)
  expect((await screen.findAllByText('The brand needs approval.')).length).toBeGreaterThan(0)
  expect(screen.getByText(/Apply for approval/)).toBeTruthy()
  expect(screen.getByText(/Brand not authorised/)).toBeTruthy()
})

test('the photo check only runs when asked, then names each problem', async () => {
  const get = vi.spyOn(api, 'get').mockImplementation((url) => Promise.resolve({ data: url.includes('photos')
    ? { ok: false, problems: [], images: [{ url: 'https://x/a.png', ok: false, width: 300, height: 300, format: 'PNG', problems: ['Too small: 300×300.'], tips: [] }] }
    : { live: false, headline: 'x', reasons: [] } }))
  renderWithApp(<ListingHealth listing={listing} canEdit />)
  fireEvent.click(screen.getByRole('tab', { name: 'Pictures' }))
  expect(get).not.toHaveBeenCalledWith('/listings/5/photos/')
  fireEvent.click(screen.getByRole('button', { name: 'Check pictures' }))
  expect(await screen.findByText(/Too small: 300×300/)).toBeTruthy()
})

test('scheduling sends the chosen time; relisting saves straight away; viewers cannot change either', async () => {
  vi.spyOn(api, 'get').mockResolvedValue({ data: { live: false, headline: 'x', reasons: [] } })
  const patch = vi.spyOn(api, 'patch').mockResolvedValue({ data: {} })
  const { unmount } = renderWithApp(<ListingHealth listing={listing} canEdit />)
  fireEvent.click(screen.getByRole('tab', { name: 'Schedule' }))
  fireEvent.change(screen.getByLabelText('Publish at'), { target: { value: '2030-01-02T09:30' } })
  fireEvent.click(screen.getByRole('button', { name: 'Schedule' }))
  await waitFor(() => expect(patch).toHaveBeenCalledWith('/listings/5/', { publish_at: new Date('2030-01-02T09:30').toISOString() }))
  fireEvent.click(screen.getByLabelText(/Relist automatically/))
  await waitFor(() => expect(patch).toHaveBeenCalledWith('/listings/5/', { auto_relist: true }))
  unmount()
  renderWithApp(<ListingHealth listing={listing} canEdit={false} />)
  fireEvent.click(screen.getByRole('tab', { name: 'Schedule' }))
  expect(screen.getByLabelText('Publish at').disabled).toBe(true)
  expect(screen.queryByRole('button', { name: 'Schedule' })).toBeNull()
})
