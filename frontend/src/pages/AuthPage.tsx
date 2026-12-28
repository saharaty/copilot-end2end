import { useState, type FormEvent } from 'react'
import { Link, useNavigate } from 'react-router-dom'

import { useAuth } from '@/auth/AuthContext'
import { Button } from '@/components/ui/button'

interface AuthPageProps {
  mode: 'login' | 'signup'
}

export function AuthPage({ mode }: AuthPageProps) {
  const { signIn, signUp } = useAuth()
  const navigate = useNavigate()
  const isLogin = mode === 'login'
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [message, setMessage] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setError(null)
    setMessage(null)
    setSubmitting(true)

    try {
      if (isLogin) {
        await signIn(email, password)
        navigate('/', { replace: true })
      } else {
        const hasSession = await signUp(email, password)
        if (hasSession) {
          navigate('/', { replace: true })
        } else {
          setMessage('Check your email to confirm your account, then log in.')
        }
      }
    } catch (submitError) {
      setError(
        submitError instanceof Error
          ? submitError.message
          : 'Authentication failed. Please try again.',
      )
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <main className="grid min-h-screen place-items-center bg-muted/40 px-4 py-10">
      <section className="w-full max-w-md rounded-xl border bg-card p-8 text-card-foreground shadow-sm">
        <p className="mb-2 text-sm font-medium text-muted-foreground">
          Document Copilot
        </p>
        <h1 className="mb-2 text-2xl font-semibold tracking-tight">
          {isLogin ? 'Welcome back' : 'Create your account'}
        </h1>
        <p className="mb-6 text-sm text-muted-foreground">
          {isLogin
            ? 'Log in to continue to your documents.'
            : 'Sign up with your email to get started.'}
        </p>

        <form className="space-y-4" onSubmit={handleSubmit}>
          <div className="space-y-2">
            <label className="text-sm font-medium" htmlFor="email">
              Email
            </label>
            <input
              autoComplete="email"
              className="h-10 w-full rounded-md border bg-background px-3 text-sm outline-none focus-visible:ring-2 focus-visible:ring-ring"
              id="email"
              onChange={(event) => setEmail(event.target.value)}
              required
              type="email"
              value={email}
            />
          </div>

          <div className="space-y-2">
            <label className="text-sm font-medium" htmlFor="password">
              Password
            </label>
            <input
              autoComplete={isLogin ? 'current-password' : 'new-password'}
              className="h-10 w-full rounded-md border bg-background px-3 text-sm outline-none focus-visible:ring-2 focus-visible:ring-ring"
              id="password"
              onChange={(event) => setPassword(event.target.value)}
              required
              type="password"
              value={password}
            />
          </div>

          {error && (
            <p className="text-sm text-destructive" role="alert">
              {error}
            </p>
          )}
          {message && (
            <p className="text-sm text-muted-foreground" role="status">
              {message}
            </p>
          )}

          <Button className="w-full" disabled={submitting} type="submit">
            {submitting
              ? 'Please wait…'
              : isLogin
                ? 'Log in'
                : 'Create account'}
          </Button>
        </form>

        <p className="mt-6 text-center text-sm text-muted-foreground">
          {isLogin ? 'New to Document Copilot?' : 'Already have an account?'}{' '}
          <Link
            className="font-medium text-foreground underline-offset-4 hover:underline"
            to={isLogin ? '/signup' : '/login'}
          >
            {isLogin ? 'Sign up' : 'Log in'}
          </Link>
        </p>
      </section>
    </main>
  )
}
