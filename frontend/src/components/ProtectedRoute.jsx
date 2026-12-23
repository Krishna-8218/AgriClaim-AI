import { Navigate, useLocation } from 'react-router-dom'
import { Loader2, ShieldAlert } from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import { useLanguage } from '../context/LanguageContext'

export default function ProtectedRoute({ children, allowedRoles = null }) {
  const { isAuthenticated, loading, profile } = useAuth()
  const { t } = useLanguage()
  const location = useLocation()

  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#fafaf7] px-4 dark:bg-[#111311]">
        <div className="flex items-center gap-3 rounded-2xl border border-[#e5e7eb] bg-white px-6 py-4 text-sm font-medium text-[#1f291e] shadow-xs dark:border-[#2a332a] dark:bg-[#181c18] dark:text-white">
          <Loader2 className="h-5 w-5 animate-spin text-[#2d5016] dark:text-[#86efac]" />
          <span>{t('protected.verifying')}</span>
        </div>
      </div>
    )
  }

  if (!isAuthenticated) {
    return <Navigate to="/login" state={{ from: location.pathname }} replace />
  }

  if (allowedRoles && profile?.role && !allowedRoles.includes(profile.role)) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#fafaf7] px-4 dark:bg-[#111311]">
        <div className="max-w-md rounded-2xl border border-[#8b4513]/40 bg-white p-6 text-center shadow-sm dark:border-[#f87171]/40 dark:bg-[#181c18]">
          <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-full bg-[#f4e4bc] text-[#8a6d3b] dark:bg-[#fde68a]/20 dark:text-[#fde68a]">
            <ShieldAlert className="h-6 w-6" />
          </div>
          <h1 className="font-heading mt-4 text-lg font-bold text-[#1f291e] dark:text-white">
            {t('protected.restrictedTitle')}
          </h1>
          <p className="mt-1.5 text-sm text-[#556254] dark:text-[#a8b5a6]">
            {t('protected.restrictedMsgPrefix')} (<strong>{profile.role}</strong>){' '}
            {t('protected.restrictedMsgSuffix')}
          </p>
        </div>
      </div>
    )
  }

  return children
}
