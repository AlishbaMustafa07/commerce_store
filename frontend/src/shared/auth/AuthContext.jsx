import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { api, clearSession } from '../api/client'

export const AuthContext = createContext(null)

const EDIT_ROLES = ['owner', 'admin', 'manager']
const MANAGE_ROLES = ['owner', 'admin']

export function AuthProvider({ children }) {
  const qc = useQueryClient()
  const [authed, setAuthed] = useState(() => !!localStorage.getItem('access'))
  const [workspaceId, setWorkspaceId] = useState(() => localStorage.getItem('workspace'))

  const workspacesQuery = useQuery({
    queryKey: ['workspaces'],
    queryFn: () => api.get('/workspaces/').then((r) => r.data.results),
    enabled: authed,
  })
  const workspaces = workspacesQuery.data

  // Keep the chosen workspace valid: fall back to the first one the user belongs to.
  useEffect(() => {
    if (!workspaces?.length) return
    if (!workspaces.some((w) => String(w.id) === String(workspaceId))) {
      localStorage.setItem('workspace', String(workspaces[0].id))
      setWorkspaceId(String(workspaces[0].id))
    }
  }, [workspaces, workspaceId])

  const login = useCallback((tokens) => {
    localStorage.setItem('access', tokens.access)
    localStorage.setItem('refresh', tokens.refresh)
    setAuthed(true)
  }, [])

  const logout = useCallback(() => {
    clearSession()
    qc.clear()
    setWorkspaceId(null)
    setAuthed(false)
  }, [qc])

  const selectWorkspace = useCallback(
    (id) => {
      localStorage.setItem('workspace', String(id))
      setWorkspaceId(String(id))
      qc.removeQueries({ predicate: (q) => q.queryKey[0] !== 'workspaces' && q.queryKey[0] !== 'me' })
    },
    [qc],
  )

  const workspace = workspaces?.find((w) => String(w.id) === String(workspaceId)) ?? null
  const role = workspace?.role ?? null

  const value = useMemo(
    () => ({
      authed,
      login,
      logout,
      workspaces: workspaces ?? [],
      workspace,
      role,
      selectWorkspace,
      loading: authed && (workspacesQuery.isLoading || (!!workspaces?.length && !workspace)),
      canEdit: EDIT_ROLES.includes(role), // the server checks this too
      canManage: MANAGE_ROLES.includes(role),
    }),
    [authed, login, logout, workspaces, workspace, role, selectWorkspace, workspacesQuery.isLoading],
  )
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth() {
  return useContext(AuthContext)
}
