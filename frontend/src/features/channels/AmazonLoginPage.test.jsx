import { screen, waitFor } from '@testing-library/react'
import { vi } from 'vitest'
import AmazonLoginPage from './AmazonLoginPage'
import { renderWithApp } from '../../test-utils'
import { api } from '../../shared/api/client'
import * as nav from '../../shared/navigation'

const route = '/amazon/login?amazon_callback_uri=https%3A%2F%2Fsellercentral.amazon.com%2Fx&amazon_state=s1&selling_partner_id=A1SELLER'

test('sends Amazon\'s details to the server once, then goes back to Amazon', async () => {
  localStorage.setItem('amazon_marketplace', 'DE')
  const post = vi.spyOn(api, 'post').mockResolvedValue({ data: { redirect_url: 'https://sellercentral.amazon.com/x?state=ours' } })
  const go = vi.spyOn(nav, 'redirect').mockImplementation(() => {})
  renderWithApp(<AmazonLoginPage />, { route })
  await waitFor(() => expect(go).toHaveBeenCalledWith('https://sellercentral.amazon.com/x?state=ours'))
  expect(post).toHaveBeenCalledTimes(1)
  expect(post).toHaveBeenCalledWith('/channels/amazon/connect/', {
    amazon_callback_uri: 'https://sellercentral.amazon.com/x', amazon_state: 's1', selling_partner_id: 'A1SELLER', marketplace: 'DE' })
})

test('shows the server\'s reason when Amazon\'s request is refused', async () => {
  vi.spyOn(api, 'post').mockRejectedValue({ response: { data: ['Amazon\'s request could not be verified. Please start again.'] } })
  renderWithApp(<AmazonLoginPage />, { route })
  expect((await screen.findByRole('alert')).textContent).toContain('could not be verified')
})
