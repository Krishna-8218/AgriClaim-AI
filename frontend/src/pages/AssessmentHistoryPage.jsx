import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  ArrowLeftRight,
  ArrowUpDown,
  Camera,
  Download,
  Eye,
  FileText,
  Loader2,
  Search,
} from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import { useLanguage } from '../context/LanguageContext'
import { getLocalizedCropLabel } from '../constants/crops'
import DashboardLayout from '../components/DashboardLayout'
import AssessmentComparisonPanel from '../components/AssessmentComparisonPanel'
import WarningBanner from '../components/WarningBanner'
import {
  downloadAssessmentPdf,
  fetchAssessmentHistory,
} from '../services/assessmentApi'

const PAGE_SIZE = 8

function fmtLabel(val, fallback = 'Unknown') {
  if (!val) return fallback
  return String(val)
    .replaceAll('__', ' — ')
    .replaceAll('_', ' ')
    .replace(/\b\w/g, (m) => m.toUpperCase())
}

function statusPill(status) {
  if (status === 'success') {
    return 'border-[#2d5016]/30 bg-[#f9fafb] text-[#2d5016] dark:border-[#86efac]/35 dark:bg-[#111311] dark:text-[#86efac]'
  }
  if (status === 'partial_success') {
    return 'border-[#e5c983] bg-[#f4e4bc]/45 text-[#8a6d3b] dark:border-[#fde68a]/35 dark:bg-[#111311] dark:text-[#fde68a]'
  }
  return 'border-[#8b4513]/45 bg-[#fdf6f3] text-[#8b4513] dark:border-[#f87171]/40 dark:bg-[#221616] dark:text-[#fca5a5]'
}

