import { Navigate, useLocation } from 'react-router-dom'
import { Loader2, ShieldAlert } from 'lucide-react'
import { useAuth } from '../context/AuthContext'

export default function ProtectedRoute({ children, allowedRoles = null }) {
  const { isAuthenticated, loading, profile } = useAuth()
  const location = useLocation()

  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#FAF8F1] px-4">
        <div className="flex items-center gap-3 rounded-2xl border border-[#E7E4D9] bg-white px-6 py-4 text-sm font-medium text-[#344536] shadow-xs">
          <Loader2 className="h-5 w-5 animate-spin text-[#75896B]" />
          <span>Verifying your session...</span>
        </div>
      </div>
    )
  }

  if (!isAuthenticated) {
    return <Navigate to="/login" state={{ from: location.pathname }} replace />
  }

  if (allowedRoles && profile?.role && !allowedRoles.includes(profile.role)) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#FAF8F1] px-4">
        <div className="max-w-md rounded-2xl border border-[#B9785E] bg-white p-6 text-center shadow-sm">
          <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-full bg-[#FDF6F3] text-[#B9785E]">
            <ShieldAlert className="h-6 w-6" />
          </div>
          <h1 className="font-heading mt-4 text-lg font-semibold text-[#344536]">
            Access Restricted
          </h1>
          <p className="mt-1.5 text-sm text-[#65705F]">
            Your account role (<strong>{profile.role}</strong>) is not authorized to view this page.
          </p>
        </div>
      </div>
    )
  }

  return children
}
