import { useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { Leaf, LogOut, Menu, Moon, Sun, X } from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import { useLanguage } from '../context/LanguageContext'
import { useTheme } from '../context/ThemeContext'
import LanguageSwitcher from './LanguageSwitcher'
import VoiceControl from './VoiceControl'

export default function Navbar() {
  const [mobileOpen, setMobileOpen] = useState(false)
  const { pathname } = useLocation()
  const navigate = useNavigate()
  const { isAuthenticated, profile, signOut } = useAuth()
  const { t } = useLanguage()
  const { isDark, toggleTheme } = useTheme()

  const handleLogout = async () => {
    await signOut()
    setMobileOpen(false)
    navigate('/login')
  }

  const navItems = [
    { key: 'home', label: t('nav.home'), to: '/' },
    { key: 'features', label: t('nav.features'), to: '/#features' },
    { key: 'howItWorks', label: t('nav.howItWorks'), to: '/#how-it-works' },
    { key: 'about', label: t('nav.about'), to: '/#about' },
  ]

  const isActive = (to) => {
    if (to === '/') return pathname === '/'
    return false
  }

  return (
    <header className="sticky top-0 z-40 border-b border-[#e5e7eb] bg-white/95 backdrop-blur dark:border-[#2a332a] dark:bg-[#111311]/95">
      <div className="mx-auto flex h-16 max-w-7xl items-center justify-between gap-4 px-4 sm:px-6 lg:px-8">
        {/* Left: Leaf Icon + Bold Serif Brand */}
        <Link to="/" className="flex shrink-0 items-center gap-2.5">
          <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-[#2d5016] text-white dark:bg-[#166534]">
            <Leaf className="h-5 w-5" />
          </div>
          <span className="font-heading text-xl font-bold tracking-tight text-[#2d5016] dark:text-[#86efac]">
            {t('common.brand')}
          </span>
        </Link>

        {/* Center: Clean Editorial Links */}
        <nav className="hidden items-center gap-7 md:flex">
          {navItems.map((item) =>
            item.to.startsWith('/#') ? (
              <a
                key={item.key}
                href={item.to}
                className="text-sm font-medium text-[#556254] transition hover:text-[#2d5016] dark:text-[#a8b5a6] dark:hover:text-[#86efac]"
              >
                {item.label}
              </a>
            ) : (
              <Link
                key={item.key}
                to={item.to}
                className={`text-sm transition ${
                  isActive(item.to)
                    ? 'font-semibold text-[#2d5016] dark:text-[#86efac]'
                    : 'font-medium text-[#556254] hover:text-[#2d5016] dark:text-[#a8b5a6] dark:hover:text-[#86efac]'
                }`}
              >
                {item.label}
              </Link>
            )
          )}
        </nav>

        {/* Right: EN HI MR KN + Theme Toggle + Auth Buttons */}
        <div className="hidden items-center gap-2.5 md:flex">
          <LanguageSwitcher variant="light" />

          <button
            type="button"
            onClick={toggleTheme}
            data-testid="theme-toggle-btn"
            aria-label={isDark ? t('common.toggleThemeLight') : t('common.toggleThemeDark')}
            title={isDark ? t('common.toggleThemeLight') : t('common.toggleThemeDark')}
            className="inline-flex h-9 w-9 items-center justify-center rounded-full border border-[#e5e7eb] bg-[#f9fafb] text-[#556254] transition hover:border-[#2d5016] hover:text-[#2d5016] dark:border-[#2a332a] dark:bg-[#181c18] dark:text-[#fde68a] dark:hover:border-[#86efac]"
          >
            {isDark ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
          </button>

          {isAuthenticated ? (
            <>
              <Link
                to="/dashboard"
                className="rounded-xl border border-[#2d5016] px-3.5 py-2 text-xs font-semibold text-[#2d5016] transition hover:bg-[#2d5016]/5 dark:border-[#86efac] dark:text-[#86efac] dark:hover:bg-[#166534]/30"
              >
                {profile?.full_name || t('nav.dashboard')}
              </Link>
              <button
                type="button"
                onClick={handleLogout}
                className="inline-flex items-center gap-1.5 rounded-xl bg-[#2d5016] px-3.5 py-2 text-xs font-semibold text-white transition hover:bg-[#234010] dark:bg-[#166534] dark:hover:bg-[#14532d]"
              >
                <LogOut className="h-3.5 w-3.5" />
                {t('common.signOut')}
              </button>
            </>
          ) : (
            <>
              <Link
                to="/login"
                className="rounded-xl border border-[#2d5016] bg-transparent px-4 py-2 text-sm font-semibold text-[#2d5016] transition hover:bg-[#2d5016]/5 dark:border-[#86efac] dark:text-[#86efac] dark:hover:bg-[#166534]/20"
              >
                {t('nav.login')}
              </Link>
              <Link
                to="/register"
                className="rounded-xl bg-[#2d5016] px-4 py-2 text-sm font-semibold text-white transition hover:bg-[#234010] dark:bg-[#166534] dark:hover:bg-[#14532d]"
              >
                {t('nav.signUp')}
              </Link>
            </>
          )}
        </div>

        {/* Mobile Right Controls */}
        <div className="flex items-center gap-2 md:hidden">
          <LanguageSwitcher variant="light" />
          <button
            type="button"
            onClick={toggleTheme}
            aria-label={isDark ? t('common.toggleThemeLight') : t('common.toggleThemeDark')}
            className="inline-flex h-9 w-9 items-center justify-center rounded-xl border border-[#e5e7eb] bg-[#f9fafb] text-[#556254] dark:border-[#2a332a] dark:bg-[#181c18] dark:text-[#fde68a]"
          >
            {isDark ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
          </button>
          <button
            type="button"
            onClick={() => setMobileOpen((prev) => !prev)}
            className="inline-flex items-center justify-center rounded-xl border border-[#e5e7eb] bg-white p-2 text-[#1f291e] hover:bg-[#f9fafb] dark:border-[#2a332a] dark:bg-[#181c18] dark:text-white"
            aria-label={t('nav.toggleMenu')}
          >
            {mobileOpen ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
          </button>
        </div>
      </div>

      {mobileOpen && (
        <div className="border-t border-[#e5e7eb] bg-white px-4 py-4 dark:border-[#2a332a] dark:bg-[#111311] md:hidden">
          <div className="mb-3">
            <VoiceControl variant="light" />
          </div>
          <div className="flex flex-col gap-1.5">
            {navItems.map((item) =>
              item.to.startsWith('/#') ? (
                <a
                  key={item.key}
                  href={item.to}
                  onClick={() => setMobileOpen(false)}
                  className="rounded-xl px-3.5 py-2.5 text-sm font-medium text-[#1f291e] hover:bg-[#f9fafb] dark:text-[#eef2ec] dark:hover:bg-[#181c18]"
                >
                  {item.label}
                </a>
              ) : (
                <Link
                  key={item.key}
                  to={item.to}
                  onClick={() => setMobileOpen(false)}
                  className="rounded-xl px-3.5 py-2.5 text-sm font-medium text-[#1f291e] hover:bg-[#f9fafb] dark:text-[#eef2ec] dark:hover:bg-[#181c18]"
                >
                  {item.label}
                </Link>
              )
            )}
            <div className="mt-2 flex flex-col gap-2 border-t border-[#e5e7eb] pt-3 dark:border-[#2a332a]">
              {isAuthenticated ? (
                <>
                  <Link
                    to="/dashboard"
                    onClick={() => setMobileOpen(false)}
                    className="rounded-xl bg-[#2d5016] px-4 py-2.5 text-center text-sm font-semibold text-white dark:bg-[#166534]"
                  >
                    {t('nav.dashboard')}
                  </Link>
                  <button
                    type="button"
                    onClick={handleLogout}
                    className="rounded-xl border border-[#e5e7eb] bg-white px-4 py-2 text-sm font-medium text-[#1f291e] dark:border-[#2a332a] dark:bg-[#181c18] dark:text-white"
                  >
                    {t('common.signOut')}
                  </button>
                </>
              ) : (
                <>
                  <Link
                    to="/login"
                    onClick={() => setMobileOpen(false)}
                    className="rounded-xl border border-[#2d5016] bg-white px-4 py-2.5 text-center text-sm font-semibold text-[#2d5016] dark:border-[#86efac] dark:bg-[#181c18] dark:text-[#86efac]"
                  >
                    {t('nav.login')}
                  </Link>
                  <Link
                    to="/register"
                    onClick={() => setMobileOpen(false)}
                    className="rounded-xl bg-[#2d5016] px-4 py-2.5 text-center text-sm font-semibold text-white dark:bg-[#166534]"
                  >
                    {t('nav.signUp')}
                  </Link>
                </>
              )}
            </div>
          </div>
        </div>
      )}
    </header>
  )
}
