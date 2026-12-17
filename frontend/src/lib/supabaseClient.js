import { createClient } from '@supabase/supabase-js'

const RAW_URL = (import.meta.env.VITE_SUPABASE_URL || '').trim().replace(/\/+$/, '')
const RAW_ANON_KEY = (import.meta.env.VITE_SUPABASE_ANON_KEY || '').trim()

const looksValidUrl =
  RAW_URL.startsWith('http') && !RAW_URL.toLowerCase().includes('your-project-ref.supabase.co')
const looksValidKey =
  RAW_ANON_KEY.length > 0 && !RAW_ANON_KEY.toLowerCase().startsWith('your-')

export const isSupabaseConfigured = Boolean(looksValidUrl && looksValidKey)

export const supabase = isSupabaseConfigured
  ? createClient(RAW_URL, RAW_ANON_KEY, {
      auth: {
        persistSession: true,
        autoRefreshToken: true,
        detectSessionInUrl: true,
      },
    })
  : null
