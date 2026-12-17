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

export default function ProfilePage() {
  const navigate = useNavigate()
  const { profile, user, saveProfile, signOut } = useAuth()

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
      setStatus({ type: 'error', text: 'Full name must be at least 2 characters.' })
      return
    }
    setSaving(true)
    try {
      await saveProfile({ fullName, phone })
      setStatus({ type: 'ok', text: 'Your farmer profile has been updated.' })
    } catch (err) {
      setStatus({ type: 'error', text: err?.message || 'Failed to update profile.' })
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
      title="Farmer Profile"
      subtitle="Manage your personal contact information and Supabase account details"
    >
      <div className="grid gap-6 lg:grid-cols-12">
        {/* Left: Profile Edit Form */}
        <section className="rounded-2xl border border-[#E7E4D9] bg-white p-6 shadow-[0_1px_3px_rgba(52,69,54,0.03)] lg:col-span-7">
          <div className="flex items-center gap-4 border-b border-[#E7E4D9] pb-5">
            <div className="flex h-14 w-14 items-center justify-center rounded-2xl bg-[#87977A] font-heading text-xl font-semibold text-white">
              {initials}
            </div>
            <div>
              <h2 className="font-heading text-xl font-semibold text-[#344536]">
                {profile?.full_name || 'Farmer Account'}
              </h2>
              <p className="text-xs text-[#65705F]">{user?.email || '—'}</p>
            </div>
          </div>

          <form onSubmit={handleSave} className="mt-5 space-y-4">
            <div>
              <label
                htmlFor="profile-name"
                className="mb-1.5 flex items-center gap-1.5 text-xs font-semibold text-[#344536]"
              >
                <User className="h-3.5 w-3.5 text-[#75896B]" />
                Farmer Name
              </label>
              <input
                id="profile-name"
                type="text"
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                className="w-full rounded-xl border border-[#E7E4D9] bg-[#FAF8F1]/60 px-3.5 py-2.5 text-sm text-[#344536] outline-none transition focus:border-[#87977A] focus:bg-white"
              />
            </div>

            <div>
              <label
                htmlFor="profile-phone"
                className="mb-1.5 flex items-center gap-1.5 text-xs font-semibold text-[#344536]"
              >
                <Phone className="h-3.5 w-3.5 text-[#75896B]" />
                Phone Number
              </label>
              <input
                id="profile-phone"
                type="tel"
                value={phone}
                onChange={(e) => setPhone(e.target.value)}
                placeholder="Optional phone number"
                className="w-full rounded-xl border border-[#E7E4D9] bg-[#FAF8F1]/60 px-3.5 py-2.5 text-sm text-[#344536] outline-none transition focus:border-[#87977A] focus:bg-white"
              />
            </div>

            <div>
              <label className="mb-1.5 flex items-center gap-1.5 text-xs font-semibold text-[#344536]">
                <Mail className="h-3.5 w-3.5 text-[#75896B]" />
                Account Email (Managed via Supabase Auth)
              </label>
              <input
                type="email"
                readOnly
                value={user?.email || '—'}
                className="w-full cursor-not-allowed rounded-xl border border-[#E7E4D9] bg-[#FAF8F1] px-3.5 py-2.5 text-sm text-[#65705F]"
              />
            </div>

            {status && (
              <div
                className={`flex items-center gap-2 rounded-xl border px-3.5 py-2.5 text-xs ${
                  status.type === 'ok'
                    ? 'border-[#A9B69A] bg-[#FAF8F1] text-[#344536]'
                    : 'border-[#B9785E] bg-[#FDF6F3] text-[#B9785E]'
                }`}
              >
                {status.type === 'ok' && <CheckCircle2 className="h-4 w-4 text-[#75896B]" />}
                <span>{status.text}</span>
              </div>
            )}

            <button
              type="submit"
              disabled={saving}
              className="inline-flex items-center justify-center gap-2 rounded-xl bg-[#75896B] px-5 py-2.5 text-sm font-medium text-white transition hover:bg-[#66785D] disabled:opacity-60"
            >
              {saving ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" />
                  Saving Changes...
                </>
              ) : (
                'Save Profile Changes'
              )}
            </button>
          </form>
        </section>

        {/* Right: Account Information & Session Controls */}
        <aside className="space-y-5 lg:col-span-5">
          <div className="rounded-2xl border border-[#E7E4D9] bg-white p-6 shadow-[0_1px_3px_rgba(52,69,54,0.03)]">
            <h3 className="font-heading text-base font-semibold text-[#344536]">
              Account Information
            </h3>
            <dl className="mt-4 divide-y divide-[#E7E4D9] text-xs">
              <div className="flex items-center justify-between py-2.5">
                <dt className="flex items-center gap-1.5 text-[#65705F]">
                  <ShieldCheck className="h-3.5 w-3.5 text-[#75896B]" />
                  Account Role
                </dt>
                <dd className="rounded-full bg-[#E9E8DC] px-2.5 py-0.5 font-semibold uppercase text-[#344536]">
                  {profile?.role || 'farmer'}
                </dd>
              </div>
              <div className="flex items-center justify-between py-2.5">
                <dt className="flex items-center gap-1.5 text-[#65705F]">
                  <Calendar className="h-3.5 w-3.5 text-[#75896B]" />
                  Member Since
                </dt>
                <dd className="font-medium text-[#344536]">
                  {profile?.created_at || user?.created_at
                    ? new Date(profile?.created_at || user?.created_at).toLocaleDateString()
                    : 'Active Session'}
                </dd>
              </div>
              <div className="py-2.5">
                <dt className="text-[#65705F]">Farmer ID</dt>
                <dd className="mt-1 truncate font-mono text-[11px] text-[#344536]">
                  {profile?.id || user?.id || '—'}
                </dd>
              </div>
            </dl>
          </div>

          <WarningBanner
            variant="info"
            title="Private Data Protection"
            items={[
              'Your uploaded crop images are stored in a private Supabase bucket and served strictly through short-lived signed URLs.',
              'Row Level Security isolates your assessments and policy conversations from all other accounts.',
            ]}
          />

          <div className="rounded-2xl border border-[#E7E4D9] bg-white p-5">
            <p className="text-sm font-semibold text-[#344536]">Session Sign Out</p>
            <p className="mt-1 text-xs text-[#65705F]">
              End your active session cleanly on shared devices.
            </p>
            <button
              type="button"
              onClick={handleLogout}
              className="mt-4 inline-flex w-full items-center justify-center gap-2 rounded-xl border border-[#B9785E]/50 bg-white px-4 py-2.5 text-sm font-medium text-[#B9785E] transition hover:bg-[#FDF6F3]"
            >
              <LogOut className="h-4 w-4" />
              Log Out
            </button>
          </div>
        </aside>
      </div>
    </DashboardLayout>
  )
}
