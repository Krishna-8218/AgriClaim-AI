import { useEffect, useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { Briefcase, Loader2, LogOut, ShieldCheck, Tractor } from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import { useLanguage } from '../context/LanguageContext'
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
  const { t } = useLanguage()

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
        next.fullName = t('auth.errNameLength')
      }
      if (form.phone.trim() && !/^[+\d\s\-()]{7,20}$/.test(form.phone.trim())) {
        next.phone = t('auth.errPhone')
      }
    }
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(form.email.trim())) {
      next.email = t('auth.errEmail')
    }
    if (form.password.length < 8) {
      next.password = t('auth.errPassMin')
    } else if (
      mode === 'register' &&
      (!/[A-Za-z]/.test(form.password) || !/\d/.test(form.password))
    ) {
      next.password = t('auth.errPassComplex')
    }
    if (mode === 'register' && form.confirmPassword !== form.password) {
      next.confirmPassword = t('auth.errPassMatch')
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
          setInfoMessage(t('auth.confirmEmailMsg'))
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
          setSubmitError(t('auth.officerUnauthorized'))
          return
        }
        navigate(redirectTo, { replace: true })
      }
    } catch (err) {
      setSubmitError(err?.message || t('auth.authErrorTitle'))
    } finally {
      setSubmitting(false)
    }
  }

  const inputClass =
    'w-full rounded-xl border border-[#e5e7eb] bg-[#f9fafb] px-3.5 py-2.5 text-sm text-[#1f291e] placeholder:text-[#556254]/70 outline-none transition focus:border-[#2d5016] focus:bg-white dark:border-[#2a332a] dark:bg-[#111311] dark:text-white dark:focus:border-[#86efac]'

  return (
    <div className="min-h-screen bg-[#fafaf7] text-[#1f291e] dark:bg-[#111311] dark:text-[#eef2ec]">
      <Navbar />

      <div className="mx-auto max-w-xl px-4 py-10 sm:px-6 sm:py-14">
        <div className="rounded-2xl border border-[#e5e7eb] bg-white p-6 shadow-md dark:border-[#2a332a] dark:bg-[#181c18] sm:p-8">
          <div className="mb-6 flex items-center gap-3.5">
            <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-[#2d5016] text-white dark:bg-[#166534]">
              <ShieldCheck className="h-5 w-5" />
            </div>
            <div>
              <h1 className="font-heading text-xl font-bold text-[#1f291e] dark:text-white sm:text-2xl">
                {mode === 'login' ? t('auth.signInTitle') : t('auth.registerTitle')}
              </h1>
              <p className="text-xs text-[#556254] dark:text-[#a8b5a6]">
                {t('auth.subtitle')}
              </p>
            </div>
          </div>

          {!isSupabaseConfigured && (
            <div className="mb-5">
              <WarningBanner
                variant="warning"
                title={t('auth.supabaseMissingTitle')}
                items={[t('auth.supabaseMissing1'), t('auth.supabaseMissing2')]}
              />
            </div>
          )}

          {isAuthenticated && (
            <div className="mb-5 rounded-xl border border-[#2d5016]/30 bg-[#f9fafb] p-4 text-sm text-[#1f291e] dark:border-[#86efac]/30 dark:bg-[#111311] dark:text-white">
              <p className="font-semibold">
                {t('auth.signedInAs')} {profile?.full_name || user?.email} (
                {profile?.role || 'farmer'})
              </p>
              <div className="mt-3 flex flex-wrap gap-2.5">
                <Link
                  to="/dashboard"
                  className="rounded-xl bg-[#2d5016] px-3.5 py-2 text-xs font-semibold text-white hover:bg-[#234010] dark:bg-[#166534]"
                >
                  {t('auth.goToDashboard')}
                </Link>
                <button
                  type="button"
                  onClick={signOut}
                  className="inline-flex items-center gap-1.5 rounded-xl border border-[#e5e7eb] bg-white px-3.5 py-2 text-xs font-medium text-[#1f291e] hover:bg-[#f9fafb] dark:border-[#2a332a] dark:bg-[#181c18] dark:text-white"
                >
                  <LogOut className="h-3.5 w-3.5" />
                  {t('common.signOut')}
                </button>
              </div>
            </div>
          )}

          {/* Role Tab */}
          <div className="grid grid-cols-2 gap-2 rounded-xl bg-[#f9fafb] p-1 dark:bg-[#111311]">
            <button
              type="button"
              onClick={() => {
                setRoleTab('farmer')
                setSubmitError(null)
              }}
              className={`flex items-center justify-center gap-2 rounded-lg px-3 py-2 text-sm font-medium transition ${
                roleTab === 'farmer'
                  ? 'bg-[#2d5016] text-white shadow-xs dark:bg-[#166534]'
                  : 'text-[#556254] hover:text-[#1f291e] dark:text-[#a8b5a6] dark:hover:text-white'
              }`}
            >
              <Tractor className="h-4 w-4" />
              {t('auth.farmerTab')}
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
                  ? 'bg-[#2d5016] text-white shadow-xs dark:bg-[#166534]'
                  : 'text-[#556254] hover:text-[#1f291e] dark:text-[#a8b5a6] dark:hover:text-white'
              }`}
            >
              <Briefcase className="h-4 w-4" />
              {t('auth.officerTab')}
            </button>
          </div>

          {roleTab === 'officer' && (
            <div className="mt-4">
              <WarningBanner
                variant="info"
                title={t('auth.officerNoticeTitle')}
                items={[t('auth.officerNotice1'), t('auth.officerNotice2')]}
              />
            </div>
          )}

          {/* Sign In / Register Mode Tabs */}
          <div className="mt-5 flex border-b border-[#e5e7eb] text-sm font-medium dark:border-[#2a332a]">
            <button
              type="button"
              onClick={() => {
                setMode('login')
                setErrors({})
                setSubmitError(null)
              }}
              className={`border-b-2 px-4 pb-2.5 transition ${
                mode === 'login'
                  ? 'border-[#2d5016] font-semibold text-[#2d5016] dark:border-[#86efac] dark:text-[#86efac]'
                  : 'border-transparent text-[#556254] hover:text-[#1f291e] dark:text-[#a8b5a6]'
              }`}
            >
              {t('auth.signInTab')}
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
                    ? 'border-[#2d5016] font-semibold text-[#2d5016] dark:border-[#86efac] dark:text-[#86efac]'
                    : 'border-transparent text-[#556254] hover:text-[#1f291e] dark:text-[#a8b5a6]'
                }`}
              >
                {t('auth.registerTab')}
              </button>
            )}
          </div>

          <form onSubmit={handleSubmit} noValidate className="mt-5 space-y-4">
            {mode === 'register' && (
              <>
                <div>
                  <label className="mb-1.5 block text-xs font-semibold text-[#1f291e] dark:text-white">
                    {t('auth.fullNameLabel')}
                  </label>
                  <input
                    type="text"
                    value={form.fullName}
                    onChange={handleChange('fullName')}
                    placeholder={t('auth.fullNamePlaceholder')}
                    className={inputClass}
                  />
                  {errors.fullName && (
                    <p className="mt-1 text-xs text-[#8b4513] dark:text-[#fca5a5]">
                      {errors.fullName}
                    </p>
                  )}
                </div>

                <div>
                  <label className="mb-1.5 block text-xs font-semibold text-[#1f291e] dark:text-white">
                    {t('auth.phoneLabel')}
                  </label>
                  <input
                    type="tel"
                    value={form.phone}
                    onChange={handleChange('phone')}
                    placeholder={t('auth.phonePlaceholder')}
                    className={inputClass}
                  />
                  {errors.phone && (
                    <p className="mt-1 text-xs text-[#8b4513] dark:text-[#fca5a5]">
                      {errors.phone}
                    </p>
                  )}
                </div>
              </>
            )}

            <div>
              <label className="mb-1.5 block text-xs font-semibold text-[#1f291e] dark:text-white">
                {t('auth.emailLabel')}
              </label>
              <input
                type="email"
                value={form.email}
                onChange={handleChange('email')}
                placeholder={t('auth.emailPlaceholder')}
                className={inputClass}
              />
              {errors.email && (
                <p className="mt-1 text-xs text-[#8b4513] dark:text-[#fca5a5]">
                  {errors.email}
                </p>
              )}
            </div>

            <div>
              <label className="mb-1.5 block text-xs font-semibold text-[#1f291e] dark:text-white">
                {t('auth.passwordLabel')}
              </label>
              <input
                type="password"
                value={form.password}
                onChange={handleChange('password')}
                placeholder={t('auth.passwordPlaceholder')}
                className={inputClass}
              />
              {errors.password && (
                <p className="mt-1 text-xs text-[#8b4513] dark:text-[#fca5a5]">
                  {errors.password}
                </p>
              )}
            </div>

            {mode === 'register' && (
              <div>
                <label className="mb-1.5 block text-xs font-semibold text-[#1f291e] dark:text-white">
                  {t('auth.confirmPasswordLabel')}
                </label>
                <input
                  type="password"
                  value={form.confirmPassword}
                  onChange={handleChange('confirmPassword')}
                  placeholder={t('auth.confirmPasswordPlaceholder')}
                  className={inputClass}
                />
                {errors.confirmPassword && (
                  <p className="mt-1 text-xs text-[#8b4513] dark:text-[#fca5a5]">
                    {errors.confirmPassword}
                  </p>
                )}
              </div>
            )}

            {submitError && (
              <WarningBanner
                variant="error"
                title={t('auth.authErrorTitle')}
                items={[submitError]}
              />
            )}

            {infoMessage && (
              <WarningBanner
                variant="info"
                title={t('auth.verificationReqTitle')}
                items={[infoMessage]}
              />
            )}

            <button
              type="submit"
              disabled={submitting || !isSupabaseConfigured}
              className="flex w-full items-center justify-center gap-2 rounded-xl bg-[#2d5016] px-4 py-3 text-sm font-semibold text-white transition hover:bg-[#234010] disabled:cursor-not-allowed disabled:opacity-60 dark:bg-[#166534] dark:hover:bg-[#14532d]"
            >
              {submitting ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" />
                  {mode === 'login' ? t('auth.signingIn') : t('auth.creatingAccount')}
                </>
              ) : mode === 'login' ? (
                roleTab === 'farmer' ? (
                  t('auth.signInAsFarmer')
                ) : (
                  t('auth.signInAsOfficer')
                )
              ) : (
                t('auth.createFarmerAccount')
              )}
            </button>
          </form>

          <div className="mt-6 flex items-center justify-between border-t border-[#e5e7eb] pt-4 text-xs text-[#556254] dark:border-[#2a332a] dark:text-[#a8b5a6]">
            <Link to="/" className="hover:text-[#2d5016] dark:hover:text-[#86efac]">
              {t('common.backToHome')}
            </Link>
            <span>{t('auth.protectedRouteNote')}</span>
          </div>
        </div>
      </div>
    </div>
  )
}