export default function AssessmentHistoryPage() {
  const { session } = useAuth()
  const { t, speechLocale } = useLanguage()

  const [rows, setRows] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)

  const [searchTerm, setSearchTerm] = useState('')
  const [cropFilter, setCropFilter] = useState('all')
  const [sortOrder, setSortOrder] = useState('desc')
  const [page, setPage] = useState(1)

  const [selectedIds, setSelectedIds] = useState([])
  const [compareError, setCompareError] = useState(null)
  const [downloadingId, setDownloadingId] = useState(null)

  const getDamageDisplay = (modelB) => {
    if (!modelB) return null
    const code = modelB.predicted_class || modelB.predicted_damage_code
    if (code) {
      const key = `mlCodes.damage.${code}`
      const translated = t(key)
      if (translated !== key) return `${translated} (${code})`
    }
    return modelB.damage_label || null
  }

  useEffect(() => {
    let active = true
    async function load() {
      if (!session?.access_token) {
        setLoading(false)
        return
      }
      setLoading(true)
      setError(null)
      try {
        const data = await fetchAssessmentHistory(session.access_token)
        if (active) setRows(data || [])
      } catch (err) {
        if (active) setError(err?.message || t('history.errorTitle'))
      } finally {
        if (active) setLoading(false)
      }
    }
    load()
    return () => {
      active = false
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [session?.access_token])

  const cropOptions = useMemo(() => {
    const set = new Set()
    rows.forEach((r) => {
      if (r.crop_name) set.add(String(r.crop_name).toLowerCase())
    })
    return Array.from(set).sort()
  }, [rows])

  const filtered = useMemo(() => {
    const q = searchTerm.trim().toLowerCase()
    const list = rows.filter((r) => {
      const c = String(r.crop_name || '').toLowerCase()
      const cropTranslated = getLocalizedCropLabel(r.crop_name, t).toLowerCase()
      if (cropFilter !== 'all' && c !== cropFilter) return false
      if (
        q &&
        !c.replaceAll('_', ' ').includes(q) &&
        !c.includes(q) &&
        !cropTranslated.includes(q) &&
        !String(r.id || '').toLowerCase().includes(q)
      ) {
        return false
      }
      return true
    })
    list.sort((a, b) => {
      const ta = new Date(a.created_at).getTime() || 0
      const tb = new Date(b.created_at).getTime() || 0
      return sortOrder === 'desc' ? tb - ta : ta - tb
    })
    return list
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [rows, searchTerm, cropFilter, sortOrder])

  const totalPages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE))
  const currentPage = Math.min(page, totalPages)
  const pagedRows = filtered.slice((currentPage - 1) * PAGE_SIZE, currentPage * PAGE_SIZE)

  useEffect(() => {
    setPage(1)
  }, [searchTerm, cropFilter, sortOrder])

  const toggleCompare = (row) => {
    setCompareError(null)
    if (selectedIds.includes(row.id)) {
      setSelectedIds((prev) => prev.filter((id) => id !== row.id))
      return
    }
    if (selectedIds.length === 0) {
      setSelectedIds([row.id])
      return
    }
    if (selectedIds.length === 1) {
      const first = rows.find((r) => r.id === selectedIds[0])
      if (
        first &&
        String(first.crop_name || '').toLowerCase() !== String(row.crop_name || '').toLowerCase()
      ) {
        setCompareError(
          `${t('history.crossCropError')} ("${getLocalizedCropLabel(first.crop_name, t)}" ${t('comparison.vsWord')} "${getLocalizedCropLabel(row.crop_name, t)}").`
        )
        return
      }
      setSelectedIds([selectedIds[0], row.id])
      return
    }
    setSelectedIds([row.id])
  }

  const comparisonPair = useMemo(() => {
    if (selectedIds.length !== 2) return null
    const a = rows.find((r) => r.id === selectedIds[0])
    const b = rows.find((r) => r.id === selectedIds[1])
    if (!a || !b) return null
    const ta = new Date(a.created_at).getTime() || 0
    const tb = new Date(b.created_at).getTime() || 0
    return ta <= tb ? { earlier: a, later: b } : { earlier: b, later: a }
  }, [selectedIds, rows])

  const handleDownloadPdf = async (assessmentId) => {
    if (!session?.access_token) return
    setDownloadingId(assessmentId)
    try {
      await downloadAssessmentPdf(assessmentId, session.access_token)
    } catch (err) {
      setError(err?.message || t('results.pdfErrorTitle'))
    } finally {
      setDownloadingId(null)
    }
  }

  return (
    <DashboardLayout
      title={t('history.title')}
      subtitle={t('history.subtitle')}
      actions={
        <Link
          to="/assessment/new"
          className="inline-flex items-center gap-2 rounded-xl bg-[#2d5016] px-4 py-2 text-xs font-semibold text-white shadow-xs transition hover:bg-[#234010] sm:text-sm dark:bg-[#166534] dark:hover:bg-[#14532d]"
        >
          <Camera className="h-4 w-4" />
          {t('nav.newAssessment')}
        </Link>
      }
    >
      <div className="space-y-5">
        {error && (
          <WarningBanner variant="error" title={t('history.errorTitle')} items={[error]} />
        )}

        {compareError && (
          <WarningBanner variant="warning" title={t('history.compareTitle')} items={[compareError]} />
        )}

        {comparisonPair && (
          <AssessmentComparisonPanel
            earlier={comparisonPair.earlier}
            later={comparisonPair.later}
            onClear={() => setSelectedIds([])}
          />
        )}

        <section className="overflow-hidden rounded-2xl border border-[#e5e7eb] bg-white shadow-xs dark:border-[#2a332a] dark:bg-[#181c18]">
          <div className="border-b border-[#e5e7eb] p-4 dark:border-[#2a332a] sm:p-5">
            <div className="grid gap-3 md:grid-cols-12">
              <div className="relative md:col-span-5">
                <Search className="pointer-events-none absolute top-1/2 left-3.5 h-4 w-4 -translate-y-1/2 text-[#556254] dark:text-[#a8b5a6]" />
                <input
                  type="text"
                  value={searchTerm}
                  onChange={(e) => setSearchTerm(e.target.value)}
                  placeholder={t('history.searchPlaceholder')}
                  aria-label={t('history.searchAria')}
                  className="w-full rounded-xl border border-[#e5e7eb] bg-[#f9fafb] py-2.5 pr-3 pl-9 text-sm text-[#1f291e] placeholder:text-[#556254]/75 outline-none transition focus:border-[#2d5016] focus:bg-white dark:border-[#2a332a] dark:bg-[#111311] dark:text-white"
                />
              </div>

              <div className="md:col-span-4">
                <select
                  value={cropFilter}
                  onChange={(e) => setCropFilter(e.target.value)}
                  aria-label={t('history.filterAria')}
                  className="w-full rounded-xl border border-[#e5e7eb] bg-[#f9fafb] px-3.5 py-2.5 text-sm text-[#1f291e] outline-none transition focus:border-[#2d5016] focus:bg-white dark:border-[#2a332a] dark:bg-[#111311] dark:text-white"
                >
                  <option value="all">
                    {t('history.allCrops')} ({rows.length})
                  </option>
                  {cropOptions.map((c) => (
                    <option key={c} value={c}>
                      {getLocalizedCropLabel(c, t)}
                    </option>
                  ))}
                </select>
              </div>

              <div className="md:col-span-3">
                <button
                  type="button"
                  onClick={() => setSortOrder((s) => (s === 'desc' ? 'asc' : 'desc'))}
                  className="flex w-full items-center justify-center gap-2 rounded-xl border border-[#e5e7eb] bg-[#f9fafb] px-3.5 py-2.5 text-sm font-medium text-[#1f291e] transition hover:bg-white dark:border-[#2a332a] dark:bg-[#111311] dark:text-white"
                >
                  <ArrowUpDown className="h-4 w-4 text-[#2d5016] dark:text-[#86efac]" />
                  {sortOrder === 'desc' ? t('history.newestFirst') : t('history.oldestFirst')}
                </button>
              </div>
            </div>

            <div className="mt-3 flex flex-wrap items-center justify-between gap-2 text-xs text-[#556254] dark:text-[#a8b5a6]">
              <span className="flex items-center gap-1.5">
                <ArrowLeftRight className="h-3.5 w-3.5 text-[#2d5016] dark:text-[#86efac]" />
                {t('history.compareHint')} ({selectedIds.length}/2 {t('history.selectedSuffix')}).
              </span>
              <span>
                {t('history.showingPrefix')} {filtered.length} {t('history.ofWord')} {rows.length}{' '}
                {t('history.assessmentUnit')}
              </span>
            </div>
          </div>

          {loading ? (
            <div className="flex items-center justify-center gap-2.5 py-16 text-sm text-[#556254] dark:text-[#a8b5a6]">
              <Loader2 className="h-5 w-5 animate-spin text-[#2d5016] dark:text-[#86efac]" />
              <span>{t('history.loadingMsg')}</span>
            </div>
          ) : rows.length === 0 ? (
            <div className="p-12 text-center">
              <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-[#f4e4bc] text-[#2d5016] dark:bg-[#166534] dark:text-white">
                <FileText className="h-6 w-6" />
              </div>
              <h2 className="font-heading mt-4 text-lg font-bold text-[#1f291e] dark:text-white">
                {t('history.emptyTitle')}
              </h2>
              <p className="mx-auto mt-1 max-w-md text-xs text-[#556254] dark:text-[#a8b5a6] sm:text-sm">
                {t('history.emptyDesc')}
              </p>
              <Link
                to="/assessment/new"
                className="mt-5 inline-flex items-center gap-2 rounded-xl bg-[#2d5016] px-5 py-2.5 text-sm font-semibold text-white hover:bg-[#234010] dark:bg-[#166534]"
              >
                <Camera className="h-4 w-4" />
                {t('nav.startAssessment')}
              </Link>
            </div>
          ) : filtered.length === 0 ? (
            <div className="p-10 text-center text-sm text-[#556254] dark:text-[#a8b5a6]">
              {t('history.noMatch')}
            </div>
          ) : (
            <>
              <div className="overflow-x-auto">
                <table className="w-full text-left text-sm">
                  <thead className="border-b border-[#e5e7eb] bg-[#f9fafb] text-xs uppercase tracking-wide text-[#556254] dark:border-[#2a332a] dark:bg-[#111311] dark:text-[#a8b5a6]">
                    <tr>
                      <th className="px-4 py-3 font-semibold">{t('history.colCompare')}</th>
                      <th className="px-4 py-3 font-semibold">{t('history.colPhoto')}</th>
                      <th className="px-4 py-3 font-semibold">{t('history.colId')}</th>
                      <th className="px-4 py-3 font-semibold">{t('history.colCrop')}</th>
                      <th className="px-4 py-3 font-semibold">{t('history.colMainPrediction')}</th>
                      <th className="px-4 py-3 font-semibold">{t('history.colDate')}</th>
                      <th className="px-5 py-3 text-right font-semibold">{t('history.colReport')}</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#e5e7eb] dark:divide-[#2a332a]">
                    {pagedRows.map((row) => {
                      const checked = selectedIds.includes(row.id)
                      const isHealthy = row.model_a_result?.category === 'healthy'
                      const damageText = getDamageDisplay(row.model_b_result)
                      return (
                        <tr
                          key={row.id}
                          className={`transition ${
                            checked
                              ? 'bg-[#f4e4bc]/35 dark:bg-[#166534]/25'
                              : 'hover:bg-[#f9fafb] dark:hover:bg-[#111311]/70'
                          }`}
                        >
                          <td className="px-4 py-3.5">
                            <input
                              type="checkbox"
                              checked={checked}
                              onChange={() => toggleCompare(row)}
                              aria-label={`Select report ${row.id} for comparison`}
                              className="h-4 w-4 rounded border-[#e5e7eb] accent-[#2d5016]"
                            />
                          </td>
                          <td className="px-4 py-3.5">
                            {row.signed_image_url ? (
                              <img
                                src={row.signed_image_url}
                                alt={getLocalizedCropLabel(row.crop_name, t)}
                                className="h-11 w-14 rounded-xl border border-[#e5e7eb] object-cover dark:border-[#2a332a]"
                              />
                            ) : (
                              <div className="flex h-11 w-14 items-center justify-center rounded-xl border border-[#e5e7eb] bg-[#f9fafb] text-[10px] text-[#556254] dark:border-[#2a332a] dark:bg-[#111311]">
                                N/A
                              </div>
                            )}
                          </td>
                          <td className="px-4 py-3.5 text-xs">
                            <div
                              className="font-mono font-semibold text-[#1f291e] dark:text-white"
                              title={row.id}
                            >
                              {row.id.slice(0, 8)}...
                            </div>
                            <span
                              className={`mt-1 inline-flex rounded-full border px-2 py-0.5 text-[10px] font-medium ${statusPill(
                                row.assessment_status
                              )}`}
                            >
                              {row.assessment_status.replaceAll('_', ' ')}
                            </span>
                          </td>
                          <td className="px-4 py-3.5 font-semibold text-[#1f291e] dark:text-white">
                            {getLocalizedCropLabel(row.crop_name, t)}
                          </td>
                          <td className="px-4 py-3.5 text-xs">
                            <span
                              className={`inline-block rounded-full px-2.5 py-0.5 font-semibold ${
                                isHealthy
                                  ? 'bg-[#f4e4bc]/70 text-[#2d5016] dark:bg-[#166534] dark:text-white'
                                  : 'bg-[#f4e4bc] text-[#8a6d3b] dark:bg-[#fde68a]/20 dark:text-[#fde68a]'
                              }`}
                            >
                              {fmtLabel(row.model_a_result?.predicted_condition, t('common.unknown'))}
                            </span>
                            {damageText && (
                              <p className="mt-1 text-[11px] text-[#556254] dark:text-[#a8b5a6]">
                                {damageText} ·{' '}
                                {row.model_b_result.estimated_extent_pct != null
                                  ? `${Math.round(Number(row.model_b_result.estimated_extent_pct))}%`
                                  : '—'}
                              </p>
                            )}
                          </td>
                          <td className="px-4 py-3.5 text-xs text-[#556254] dark:text-[#a8b5a6]">
                            {new Date(row.created_at).toLocaleDateString(speechLocale)}
                          </td>
                          <td className="px-5 py-3.5 text-right">
                            <div className="inline-flex items-center gap-2">
                              <Link
                                to={`/assessment/history/${row.id}`}
                                className="inline-flex items-center gap-1 rounded-xl bg-[#2d5016] px-3 py-1.5 text-xs font-semibold text-white transition hover:bg-[#234010] dark:bg-[#166534]"
                              >
                                <Eye className="h-3.5 w-3.5" />
                                {t('history.viewReport')}
                              </Link>
                              <Link
                                to={`/assessment/new?followUpOf=${encodeURIComponent(
                                  row.id
                                )}&crop=${encodeURIComponent(row.crop_name || '')}`}
                                className="inline-flex items-center gap-1 rounded-xl border border-[#2d5016]/35 bg-white px-2.5 py-1.5 text-xs font-medium text-[#2d5016] transition hover:bg-[#f9fafb] dark:border-[#86efac]/40 dark:bg-[#111311] dark:text-[#86efac]"
                              >
                                <Camera className="h-3.5 w-3.5" />
                                {t('cropDoctor.followupHistoryBtn')}
                              </Link>
                              <button
                                type="button"
                                onClick={() => handleDownloadPdf(row.id)}
                                disabled={downloadingId === row.id}
                                title={t('history.downloadPdfTitle')}
                                aria-label={`Download PDF report for ${row.id}`}
                                className="inline-flex items-center gap-1 rounded-xl border border-[#e5e7eb] bg-white px-2.5 py-1.5 text-xs font-medium text-[#1f291e] transition hover:bg-[#f9fafb] disabled:opacity-50 dark:border-[#2a332a] dark:bg-[#111311] dark:text-white"
                              >
                                <Download className="h-3.5 w-3.5 text-[#2d5016] dark:text-[#86efac]" />
                                {downloadingId === row.id ? '...' : 'PDF'}
                              </button>
                            </div>
                          </td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </div>

              {totalPages > 1 && (
                <div className="flex items-center justify-between border-t border-[#e5e7eb] px-5 py-3 text-xs text-[#556254] dark:border-[#2a332a] dark:text-[#a8b5a6]">
                  <span>
                    {t('history.pagePrefix')} {currentPage} {t('history.ofWord')} {totalPages}
                  </span>
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      disabled={currentPage <= 1}
                      onClick={() => setPage((p) => Math.max(1, p - 1))}
                      className="rounded-lg border border-[#e5e7eb] bg-white px-3 py-1 font-medium text-[#1f291e] hover:bg-[#f9fafb] disabled:opacity-40 dark:border-[#2a332a] dark:bg-[#111311] dark:text-white"
                    >
                      {t('common.previous')}
                    </button>
                    <button
                      type="button"
                      disabled={currentPage >= totalPages}
                      onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                      className="rounded-lg border border-[#e5e7eb] bg-white px-3 py-1 font-medium text-[#1f291e] hover:bg-[#f9fafb] disabled:opacity-40 dark:border-[#2a332a] dark:bg-[#111311] dark:text-white"
                    >
                      {t('common.next')}
                    </button>
                  </div>
                </div>
              )}
            </>
          )}
        </section>
      </div>
    </DashboardLayout>
  )
}
