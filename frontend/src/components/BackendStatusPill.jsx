import { useEffect, useState } from 'react'
import { Activity, AlertCircle, CheckCircle2, RefreshCw } from 'lucide-react'
import { fetchBackendHealth } from '../services/assessmentApi'

export default function BackendStatusPill({ onStatusChange }) {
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
      <div className="inline-flex items-center gap-2 rounded-full border border-[#E7E4D9] bg-white px-3 py-1.5 text-xs font-medium text-[#65705F]">
        <Activity className="h-3.5 w-3.5 animate-pulse text-[#87977A]" />
        <span>Checking AI...</span>
      </div>
    )
  }

  if (state.error || !state.health) {
    return (
      <div className="inline-flex items-center gap-2 rounded-full border border-[#B9785E]/40 bg-white px-3 py-1.5 text-xs font-medium text-[#B9785E]">
        <AlertCircle className="h-3.5 w-3.5 shrink-0" />
        <span>Backend Offline</span>
        <button
          type="button"
          onClick={checkHealth}
          className="ml-0.5 inline-flex items-center rounded-full p-0.5 hover:bg-[#E9E8DC]"
          title="Retry backend connection"
        >
          <RefreshCw className="h-3 w-3" />
        </button>
      </div>
    )
  }

  const healthy = state.health.status === 'healthy'
  return (
    <div
      className={`inline-flex items-center gap-2 rounded-full border bg-white px-3 py-1.5 text-xs font-medium ${
        healthy
          ? 'border-[#A9B69A]/70 text-[#344536]'
          : 'border-[#B9785E]/50 text-[#B9785E]'
      }`}
    >
      <CheckCircle2
        className={`h-3.5 w-3.5 shrink-0 ${
          healthy ? 'text-[#75896B]' : 'text-[#B9785E]'
        }`}
      />
      <span>
        Models {healthy ? 'Ready' : state.health.status} ·{' '}
        <span className="uppercase">{state.health.active_device}</span>
      </span>
      <button
        type="button"
        onClick={checkHealth}
        className="ml-0.5 inline-flex items-center rounded-full p-0.5 text-[#65705F] hover:bg-[#E9E8DC]"
        title="Refresh model health status"
      >
        <RefreshCw className="h-3 w-3" />
      </button>
    </div>
  )
}
