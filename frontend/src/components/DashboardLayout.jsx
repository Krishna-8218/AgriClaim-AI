import { useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import {
  Camera,
  FileBarChart2,
  Home,
  Leaf,
  LogOut,
  Menu,
  Moon,
  ShieldCheck,
  Sun,
  User,
  X,
} from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import { useLanguage } from '../context/LanguageContext'
import { useTheme } from '../context/ThemeContext'
import BackendStatusPill from './BackendStatusPill'
import LanguageSwitcher from './LanguageSwitcher'
import VoiceControl from './VoiceControl'

export default function DashboardLayout({ title, subtitle, actions, children }) {
  const [mobileOpen, setMobileOpen] = useState(false)
  const { pathname } = useLocation()
  const navigate = useNavigate()
  const { profile, user, signOut } = useAuth()
  const { t } = useLanguage()
  const { isDark, toggleTheme } = useTheme()

  const handleSignOut = async () => {
    await signOut()
    setMobileOpen(false)
    navigate('/login')
  }

  const navLinks = [
    {
      key: 'dashboard',
      label: t('nav.dashboard'),
      to: '/dashboard',
      icon: Home,
      active: pathname === '/dashboard',
    },
    {
      key: 'newAssessment',
      label: t('nav.newAssessment'),
      to: '/assessment/new',
      icon: Camera,
      active: pathname === '/assessment/new',
    },
    {
      key: 'assessmentHistory',
      label: t('nav.assessmentHistory'),
      to: '/assessment/history',
      icon: FileBarChart2,
      active: pathname.startsWith('/assessment/history') || pathname === '/results',
    },
    {
      key: 'policyAssistant',
      label: t('nav.policyAssistant'),
      to: '/policy-assistant',
      icon: ShieldCheck,
      active: pathname === '/policy-assistant',
    },
    {
      key: 'profile',
      label: t('nav.profile'),
      to: '/profile',
      icon: User,
      active: pathname === '/profile',
    },
  ]

  const initials = (profile?.full_name || user?.email || 'F')
    .split(' ')
    .filter(Boolean)
    .slice(0, 2)
    .map((p) => p[0].toUpperCase())
    .join('')

  const renderSidebarLinks = (onItemClick = null) => (
    <nav className="space-y-1.5 px-3" aria-label="Primary farmer navigation">
      {navLinks.map((item) => {
        const Icon = item.icon
        return (
          <Link
            key={item.key}
            to={item.to}
            onClick={onItemClick || undefined}
            className={`flex items-center gap-3 rounded-xl px-3.5 py-2.5 text-sm transition ${
              item.active
                ? 'bg-white font-semibold text-[#2d5016] shadow-xs dark:bg-[#166534] dark:text-white'
                : 'font-medium text-white/90 hover:bg-white/15 hover:text-white'
            }`}
          >
            <Icon
              className={`h-4 w-4 shrink-0 ${
                item.active ? 'text-[#2d5016] dark:text-white' : 'text-white'
              }`}
            />
            <span className="truncate">{item.label}</span>
          </Link>
        )
      })}
    </nav>
  )

  return (
    <div className="min-h-screen bg-[#fafaf7] text-[#1f291e] dark:bg-[#111311] dark:text-[#eef2ec]">
      <div className="flex min-h-screen">
        {/* Desktop Forest Green Sidebar */}
        <aside className="relative hidden w-64 shrink-0 flex-col justify-between bg-[#2d5016] text-white dark:border-r dark:border-[#2a332a] dark:bg-[#181c18] lg:flex">
          <div>
            <div className="px-5 pt-6 pb-7">
              <Link to="/" className="flex items-center gap-2.5">
                <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-white/15 text-white">
                  <Leaf className="h-5 w-5" />
                </div>
                <span className="font-heading text-xl font-bold tracking-tight text-white dark:text-[#86efac]">
                  {t('common.brand')}
                </span>
              </Link>
            </div>

            {renderSidebarLinks()}
          </div>

          <div className="space-y-2 border-t border-white/15 p-3">
            <VoiceControl variant="sidebar" />
            <button
              type="button"
              onClick={handleSignOut}
              aria-label={t('common.signOut')}
              className="flex w-full items-center gap-3 rounded-xl px-3.5 py-2.5 text-sm font-medium text-white/90 transition hover:bg-white/15 hover:text-white"
            >
              <LogOut className="h-4 w-4 shrink-0 text-white" />
              <span>{t('common.signOut')}</span>
            </button>
          </div>
        </aside>

        {/* Mobile Drawer */}
        {mobileOpen && (
          <div className="fixed inset-0 z-50 flex lg:hidden">
            <div
              className="fixed inset-0 bg-black/40 backdrop-blur-[1px]"
              onClick={() => setMobileOpen(false)}
            />
            <div className="relative z-10 flex w-68 max-w-[82vw] flex-col justify-between bg-[#2d5016] text-white shadow-xl dark:bg-[#181c18]">
              <div>
                <div className="flex items-center justify-between px-5 pt-5 pb-6">
                  <Link
                    to="/"
                    onClick={() => setMobileOpen(false)}
                    className="flex items-center gap-2.5"
                  >
                    <div className="flex h-8 w-8 items-center justify-center rounded-xl bg-white/15 text-white">
                      <Leaf className="h-4 w-4" />
                    </div>
                    <span className="font-heading text-lg font-bold text-white dark:text-[#86efac]">
                      {t('common.brand')}
                    </span>
                  </Link>
                  <button
                    type="button"
                    onClick={() => setMobileOpen(false)}
                    aria-label={t('nav.closeMenu')}
                    className="rounded-lg p-1.5 text-white/90 hover:bg-white/15"
                  >
                    <X className="h-5 w-5" />
                  </button>
                </div>

                {renderSidebarLinks(() => setMobileOpen(false))}
              </div>

              <div className="space-y-2.5 border-t border-white/15 p-3">
                <LanguageSwitcher variant="sidebar" />
                <VoiceControl variant="sidebar" />
                <button
                  type="button"
                  onClick={handleSignOut}
                  className="flex w-full items-center gap-3 rounded-xl px-3.5 py-2.5 text-sm font-medium text-white/95 transition hover:bg-white/15"
                >
                  <LogOut className="h-4 w-4 shrink-0" />
                  <span>{t('common.signOut')}</span>
                </button>
              </div>
            </div>
          </div>
        )}

        {/* Right Clean Content Area */}
        <div className="flex min-w-0 flex-1 flex-col bg-[#fafaf7] dark:bg-[#111311]">
          <header className="border-b border-[#e5e7eb] bg-white/95 px-4 py-4 backdrop-blur dark:border-[#2a332a] dark:bg-[#181c18]/95 sm:px-8">
            <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-4">
              <div className="flex min-w-0 items-center gap-3">
                <button
                  type="button"
                  onClick={() => setMobileOpen(true)}
                  className="inline-flex h-10 w-10 items-center justify-center rounded-xl border border-[#e5e7eb] bg-white text-[#1f291e] hover:bg-[#f9fafb] dark:border-[#2a332a] dark:bg-[#111311] dark:text-white lg:hidden"
                  aria-label={t('nav.openMenu')}
                >
                  <Menu className="h-5 w-5" />
                </button>
                <div className="min-w-0">
                  <h1 className="font-heading truncate text-xl font-bold tracking-tight text-[#1f291e] dark:text-white sm:text-2xl">
                    {title}
                  </h1>
                  {subtitle && (
                    <p className="mt-0.5 truncate text-xs text-[#556254] dark:text-[#a8b5a6] sm:text-sm">
                      {subtitle}
                    </p>
                  )}
                </div>
              </div>

              <div className="flex flex-wrap items-center gap-2.5">
                {actions}
                <LanguageSwitcher variant="light" />
                <button
                  type="button"
                  onClick={toggleTheme}
                  aria-label={isDark ? t('common.toggleThemeLight') : t('common.toggleThemeDark')}
                  className="inline-flex h-9 w-9 items-center justify-center rounded-full border border-[#e5e7eb] bg-[#f9fafb] text-[#556254] transition hover:border-[#2d5016] hover:text-[#2d5016] dark:border-[#2a332a] dark:bg-[#111311] dark:text-[#fde68a]"
                >
                  {isDark ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
                </button>
                <div className="hidden sm:block">
                  <BackendStatusPill />
                </div>
                <Link
                  to="/profile"
                  title={`${profile?.full_name || user?.email || t('nav.farmerFallback')} (${profile?.role || 'farmer'})`}
                  className="flex h-9 w-9 items-center justify-center rounded-full border border-[#e5e7eb] bg-[#f4e4bc] text-xs font-bold text-[#2d5016] transition hover:border-[#2d5016] dark:border-[#2a332a] dark:bg-[#166534] dark:text-white"
                >
                  {initials}
                </Link>
              </div>
            </div>
          </header>

          <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-6 sm:px-8 sm:py-7">
            {children}
          </main>
        </div>
      </div>
    </div>
  )
}
