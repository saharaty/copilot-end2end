import { useEffect, useMemo, useRef, useState, type FormEvent } from 'react'
import { DefaultChatTransport, type UIMessage } from 'ai'
import { ArrowUp, ExternalLink, LoaderCircle } from 'lucide-react'
import { useChat } from '@ai-sdk/react'

import { Button } from '@/components/ui/button'
import {
  chatApi,
  getChatAccessToken,
  type CitationData,
} from '@/lib/chat'
import { env } from '@/lib/env'

type ProgressData = { stage: string }
type ChatUIMessage = UIMessage<
  unknown,
  { citation: CitationData; progress: ProgressData }
>

interface ChatConversationProps {
  threadId: string
  title: string
  onTurnFinish: () => void | Promise<void>
}

const progressLabels: Record<string, string> = {
  searching_filings: 'Searching filings',
  no_matches: 'No matching filings found (no corpus match)',
  drafting_answer: 'Reviewing the retrieved passages',
  verifying_sources: 'Verifying every claim against its sources',
  saving_answer: 'Preparing your sourced answer',
  complete: 'Answer ready',
}

const progressSteps: Record<string, number> = {
  searching_filings: 1,
  no_matches: 1,
  drafting_answer: 2,
  verifying_sources: 3,
  saving_answer: 4,
  complete: 4,
}

async function chatFetch(input: RequestInfo | URL, init?: RequestInit) {
  let response: Response
  try {
    response = await fetch(input, init)
  } catch (error) {
    if (error instanceof TypeError) {
      throw new Error(
        'Network/CORS error: the backend could not be reached. Check the connection and try again.',
        { cause: error },
      )
    }
    throw error
  }

  if (response.status === 401) {
    throw new Error('Your session expired. Please sign in again.')
  }
  if (response.status === 403) {
    throw new Error('You no longer have access to this conversation.')
  }
  if (response.status === 410) {
    throw new Error('The filing retrieval has expired. Please retry your question.')
  }
  if (!response.ok) {
    throw new Error(
      `The assistant request failed (${response.status}). Please try again.`,
    )
  }
  return response
}

function citationParts(message: ChatUIMessage): CitationData[] {
  return message.parts.flatMap((part) =>
    part.type === 'data-citation' ? [part.data] : [],
  )
}

function currentProgress(message: ChatUIMessage | undefined): ProgressData | null {
  if (!message) {
    return null
  }
  const updates = message.parts.flatMap((part) =>
    part.type === 'data-progress' ? [part.data] : [],
  )
  return updates.at(-1) ?? null
}

function renderCitationLinks(
  text: string,
  citations: CitationData[],
  onSelect: (citation: CitationData) => void,
  keyPrefix: string,
) {
  const citationByIndex = new Map(
    citations.map((citation) => [citation.citationIndex, citation]),
  )

  return text.split(/(\[\d+\])/g).map((segment, index) => {
    const citationNumber = /^\[(\d+)\]$/.exec(segment)
    const citation = citationNumber
      ? citationByIndex.get(Number(citationNumber[1]))
      : undefined

    return citation ? (
      <button
        className="mx-0.5 inline-flex rounded px-1 font-semibold text-primary underline decoration-primary/40 underline-offset-2 hover:bg-accent"
        key={`${keyPrefix}-${index}`}
        onClick={() => onSelect(citation)}
        type="button"
      >
        {segment}
      </button>
    ) : (
      <span key={`${keyPrefix}-${index}`}>{segment}</span>
    )
  })
}

