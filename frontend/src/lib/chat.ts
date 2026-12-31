import { api } from '@/lib/api'
import { supabase } from '@/lib/supabase'

export interface ChatThread {
  id: string
  title: string | null
  created_at: string
  updated_at: string
}

export interface StoredChatMessage {
  id: string
  position: number
  role: 'user' | 'assistant'
  content: string
  created_at: string
  citations: StoredCitation[]
}

export interface CitationData {
  citationIndex: number
  chunkId: string
  ticker: string
  companyName: string
  filingType: string
  filingDate: string
  fiscalYear: number | null
  accessionNumber: string
  pageNumber: number | null
  sectionTitle: string | null
  sourceUrl: string
  excerpt: string
}

export interface StoredCitation {
  citation_index: number
  chunk_id: string
  excerpt: string
  ticker: string
  company_name: string
  filing_type: string
  filing_date: string
  fiscal_year: number | null
  accession_number: string
  page_number: number | null
  section_title: string | null
  source_url: string
}

export const chatApi = {
  listThreads: () => api.get<ChatThread[]>('/chat/threads'),
  createThread: () => api.post<ChatThread>('/chat/threads', {}),
  getMessages: (threadId: string) =>
    api.get<StoredChatMessage[]>(
      `/chat/threads/${encodeURIComponent(threadId)}/messages`,
    ),
}

export async function getChatAccessToken(): Promise<string> {
  const { data, error } = await supabase.auth.getSession()
  if (error) {
    throw error
  }

  const accessToken = data.session?.access_token
  if (!accessToken) {
    throw new Error('No active Supabase session.')
  }
  return accessToken
}
