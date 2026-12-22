import { Navigate } from 'react-router-dom'

// UI-only convenience. The server checks workspace and role on every request.
export default function RoleGuard({ roles, role, children }) {
  if (roles && !roles.includes(role)) return <Navigate to="/" replace />
  return children
}
