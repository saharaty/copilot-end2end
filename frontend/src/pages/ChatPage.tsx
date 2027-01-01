import { useCallback, useEffect, useState } from 'react'
import { NavLink, useNavigate, useParams } from 'react-router-dom'
import { LogOut, MessageSquare, Plus } from 'lucide-react'

import { useAuth } from '@/auth/AuthContext'
import { Button } from '@/components/ui/button'
import { ChatConversation } from '@/components/chat/ChatConversation'
import { chatApi, type ChatThread } from '@/lib/chat'

function threadLabel(thread: ChatThread): string {
  return thread.title?.trim() || 'New conversation'
}

export function ChatPage() {
  const { threadId } = useParams()
  const { signOut, session } = useAuth()
  const navigate = useNavigate()
  const [threads, setThreads] = useState<ChatThread[]>([])
  const [loadingThreads, setLoadingThreads] = useState(true)
  const [threadError, setThreadError] = useState<string | null>(null)
  const [creatingThread, setCreatingThread] = useState(false)

  useEffect(() => {
    let active = true

    void chatApi
      .listThreads()
      .then((loadedThreads) => {
        if (active) {
          setThreads(loadedThreads)
        }
      })
      .catch((error: unknown) => {
        if (active) {
          setThreadError(
            error instanceof Error
              ? error.message
              : 'Unable to load conversations.',
          )
        }
      })
      .finally(() => {
        if (active) {
          setLoadingThreads(false)
        }
      })

    return () => {
      active = false
    }
  }, [])

  const refreshThreads = useCallback(async () => {
    try {
      setThreads(await chatApi.listThreads())
      setThreadError(null)
    } catch (error) {
      setThreadError(
        error instanceof Error ? error.message : 'Unable to load conversations.',
      )
    } finally {
      setLoadingThreads(false)
    }
  }, [])

  async function handleNewConversation() {
    setCreatingThread(true)
    setThreadError(null)
    try {
      const thread = await chatApi.createThread()
      setThreads((current) => [thread, ...current])
      navigate(`/chat/${thread.id}`)
    } catch (error) {
      setThreadError(
        error instanceof Error ? error.message : 'Unable to create a conversation.',
      )
    } finally {
      setCreatingThread(false)
    }
  }

  async function handleSignOut() {
    try {
      await signOut()
      navigate('/login', { replace: true })
    } catch (error) {
      setThreadError(error instanceof Error ? error.message : 'Unable to sign out.')
    }
  }

  const activeThread = threads.find((thread) => thread.id === threadId)

  return (
    <main className="flex min-h-screen flex-col bg-background text-foreground md:h-screen md:flex-row md:overflow-hidden">
      <aside className="flex w-full shrink-0 flex-col border-b bg-muted/30 md:h-full md:w-72 md:border-b-0 md:border-r">
        <div className="flex items-center gap-3 border-b px-5 py-5">
          <div className="grid size-11 shrink-0 place-items-center rounded-xl bg-black p-1.5">
            <img
              alt=""
              aria-hidden="true"
              className="size-full rounded-lg object-contain"
              src="/construction-and-tools.png"
            />
          </div>
          <div className="min-w-0">
            <p className="truncate text-sm font-semibold">Document Copilot</p>
            <p className="text-xs text-muted-foreground">Your workspace</p>
          </div>
        </div>

        <div className="p-4">
          <Button
            className="w-full justify-start gap-2"
            disabled={creatingThread}
            onClick={handleNewConversation}
          >
            <Plus aria-hidden="true" />
            {creatingThread ? 'Starting…' : 'New conversation'}
          </Button>
        </div>

        <div className="flex min-h-0 flex-1 flex-col px-3 pb-3">
          <h2 className="px-2 pb-2 text-xs font-semibold uppercase tracking-wide text-muted-foreground">
            Recent conversations
          </h2>
          <nav aria-label="Recent conversations" className="space-y-1 overflow-y-auto">
            {loadingThreads ? (
              <p className="px-2 py-3 text-sm text-muted-foreground" role="status">
                Loading conversations…
              </p>
            ) : threadError ? (
              <div className="space-y-2 px-2 py-2">
                <p className="text-sm text-destructive" role="alert">
                  {threadError}
                </p>
                <button
                  className="text-sm font-medium underline underline-offset-4"
                  onClick={() => {
                    setLoadingThreads(true)
                    void refreshThreads()
                  }}
                  type="button"
                >
                  Try again
                </button>
              </div>
            ) : threads.length === 0 ? (
              <p className="px-2 py-3 text-sm text-muted-foreground">
                Your conversations will appear here.
              </p>
            ) : (
              threads.map((thread) => (
                <NavLink
                  aria-current={thread.id === threadId ? 'page' : undefined}
                  className={({ isActive }) =>
                    `flex items-center gap-2 rounded-lg px-2.5 py-2 text-sm transition-colors ${
                      isActive
                        ? 'bg-accent text-accent-foreground'
                        : 'text-muted-foreground hover:bg-accent/70 hover:text-foreground'
                    }`
                  }
                  key={thread.id}
                  to={`/chat/${thread.id}`}
                >
                  <MessageSquare aria-hidden="true" className="size-4 shrink-0" />
                  <span className="truncate">{threadLabel(thread)}</span>
                </NavLink>
              ))
            )}
          </nav>
        </div>

        <div className="flex items-center justify-between gap-3 border-t px-4 py-3">
          <p className="truncate text-xs text-muted-foreground">
            {session?.user.email}
          </p>
          <Button
            aria-label="Log out"
            onClick={handleSignOut}
            size="icon"
            title="Log out"
            type="button"
            variant="ghost"
          >
            <LogOut aria-hidden="true" />
          </Button>
        </div>
      </aside>

      <section className="flex min-h-[65vh] min-w-0 flex-1 flex-col md:min-h-0">
        {threadId ? (
          <ChatConversation
            key={threadId}
            onTurnFinish={refreshThreads}
            threadId={threadId}
            title={activeThread ? threadLabel(activeThread) : 'Conversation'}
          />
        ) : (
          <div className="grid flex-1 place-items-center p-8">
            <div className="max-w-lg text-center">
              <div className="mx-auto mb-5 grid size-16 place-items-center rounded-2xl bg-black p-2">
                <img
                  alt=""
                  aria-hidden="true"
                  className="size-full rounded-xl object-contain"
                  src="/construction-and-tools.png"
                />
              </div>
              <h1 className="text-3xl font-semibold tracking-tight">
                What can I help you find?
              </h1>
              <p className="mt-3 text-muted-foreground">
                Start a conversation to explore your documents and get clear,
                sourced answers.
              </p>
              <Button
                className="mt-6"
                disabled={creatingThread}
                onClick={handleNewConversation}
              >
                <Plus aria-hidden="true" />
                Start a conversation
              </Button>
            </div>
          </div>
        )}
      </section>
    </main>
  )
}
