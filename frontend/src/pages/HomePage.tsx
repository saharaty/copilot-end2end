import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'

import { useAuth } from '@/auth/AuthContext'
import { Button } from '@/components/ui/button'
import { api, ApiError } from '@/lib/api'

interface CurrentUser {
  id: string
  email: string
}

export function HomePage() {
  const { signOut } = useAuth()
  const navigate = useNavigate()
  const [user, setUser] = useState<CurrentUser | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [retry, setRetry] = useState(0)

  useEffect(() => {
    let active = true

    void api
      .get<CurrentUser>('/me')
      .then((currentUser) => {
        if (active) {
          setUser(currentUser)
        }
      })
      .catch(async (requestError: unknown) => {
        if (!active) {
          return
        }

        if (requestError instanceof ApiError && requestError.status === 401) {
          try {
            await signOut()
            navigate('/login', { replace: true })
          } catch (signOutError) {
            setError(
              signOutError instanceof Error
                ? signOutError.message
                : 'Unable to clear the expired session.',
            )
          }
          return
        }

        setError(
          requestError instanceof Error
            ? requestError.message
            : 'Unable to verify your session with the backend.',
        )
      })
      .finally(() => {
        if (active) {
          setLoading(false)
        }
      })

    return () => {
      active = false
    }
  }, [navigate, retry, signOut])

  async function handleSignOut() {
    setError(null)
    try {
      await signOut()
    } catch (signOutError) {
      setError(
        signOutError instanceof Error
          ? signOutError.message
          : 'Unable to sign out.',
      )
    }
  }

  function handleRetry() {
    setError(null)
    setLoading(true)
    setRetry((attempt) => attempt + 1)
  }

  return (
    <main className="min-h-screen bg-muted/40 px-4 py-10">
      <section className="mx-auto w-full max-w-2xl rounded-xl border bg-card p-8 text-card-foreground shadow-sm">
        <header className="mb-8 flex items-center justify-between gap-4">
          <div>
            <p className="text-sm font-medium text-muted-foreground">
              Document Copilot
            </p>
            <h1 className="mt-1 text-2xl font-semibold tracking-tight">
              Your home
            </h1>
          </div>
          <Button onClick={handleSignOut} type="button" variant="outline">
            Log out
          </Button>
        </header>

        {loading ? (
          <p role="status">Verifying your session with the backend…</p>
        ) : error ? (
          <div className="space-y-4">
            <p className="text-sm text-destructive" role="alert">
              {error}
            </p>
            <Button onClick={handleRetry}>Retry</Button>
          </div>
        ) : user ? (
          <div className="space-y-4">
            <p className="text-sm text-muted-foreground">
              The backend verified your Supabase access token.
            </p>
            <dl className="grid gap-3 text-sm">
              <div>
                <dt className="font-medium">Email</dt>
                <dd className="text-muted-foreground">{user.email}</dd>
              </div>
              <div>
                <dt className="font-medium">User ID</dt>
                <dd className="break-all font-mono text-muted-foreground">
                  {user.id}
                </dd>
              </div>
            </dl>
          </div>
        ) : null}
      </section>
    </main>
  )
}
