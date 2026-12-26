import { screen } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import { api } from '../../shared/api/client'
import { renderWithApp } from '../../test-utils'
import TrueMarginPage from './TrueMarginPage'

afterEach(() => vi.restoreAllMocks())

const reply = (status) => (url) => Promise.resolve({
  data: url === '/billing/'
    ? { subscription: { status } }
    : { currency: 'USD', rows: [], totals: { orders: 3, revenue: '100', profit: '25' } },
})

test('an ended plan shows the lock card', async () => {
  vi.spyOn(api, 'get').mockImplementation(reply('ended'))
  renderWithApp(<TrueMarginPage />)
  expect(await screen.findByText('Choose a plan to use True Margin')).toBeTruthy()
})

test('a trial shows the overview with the margin', async () => {
  vi.spyOn(api, 'get').mockImplementation(reply('trialing'))
  renderWithApp(<TrueMarginPage />)
  expect(await screen.findByText('25.0%')).toBeTruthy()
})
