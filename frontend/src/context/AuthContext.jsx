import { createContext, useCallback, useContext, useEffect, useState } from 'react'
import { isSupabaseConfigured, supabase } from '../lib/supabaseClient'
import { fetchMyProfile, updateMyProfile } from '../services/assessmentApi'

const AuthContext = createContext(null)

export function AuthProvider({ children }) {
  const [session, setSession] = useState(null)
  const [user, setUser] = useState(null)
  const [profile, setProfile] = useState(null)
  const [loading, setLoading] = useState(true)
  const [authError, setAuthError] = useState(null)

  const loadProfileForSession = useCallback(async (activeSession) => {
    if (!activeSession?.access_token || !activeSession?.user) {
      setProfile(null)
      return null
    }
    try {
      const me = await fetchMyProfile(activeSession.access_token)
      setProfile(me)
      return me
    } catch {
      // Fallback to direct RLS-protected Supabase select if FastAPI backend is temporarily down
      if (supabase) {
        const { data } = await supabase
          .from('profiles')
          .select('id, full_name, phone, role, created_at')
          .eq('id', activeSession.user.id)
          .maybeSingle()
        if (data) {
          const merged = { ...data, email: activeSession.user.email }
          setProfile(merged)
          return merged
        }
      }
      setProfile({
        id: activeSession.user.id,
        email: activeSession.user.email,
        full_name:
          activeSession.user.user_metadata?.full_name ||
          activeSession.user.email?.split('@')[0] ||
          'Farmer',
        phone: activeSession.user.user_metadata?.phone || null,
        role: 'farmer',
      })
      return null
    }
  }, [])

  useEffect(() => {
    let mounted = true
    if (!isSupabaseConfigured || !supabase) {
      setLoading(false)
      return () => {
        mounted = false
      }
    }

    supabase.auth
      .getSession()
      .then(async ({ data, error }) => {
        if (!mounted) return
        if (error) {
          setAuthError(error.message)
        }
        const currentSession = data?.session || null
        setSession(currentSession)
        setUser(currentSession?.user || null)
        if (currentSession) {
          await loadProfileForSession(currentSession)
        }
        if (mounted) setLoading(false)
      })
      .catch(() => {
        if (mounted) setLoading(false)
      })

    const { data: listener } = supabase.auth.onAuthStateChange(
      async (_event, nextSession) => {
        if (!mounted) return
        setSession(nextSession || null)
        setUser(nextSession?.user || null)
        if (nextSession) {
          await loadProfileForSession(nextSession)
        } else {
          setProfile(null)
        }
        setLoading(false)
      }
    )

    return () => {
      mounted = false
      listener?.subscription?.unsubscribe()
    }
  }, [loadProfileForSession])

  const signUpFarmer = async ({ fullName, phone, email, password }) => {
    if (!supabase) {
      throw new Error(
        'Supabase is not configured. Set VITE_SUPABASE_URL and VITE_SUPABASE_ANON_KEY in frontend/.env.'
      )
    }
    setAuthError(null)
    // Public registration NEVER sends a role field; DB trigger & backend hardcode 'farmer'
    const { data, error } = await supabase.auth.signUp({
      email: email.trim(),
      password,
      options: {
        data: {
          full_name: fullName.trim(),
          phone: phone?.trim() || null,
        },
      },
    })
    if (error) {
      const msg = error.message || 'Signup failed.'
      if (msg.toLowerCase().includes('rate limit')) {
        throw new Error(
          `${msg}. Supabase's default email service is limited (2 emails/hour). In Supabase Dashboard -> Authentication -> Providers -> Email, turn OFF "Confirm email" for local development (or configure Custom SMTP).`
        )
      }
      throw new Error(msg)
    }

    if (data?.session) {
      setSession(data.session)
      setUser(data.user)
      await loadProfileForSession(data.session)
      return {
        user: data.user,
        session: data.session,
        requiresEmailConfirmation: false,
      }
    }

    return {
      user: data?.user || null,
      session: null,
      requiresEmailConfirmation: true,
    }
  }

  const signInWithPassword = async ({ email, password }) => {
    if (!supabase) {
      throw new Error(
        'Supabase is not configured. Set VITE_SUPABASE_URL and VITE_SUPABASE_ANON_KEY in frontend/.env.'
      )
    }
    setAuthError(null)
    const { data, error } = await supabase.auth.signInWithPassword({
      email: email.trim(),
      password,
    })
    if (error) {
      const msg = error.message || 'Signup failed.'
      if (msg.toLowerCase().includes('rate limit')) {
        throw new Error(
          `${msg}. Supabase's default email service is limited (2 emails/hour). In Supabase Dashboard -> Authentication -> Providers -> Email, turn OFF "Confirm email" for local development (or configure Custom SMTP).`
        )
      }
      throw new Error(msg)
    }
    setSession(data.session)
    setUser(data.user)
    const loadedProfile = await loadProfileForSession(data.session)
    return { session: data.session, user: data.user, profile: loadedProfile }
  }

  const signOut = async () => {
    if (supabase) {
      await supabase.auth.signOut()
    }
    setSession(null)
    setUser(null)
    setProfile(null)
  }

  const saveProfile = async ({ fullName, phone }) => {
    if (!session?.access_token) {
      throw new Error('Authentication required to update your profile.')
    }
    const updated = await updateMyProfile(
      { full_name: fullName.trim(), phone: phone?.trim() || null },
      session.access_token
    )
    setProfile(updated)
    return updated
  }

  const value = {
    session,
    user,
    profile,
    loading,
    authError,
    isAuthenticated: Boolean(session?.access_token && user),
    isSupabaseConfigured,
    signUpFarmer,
    signInWithPassword,
    signOut,
    saveProfile,
    refreshProfile: () => loadProfileForSession(session),
  }

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth() {
  const ctx = useContext(AuthContext)
  if (!ctx) {
    throw new Error('useAuth must be used inside an <AuthProvider>.')
  }
  return ctx
}
