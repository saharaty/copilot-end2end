import { Navigate, Outlet } from 'react-router-dom'

import { useAuth } from '@/auth/AuthContext'

function AuthLoading() {
  return (
    <main className="grid min-h-screen place-items-center bg-background text-foreground">
      <p role="status">Loading your session…</p>
    </main>
  )
}

export function ProtectedRoute() {
  const { session, loading } = useAuth()

  if (loading) {
    return <AuthLoading />
  }

  return session ? <Outlet /> : <Navigate to="/signup" replace />
}

export function PublicOnlyRoute() {
  const { session, loading } = useAuth()

  if (loading) {
    return <AuthLoading />
  }

  return session ? <Navigate to="/" replace /> : <Outlet />
}
