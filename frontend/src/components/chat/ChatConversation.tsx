import { useEffect, useMemo, useRef, useState, type FormEvent } from 'react'
import { DefaultChatTransport, type UIMessage } from 'ai'
import { ArrowUp, LoaderCircle, Sparkles } from 'lucide-react'
import { useChat } from '@ai-sdk/react'

import { Button } from '@/components/ui/button'
import {
  chatApi,
  getChatAccessToken,
  type CitationData,
} from '@/lib/chat'
import { env } from '@/lib/env'

type ChatUIMessage = UIMessage<unknown, { citation: CitationData }>

interface ChatConversationProps {
  threadId: string
  title: string
  onTurnFinish: () => void | Promise<void>
}

export function ChatConversation({
  threadId,
  title,
  onTurnFinish,
}: ChatConversationProps) {
  const [input, setInput] = useState('')
  const [historyLoading, setHistoryLoading] = useState(true)
  const [historyError, setHistoryError] = useState<string | null>(null)
  const endOfMessagesRef = useRef<HTMLDivElement>(null)

  const transport = useMemo(
    () =>
      new DefaultChatTransport({
        api: `${env.apiBaseUrl}/chat/stream`,
        body: { threadId },
        headers: async () => ({
          Authorization: `Bearer ${await getChatAccessToken()}`,
        }),
      }),
    [threadId],
  )

  const { messages, sendMessage, setMessages, status, error } =
    useChat<ChatUIMessage>({
      id: threadId,
      transport,
      onFinish: onTurnFinish,
    })

  useEffect(() => {
    let active = true

    void chatApi
      .getMessages(threadId)
      .then((storedMessages) => {
        if (!active) {
          return
        }
        const history: ChatUIMessage[] = storedMessages.map((message) => ({
          id: message.id,
          role: message.role,
          parts: [
            { type: 'text', text: message.content },
            ...message.citations.map((citation) => ({
              type: 'data-citation' as const,
              id: citation.chunk_id,
              data: {
                citationIndex: citation.citation_index,
                chunkId: citation.chunk_id,
                ticker: citation.ticker,
                companyName: citation.company_name,
                filingType: citation.filing_type,
                filingDate: citation.filing_date,
                fiscalYear: citation.fiscal_year,
                accessionNumber: citation.accession_number,
                pageNumber: citation.page_number,
                sectionTitle: citation.section_title,
                sourceUrl: citation.source_url,
                excerpt: citation.excerpt,
              },
            })),
          ],
        }))
        setMessages(history)
      })
      .catch((loadError: unknown) => {
        if (active) {
          setHistoryError(
            loadError instanceof Error
              ? loadError.message
              : 'Unable to load this conversation.',
          )
        }
      })
      .finally(() => {
        if (active) {
          setHistoryLoading(false)
        }
      })

    return () => {
      active = false
    }
  }, [setMessages, threadId])

  useEffect(() => {
    endOfMessagesRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, status])

  const isStreaming = status === 'submitted' || status === 'streaming'
  const lastMessage = messages.at(-1)
  const showThinking =
    isStreaming &&
    (lastMessage?.role !== 'assistant' ||
      !lastMessage.parts.some(
        (part) => part.type === 'text' && part.text.length > 0,
      ))

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const text = input.trim()
    if (!text || historyLoading || historyError || isStreaming) {
      return
    }
    setInput('')
    void sendMessage({ text })
  }

  return (
    <>
      <header className="flex h-16 shrink-0 items-center border-b px-5 md:px-8">
        <div className="min-w-0">
          <h1 className="truncate text-base font-semibold">{title}</h1>
          <p className="text-xs text-muted-foreground">Document Copilot</p>
        </div>
      </header>

      <div className="flex-1 overflow-y-auto px-4 py-8 md:px-8">
        <div className="mx-auto flex min-h-full w-full max-w-3xl flex-col">
          {historyLoading ? (
            <div className="grid flex-1 place-items-center">
              <p className="text-sm text-muted-foreground" role="status">
                Loading conversation…
              </p>
            </div>
          ) : historyError ? (
            <div className="grid flex-1 place-items-center">
              <p className="text-sm text-destructive" role="alert">
                {historyError}
              </p>
            </div>
          ) : messages.length === 0 ? (
            <div className="grid flex-1 place-items-center py-16 text-center">
              <div>
                <div className="mx-auto mb-4 grid size-12 place-items-center rounded-2xl bg-accent text-primary">
                  <Sparkles aria-hidden="true" className="size-5" />
                </div>
                <h2 className="text-xl font-semibold">Ask about your documents</h2>
                <p className="mt-2 text-sm text-muted-foreground">
                  Your conversation history will stay here.
                </p>
              </div>
            </div>
          ) : (
            <div aria-live="polite" className="space-y-7">
              {messages.map((message) => (
                <article
                  className={`flex gap-3 ${
                    message.role === 'user' ? 'justify-end' : 'justify-start'
                  }`}
                  key={message.id}
                >
                  {message.role === 'assistant' && (
                    <div className="mt-0.5 grid size-8 shrink-0 place-items-center rounded-full bg-accent text-primary">
                      <Sparkles aria-hidden="true" className="size-4" />
                    </div>
                  )}
                  <div
                    className={`max-w-[85%] whitespace-pre-wrap break-words text-sm leading-7 ${
                      message.role === 'user'
                        ? 'rounded-2xl bg-primary px-4 py-3 text-primary-foreground'
                        : 'py-1 text-foreground'
                    }`}
                  >
                    {message.parts.map((part, index) => {
                      if (part.type === 'text') {
                        return (
                          <span key={`${message.id}-${index}`}>{part.text}</span>
                        )
                      }
                      return null
                    })}
                    {message.role === 'assistant' &&
                      message.parts.some(
                        (part) => part.type === 'data-citation',
                      ) && (
                      <ol className="mt-4 space-y-3 border-t pt-3">
                        {message.parts.flatMap((part) =>
                          part.type === 'data-citation' ? (
                            <li
                              className="rounded-lg border bg-card/60 p-3 text-xs leading-5"
                              key={part.data.chunkId}
                            >
                              <a
                                className="font-medium text-primary underline-offset-4 hover:underline"
                                href={part.data.sourceUrl}
                                rel="noreferrer"
                                target="_blank"
                              >
                                [{part.data.citationIndex}] {part.data.ticker} ·{' '}
                                {part.data.filingType}
                                {part.data.fiscalYear
                                  ? ` FY${part.data.fiscalYear}`
                                  : ''}
                                {part.data.pageNumber
                                  ? ` · p. ${part.data.pageNumber}`
                                  : ' · page unavailable'}
                              </a>
                              {part.data.sectionTitle && (
                                <p className="text-muted-foreground">
                                  {part.data.sectionTitle}
                                </p>
                              )}
                              <details className="mt-2">
                                <summary className="cursor-pointer text-muted-foreground">
                                  View source passage
                                </summary>
                                <p className="mt-2 whitespace-pre-wrap">
                                  {part.data.excerpt}
                                </p>
                              </details>
                            </li>
                          ) : [],
                        )}
                      </ol>
                    )}
                  </div>
                </article>
              ))}
              {showThinking && (
                <div className="flex items-center gap-3 text-sm text-muted-foreground">
                  <div className="grid size-8 place-items-center rounded-full bg-accent text-primary">
                    <Sparkles aria-hidden="true" className="size-4" />
                  </div>
                  <span className="flex items-center gap-2" role="status">
                    <LoaderCircle aria-hidden="true" className="size-4 animate-spin" />
                    Thinking…
                  </span>
                </div>
              )}
              <div ref={endOfMessagesRef} />
            </div>
          )}

          {error && (
            <p className="mt-5 text-sm text-destructive" role="alert">
              {error.message || 'Unable to send your message.'}
            </p>
          )}
        </div>
      </div>

      <div className="shrink-0 px-4 pb-5 pt-2 md:px-8">
        <form
          className="mx-auto flex max-w-3xl items-end gap-3 rounded-2xl border bg-card p-3 shadow-sm focus-within:ring-2 focus-within:ring-ring/40"
          onSubmit={handleSubmit}
        >
          <textarea
            aria-label="Message"
            className="max-h-40 min-h-10 flex-1 resize-y bg-transparent px-1 py-2 text-sm outline-none placeholder:text-muted-foreground disabled:cursor-not-allowed"
            disabled={historyLoading || Boolean(historyError)}
            onChange={(event) => setInput(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === 'Enter' && !event.shiftKey) {
                event.preventDefault()
                event.currentTarget.form?.requestSubmit()
              }
            }}
            placeholder="Ask a question about your documents…"
            value={input}
          />
          <Button
            aria-label="Send message"
            className="size-9 rounded-xl"
            disabled={!input.trim() || historyLoading || Boolean(historyError) || isStreaming}
            size="icon"
            type="submit"
          >
            <ArrowUp aria-hidden="true" />
          </Button>
        </form>
        <p className="mx-auto mt-2 max-w-3xl text-center text-xs text-muted-foreground">
          AI responses may be inaccurate. Verify important information.
        </p>
      </div>
    </>
  )
}
