import { render } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'
import { AuthContext } from './shared/auth/AuthContext'

export const ownerAuth = {
  authed: true,
  login: () => {},
  logout: () => {},
  workspaces: [{ id: 1, name: 'My workspace', role: 'owner' }],
  workspace: { id: 1, name: 'My workspace', role: 'owner' },
  role: 'owner',
  selectWorkspace: () => {},
  loading: false,
  canEdit: true,
  canManage: true,
}

export function renderWithApp(ui, { auth = ownerAuth, route = '/' } = {}) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <AuthContext.Provider value={auth}>
        <MemoryRouter initialEntries={[route]}>{ui}</MemoryRouter>
      </AuthContext.Provider>
    </QueryClientProvider>,
  )
}
