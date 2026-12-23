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
import { useLanguage } from '../context/LanguageContext'
import DashboardLayout from '../components/DashboardLayout'
import WarningBanner from '../components/WarningBanner'
import wheatBannerImg from '../assets/wheat-field-banner.jpg'
import { getLocalizedCropLabel } from '../constants/crops'
import {
  fetchAssessmentHistory,
  historyRowToBundle,
} from '../services/assessmentApi'

function fmtLabel(val, fallback = 'Unknown') {
  if (!val) return fallback
  return String(val)
    .replaceAll('__', ' — ')
    .replaceAll('_', ' ')
    .replace(/\b\w/g, (m) => m.toUpperCase())
}

export default function FarmerDashboardPage({ onSelectAssessment }) {
  const navigate = useNavigate()
  const { session, profile, user } = useAuth()
  const { t, speechLocale } = useLanguage()

  const [assessments, setAssessments] = useState([])
  const [loadingData, setLoadingData] = useState(true)
  const [dataError, setDataError] = useState(null)

  const getDamageLabel = (modelB) => {
    if (!modelB) return t('dashboard.assessedFallback')
    const code = modelB.predicted_class || modelB.predicted_damage_code
    if (code) {
      const key = `mlCodes.damage.${code}`
      const translated = t(key)
      if (translated !== key) return `${translated} (${code})`
    }
    return modelB.damage_label || t('dashboard.assessedFallback')
  }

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
        if (active) setDataError(err?.message || t('dashboard.loadErrorTitle'))
      } finally {
        if (active) setLoadingData(false)
      }
    }
    load()
    return () => {
      active = false
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [session?.access_token])

  const totalAssessments = assessments.length
  const latestAssessment = assessments[0] || null
  const mostRecentDate = latestAssessment?.created_at
    ? new Date(latestAssessment.created_at).toLocaleDateString(speechLocale, {
        month: 'short',
        day: '2-digit',
        year: 'numeric',
      })
    : t('dashboard.noAssessmentsYet')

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
      title={`${t('dashboard.welcomePrefix')} ${profile?.full_name || user?.email || t('nav.farmerFallback')}`}
      subtitle={t('dashboard.subtitle')}
      actions={
        <Link
          to="/assessment/new"
          className="inline-flex items-center gap-2 rounded-xl bg-[#2d5016] px-4 py-2 text-xs font-semibold text-white shadow-xs transition hover:bg-[#234010] sm:text-sm dark:bg-[#166534] dark:hover:bg-[#14532d]"
        >
          <Upload className="h-3.5 w-3.5" />
          {t('nav.newAssessment')}
        </Link>
      }
    >
      <div className="space-y-6">
        {dataError && (
          <WarningBanner
            variant="warning"
            title={t('dashboard.loadErrorTitle')}
            items={[dataError]}
          />
        )}

        {/* 4 Spacious Overview Cards */}
        <section className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <div className="group rounded-2xl border border-[#e5e7eb] bg-white p-5 shadow-xs transition-all duration-300 hover:-translate-y-0.5 hover:shadow-md dark:border-[#2a332a] dark:bg-[#181c18]">
            <div className="flex items-center gap-3">
              <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-[#f4e4bc] text-[#2d5016] transition-transform duration-300 group-hover:scale-110 dark:bg-[#166534]/40 dark:text-[#86efac]">
                <Sprout className="h-5 w-5" />
              </div>
              <div>
                <p className="font-heading text-2xl font-bold text-[#1f291e] tabular-nums dark:text-white">
                  {loadingData ? '—' : totalAssessments}
                </p>
                <p className="text-xs text-[#556254] dark:text-[#a8b5a6]">
                  {t('dashboard.totalAssessments')}
                </p>
              </div>
            </div>
          </div>

          <div className="group rounded-2xl border border-[#e5e7eb] bg-white p-5 shadow-xs transition-all duration-300 hover:-translate-y-0.5 hover:shadow-md dark:border-[#2a332a] dark:bg-[#181c18]">
            <div className="flex items-center gap-3">
              <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-[#f4e4bc] text-[#8a6d3b] transition-transform duration-300 group-hover:scale-110 dark:bg-[#fde68a]/20 dark:text-[#fde68a]">
                <Layers className="h-5 w-5" />
              </div>
              <div>
                <p className="font-heading text-2xl font-bold text-[#1f291e] tabular-nums dark:text-white">
                  {loadingData ? '—' : cropWiseCounts.length}
                </p>
                <p className="text-xs text-[#556254] dark:text-[#a8b5a6]">
                  {t('dashboard.cropsAnalyzed')}
                </p>
              </div>
            </div>
          </div>

          <div className="group rounded-2xl border border-[#e5e7eb] bg-white p-5 shadow-xs transition-all duration-300 hover:-translate-y-0.5 hover:shadow-md dark:border-[#2a332a] dark:bg-[#181c18]">
            <div className="flex items-center gap-3">
              <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-[#87ceeb]/35 text-[#087ec3] transition-transform duration-300 group-hover:scale-110 dark:bg-[#087ec3]/25 dark:text-[#87ceeb]">
                <Calendar className="h-5 w-5" />
              </div>
              <div className="min-w-0">
                <p className="font-heading truncate text-lg font-bold text-[#1f291e] dark:text-white">
                  {loadingData ? '—' : mostRecentDate}
                </p>
                <p className="text-xs text-[#556254] dark:text-[#a8b5a6]">
                  {t('dashboard.lastAssessment')}
                </p>
              </div>
            </div>
          </div>

          <Link
            to="/policy-assistant"
            className="group flex items-center justify-between rounded-2xl border border-[#e5e7eb] bg-white p-5 shadow-xs transition-all duration-300 hover:-translate-y-0.5 hover:border-[#2d5016] hover:shadow-md dark:border-[#2a332a] dark:bg-[#181c18] dark:hover:border-[#86efac]"
          >
            <div className="flex items-center gap-3">
              <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-[#f4e4bc]/75 text-[#2d5016] transition-transform duration-300 group-hover:scale-110 dark:bg-[#166534]/40 dark:text-[#86efac]">
                <ShieldCheck className="h-5 w-5" />
              </div>
              <div>
                <p className="text-sm font-semibold text-[#1f291e] dark:text-white">
                  {t('dashboard.policyAssistantCardTitle')}
                </p>
                <p className="text-xs text-[#556254] dark:text-[#a8b5a6]">
                  {t('dashboard.policyAssistantCardSub')}
                </p>
              </div>
            </div>
            <ChevronRight className="h-4 w-4 text-[#556254] transition group-hover:translate-x-0.5 group-hover:text-[#2d5016] dark:text-[#a8b5a6] dark:group-hover:text-[#86efac]" />
          </Link>
        </section>

        {/* Main Content Split */}
        <div className="grid gap-6 lg:grid-cols-12">
          <div className="space-y-5 lg:col-span-7">
            <section className="rounded-2xl border border-[#e5e7eb] bg-white p-5 shadow-xs dark:border-[#2a332a] dark:bg-[#181c18] sm:p-6">
              <div className="mb-4 flex items-center justify-between border-b border-[#e5e7eb] pb-3 dark:border-[#2a332a]">
                <h2 className="font-heading text-lg font-bold text-[#1f291e] dark:text-white">
                  {t('dashboard.recentAssessments')}
                </h2>
                <Link
                  to="/assessment/history"
                  className="inline-flex items-center gap-1 text-xs font-semibold text-[#2d5016] hover:underline dark:text-[#86efac]"
                >
                  {t('dashboard.viewAll')} <ArrowRight className="h-3.5 w-3.5" />
                </Link>
              </div>

              {loadingData ? (
                <div className="flex items-center gap-2.5 py-10 text-xs text-[#556254] dark:text-[#a8b5a6]">
                  <Loader2 className="h-4 w-4 animate-spin text-[#2d5016] dark:text-[#86efac]" />
                  {t('dashboard.loadingStored')}
                </div>
              ) : assessments.length === 0 ? (
                <div className="rounded-xl border border-dashed border-[#e5e7eb] bg-[#f9fafb] px-5 py-8 text-center dark:border-[#2a332a] dark:bg-[#111311]">
                  <FileBarChart2 className="mx-auto h-7 w-7 text-[#2d5016] dark:text-[#86efac]" />
                  <p className="mt-2.5 text-sm font-semibold text-[#1f291e] dark:text-white">
                    {t('dashboard.emptyTitle')}
                  </p>
                  <p className="mt-1 text-xs text-[#556254] dark:text-[#a8b5a6]">
                    {t('dashboard.emptyDesc')}
                  </p>
                </div>
              ) : (
                <div className="divide-y divide-[#e5e7eb] dark:divide-[#2a332a]">
                  {assessments.slice(0, 4).map((row) => {
                    const mainPred = row.model_a_result?.predicted_condition
                      ? fmtLabel(row.model_a_result.predicted_condition)
                      : getDamageLabel(row.model_b_result)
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
                              alt={getLocalizedCropLabel(row.crop_name, t)}
                              className="h-12 w-14 shrink-0 rounded-xl border border-[#e5e7eb] object-cover dark:border-[#2a332a]"
                            />
                          ) : (
                            <div className="flex h-12 w-14 shrink-0 items-center justify-center rounded-xl border border-[#e5e7eb] bg-[#f9fafb] text-[10px] text-[#556254] dark:border-[#2a332a] dark:bg-[#111311]">
                              {t('dashboard.noPhoto')}
                            </div>
                          )}
                          <div className="min-w-0">
                            <p className="truncate text-sm font-semibold text-[#1f291e] dark:text-white">
                              {getLocalizedCropLabel(row.crop_name, t)}
                            </p>
                            <p className="truncate text-xs text-[#556254] dark:text-[#a8b5a6]">
                              {mainPred}
                              {confPct ? ` · ${confPct}` : ''}
                            </p>
                          </div>
                        </div>

                        <div className="flex items-center gap-3">
                          <span className="text-xs text-[#556254] dark:text-[#a8b5a6]">
                            {new Date(row.created_at).toLocaleDateString(speechLocale)}
                          </span>
                          <button
                            type="button"
                            onClick={() => handleInspectAssessment(row)}
                            className="inline-flex items-center gap-1 rounded-xl border border-[#e5e7eb] bg-[#f9fafb] px-3 py-1.5 text-xs font-semibold text-[#2d5016] transition hover:border-[#2d5016] hover:bg-white dark:border-[#2a332a] dark:bg-[#111311] dark:text-[#86efac]"
                          >
                            {t('dashboard.viewReport')}
                            <ChevronRight className="h-3.5 w-3.5" />
                          </button>
                        </div>
                      </div>
                    )
                  })}
                </div>
              )}
            </section>

            {/* Checks by Crop */}
            <section className="rounded-2xl border border-[#e5e7eb] bg-white p-5 shadow-xs dark:border-[#2a332a] dark:bg-[#181c18]">
              <div className="mb-3 flex items-center justify-between">
                <h3 className="text-xs font-semibold uppercase tracking-wider text-[#556254] dark:text-[#a8b5a6]">
                  {t('dashboard.cropWiseTitle')}
                </h3>
                <span className="text-xs text-[#556254] dark:text-[#a8b5a6]">
                  {t('dashboard.liveRecords')}
                </span>
              </div>
              {cropWiseCounts.length === 0 ? (
                <p className="text-xs text-[#556254] dark:text-[#a8b5a6]">
                  {t('dashboard.noCropsYet')}
                </p>
              ) : (
                <div className="flex flex-wrap gap-2">
                  {cropWiseCounts.map((item) => (
                    <div
                      key={item.crop}
                      className="inline-flex items-center gap-2 rounded-full border border-[#e5e7eb] bg-[#f9fafb] px-3.5 py-1.5 text-xs dark:border-[#2a332a] dark:bg-[#111311]"
                    >
                      <span className="font-semibold text-[#1f291e] dark:text-white">
                        {getLocalizedCropLabel(item.crop, t)}
                      </span>
                      <span className="rounded-full bg-[#f4e4bc] px-2 py-0.5 font-bold text-[#8a6d3b] tabular-nums dark:bg-[#166534] dark:text-white">
                        {item.count}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </section>
          </div>

          {/* Right: Photographic Start New Assessment Banner */}
          <div className="space-y-5 lg:col-span-5">
            <div className="relative min-h-[260px] overflow-hidden rounded-2xl border border-[#e5e7eb] shadow-md dark:border-[#2a332a]">
              <img
                src={wheatBannerImg}
                alt={t('dashboard.bannerImgAlt')}
                className="absolute inset-0 h-full w-full object-cover"
              />
              <div
                className="absolute inset-0"
                style={{
                  background:
                    'linear-gradient(rgba(45, 80, 22, 0.58), rgba(20, 38, 12, 0.78))',
                }}
              />

              <div className="relative z-10 flex h-full min-h-[260px] flex-col justify-between p-6 text-white sm:p-7">
                <div className="max-w-xs space-y-2.5">
                  <span className="inline-block rounded-full bg-white/20 px-3 py-1 text-[11px] font-semibold backdrop-blur-xs">
                    {t('dashboard.bannerBadge')}
                  </span>
                  <h2 className="font-heading text-2xl leading-snug font-bold text-white">
                    {t('dashboard.bannerTitle')}
                  </h2>
                  <p className="text-xs leading-relaxed text-white/90 sm:text-sm">
                    {t('dashboard.bannerDesc')}
                  </p>
                </div>

                <div className="pt-5">
                  <Link
                    to="/assessment/new"
                    className="inline-flex items-center gap-2 rounded-xl bg-white px-4 py-2.5 text-xs font-semibold text-[#2d5016] shadow-xs transition hover:bg-[#fafaf7] sm:text-sm"
                  >
                    {t('dashboard.uploadImageCta')}
                    <ArrowRight className="h-4 w-4" />
                  </Link>
                </div>
              </div>
            </div>

            <div className="rounded-2xl border border-[#e5c983] bg-[#f4e4bc]/45 p-5 text-xs leading-relaxed text-[#8a6d3b] dark:border-[#fde68a]/30 dark:bg-[#181c18] dark:text-[#fde68a]">
              <p className="font-semibold">{t('dashboard.advisoryTitle')}</p>
              <p className="mt-1.5">{t('dashboard.advisoryDesc')}</p>
            </div>
          </div>
        </div>
      </div>
    </DashboardLayout>
  )
}
