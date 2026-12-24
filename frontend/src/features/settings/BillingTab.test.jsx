import { fireEvent, screen, waitFor } from '@testing-library/react'
import { vi } from 'vitest'
import BillingTab from './BillingTab'
import { ownerAuth, renderWithApp } from '../../test-utils'
import { api } from '../../shared/api/client'

const plan = (code, name, m) => ({ code, name, price_monthly: m, price_yearly: m * 10, currency: 'USD', max_channels: 2, max_skus: 500, max_users: 2, ai_requests: 100 })
const billing = (over = {}) => ({
  subscription: { plan: plan('trial', 'Free trial', 0), interval: 'monthly', status: 'trialing', trial_ends_at: '2027-01-05T00:00:00Z', period_end: null, cancel_at_period_end: false, delete_after: null },
  limits: { channels: 5, skus: 500, users: 5, ai_requests: 30 }, usage: { channels: 1, skus: 12, users: 2, ai_requests: 4 }, read_only: false,
  plans: [plan('starter', 'Starter', 19), plan('growth', 'Growth', 49)], ...over })

function mock(data) {
  vi.spyOn(api, 'get').mockImplementation((url) => {
    if (url === '/billing/') return Promise.resolve({ data })
    if (url === '/billing/invoices/') return Promise.resolve({ data: [{ id: 1, number: 'INV-000001', description: 'Starter plan', amount: '190.00', currency: 'USD', status: 'open', issued_at: '2026-12-22T00:00:00Z' }] })
    if (url === '/billing/support-access/') return Promise.resolve({ data: { active: false, expires_at: null } })
    return Promise.reject(new Error(url))
  })
}

test('shows the trial, usage against limits, plans and invoices; the owner can choose a yearly plan', async () => {
  mock(billing())
  const post = vi.spyOn(api, 'post').mockResolvedValue({ data: {} })
  renderWithApp(<BillingTab />)
  expect(await screen.findByText('Free trial', { selector: 'h2' })).toBeTruthy()
  expect(screen.getByText('12 of 500')).toBeTruthy()
  expect(await screen.findByText('INV-000001')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Yearly' }))
  fireEvent.click(screen.getAllByRole('button', { name: 'Choose' })[0])
  await waitFor(() => expect(post).toHaveBeenCalledWith('/billing/', { plan: 'starter', interval: 'yearly' }))
})

test('an ended workspace says it is read-only; a refused plan change shows why', async () => {
  mock(billing({ read_only: true, subscription: { ...billing().subscription, status: 'ended', delete_after: '2027-02-01T00:00:00Z' } }))
  vi.spyOn(api, 'post').mockRejectedValue({ response: { data: { plan: ['This plan is too small for what you use now: 3 users (plan allows 2).'] } } })
  renderWithApp(<BillingTab />)
  expect(await screen.findByText(/read-only/)).toBeTruthy()
  fireEvent.click(screen.getAllByRole('button', { name: 'Choose' })[0])
  expect(await screen.findByText(/too small/)).toBeTruthy()
})

test('only the owner can change the plan or give support access', async () => {
  mock(billing())
  renderWithApp(<BillingTab />, { auth: { ...ownerAuth, role: 'admin', workspace: { id: 1, name: 'W', role: 'admin' } } })
  await screen.findByText('12 of 500')
  expect(screen.queryByRole('button', { name: 'Choose' })).toBeNull()
  expect(screen.queryByText('Support access')).toBeNull()
})

test('with card payments on, Subscribe goes to the payment page and no plan is changed here', async () => {
  mock(billing({ card_payments: true, card_on_file: true }))
  const post = vi.spyOn(api, 'post').mockImplementation((url) => Promise.resolve({ data: url === '/billing/checkout/' ? { url: 'https://checkout.stripe.test/s1' } : { url: 'https://portal.stripe.test/p1' } }))
  const original = window.location
  delete window.location
  window.location = { assign: vi.fn(), search: '' }
  try {
    renderWithApp(<BillingTab />)
    fireEvent.click((await screen.findAllByRole('button', { name: 'Subscribe' }))[0])
    await waitFor(() => expect(post).toHaveBeenCalledWith('/billing/checkout/', { plan: 'starter', interval: 'monthly' }))
    await waitFor(() => expect(window.location.assign).toHaveBeenCalledWith('https://checkout.stripe.test/s1'))
    expect(post).not.toHaveBeenCalledWith('/billing/', expect.anything())
    fireEvent.click(screen.getByRole('button', { name: 'Manage card and invoices' }))
    await waitFor(() => expect(window.location.assign).toHaveBeenCalledWith('https://portal.stripe.test/p1'))
  } finally {
    window.location = original
  }
})
