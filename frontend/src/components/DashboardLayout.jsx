import { useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import {
  Camera,
  FileBarChart2,
  Home,
  LogOut,
  Menu,
  ShieldCheck,
  Sprout,
  User,
  X,
} from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import BackendStatusPill from './BackendStatusPill'

function SidebarHillsIllustration() {
  return (
    <svg
      viewBox="0 0 260 110"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      className="pointer-events-none w-full select-none opacity-25"
      aria-hidden="true"
    >
      <path
        d="M0 78C38 56 84 52 130 68C176 84 218 78 260 58V110H0V78Z"
        fill="#FFFFFF"
        fillOpacity="0.35"
      />
      <path
        d="M0 90C52 68 112 72 162 88C202 100 232 95 260 82V110H0V90Z"
        fill="#FFFFFF"
        fillOpacity="0.55"
      />
      <path
        d="M16 96C62 84 114 86 168 99C204 108 236 104 260 95V110H0V100C5 98 10 97 16 96Z"
        fill="#FAF8F1"
        fillOpacity="0.35"
      />
    </svg>
  )
}

export default function DashboardLayout({ title, subtitle, actions, children }) {
  const [mobileOpen, setMobileOpen] = useState(false)
  const { pathname } = useLocation()
  const navigate = useNavigate()
  const { profile, user, signOut } = useAuth()

  const handleSignOut = async () => {
    await signOut()
    setMobileOpen(false)
    navigate('/login')
  }

  const navLinks = [
    {
      label: 'Dashboard',
      to: '/dashboard',
      icon: Home,
      active: pathname === '/dashboard',
    },
    {
      label: 'New Assessment',
      to: '/assessment/new',
      icon: Camera,
      active: pathname === '/assessment/new',
    },
    {
      label: 'Assessment History',
      to: '/assessment/history',
      icon: FileBarChart2,
      active: pathname.startsWith('/assessment/history') || pathname === '/results',
    },
    {
      label: 'Policy Assistant',
      to: '/policy-assistant',
      icon: ShieldCheck,
      active: pathname === '/policy-assistant',
    },
    {
      label: 'Profile',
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
            key={item.label}
            to={item.to}
            onClick={onItemClick || undefined}
            className={`flex items-center gap-3 rounded-xl px-3.5 py-2.5 text-sm transition ${
              item.active
                ? 'bg-[#FAF8F1] font-semibold text-[#344536] shadow-[0_1px_3px_rgba(52,69,54,0.08)]'
                : 'font-medium text-white/95 hover:bg-white/15 hover:text-white'
            }`}
          >
            <Icon
              className={`h-4 w-4 shrink-0 ${
                item.active ? 'text-[#344536]' : 'text-white'
              }`}
            />
            <span className="truncate">{item.label}</span>
          </Link>
        )
      })}
    </nav>
  )

  return (
    <div className="min-h-screen bg-[#FAF8F1] text-[#344536]">
      <div className="flex min-h-screen">
        {/* Desktop Muted Sage Sidebar */}
        <aside className="relative hidden w-64 shrink-0 flex-col justify-between overflow-hidden bg-[#87977A] text-white lg:flex">
          <div>
            <div className="px-5 pt-6 pb-7">
              <Link to="/" className="flex items-center gap-2.5">
                <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-white/20 text-white">
                  <Sprout className="h-5 w-5" />
                </div>
                <span className="font-heading text-xl font-semibold tracking-tight text-white">
                  AgriClaim AI
                </span>
              </Link>
            </div>

            {renderSidebarLinks()}
          </div>

          <div className="relative z-10 flex flex-col">
            <div className="px-3 pb-3">
              <button
                type="button"
                onClick={handleSignOut}
                aria-label="Sign Out"
                className="flex w-full items-center gap-3 rounded-xl px-3.5 py-2.5 text-sm font-medium text-white/90 transition hover:bg-white/15 hover:text-white"
              >
                <LogOut className="h-4 w-4 shrink-0 text-white" />
                <span>Sign Out</span>
              </button>
            </div>
            <SidebarHillsIllustration />
          </div>
        </aside>

        {/* Mobile Drawer */}
        {mobileOpen && (
          <div className="fixed inset-0 z-50 flex lg:hidden">
            <div
              className="fixed inset-0 bg-[#344536]/35 backdrop-blur-[1px]"
              onClick={() => setMobileOpen(false)}
            />
            <div className="relative z-10 flex w-68 max-w-[82vw] flex-col justify-between overflow-hidden bg-[#87977A] text-white shadow-xl">
              <div>
                <div className="flex items-center justify-between px-5 pt-5 pb-6">
                  <Link
                    to="/"
                    onClick={() => setMobileOpen(false)}
                    className="flex items-center gap-2.5"
                  >
                    <div className="flex h-8 w-8 items-center justify-center rounded-xl bg-white/20 text-white">
                      <Sprout className="h-4 w-4" />
                    </div>
                    <span className="font-heading text-lg font-semibold text-white">
                      AgriClaim AI
                    </span>
                  </Link>
                  <button
                    type="button"
                    onClick={() => setMobileOpen(false)}
                    aria-label="Close navigation menu"
                    className="rounded-lg p-1.5 text-white/90 hover:bg-white/15"
                  >
                    <X className="h-5 w-5" />
                  </button>
                </div>

                {renderSidebarLinks(() => setMobileOpen(false))}
              </div>

              <div className="flex flex-col">
                <div className="px-3 pb-3">
                  <button
                    type="button"
                    onClick={handleSignOut}
                    className="flex w-full items-center gap-3 rounded-xl px-3.5 py-2.5 text-sm font-medium text-white/95 transition hover:bg-white/15"
                  >
                    <LogOut className="h-4 w-4 shrink-0" />
                    <span>Sign Out</span>
                  </button>
                </div>
                <SidebarHillsIllustration />
              </div>
            </div>
          </div>
        )}

        {/* Right Warm Ivory Content Area */}
        <div className="flex min-w-0 flex-1 flex-col bg-[#FAF8F1]">
          <header className="border-b border-[#E7E4D9] bg-[#FAF8F1]/95 px-4 py-4 backdrop-blur sm:px-8">
            <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-4">
              <div className="flex min-w-0 items-center gap-3">
                <button
                  type="button"
                  onClick={() => setMobileOpen(true)}
                  className="inline-flex h-10 w-10 items-center justify-center rounded-xl border border-[#E7E4D9] bg-white text-[#344536] hover:bg-[#E9E8DC]/50 lg:hidden"
                  aria-label="Open navigation menu"
                >
                  <Menu className="h-5 w-5" />
                </button>
                <div className="min-w-0">
                  <h1 className="font-heading truncate text-xl font-semibold tracking-tight text-[#344536] sm:text-2xl">
                    {title}
                  </h1>
                  {subtitle && (
                    <p className="mt-0.5 truncate text-xs text-[#65705F] sm:text-sm">
                      {subtitle}
                    </p>
                  )}
                </div>
              </div>

              <div className="flex flex-wrap items-center gap-2.5">
                {actions}
                <div className="hidden sm:block">
                  <BackendStatusPill />
                </div>
                <Link
                  to="/profile"
                  title={`${profile?.full_name || user?.email || 'Farmer'} (${profile?.role || 'farmer'})`}
                  className="flex h-9 w-9 items-center justify-center rounded-full border border-[#E7E4D9] bg-[#E9E8DC] text-xs font-semibold text-[#344536] transition hover:border-[#87977A] hover:bg-white"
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
