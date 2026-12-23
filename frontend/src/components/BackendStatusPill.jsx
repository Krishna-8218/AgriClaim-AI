import { useEffect, useState } from 'react'
import { Activity, AlertCircle, CheckCircle2, RefreshCw } from 'lucide-react'
import { fetchBackendHealth } from '../services/assessmentApi'
import { useLanguage } from '../context/LanguageContext'

export default function BackendStatusPill({ onStatusChange }) {
  const { t } = useLanguage()
  const [state, setState] = useState({
    loading: true,
    health: null,
    error: null,
  })

  const checkHealth = async () => {
    setState((prev) => ({ ...prev, loading: true, error: null }))
    try {
      const data = await fetchBackendHealth()
      setState({ loading: false, health: data, error: null })
      if (onStatusChange) onStatusChange({ connected: true, health: data })
    } catch (err) {
      setState({ loading: false, health: null, error: err.message })
      if (onStatusChange) onStatusChange({ connected: false, error: err.message })
    }
  }

  useEffect(() => {
    checkHealth()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  if (state.loading) {
    return (
      <div className="inline-flex items-center gap-2 rounded-full border border-[#e5e7eb] bg-white px-3 py-1.5 text-xs font-medium text-[#556254] dark:border-[#2a332a] dark:bg-[#111311] dark:text-[#a8b5a6]">
        <Activity className="h-3.5 w-3.5 animate-pulse text-[#2d5016] dark:text-[#86efac]" />
        <span>{t('backendStatus.checking')}</span>
      </div>
    )
  }

  if (state.error || !state.health) {
    return (
      <div className="inline-flex items-center gap-2 rounded-full border border-[#e5c983] bg-[#f4e4bc]/50 px-3 py-1.5 text-xs font-medium text-[#8a6d3b] dark:border-[#fde68a]/40 dark:bg-[#111311] dark:text-[#fde68a]">
        <AlertCircle className="h-3.5 w-3.5 shrink-0" />
        <span>{t('backendStatus.offline')}</span>
        <button
          type="button"
          onClick={checkHealth}
          className="ml-0.5 inline-flex items-center rounded-full p-0.5 hover:bg-white/60"
          title={t('backendStatus.retryTitle')}
        >
          <RefreshCw className="h-3 w-3" />
        </button>
      </div>
    )
  }

  const healthy = state.health.status === 'healthy'
  return (
    <div
      className={`inline-flex items-center gap-2 rounded-full border bg-white px-3 py-1.5 text-xs font-medium dark:bg-[#111311] ${
        healthy
          ? 'border-[#2d5016]/30 text-[#2d5016] dark:border-[#86efac]/35 dark:text-[#86efac]'
          : 'border-[#e5c983] text-[#8a6d3b] dark:text-[#fde68a]'
      }`}
    >
      <CheckCircle2 className="h-3.5 w-3.5 shrink-0" />
      <span>{healthy ? t('backendStatus.ready') : state.health.status}</span>
      <button
        type="button"
        onClick={checkHealth}
        className="ml-0.5 inline-flex items-center rounded-full p-0.5 text-[#556254] hover:bg-[#f9fafb] dark:text-[#a8b5a6]"
        title={t('backendStatus.refreshTitle')}
      >
        <RefreshCw className="h-3 w-3" />
      </button>
    </div>
  )
}
