import { useEffect, useMemo, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import {
  ArrowRight,
  Calendar,
  ChevronRight,
  FileBarChart2,
  Layers,
  Loader2,
  ShieldCheck,
  Sprout,
  Upload,
} from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import DashboardLayout from '../components/DashboardLayout'
import WarningBanner from '../components/WarningBanner'
import wheatBannerImg from '../assets/wheat-field-banner.jpg'
import {
  fetchAssessmentHistory,
  historyRowToBundle,
} from '../services/assessmentApi'

function fmtLabel(val) {
  if (!val) return 'Unknown'
  return String(val)
    .replaceAll('__', ' — ')
    .replaceAll('_', ' ')
    .replace(/\b\w/g, (m) => m.toUpperCase())
}

export default function FarmerDashboardPage({ onSelectAssessment }) {
  const navigate = useNavigate()
  const { session, profile, user } = useAuth()

  const [assessments, setAssessments] = useState([])
  const [loadingData, setLoadingData] = useState(true)
  const [dataError, setDataError] = useState(null)

  useEffect(() => {
    let active = true
    async function load() {
      if (!session?.access_token) {
        setLoadingData(false)
        return
      }
      setLoadingData(true)
      setDataError(null)
      try {
        const rows = await fetchAssessmentHistory(session.access_token)
        if (active) setAssessments(rows || [])
      } catch (err) {
        if (active) setDataError(err?.message || 'Failed to load dashboard assessments.')
      } finally {
        if (active) setLoadingData(false)
      }
    }
    load()
    return () => {
      active = false
    }
  }, [session?.access_token])

  const totalAssessments = assessments.length
  const latestAssessment = assessments[0] || null
  const mostRecentDate = latestAssessment?.created_at
    ? new Date(latestAssessment.created_at).toLocaleDateString(undefined, {
        month: 'short',
        day: '2-digit',
        year: 'numeric',
      })
    : 'No assessments yet'

  const cropWiseCounts = useMemo(() => {
    const map = new Map()
    assessments.forEach((row) => {
      const key = String(row.crop_name || 'unidentified').toLowerCase()
      map.set(key, (map.get(key) || 0) + 1)
    })
    return Array.from(map.entries())
      .map(([crop, count]) => ({ crop, count }))
      .sort((a, b) => b.count - a.count)
  }, [assessments])

  const handleInspectAssessment = (row) => {
    const bundle = historyRowToBundle(row)
    if (onSelectAssessment && bundle) onSelectAssessment(bundle)
    navigate(`/assessment/history/${row.id}`, { state: bundle })
  }

  return (
    <DashboardLayout
      title={`Welcome, ${profile?.full_name || user?.email || 'Farmer'}`}
      subtitle="Good morning! Welcome to AgriClaim AI — here is an overview of your crop assessments."
      actions={
        <Link
          to="/assessment/new"
          className="inline-flex items-center gap-2 rounded-xl bg-[#75896B] px-4 py-2 text-xs font-medium text-white shadow-2xs transition hover:bg-[#66785D] sm:text-sm"
        >
          <Upload className="h-3.5 w-3.5" />
          New Assessment
        </Link>
      }
    >
      <div className="space-y-6">
        {dataError && (
          <WarningBanner
            variant="warning"
            title="Could not load Supabase assessments"
            items={[dataError]}
          />
        )}

        {/* 4 Spacious Overview Cards */}
        <section className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <div className="rounded-2xl border border-[#E7E4D9] bg-white p-5 shadow-[0_1px_3px_rgba(52,69,54,0.03)]">
            <div className="flex items-center gap-3">
              <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-[#E9E8DC] text-[#75896B]">
                <Sprout className="h-5 w-5" />
              </div>
              <div>
                <p className="font-heading text-2xl font-semibold text-[#344536] tabular-nums">
                  {loadingData ? '—' : totalAssessments}
                </p>
                <p className="text-xs text-[#65705F]">Total Assessments</p>
              </div>
            </div>
          </div>

          <div className="rounded-2xl border border-[#E7E4D9] bg-white p-5 shadow-[0_1px_3px_rgba(52,69,54,0.03)]">
            <div className="flex items-center gap-3">
              <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-[#E9E8DC] text-[#75896B]">
                <Layers className="h-5 w-5" />
              </div>
              <div>
                <p className="font-heading text-2xl font-semibold text-[#344536] tabular-nums">
                  {loadingData ? '—' : cropWiseCounts.length}
                </p>
                <p className="text-xs text-[#65705F]">Crops Analyzed</p>
              </div>
            </div>
          </div>

          <div className="rounded-2xl border border-[#E7E4D9] bg-white p-5 shadow-[0_1px_3px_rgba(52,69,54,0.03)]">
            <div className="flex items-center gap-3">
              <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-[#E9E8DC] text-[#75896B]">
                <Calendar className="h-5 w-5" />
              </div>
              <div className="min-w-0">
                <p className="font-heading truncate text-lg font-semibold text-[#344536]">
                  {loadingData ? '—' : mostRecentDate}
                </p>
                <p className="text-xs text-[#65705F]">Last Assessment</p>
              </div>
            </div>
          </div>

          <Link
            to="/policy-assistant"
            className="group flex items-center justify-between rounded-2xl border border-[#E7E4D9] bg-white p-5 shadow-[0_1px_3px_rgba(52,69,54,0.03)] transition hover:border-[#A9B69A]"
          >
            <div className="flex items-center gap-3">
              <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-[#E9E8DC] text-[#75896B]">
                <ShieldCheck className="h-5 w-5" />
              </div>
              <div>
                <p className="text-sm font-semibold text-[#344536]">Policy Assistant</p>
                <p className="text-xs text-[#65705F]">Ask about insurance</p>
              </div>
            </div>
            <ChevronRight className="h-4 w-4 text-[#65705F] transition group-hover:translate-x-0.5 group-hover:text-[#344536]" />
          </Link>
        </section>

        {/* Main Content Split: Recent Assessments + Photographic Start Assessment Banner */}
        <div className="grid gap-6 lg:grid-cols-12">
          {/* Recent Assessments */}
          <div className="space-y-5 lg:col-span-7">
            <section className="rounded-2xl border border-[#E7E4D9] bg-white p-5 shadow-[0_1px_3px_rgba(52,69,54,0.03)] sm:p-6">
              <div className="mb-4 flex items-center justify-between border-b border-[#E7E4D9] pb-3">
                <h2 className="font-heading text-lg font-semibold text-[#344536]">
                  Recent Assessments
                </h2>
                <Link
                  to="/assessment/history"
                  className="inline-flex items-center gap-1 text-xs font-medium text-[#75896B] hover:text-[#344536]"
                >
                  View All <ArrowRight className="h-3.5 w-3.5" />
                </Link>
              </div>

              {loadingData ? (
                <div className="flex items-center gap-2.5 py-10 text-xs text-[#65705F]">
                  <Loader2 className="h-4 w-4 animate-spin text-[#75896B]" />
                  Loading your stored assessments...
                </div>
              ) : assessments.length === 0 ? (
                <div className="rounded-xl border border-dashed border-[#E7E4D9] bg-[#FAF8F1] px-5 py-8 text-center">
                  <FileBarChart2 className="mx-auto h-7 w-7 text-[#87977A]" />
                  <p className="mt-2.5 text-sm font-medium text-[#344536]">
                    No crop assessments recorded yet
                  </p>
                  <p className="mt-1 text-xs text-[#65705F]">
                    Upload your first crop photograph to store results privately and view preliminary reports.
                  </p>
                </div>
              ) : (
                <div className="divide-y divide-[#E7E4D9]">
                  {assessments.slice(0, 4).map((row) => {
                    const mainPred =
                      row.model_a_result?.predicted_condition
                        ? fmtLabel(row.model_a_result.predicted_condition)
                        : row.model_b_result?.damage_label || 'Assessed'
                    const confPct =
                      row.model_a_result?.confidence != null
                        ? `${(row.model_a_result.confidence * 100).toFixed(1)}%`
                        : null

                    return (
                      <div
                        key={row.id}
                        className="flex flex-wrap items-center justify-between gap-3 py-3.5 first:pt-1 last:pb-1"
                      >
                        <div className="flex min-w-0 items-center gap-3.5">
                          {row.signed_image_url ? (
                            <img
                              src={row.signed_image_url}
                              alt={row.crop_name || 'Assessed crop'}
                              className="h-12 w-14 shrink-0 rounded-xl border border-[#E7E4D9] object-cover"
                            />
                          ) : (
                            <div className="flex h-12 w-14 shrink-0 items-center justify-center rounded-xl border border-[#E7E4D9] bg-[#FAF8F1] text-[10px] text-[#65705F]">
                              No Photo
                            </div>
                          )}
                          <div className="min-w-0">
                            <p className="truncate text-sm font-semibold text-[#344536]">
                              {fmtLabel(row.crop_name)}
                            </p>
                            <p className="truncate text-xs text-[#65705F]">
                              {mainPred}
                              {confPct ? ` · ${confPct}` : ''}
                            </p>
                          </div>
                        </div>

                        <div className="flex items-center gap-3">
                          <span className="text-xs text-[#65705F]">
                            {new Date(row.created_at).toLocaleDateString()}
                          </span>
                          <button
                            type="button"
                            onClick={() => handleInspectAssessment(row)}
                            className="inline-flex items-center gap-1 rounded-lg border border-[#E7E4D9] bg-[#FAF8F1] px-2.5 py-1.5 text-xs font-medium text-[#344536] transition hover:border-[#87977A] hover:bg-[#E9E8DC]/60"
                          >
                            View Report
                            <ChevronRight className="h-3.5 w-3.5" />
                          </button>
                        </div>
                      </div>
                    )
                  })}
                </div>
              )}
            </section>

            {/* Real Crop-Wise Breakdown */}
            <section className="rounded-2xl border border-[#E7E4D9] bg-white p-5 shadow-[0_1px_3px_rgba(52,69,54,0.03)]">
              <div className="mb-3 flex items-center justify-between">
                <h3 className="text-xs font-semibold uppercase tracking-wider text-[#65705F]">
                  Crop-Wise Assessment Count
                </h3>
                <span className="text-xs text-[#65705F]">Live Supabase records</span>
              </div>
              {cropWiseCounts.length === 0 ? (
                <p className="text-xs text-[#65705F]">No crops analyzed yet.</p>
              ) : (
                <div className="flex flex-wrap gap-2">
                  {cropWiseCounts.map((item) => (
                    <div
                      key={item.crop}
                      className="inline-flex items-center gap-2 rounded-full border border-[#E7E4D9] bg-[#FAF8F1] px-3.5 py-1.5 text-xs"
                    >
                      <span className="font-medium text-[#344536]">
                        {fmtLabel(item.crop)}
                      </span>
                      <span className="rounded-full bg-[#E9E8DC] px-2 py-0.5 font-semibold text-[#344536] tabular-nums">
                        {item.count}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </section>
          </div>

          {/* Right: Photographic Start New Assessment Banner + Preliminary Notice */}
          <div className="space-y-5 lg:col-span-5">
            <div className="relative min-h-[260px] overflow-hidden rounded-2xl border border-[#E7E4D9] shadow-[0_4px_20px_rgba(52,69,54,0.07)]">
              <img
                src={wheatBannerImg}
                alt="Sunlit crop field at morning light"
                className="absolute inset-0 h-full w-full object-cover"
              />
              <div className="absolute inset-0 bg-gradient-to-r from-[#344536]/90 via-[#344536]/70 to-[#344536]/25" />

              <div className="relative z-10 flex h-full min-h-[260px] flex-col justify-between p-6 text-white sm:p-7">
                <div className="max-w-xs space-y-2.5">
                  <span className="inline-block rounded-full bg-white/20 px-3 py-1 text-[11px] font-medium backdrop-blur-xs">
                    Models A · B · C
                  </span>
                  <h2 className="font-heading text-2xl leading-snug font-semibold text-white">
                    Start a New Assessment
                  </h2>
                  <p className="text-xs leading-relaxed text-white/90 sm:text-sm">
                    Upload a crop photograph to analyze disease, physical damage, growth
                    stage, and drought condition.
                  </p>
                </div>

                <div className="pt-5">
                  <Link
                    to="/assessment/new"
                    className="inline-flex items-center gap-2 rounded-xl bg-[#FAF8F1] px-4 py-2.5 text-xs font-semibold text-[#344536] shadow-xs transition hover:bg-white sm:text-sm"
                  >
                    Upload Image
                    <ArrowRight className="h-4 w-4 text-[#75896B]" />
                  </Link>
                </div>
              </div>
            </div>

            <div className="rounded-2xl border border-[#E7E4D9] bg-white p-5 text-xs leading-relaxed text-[#65705F]">
              <p className="font-semibold text-[#344536]">Preliminary Guidance Only</p>
              <p className="mt-1.5">
                AgriClaim AI assessments help you spot potential crop issues and prepare
                records for qualified agricultural advisors or insurance officers. They
                are not verified diagnoses or claim approvals.
              </p>
            </div>
          </div>
        </div>
      </div>
    </DashboardLayout>
  )
}
