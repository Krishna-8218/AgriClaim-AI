import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

// Hoisted mock state for Supabase Auth + API responses
const authState = {
  session: null,
  listener: null,
}

const mockSignUp = vi.fn(async ({ email, options }) => {
  const user = { id: 'uid-farmer-1', email, user_metadata: options?.data || {} }
  const session = { access_token: 'jwt-farmer-1', user }
  authState.session = session
  if (authState.listener) authState.listener('SIGNED_IN', session)
  return { data: { user, session }, error: null }
})

const mockSignInWithPassword = vi.fn(async ({ email }) => {
  const user = { id: 'uid-farmer-1', email, user_metadata: { full_name: 'Daniel Mwangi' } }
  const session = { access_token: 'jwt-farmer-1', user }
  authState.session = session
  if (authState.listener) authState.listener('SIGNED_IN', session)
  return { data: { user, session }, error: null }
})

const mockSignOut = vi.fn(async () => {
  authState.session = null
  if (authState.listener) authState.listener('SIGNED_OUT', null)
  return { error: null }
})

const mockGetSession = vi.fn(async () => ({
  data: { session: authState.session },
  error: null,
}))

vi.mock('../lib/supabaseClient', () => ({
  isSupabaseConfigured: true,
  supabase: {
    auth: {
      getSession: (...args) => mockGetSession(...args),
      onAuthStateChange: (cb) => {
        authState.listener = cb
        return { data: { subscription: { unsubscribe: vi.fn() } } }
      },
      signUp: (...args) => mockSignUp(...args),
      signInWithPassword: (...args) => mockSignInWithPassword(...args),
      signOut: (...args) => mockSignOut(...args),
    },
    from: () => ({
      select: () => ({
        eq: () => ({
          maybeSingle: async () => ({
            data: { id: 'uid-farmer-1', full_name: 'Daniel Mwangi', phone: '+254712345678', role: 'farmer' },
          }),
        }),
      }),
    }),
  },
}))

vi.mock('../services/assessmentApi', () => ({
  API_BASE_URL: 'http://127.0.0.1:8010',
  fetchBackendHealth: vi.fn(async () => ({
    status: 'healthy',
    active_device: 'cuda',
    cuda_available: true,
    models: {},
  })),
  fetchMyProfile: vi.fn(async () => ({
    id: 'uid-farmer-1',
    email: 'daniel@example.com',
    full_name: 'Daniel Mwangi',
    phone: '+254712345678',
    role: 'farmer',
  })),
  updateMyProfile: vi.fn(async (payload) => ({
    id: 'uid-farmer-1',
    email: 'daniel@example.com',
    full_name: payload.full_name,
    phone: payload.phone,
    role: 'farmer',
  })),
  fetchAssessmentHistory: vi.fn(async () => []),
  fetchMyClaims: vi.fn(async () => []),
  submitPersistedAssessment: vi.fn(),
  createClaimRecord: vi.fn(),
}))

import App from '../App'

describe('Phase 4A Frontend Auth, Session Persistence & Protected Routes', () => {
  beforeEach(() => {
    authState.session = null
    authState.listener = null
    vi.clearAllMocks()
    window.history.pushState({}, '', '/')
  })

  it('redirects unauthenticated users away from protected /dashboard route to /login', async () => {
    window.history.pushState({}, '', '/dashboard')
    render(<App />)

    await waitFor(() => {
      expect(screen.getByText(/Sign in to AgriClaim AI/i)).toBeInTheDocument()
    })
  })

  it('enforces farmer-only signup (never sends role) and password complexity validation', async () => {
    window.history.pushState({}, '', '/register')
    render(<App />)

    await waitFor(() => {
      expect(screen.getByText(/Farmer Account Registration/i)).toBeInTheDocument()
    })

    // Switching to Officer tab removes public registration
    fireEvent.click(screen.getByRole('button', { name: /Insurance Officer/i }))
    expect(screen.queryByRole('button', { name: /Farmer Register/i })).not.toBeInTheDocument()
    expect(screen.getByText(/Officer accounts cannot be created via public signup/i)).toBeInTheDocument()

    // Switch back to Farmer Register
    fireEvent.click(screen.getByRole('button', { name: /Farmer/i }))
    fireEvent.click(screen.getByRole('button', { name: /Farmer Register/i }))

    fireEvent.change(screen.getByPlaceholderText(/Daniel Mwangi/i), { target: { value: 'Daniel Mwangi' } })
    fireEvent.change(screen.getByPlaceholderText(/farmer@example\.com/i), { target: { value: 'daniel@example.com' } })
    fireEvent.change(screen.getByPlaceholderText(/Minimum 8 characters/i), { target: { value: 'onlyletters' } })
    fireEvent.change(screen.getByPlaceholderText(/Re-enter password/i), { target: { value: 'onlyletters' } })
    fireEvent.click(screen.getByRole('button', { name: /Create Farmer Account/i }))

    expect(screen.getByText(/at least one letter and one number/i)).toBeInTheDocument()
    expect(mockSignUp).not.toHaveBeenCalled()

    // Valid strong password submits signup WITHOUT any role field in options.data
    fireEvent.change(screen.getByPlaceholderText(/Minimum 8 characters/i), { target: { value: 'Farmer2026!' } })
    fireEvent.change(screen.getByPlaceholderText(/Re-enter password/i), { target: { value: 'Farmer2026!' } })
    fireEvent.click(screen.getByRole('button', { name: /Create Farmer Account/i }))

    await waitFor(() => {
      expect(mockSignUp).toHaveBeenCalledTimes(1)
    })
    const signUpArg = mockSignUp.mock.calls[0][0]
    expect(signUpArg.options.data).not.toHaveProperty('role')

    await waitFor(() => {
      expect(screen.getByText(/Welcome, Daniel Mwangi/i)).toBeInTheDocument()
    })
  })

  it('persists session on protected routes and supports login + logout', async () => {
    // Pre-populate persisted session returned by supabase.auth.getSession()
    authState.session = {
      access_token: 'jwt-farmer-1',
      user: { id: 'uid-farmer-1', email: 'daniel@example.com' },
    }
    window.history.pushState({}, '', '/dashboard')
    render(<App />)

    await waitFor(() => {
      expect(screen.getByText(/Welcome, Daniel Mwangi/i)).toBeInTheDocument()
    })

    // Trigger Sign Out inside Dashboard sidebar
    fireEvent.click(screen.getByRole('button', { name: /Sign Out/i }))

    await waitFor(() => {
      expect(mockSignOut).toHaveBeenCalledTimes(1)
      expect(screen.getByText(/Sign in to AgriClaim AI/i)).toBeInTheDocument()
    })

    // Log back in cleanly
    fireEvent.change(screen.getByPlaceholderText(/farmer@example\.com/i), { target: { value: 'daniel@example.com' } })
    fireEvent.change(screen.getByPlaceholderText(/Minimum 8 characters/i), { target: { value: 'Farmer2026!' } })
    fireEvent.click(screen.getByRole('button', { name: /Sign In as Farmer/i }))

    await waitFor(() => {
      expect(mockSignInWithPassword).toHaveBeenCalledTimes(1)
      expect(screen.getByText(/Welcome, Daniel Mwangi/i)).toBeInTheDocument()
    })
  })
})
