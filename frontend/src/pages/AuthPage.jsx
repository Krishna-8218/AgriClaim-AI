import { useEffect, useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { Briefcase, Loader2, LogOut, ShieldCheck, Tractor } from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import Navbar from '../components/Navbar'
import WarningBanner from '../components/WarningBanner'

export default function AuthPage({ defaultMode = 'login' }) {
  const navigate = useNavigate()
  const location = useLocation()
  const {
    isAuthenticated,
    isSupabaseConfigured,
    profile,
    user,
    signUpFarmer,
    signInWithPassword,
    signOut,
  } = useAuth()

  const redirectTo = location.state?.from || '/dashboard'
  const [mode, setMode] = useState(
    location.pathname === '/register' ? 'register' : defaultMode
  )
  const [roleTab, setRoleTab] = useState('farmer')
  const [form, setForm] = useState({
    fullName: '',
    phone: '',
    email: '',
    password: '',
    confirmPassword: '',
  })
  const [errors, setErrors] = useState({})
  const [submitError, setSubmitError] = useState(null)
  const [infoMessage, setInfoMessage] = useState(null)
  const [submitting, setSubmitting] = useState(false)

  useEffect(() => {
    setMode(location.pathname === '/register' ? 'register' : defaultMode)
    setErrors({})
    setSubmitError(null)
  }, [location.pathname, defaultMode])

  useEffect(() => {
    if (roleTab === 'officer' && mode === 'register') {
      setMode('login')
    }
  }, [roleTab, mode])

  const handleChange = (field) => (e) => {
    setForm((prev) => ({ ...prev, [field]: e.target.value }))
    setErrors((prev) => ({ ...prev, [field]: undefined }))
    setSubmitError(null)
    setInfoMessage(null)
  }

  const validate = () => {
    const next = {}
    if (mode === 'register') {
      if (form.fullName.trim().length < 2) {
        next.fullName = 'Full name must be at least 2 characters.'
      }
      if (form.phone.trim() && !/^[+\d\s\-()]{7,20}$/.test(form.phone.trim())) {
        next.phone = 'Enter a valid phone number (7–20 characters) or leave blank.'
      }
    }
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(form.email.trim())) {
      next.email = 'Please enter a valid email address.'
    }
    if (form.password.length < 8) {
      next.password = 'Password must be at least 8 characters.'
    } else if (
      mode === 'register' &&
      (!/[A-Za-z]/.test(form.password) || !/\d/.test(form.password))
    ) {
      next.password = 'Password must include at least one letter and one number.'
    }
    if (mode === 'register' && form.confirmPassword !== form.password) {
      next.confirmPassword = 'Passwords do not match.'
    }
    setErrors(next)
    return Object.keys(next).length === 0
  }

  const handleSubmit = async (e) => {
    e.preventDefault()
    setSubmitError(null)
    setInfoMessage(null)
    if (!validate()) return

    setSubmitting(true)
    try {
      if (mode === 'register') {
        const res = await signUpFarmer({
          fullName: form.fullName,
          phone: form.phone,
          email: form.email,
          password: form.password,
        })
        if (res.requiresEmailConfirmation) {
          setInfoMessage(
            'Account created! Please check your email inbox and confirm your address via the Supabase verification link before signing in.'
          )
        } else {
          navigate(redirectTo, { replace: true })
        }
      } else {
        const res = await signInWithPassword({
          email: form.email,
          password: form.password,
        })
        if (roleTab === 'officer' && res.profile?.role !== 'officer') {
          await signOut()
          setSubmitError(
            'Signed-in user does not hold an authorized officer role. Only administrator-provisioned officer accounts may sign in via Officer Login.'
          )
          return
        }
        navigate(redirectTo, { replace: true })
      }
    } catch (err) {
      setSubmitError(err?.message || 'Authentication failed.')
    } finally {
      setSubmitting(false)
    }
  }

  const inputClass =
    'w-full rounded-xl border border-[#E7E4D9] bg-[#FAF8F1]/50 px-3.5 py-2.5 text-sm text-[#344536] placeholder:text-[#65705F]/70 outline-none transition focus:border-[#87977A] focus:bg-white'

  return (
    <div className="min-h-screen bg-[#FAF8F1] text-[#344536]">
      <Navbar />

      <div className="mx-auto max-w-xl px-4 py-10 sm:px-6 sm:py-14">
        <div className="rounded-3xl border border-[#E7E4D9] bg-white p-6 shadow-[0_6px_28px_rgba(52,69,54,0.05)] sm:p-8">
          <div className="mb-6 flex items-center gap-3.5">
            <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-[#87977A] text-white">
              <ShieldCheck className="h-5 w-5" />
            </div>
            <div>
              <h1 className="font-heading text-xl font-semibold text-[#344536] sm:text-2xl">
                {mode === 'login' ? 'Sign in to AgriClaim AI' : 'Farmer Account Registration'}
              </h1>
              <p className="text-xs text-[#65705F]">
                Secured via Supabase Authentication &amp; Row Level Security
              </p>
            </div>
          </div>

          {!isSupabaseConfigured && (
            <div className="mb-5">
              <WarningBanner
                variant="warning"
                title="Supabase Configuration Required"
                items={[
                  'Add VITE_SUPABASE_URL and VITE_SUPABASE_ANON_KEY to frontend/.env to enable real authentication.',
                  'See SUPABASE_SETUP.md for SQL migration and dashboard setup steps.',
                ]}
              />
            </div>
          )}

          {isAuthenticated && (
            <div className="mb-5 rounded-2xl border border-[#A9B69A] bg-[#FAF8F1] p-4 text-sm text-[#344536]">
              <p className="font-semibold">
                Currently signed in as {profile?.full_name || user?.email} ({profile?.role || 'farmer'})
              </p>
              <div className="mt-3 flex flex-wrap gap-2.5">
                <Link
                  to="/dashboard"
                  className="rounded-xl bg-[#75896B] px-3.5 py-2 text-xs font-medium text-white hover:bg-[#66785D]"
                >
                  Go to Dashboard
                </Link>
                <button
                  type="button"
                  onClick={signOut}
                  className="inline-flex items-center gap-1.5 rounded-xl border border-[#E7E4D9] bg-white px-3.5 py-2 text-xs font-medium text-[#344536] hover:bg-[#E9E8DC]/50"
                >
                  <LogOut className="h-3.5 w-3.5" />
                  Sign Out
                </button>
              </div>
            </div>
          )}

          {/* Role Tab */}
          <div className="grid grid-cols-2 gap-2 rounded-xl bg-[#E9E8DC] p-1">
            <button
              type="button"
              onClick={() => {
                setRoleTab('farmer')
                setSubmitError(null)
              }}
              className={`flex items-center justify-center gap-2 rounded-lg px-3 py-2 text-sm font-medium transition ${
                roleTab === 'farmer'
                  ? 'bg-white text-[#344536] shadow-2xs'
                  : 'text-[#65705F] hover:text-[#344536]'
              }`}
            >
              <Tractor className="h-4 w-4" />
              Farmer
            </button>
            <button
              type="button"
              onClick={() => {
                setRoleTab('officer')
                setMode('login')
                setSubmitError(null)
              }}
              className={`flex items-center justify-center gap-2 rounded-lg px-3 py-2 text-sm font-medium transition ${
                roleTab === 'officer'
                  ? 'bg-white text-[#344536] shadow-2xs'
                  : 'text-[#65705F] hover:text-[#344536]'
              }`}
            >
              <Briefcase className="h-4 w-4" />
              Insurance Officer
            </button>
          </div>

          {roleTab === 'officer' && (
            <div className="mt-4">
              <WarningBanner
                variant="info"
                title="Administrator-Provisioned Officer Access"
                items={[
                  'Officer accounts cannot be created via public signup. Officer roles are assigned exclusively by an administrator in the database.',
                  'AgriClaim AI currently serves farmer crop assessment and policy insights.',
                ]}
              />
            </div>
          )}

          {/* Sign In / Register Mode Tabs */}
          <div className="mt-5 flex border-b border-[#E7E4D9] text-sm font-medium">
            <button
              type="button"
              onClick={() => {
                setMode('login')
                setErrors({})
                setSubmitError(null)
              }}
              className={`border-b-2 px-4 pb-2.5 transition ${
                mode === 'login'
                  ? 'border-[#75896B] font-semibold text-[#344536]'
                  : 'border-transparent text-[#65705F] hover:text-[#344536]'
              }`}
            >
              Sign In
            </button>
            {roleTab === 'farmer' && (
              <button
                type="button"
                onClick={() => {
                  setMode('register')
                  setErrors({})
                  setSubmitError(null)
                }}
                className={`border-b-2 px-4 pb-2.5 transition ${
                  mode === 'register'
                    ? 'border-[#75896B] font-semibold text-[#344536]'
                    : 'border-transparent text-[#65705F] hover:text-[#344536]'
                }`}
              >
                Farmer Register
              </button>
            )}
          </div>

          <form onSubmit={handleSubmit} noValidate className="mt-5 space-y-4">
            {mode === 'register' && (
              <>
                <div>
                  <label className="mb-1.5 block text-xs font-semibold text-[#344536]">
                    Full Name
                  </label>
                  <input
                    type="text"
                    value={form.fullName}
                    onChange={handleChange('fullName')}
                    placeholder="e.g. Daniel Mwangi"
                    className={inputClass}
                  />
                  {errors.fullName && (
                    <p className="mt-1 text-xs text-[#B9785E]">{errors.fullName}</p>
                  )}
                </div>

                <div>
                  <label className="mb-1.5 block text-xs font-semibold text-[#344536]">
                    Phone Number (Optional)
                  </label>
                  <input
                    type="tel"
                    value={form.phone}
                    onChange={handleChange('phone')}
                    placeholder="e.g. +254 712 345 678"
                    className={inputClass}
                  />
                  {errors.phone && (
                    <p className="mt-1 text-xs text-[#B9785E]">{errors.phone}</p>
                  )}
                </div>
              </>
            )}

            <div>
              <label className="mb-1.5 block text-xs font-semibold text-[#344536]">
                Email Address
              </label>
              <input
                type="email"
                value={form.email}
                onChange={handleChange('email')}
                placeholder="farmer@example.com"
                className={inputClass}
              />
              {errors.email && (
                <p className="mt-1 text-xs text-[#B9785E]">{errors.email}</p>
              )}
            </div>

            <div>
              <label className="mb-1.5 block text-xs font-semibold text-[#344536]">
                Password
              </label>
              <input
                type="password"
                value={form.password}
                onChange={handleChange('password')}
                placeholder="Minimum 8 characters (letters + numbers)"
                className={inputClass}
              />
              {errors.password && (
                <p className="mt-1 text-xs text-[#B9785E]">{errors.password}</p>
              )}
            </div>

            {mode === 'register' && (
              <div>
                <label className="mb-1.5 block text-xs font-semibold text-[#344536]">
                  Confirm Password
                </label>
                <input
                  type="password"
                  value={form.confirmPassword}
                  onChange={handleChange('confirmPassword')}
                  placeholder="Re-enter password"
                  className={inputClass}
                />
                {errors.confirmPassword && (
                  <p className="mt-1 text-xs text-[#B9785E]">{errors.confirmPassword}</p>
                )}
              </div>
            )}

            {submitError && (
              <WarningBanner
                variant="error"
                title="Authentication Error"
                items={[submitError]}
              />
            )}

            {infoMessage && (
              <WarningBanner
                variant="info"
                title="Verification Required"
                items={[infoMessage]}
              />
            )}

            <button
              type="submit"
              disabled={submitting || !isSupabaseConfigured}
              className="flex w-full items-center justify-center gap-2 rounded-xl bg-[#75896B] px-4 py-3 text-sm font-medium text-white transition hover:bg-[#66785D] disabled:cursor-not-allowed disabled:opacity-60"
            >
              {submitting ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" />
                  {mode === 'login' ? 'Signing In...' : 'Creating Farmer Account...'}
                </>
              ) : mode === 'login' ? (
                `Sign In as ${roleTab === 'farmer' ? 'Farmer' : 'Officer'}`
              ) : (
                'Create Farmer Account'
              )}
            </button>
          </form>

          <div className="mt-6 flex items-center justify-between border-t border-[#E7E4D9] pt-4 text-xs text-[#65705F]">
            <Link to="/" className="hover:text-[#344536]">
              Back to Home
            </Link>
            <span>Protected routes require an active session</span>
          </div>
        </div>
      </div>
    </div>
  )
}
