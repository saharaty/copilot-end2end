function requiredEnv(name: string, value: string | undefined): string {
  const normalized = value?.trim()
  if (!normalized) {
    throw new Error(`Missing required environment variable: ${name}`)
  }
  return normalized
}

const apiBaseUrl = requiredEnv(
  'VITE_API_BASE_URL',
  import.meta.env.VITE_API_BASE_URL,
)

try {
  new URL(apiBaseUrl)
} catch {
  throw new Error('VITE_API_BASE_URL must be an absolute URL')
}

export const env = {
  apiBaseUrl: apiBaseUrl.replace(/\/+$/, ''),
  supabaseUrl: requiredEnv(
    'VITE_SUPABASE_URL',
    import.meta.env.VITE_SUPABASE_URL,
  ),
  supabaseAnonKey: requiredEnv(
    'VITE_SUPABASE_ANON_KEY',
    import.meta.env.VITE_SUPABASE_ANON_KEY,
  ),
}
