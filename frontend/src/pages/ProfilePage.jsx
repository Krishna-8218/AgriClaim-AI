import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  Calendar,
  CheckCircle2,
  Loader2,
  LogOut,
  Mail,
  Phone,
  ShieldCheck,
  User,
} from 'lucide-react'
import DashboardLayout from '../components/DashboardLayout'
import WarningBanner from '../components/WarningBanner'
import { useAuth } from '../context/AuthContext'
import { useLanguage } from '../context/LanguageContext'

export default function ProfilePage() {
  const navigate = useNavigate()
  const { profile, user, saveProfile, signOut } = useAuth()
  const { t, speechLocale } = useLanguage()

  const [fullName, setFullName] = useState(profile?.full_name || '')
  const [phone, setPhone] = useState(profile?.phone || '')
  const [saving, setSaving] = useState(false)
  const [status, setStatus] = useState(null)

  useEffect(() => {
    setFullName(profile?.full_name || '')
    setPhone(profile?.phone || '')
  }, [profile])

  const handleSave = async (e) => {
    e.preventDefault()
    setStatus(null)
    if (fullName.trim().length < 2) {
      setStatus({ type: 'error', text: t('auth.errNameLength') })
      return
    }
    setSaving(true)
    try {
      await saveProfile({ fullName, phone })
      setStatus({ type: 'ok', text: t('profile.updatedOk') })
    } catch (err) {
      setStatus({ type: 'error', text: err?.message || t('common.unavailable') })
    } finally {
      setSaving(false)
    }
  }

  const handleLogout = async () => {
    await signOut()
    navigate('/login', { replace: true })
  }

  const initials = (profile?.full_name || user?.email || 'F')
    .split(' ')
    .filter(Boolean)
    .slice(0, 2)
    .map((p) => p[0].toUpperCase())
    .join('')

  return (
    <DashboardLayout
      title={t('profile.title')}
      subtitle={t('profile.subtitle')}
    >
      <div className="grid gap-6 lg:grid-cols-12">
        {/* Left: Profile Edit Form */}
        <section className="rounded-2xl border border-[#e5e7eb] bg-white p-6 shadow-xs dark:border-[#2a332a] dark:bg-[#181c18] lg:col-span-7">
          <div className="flex items-center gap-4 border-b border-[#e5e7eb] pb-5 dark:border-[#2a332a]">
            <div className="flex h-14 w-14 items-center justify-center rounded-2xl bg-[#2d5016] font-heading text-xl font-bold text-white dark:bg-[#166534]">
              {initials}
            </div>
            <div>
              <h2 className="font-heading text-xl font-bold text-[#1f291e] dark:text-white">
                {profile?.full_name || t('profile.farmerFallbackTitle')}
              </h2>
              <p className="text-xs text-[#556254] dark:text-[#a8b5a6]">
                {user?.email || '—'}
              </p>
            </div>
          </div>

          <form onSubmit={handleSave} className="mt-5 space-y-4">
            <div>
              <label
                htmlFor="profile-name"
                className="mb-1.5 flex items-center gap-1.5 text-xs font-semibold text-[#1f291e] dark:text-white"
              >
                <User className="h-3.5 w-3.5 text-[#2d5016] dark:text-[#86efac]" />
                {t('profile.farmerNameLabel')}
              </label>
              <input
                id="profile-name"
                type="text"
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                className="w-full rounded-xl border border-[#e5e7eb] bg-[#f9fafb] px-3.5 py-2.5 text-sm text-[#1f291e] outline-none transition focus:border-[#2d5016] focus:bg-white dark:border-[#2a332a] dark:bg-[#111311] dark:text-white dark:focus:border-[#86efac]"
              />
            </div>

            <div>
              <label
                htmlFor="profile-phone"
                className="mb-1.5 flex items-center gap-1.5 text-xs font-semibold text-[#1f291e] dark:text-white"
              >
                <Phone className="h-3.5 w-3.5 text-[#2d5016] dark:text-[#86efac]" />
                {t('profile.phoneLabel')}
              </label>
              <input
                id="profile-phone"
                type="tel"
                value={phone}
                onChange={(e) => setPhone(e.target.value)}
                placeholder={t('profile.phonePlaceholder')}
                className="w-full rounded-xl border border-[#e5e7eb] bg-[#f9fafb] px-3.5 py-2.5 text-sm text-[#1f291e] outline-none transition focus:border-[#2d5016] focus:bg-white dark:border-[#2a332a] dark:bg-[#111311] dark:text-white dark:focus:border-[#86efac]"
              />
            </div>

            <div>
              <label className="mb-1.5 flex items-center gap-1.5 text-xs font-semibold text-[#1f291e] dark:text-white">
                <Mail className="h-3.5 w-3.5 text-[#2d5016] dark:text-[#86efac]" />
                {t('profile.emailLabel')}
              </label>
              <input
                type="email"
                readOnly
                value={user?.email || '—'}
                className="w-full cursor-not-allowed rounded-xl border border-[#e5e7eb] bg-[#f9fafb] px-3.5 py-2.5 text-sm text-[#556254] dark:border-[#2a332a] dark:bg-[#111311] dark:text-[#a8b5a6]"
              />
            </div>

            {status && (
              <div
                className={`flex items-center gap-2 rounded-xl border px-3.5 py-2.5 text-xs ${
                  status.type === 'ok'
                    ? 'border-[#2d5016]/35 bg-[#f9fafb] text-[#2d5016] dark:border-[#86efac]/35 dark:bg-[#111311] dark:text-[#86efac]'
                    : 'border-[#8b4513]/45 bg-[#fdf6f3] text-[#8b4513] dark:border-[#f87171]/40 dark:bg-[#221616] dark:text-[#fca5a5]'
                }`}
              >
                {status.type === 'ok' && <CheckCircle2 className="h-4 w-4" />}
                <span>{status.text}</span>
              </div>
            )}

            <button
              type="submit"
              disabled={saving}
              className="inline-flex items-center justify-center gap-2 rounded-xl bg-[#2d5016] px-5 py-2.5 text-sm font-semibold text-white transition hover:bg-[#234010] disabled:opacity-60 dark:bg-[#166534] dark:hover:bg-[#14532d]"
            >
              {saving ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" />
                  {t('profile.saving')}
                </>
              ) : (
                t('profile.saveBtn')
              )}
            </button>
          </form>
        </section>

        {/* Right: Account Information & Session Controls */}
        <aside className="space-y-5 lg:col-span-5">
          <div className="rounded-2xl border border-[#e5e7eb] bg-white p-6 shadow-xs dark:border-[#2a332a] dark:bg-[#181c18]">
            <h3 className="font-heading text-base font-bold text-[#1f291e] dark:text-white">
              {t('profile.accountInfoTitle')}
            </h3>
            <dl className="mt-4 divide-y divide-[#e5e7eb] text-xs dark:divide-[#2a332a]">
              <div className="flex items-center justify-between py-2.5">
                <dt className="flex items-center gap-1.5 text-[#556254] dark:text-[#a8b5a6]">
                  <ShieldCheck className="h-3.5 w-3.5 text-[#2d5016] dark:text-[#86efac]" />
                  {t('profile.roleLabel')}
                </dt>
                <dd className="rounded-full bg-[#f4e4bc] px-2.5 py-0.5 font-semibold uppercase text-[#8a6d3b] dark:bg-[#166534] dark:text-white">
                  {profile?.role || 'farmer'}
                </dd>
              </div>
              <div className="flex items-center justify-between py-2.5">
                <dt className="flex items-center gap-1.5 text-[#556254] dark:text-[#a8b5a6]">
                  <Calendar className="h-3.5 w-3.5 text-[#2d5016] dark:text-[#86efac]" />
                  {t('profile.memberSinceLabel')}
                </dt>
                <dd className="font-medium text-[#1f291e] dark:text-white">
                  {profile?.created_at || user?.created_at
                    ? new Date(profile?.created_at || user?.created_at).toLocaleDateString(
                        speechLocale
                      )
                    : t('profile.activeSessionFallback')}
                </dd>
              </div>
              <div className="py-2.5">
                <dt className="text-[#556254] dark:text-[#a8b5a6]">
                  {t('profile.farmerIdLabel')}
                </dt>
                <dd className="mt-1 truncate font-mono text-[11px] text-[#1f291e] dark:text-white">
                  {profile?.id || user?.id || '—'}
                </dd>
              </div>
            </dl>
          </div>

          <WarningBanner
            variant="info"
            title={t('profile.privacyTitle')}
            items={[t('profile.privacy1'), t('profile.privacy2')]}
          />

          <div className="rounded-2xl border border-[#e5e7eb] bg-white p-5 dark:border-[#2a332a] dark:bg-[#181c18]">
            <p className="text-sm font-semibold text-[#1f291e] dark:text-white">
              {t('profile.signOutCardTitle')}
            </p>
            <p className="mt-1 text-xs text-[#556254] dark:text-[#a8b5a6]">
              {t('profile.signOutCardDesc')}
            </p>
            <button
              type="button"
              onClick={handleLogout}
              className="mt-4 inline-flex w-full items-center justify-center gap-2 rounded-xl border border-[#8b4513]/40 bg-white px-4 py-2.5 text-sm font-semibold text-[#8b4513] transition hover:bg-[#fdf6f3] dark:border-[#f87171]/40 dark:bg-[#111311] dark:text-[#fca5a5]"
            >
              <LogOut className="h-4 w-4" />
              {t('common.logOut')}
            </button>
          </div>
        </aside>
      </div>
    </DashboardLayout>
  )
}
