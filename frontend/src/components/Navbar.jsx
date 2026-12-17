import { useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { ArrowRight, LogOut, Menu, Sprout, X } from 'lucide-react'
import { useAuth } from '../context/AuthContext'

export default function Navbar() {
  const [mobileOpen, setMobileOpen] = useState(false)
  const { pathname } = useLocation()
  const navigate = useNavigate()
  const { isAuthenticated, profile, signOut } = useAuth()

  const handleLogout = async () => {
    await signOut()
    setMobileOpen(false)
    navigate('/login')
  }

  const navItems = [
    { label: 'Home', to: '/' },
    { label: 'Features', to: '/#features' },
    { label: 'How It Works', to: '/#how-it-works' },
    { label: 'Dashboard', to: '/dashboard' },
  ]

  const isActive = (to) => {
    if (to === '/') return pathname === '/'
    if (to.startsWith('/#')) return false
    return pathname.startsWith(to)
  }

  return (
    <header className="sticky top-0 z-40 border-b border-[#E7E4D9] bg-[#FAF8F1]/95 backdrop-blur">
      <div className="mx-auto flex h-17 max-w-7xl items-center justify-between px-4 sm:px-6 lg:px-8">
        <Link to="/" className="flex items-center gap-2.5">
          <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-[#87977A] text-white">
            <Sprout className="h-5 w-5" />
          </div>
          <span className="font-heading text-xl font-semibold tracking-tight text-[#344536]">
            AgriClaim AI
          </span>
        </Link>

        {/* Editorial Horizontal Links */}
        <nav className="hidden items-center gap-7 md:flex">
          {navItems.map((item) =>
            item.to.startsWith('/#') ? (
              <a
                key={item.label}
                href={item.to}
                className="text-sm font-medium text-[#65705F] transition hover:text-[#344536]"
              >
                {item.label}
              </a>
            ) : (
              <Link
                key={item.label}
                to={item.to}
                className={`text-sm transition ${
                  isActive(item.to)
                    ? 'font-semibold text-[#344536]'
                    : 'font-medium text-[#65705F] hover:text-[#344536]'
                }`}
              >
                {item.label}
              </Link>
            )
          )}
        </nav>

        <div className="hidden items-center gap-3 md:flex">
          {isAuthenticated ? (
            <>
              <Link
                to="/profile"
                className="rounded-lg border border-[#E7E4D9] bg-white px-3.5 py-1.5 text-xs font-medium text-[#344536] transition hover:bg-[#E9E8DC]/50"
              >
                {profile?.full_name || 'Farmer'}
              </Link>
              <button
                type="button"
                onClick={handleLogout}
                className="inline-flex items-center gap-1.5 rounded-lg border border-[#E7E4D9] bg-white px-3.5 py-1.5 text-xs font-medium text-[#65705F] transition hover:text-[#344536]"
              >
                <LogOut className="h-3.5 w-3.5" />
                Sign Out
              </button>
              <Link
                to="/assessment/new"
                className="inline-flex items-center gap-1.5 rounded-lg bg-[#75896B] px-4 py-2 text-sm font-medium text-white transition hover:bg-[#66785D]"
              >
                Start Assessment
                <ArrowRight className="h-4 w-4" />
              </Link>
            </>
          ) : (
            <>
              <Link
                to="/login"
                className="rounded-lg border border-[#E7E4D9] bg-white px-4 py-2 text-sm font-medium text-[#344536] transition hover:bg-[#E9E8DC]/60"
              >
                Login
              </Link>
              <Link
                to="/register"
                className="inline-flex items-center gap-1.5 rounded-lg bg-[#75896B] px-4 py-2 text-sm font-medium text-white transition hover:bg-[#66785D]"
              >
                Get Started
                <ArrowRight className="h-4 w-4" />
              </Link>
            </>
          )}
        </div>

        <button
          type="button"
          onClick={() => setMobileOpen((prev) => !prev)}
          className="inline-flex items-center justify-center rounded-xl border border-[#E7E4D9] bg-white p-2 text-[#344536] hover:bg-[#E9E8DC]/50 md:hidden"
          aria-label="Toggle navigation menu"
        >
          {mobileOpen ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
        </button>
      </div>

      {mobileOpen && (
        <div className="border-t border-[#E7E4D9] bg-[#FAF8F1] px-4 py-4 md:hidden">
          <div className="flex flex-col gap-2">
            {navItems.map((item) =>
              item.to.startsWith('/#') ? (
                <a
                  key={item.label}
                  href={item.to}
                  onClick={() => setMobileOpen(false)}
                  className="rounded-xl px-3.5 py-2.5 text-sm font-medium text-[#344536] hover:bg-[#E9E8DC]/70"
                >
                  {item.label}
                </a>
              ) : (
                <Link
                  key={item.label}
                  to={item.to}
                  onClick={() => setMobileOpen(false)}
                  className="rounded-xl px-3.5 py-2.5 text-sm font-medium text-[#344536] hover:bg-[#E9E8DC]/70"
                >
                  {item.label}
                </Link>
              )
            )}
            <div className="mt-2 flex flex-col gap-2 border-t border-[#E7E4D9] pt-3">
              {isAuthenticated ? (
                <>
                  <Link
                    to="/assessment/new"
                    onClick={() => setMobileOpen(false)}
                    className="rounded-lg bg-[#75896B] px-4 py-2.5 text-center text-sm font-medium text-white"
                  >
                    Start Assessment
                  </Link>
                  <button
                    type="button"
                    onClick={handleLogout}
                    className="rounded-lg border border-[#E7E4D9] bg-white px-4 py-2 text-sm font-medium text-[#344536]"
                  >
                    Sign Out
                  </button>
                </>
              ) : (
                <>
                  <Link
                    to="/login"
                    onClick={() => setMobileOpen(false)}
                    className="rounded-lg border border-[#E7E4D9] bg-white px-4 py-2.5 text-center text-sm font-medium text-[#344536]"
                  >
                    Login
                  </Link>
                  <Link
                    to="/register"
                    onClick={() => setMobileOpen(false)}
                    className="rounded-lg bg-[#75896B] px-4 py-2.5 text-center text-sm font-medium text-white"
                  >
                    Get Started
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
