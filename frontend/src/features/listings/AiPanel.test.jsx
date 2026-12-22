import { fireEvent, screen, waitFor } from '@testing-library/react'
import { vi } from 'vitest'
import AiPanel from './AiPanel'
import { renderWithApp } from '../../test-utils'
import { api } from '../../shared/api/client'

const listing = { id: 1 }
const answer = {
  current: { title: 'Old title', description: 'Old text', bullets: [], attributes: {} },
  proposed: { title: 'New title', description: 'New text', bullets: ['Dishwasher safe'], attributes: { Material: 'Ceramic' } },
  flags: [{ field: 'missing', message: 'Not provided, so left empty: Dimensions' }],
  usage: { used: 1, limit: 30 },
}

test('shows old and new side by side, flags unknown facts, and applies only after approval', async () => {
  const post = vi.spyOn(api, 'post').mockResolvedValue({ data: answer })
  const onUse = vi.fn()
  renderWithApp(<AiPanel listing={listing} onUse={onUse} />)
  fireEvent.click(screen.getByRole('button', { name: 'Write listing text' }))
  expect(await screen.findByText('New title')).toBeTruthy()
  expect(screen.getByText('Old title')).toBeTruthy()
  expect(screen.getByText('Not provided, so left empty: Dimensions')).toBeTruthy()
  expect(screen.getByText('1 of 30 AI requests used this month')).toBeTruthy()
  expect(post.mock.calls[0][1]).toMatchObject({ listing: 1 })
  expect(onUse).not.toHaveBeenCalled() // nothing is applied by itself
  fireEvent.click(screen.getByRole('button', { name: 'Use this text' }))
  expect(onUse).toHaveBeenCalledWith(answer.proposed)
})

test('discarding keeps the current text, and a refused request shows the reason', async () => {
  vi.spyOn(api, 'post').mockResolvedValueOnce({ data: answer }).mockRejectedValueOnce({ response: { data: { detail: 'Your plan includes 30 AI requests a month and all of them are used.' } } })
  const onUse = vi.fn()
  renderWithApp(<AiPanel listing={listing} onUse={onUse} />)
  fireEvent.click(screen.getByRole('button', { name: 'Write listing text' }))
  fireEvent.click(await screen.findByRole('button', { name: 'Discard' }))
  expect(screen.queryByText('New title')).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: 'Translate' }))
  expect(await screen.findByText(/all of them are used/)).toBeTruthy()
  expect(onUse).not.toHaveBeenCalled()
})

test('score shows the number and what to fix; a new listing can still write text from the chosen product', async () => {
  const post = vi.spyOn(api, 'post')
    .mockResolvedValueOnce({ data: { score: 72, summary: 'Decent', issues: [{ field: 'title', problem: 'Too generic', fix: 'Add the material' }], usage: { used: 2, limit: 30 } } })
    .mockResolvedValueOnce({ data: answer })
  const { unmount } = renderWithApp(<AiPanel listing={listing} onUse={() => {}} />)
  fireEvent.click(screen.getByRole('button', { name: 'Score this listing' }))
  expect(await screen.findByText('Score: 72/100')).toBeTruthy()
  expect(screen.getByText('Too generic')).toBeTruthy()
  unmount()
  renderWithApp(<AiPanel productId="5" accountId="2" onUse={() => {}} />)
  expect(screen.queryByRole('button', { name: 'Score this listing' })).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: 'Write listing text' }))
  await waitFor(() => expect(post).toHaveBeenLastCalledWith('/ai/generate/', expect.objectContaining({ product: 5, channel_account: 2 })))
})
