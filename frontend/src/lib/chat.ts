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