export function ChatConversation({
  threadId,
  title,
  onTurnFinish,
}: ChatConversationProps) {
  const [input, setInput] = useState('')
  const [historyLoading, setHistoryLoading] = useState(true)
  const [historyError, setHistoryError] = useState<string | null>(null)
  const [selectedCitation, setSelectedCitation] = useState<CitationData | null>(
    null,
  )
  const endOfMessagesRef = useRef<HTMLDivElement>(null)

  const transport = useMemo(
    () =>
      new DefaultChatTransport({
        api: `${env.apiBaseUrl}/chat/stream`,
        body: { threadId },
        fetch: chatFetch,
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
  const latestProgress =
    lastMessage?.role === 'assistant' ? currentProgress(lastMessage) : null
  const latestAssistant = messages.findLast(
    (message) => message.role === 'assistant',
  )
  const hasCitationSources =
    latestAssistant !== undefined &&
    citationParts(latestAssistant).length > 0
  const showThinking =
    isStreaming &&
    !latestProgress &&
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
    setSelectedCitation(null)
    setInput('')
    void sendMessage({ text })
  }

  return (
    <>
      <header className="flex h-16 shrink-0 items-center border-b px-5 md:px-8">
        <div className="flex min-w-0 items-center gap-3">
          <div className="grid size-10 shrink-0 place-items-center rounded-xl bg-black p-1">
            <img
              alt=""
              aria-hidden="true"
              className="size-full rounded-lg object-contain"
              src="/construction-and-tools.png"
            />
          </div>
          <div className="min-w-0 text-left">
            <h1 className="truncate text-base font-semibold">{title}</h1>
            <p className="text-xs text-muted-foreground">Document Copilot</p>
          </div>
        </div>
      </header>

      <div className="flex-1 overflow-y-auto px-4 py-8 md:px-8">
        <div className="mx-auto flex min-h-full w-full max-w-6xl flex-col gap-6 lg:flex-row lg:items-start lg:gap-8">
          <div className="min-w-0 flex-1">
            {historyLoading ? (
              <div className="grid min-h-64 place-items-center">
                <p className="text-sm text-muted-foreground" role="status">
                  Loading conversation…
                </p>
              </div>
            ) : historyError ? (
              <div className="grid min-h-64 place-items-center">
                <p className="text-sm text-destructive" role="alert">
                  {historyError}
                </p>
              </div>
            ) : messages.length === 0 ? (
              <div className="grid min-h-64 place-items-center py-16 text-center">
                <div>
                  <div className="mx-auto mb-4 grid size-14 place-items-center rounded-2xl bg-black p-1.5">
                    <img
                      alt=""
                      aria-hidden="true"
                      className="size-full rounded-xl object-contain"
                      src="/construction-and-tools.png"
                    />
                  </div>
                  <h2 className="text-xl font-semibold">
                    Ask about your documents
                  </h2>
                  <p className="mt-2 text-sm text-muted-foreground">
                    Your conversation history will stay here.
                  </p>
                </div>
              </div>
            ) : (
              <div aria-live="polite" className="space-y-7">
                {messages.map((message) => {
                  const citations = citationParts(message)
                  const progress = currentProgress(message)
                  const stage = progress?.stage
                  const label = stage ? progressLabels[stage] : undefined
                  const step = stage ? progressSteps[stage] : undefined

                  return (
                    <article
                      className={`flex gap-3 ${
                        message.role === 'user'
                          ? 'justify-end'
                          : 'justify-start'
                      }`}
                      key={message.id}
                    >
                      {message.role === 'assistant' && (
                        <div className="mt-0.5 grid size-9 shrink-0 place-items-center rounded-xl bg-black p-1">
                          <img
                            alt=""
                            aria-hidden="true"
                            className="size-full rounded-lg object-contain"
                            src="/construction-and-tools.png"
                          />
                        </div>
                      )}
                      <div
                        className={`max-w-full break-words text-sm leading-7 ${
                          message.role === 'user'
                            ? 'max-w-[85%] whitespace-pre-wrap rounded-2xl bg-primary px-4 py-3 text-primary-foreground'
                            : 'min-w-0 flex-1 py-1 text-foreground'
                        }`}
                      >
                        {label && (
                          <p
                            className="mb-2 flex items-center gap-2 text-xs text-muted-foreground"
                            role="status"
                          >
                            {isStreaming &&
                              message.id === lastMessage?.id && (
                                <LoaderCircle
                                  aria-hidden="true"
                                  className="size-3.5 animate-spin"
                                />
                              )}
                            {step && stage !== 'complete'
                              ? `Step ${step} of 4 · `
                              : ''}
                            {label}
                          </p>
                        )}
                        {message.parts.map((part, index) => {
                          if (part.type !== 'text') {
                            return null
                          }
                          return (
                            <span key={`${message.id}-${index}`}>
                              {message.role === 'assistant'
                                ? renderCitationLinks(
                                    part.text,
                                    citations,
                                    setSelectedCitation,
                                    `${message.id}-${index}`,
                                  )
                                : part.text}
                            </span>
                          )
                        })}
                        {message.role === 'assistant' &&
                          citations.length > 0 && (
                            <div className="mt-4 border-t pt-3">
                              <p className="mb-2 text-xs font-medium text-muted-foreground">
                                Sources · {citations.length}
                              </p>
                              <ol className="space-y-2">
                                {citations.map((citation) => (
                                  <li key={citation.chunkId}>
                                    <button
                                      aria-pressed={
                                        selectedCitation?.chunkId ===
                                        citation.chunkId
                                      }
                                      className={`w-full rounded-lg border p-3 text-left text-xs leading-5 transition-colors hover:bg-accent/60 ${
                                        selectedCitation?.chunkId ===
                                        citation.chunkId
                                          ? 'border-primary/50 bg-accent/50'
                                          : 'bg-card/60'
                                      }`}
                                      onClick={() =>
                                        setSelectedCitation(citation)
                                      }
                                      type="button"
                                    >
                                      <span className="block font-medium text-primary">
                                        [{citation.citationIndex}] ·{' '}
                                        {citation.companyName} (
                                        {citation.ticker})
                                      </span>
                                      <span className="block text-foreground">
                                        {citation.filingType}
                                        {citation.fiscalYear
                                          ? ` · FY${citation.fiscalYear}`
                                          : ''}
                                        {' · '}
                                        {citation.filingDate}
                                        {citation.pageNumber
                                          ? ` · p. ${citation.pageNumber}`
                                          : ' · page unavailable'}
                                      </span>
                                      <span className="block text-muted-foreground">
                                        {citation.sectionTitle ??
                                          'Section unavailable'}
                                      </span>
                                    </button>
                                  </li>
                                ))}
                              </ol>
                            </div>
                          )}
                      </div>
                    </article>
                  )
                })}
                {showThinking && (
                  <div className="flex items-center gap-3 text-sm text-muted-foreground">
                    <div className="grid size-9 place-items-center rounded-xl bg-black p-1">
                      <img
                        alt=""
                        aria-hidden="true"
                        className="size-full rounded-lg object-contain"
                        src="/construction-and-tools.png"
                      />
                    </div>
                    <span className="flex items-center gap-2" role="status">
                      <LoaderCircle
                        aria-hidden="true"
                        className="size-4 animate-spin"
                      />
                      Connecting to filing search…
                    </span>
                  </div>
                )}
                <div ref={endOfMessagesRef} />
              </div>
            )}

            {error && (
              <div
                className="mt-5 rounded-lg border border-destructive/30 bg-destructive/5 p-3 text-sm text-destructive"
                role="alert"
              >
                {error.message ||
                  'The assistant could not complete this request. Please try again.'}
              </div>
            )}
          </div>

          <aside
            aria-label="Citation source passage"
            className="w-full shrink-0 rounded-xl border bg-card p-4 lg:sticky lg:top-6 lg:w-80"
          >
            {selectedCitation ? (
              <div className="space-y-4">
                <div>
                  <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
                    Source passage · [{selectedCitation.citationIndex}]
                  </p>
                  <h2 className="mt-1 text-sm font-semibold">
                    {selectedCitation.companyName} ({selectedCitation.ticker})
                  </h2>
                  <p className="text-xs text-muted-foreground">
                    {selectedCitation.filingType}
                    {selectedCitation.fiscalYear
                      ? ` · FY${selectedCitation.fiscalYear}`
                      : ''}
                    {' · '}
                    {selectedCitation.filingDate}
                  </p>
                  <p className="mt-1 text-xs text-muted-foreground">
                    {selectedCitation.pageNumber
                      ? `Page ${selectedCitation.pageNumber}`
                      : 'Page unavailable'}
                    {selectedCitation.sectionTitle
                      ? ` · ${selectedCitation.sectionTitle}`
                      : ''}
                  </p>
                </div>
                {selectedCitation.excerpt.trim() ? (
                  <blockquote className="max-h-[55vh] overflow-y-auto whitespace-pre-wrap border-l-2 border-primary/40 pl-3 text-sm leading-6 text-foreground">
                    {selectedCitation.excerpt}
                  </blockquote>
                ) : (
                  <p className="text-sm text-muted-foreground">
                    This citation has no stored source excerpt.
                  </p>
                )}
                <a
                  className="inline-flex items-center gap-1.5 text-xs font-medium text-primary underline-offset-4 hover:underline"
                  href={selectedCitation.sourceUrl}
                  rel="noreferrer"
                  target="_blank"
                >
                  Open filing source
                  <ExternalLink aria-hidden="true" className="size-3.5" />
                </a>
              </div>
            ) : (
              <div className="py-2">
                <h2 className="text-sm font-semibold">Verify a claim</h2>
                <p className="mt-1 text-xs leading-5 text-muted-foreground">
                  {messages.length === 0
                    ? 'No filing traits or passages are available yet (ask a question to search the corpus).'
                    : hasCitationSources
                      ? 'Select a citation to see its exact filing passage.'
                      : 'No source passages are attached to this answer (no corpus match).'}
                </p>
              </div>
            )}
          </aside>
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
            disabled={
              !input.trim() ||
              historyLoading ||
              Boolean(historyError) ||
              isStreaming
            }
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
