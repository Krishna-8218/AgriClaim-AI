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
import DashboardLayout from '../components/DashboardLayout'
import AssessmentComparisonPanel from '../components/AssessmentComparisonPanel'
import WarningBanner from '../components/WarningBanner'
import {
  downloadAssessmentPdf,
  fetchAssessmentHistory,
} from '../services/assessmentApi'

const PAGE_SIZE = 8

function fmtLabel(val) {
  if (!val) return 'Unknown'
  return String(val)
    .replaceAll('__', ' — ')
    .replaceAll('_', ' ')
    .replace(/\b\w/g, (m) => m.toUpperCase())
}

function statusPill(status) {
  if (status === 'success') {
    return 'border-[#A9B69A] bg-[#FAF8F1] text-[#344536]'
  }
  if (status === 'partial_success') {
    return 'border-[#B9785E]/50 bg-[#FDF9F5] text-[#B9785E]'
  }
  return 'border-[#B9785E] bg-[#FDF6F3] text-[#B9785E]'
}

export default function AssessmentHistoryPage() {
  const { session } = useAuth()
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
        if (active) setError(err?.message || 'Could not load assessment history.')
      } finally {
        if (active) setLoading(false)
      }
    }
    load()
    return () => {
      active = false
    }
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
      if (cropFilter !== 'all' && c !== cropFilter) return false
      if (
        q &&
        !c.replaceAll('_', ' ').includes(q) &&
        !c.includes(q) &&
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
          `Comparison requires two assessments of the same crop (selected "${fmtLabel(first.crop_name)}" vs "${fmtLabel(row.crop_name)}").`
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
      setError(err?.message || 'Failed to download PDF report.')
    } finally {
      setDownloadingId(null)
    }
  }

  return (
    <DashboardLayout
      title="Assessment History"
      subtitle="Your past crop assessments, crop-wise filtering, and downloadable PDF reports"
      actions={
        <Link
          to="/assessment/new"
          className="inline-flex items-center gap-2 rounded-xl bg-[#75896B] px-4 py-2 text-xs font-medium text-white shadow-2xs transition hover:bg-[#66785D] sm:text-sm"
        >
          <Camera className="h-4 w-4" />
          New Assessment
        </Link>
      }
    >
      <div className="space-y-5">
        {error && (
          <WarningBanner variant="error" title="Assessment History Error" items={[error]} />
        )}

        {compareError && (
          <WarningBanner variant="warning" title="Comparison Selection" items={[compareError]} />
        )}

        {comparisonPair && (
          <AssessmentComparisonPanel
            earlier={comparisonPair.earlier}
            later={comparisonPair.later}
            onClear={() => setSelectedIds([])}
          />
        )}

        {/* Unified White Container with Toolbar & Subtle Table Separators */}
        <section className="overflow-hidden rounded-2xl border border-[#E7E4D9] bg-white shadow-[0_1px_3px_rgba(52,69,54,0.03)]">
          <div className="border-b border-[#E7E4D9] p-4 sm:p-5">
            <div className="grid gap-3 md:grid-cols-12">
              <div className="relative md:col-span-5">
                <Search className="pointer-events-none absolute top-1/2 left-3.5 h-4 w-4 -translate-y-1/2 text-[#65705F]" />
                <input
                  type="text"
                  value={searchTerm}
                  onChange={(e) => setSearchTerm(e.target.value)}
                  placeholder="Search by crop or assessment ID..."
                  aria-label="Search assessments by crop name"
                  className="w-full rounded-xl border border-[#E7E4D9] bg-[#FAF8F1]/60 py-2.5 pr-3 pl-9 text-sm text-[#344536] placeholder:text-[#65705F]/75 outline-none transition focus:border-[#87977A] focus:bg-white"
                />
              </div>

              <div className="md:col-span-4">
                <select
                  value={cropFilter}
                  onChange={(e) => setCropFilter(e.target.value)}
                  aria-label="Filter by crop"
                  className="w-full rounded-xl border border-[#E7E4D9] bg-[#FAF8F1]/60 px-3.5 py-2.5 text-sm text-[#344536] outline-none transition focus:border-[#87977A] focus:bg-white"
                >
                  <option value="all">All Crops ({rows.length})</option>
                  {cropOptions.map((c) => (
                    <option key={c} value={c}>
                      {fmtLabel(c)}
                    </option>
                  ))}
                </select>
              </div>

              <div className="md:col-span-3">
                <button
                  type="button"
                  onClick={() => setSortOrder((s) => (s === 'desc' ? 'asc' : 'desc'))}
                  className="flex w-full items-center justify-center gap-2 rounded-xl border border-[#E7E4D9] bg-[#FAF8F1] px-3.5 py-2.5 text-sm font-medium text-[#344536] transition hover:bg-[#E9E8DC]/70"
                >
                  <ArrowUpDown className="h-4 w-4 text-[#75896B]" />
                  {sortOrder === 'desc' ? 'Date: Newest First' : 'Date: Oldest First'}
                </button>
              </div>
            </div>

            <div className="mt-3 flex flex-wrap items-center justify-between gap-2 text-xs text-[#65705F]">
              <span className="flex items-center gap-1.5">
                <ArrowLeftRight className="h-3.5 w-3.5 text-[#75896B]" />
                Select any 2 assessments of the same crop to compare ({selectedIds.length}/2 selected).
              </span>
              <span>
                Showing {filtered.length} of {rows.length} assessment(s)
              </span>
            </div>
          </div>

          {loading ? (
            <div className="flex items-center justify-center gap-2.5 py-16 text-sm text-[#65705F]">
              <Loader2 className="h-5 w-5 animate-spin text-[#75896B]" />
              <span>Loading your saved assessments...</span>
            </div>
          ) : rows.length === 0 ? (
            <div className="p-12 text-center">
              <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-[#E9E8DC] text-[#75896B]">
                <FileText className="h-6 w-6" />
              </div>
              <h2 className="font-heading mt-4 text-lg font-semibold text-[#344536]">
                No Saved Assessments Yet
              </h2>
              <p className="mx-auto mt-1 max-w-md text-xs text-[#65705F] sm:text-sm">
                Submit a crop or leaf photograph in New Assessment to store predictions and generate preliminary reports.
              </p>
              <Link
                to="/assessment/new"
                className="mt-5 inline-flex items-center gap-2 rounded-xl bg-[#75896B] px-5 py-2.5 text-sm font-medium text-white hover:bg-[#66785D]"
              >
                <Camera className="h-4 w-4" />
                Start New Assessment
              </Link>
            </div>
          ) : filtered.length === 0 ? (
            <div className="p-10 text-center text-sm text-[#65705F]">
              No assessments match your current search or crop filter.
            </div>
          ) : (
            <>
              <div className="overflow-x-auto">
                <table className="w-full text-left text-sm">
                  <thead className="border-b border-[#E7E4D9] bg-[#FAF8F1] text-xs uppercase tracking-wide text-[#65705F]">
                    <tr>
                      <th className="px-4 py-3 font-semibold">Compare</th>
                      <th className="px-4 py-3 font-semibold">Photo</th>
                      <th className="px-4 py-3 font-semibold">Assessment ID</th>
                      <th className="px-4 py-3 font-semibold">Crop</th>
                      <th className="px-4 py-3 font-semibold">Main Prediction</th>
                      <th className="px-4 py-3 font-semibold">Date</th>
                      <th className="px-5 py-3 text-right font-semibold">Report</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#E7E4D9]">
                    {pagedRows.map((row) => {
                      const checked = selectedIds.includes(row.id)
                      const isHealthy = row.model_a_result?.category === 'healthy'
                      return (
                        <tr
                          key={row.id}
                          className={`transition ${
                            checked ? 'bg-[#E9E8DC]/45' : 'hover:bg-[#FAF8F1]/80'
                          }`}
                        >
                          <td className="px-4 py-3.5">
                            <input
                              type="checkbox"
                              checked={checked}
                              onChange={() => toggleCompare(row)}
                              aria-label={`Select assessment ${row.id} for comparison`}
                              className="h-4 w-4 rounded border-[#E7E4D9] accent-[#75896B]"
                            />
                          </td>
                          <td className="px-4 py-3.5">
                            {row.signed_image_url ? (
                              <img
                                src={row.signed_image_url}
                                alt={`Crop ${row.crop_name || ''}`}
                                className="h-11 w-14 rounded-xl border border-[#E7E4D9] object-cover"
                              />
                            ) : (
                              <div className="flex h-11 w-14 items-center justify-center rounded-xl border border-[#E7E4D9] bg-[#FAF8F1] text-[10px] text-[#65705F]">
                                N/A
                              </div>
                            )}
                          </td>
                          <td className="px-4 py-3.5 text-xs">
                            <div
                              className="font-mono font-semibold text-[#344536]"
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
                          <td className="px-4 py-3.5 font-medium text-[#344536]">
                            {fmtLabel(row.crop_name)}
                          </td>
                          <td className="px-4 py-3.5 text-xs">
                            <span
                              className={`inline-block rounded-full px-2.5 py-0.5 font-medium ${
                                isHealthy
                                  ? 'bg-[#E9E8DC] text-[#344536]'
                                  : 'bg-[#FDF6F3] text-[#B9785E]'
                              }`}
                            >
                              {fmtLabel(row.model_a_result?.predicted_condition)}
                            </span>
                            {row.model_b_result?.damage_label && (
                              <p className="mt-1 text-[11px] text-[#65705F]">
                                {row.model_b_result.damage_label} ·{' '}
                                {row.model_b_result.estimated_extent_pct ?? '—'}%
                              </p>
                            )}
                          </td>
                          <td className="px-4 py-3.5 text-xs text-[#65705F]">
                            {new Date(row.created_at).toLocaleDateString()}
                          </td>
                          <td className="px-5 py-3.5 text-right">
                            <div className="inline-flex items-center gap-2">
                              <Link
                                to={`/assessment/history/${row.id}`}
                                className="inline-flex items-center gap-1 rounded-xl bg-[#75896B] px-3 py-1.5 text-xs font-medium text-white transition hover:bg-[#66785D]"
                              >
                                <Eye className="h-3.5 w-3.5" />
                                View Report
                              </Link>
                              <button
                                type="button"
                                onClick={() => handleDownloadPdf(row.id)}
                                disabled={downloadingId === row.id}
                                title="Download PDF Report"
                                aria-label={`Download PDF report for ${row.id}`}
                                className="inline-flex items-center gap-1 rounded-xl border border-[#E7E4D9] bg-white px-2.5 py-1.5 text-xs font-medium text-[#344536] transition hover:bg-[#E9E8DC]/50 disabled:opacity-50"
                              >
                                <Download className="h-3.5 w-3.5 text-[#75896B]" />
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
                <div className="flex items-center justify-between border-t border-[#E7E4D9] px-5 py-3 text-xs text-[#65705F]">
                  <span>
                    Page {currentPage} of {totalPages}
                  </span>
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      disabled={currentPage <= 1}
                      onClick={() => setPage((p) => Math.max(1, p - 1))}
                      className="rounded-lg border border-[#E7E4D9] bg-white px-3 py-1 font-medium text-[#344536] hover:bg-[#E9E8DC]/50 disabled:opacity-40"
                    >
                      Previous
                    </button>
                    <button
                      type="button"
                      disabled={currentPage >= totalPages}
                      onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                      className="rounded-lg border border-[#E7E4D9] bg-white px-3 py-1 font-medium text-[#344536] hover:bg-[#E9E8DC]/50 disabled:opacity-40"
                    >
                      Next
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
