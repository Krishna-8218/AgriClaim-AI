import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  AlertTriangle,
  ArrowRight,
  BookOpen,
  CalendarDays,
  Camera,
  CheckCircle2,
  ClipboardCheck,
  Loader2,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  Sprout,
  Square,
  Stethoscope,
  Volume2,
} from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import { useLanguage } from '../context/LanguageContext'
import { getLocalizedCropLabel } from '../constants/crops'
import { fetchAssessmentHistory } from '../services/assessmentApi'
import {
  fetchCropDoctorReport,
  generateCropDoctorReport,
} from '../services/cropDoctorApi'
import {
  isSpeechSynthesisSupported,
  speakText,
  stopSpeaking,
} from '../utils/speech'
import WarningBanner from './WarningBanner'

function trendBadgeStyle(trend) {
  if (trend === 'likely_improvement') {
    return 'border-[#2d5016]/35 bg-[#f4e4bc]/50 text-[#2d5016] dark:border-[#86efac]/40 dark:bg-[#166534]/40 dark:text-[#86efac]'
  }
  if (trend === 'possible_worsening') {
    return 'border-[#8b4513]/45 bg-[#fdf6f3] text-[#8b4513] dark:border-[#f87171]/40 dark:bg-[#221616] dark:text-[#fca5a5]'
  }
  return 'border-[#e5c983] bg-[#f4e4bc]/45 text-[#8a6d3b] dark:border-[#fde68a]/35 dark:bg-[#111311] dark:text-[#fde68a]'
}

export default function CropDoctorSection({ assessmentId, resultData }) {
  const { session } = useAuth()
  const { language, speechLocale, t } = useLanguage()

  const [doctorResp, setDoctorResp] = useState(null)
  const [loading, setLoading] = useState(false)
  const [generating, setGenerating] = useState(false)
  const [error, setError] = useState(null)

  const [farmerLocation, setFarmerLocation] = useState(resultData?.farmer_location || '')
  const [farmerSymptoms, setFarmerSymptoms] = useState(resultData?.farmer_symptoms || '')
  const [previousAssessmentId, setPreviousAssessmentId] = useState(
    resultData?.previous_assessment_id || ''
  )
  const [historyOptions, setHistoryOptions] = useState([])
  const [isSpeaking, setIsSpeaking] = useState(false)

  const ttsSupported = isSpeechSynthesisSupported()
  const cropKey = String(
    resultData?.crop_name || resultData?.disease_assessment?.predicted_crop || ''
  ).toLowerCase()

  useEffect(() => {
    setFarmerLocation(resultData?.farmer_location || '')
    setFarmerSymptoms(resultData?.farmer_symptoms || '')
    setPreviousAssessmentId(resultData?.previous_assessment_id || '')
  }, [
    assessmentId,
    resultData?.farmer_location,
    resultData?.farmer_symptoms,
    resultData?.previous_assessment_id,
  ])

  useEffect(() => {
    stopSpeaking()
    setIsSpeaking(false)
    return () => stopSpeaking()
  }, [speechLocale, assessmentId])

  useEffect(() => {
    let active = true
    async function loadOptions() {
      if (!session?.access_token) return
      try {
        const rows = await fetchAssessmentHistory(session.access_token)
        if (!active || !Array.isArray(rows)) return
        const filtered = rows.filter((r) => {
          if (String(r.id) === String(assessmentId)) return false
          if (!cropKey) return true
          return !r.crop_name || String(r.crop_name).toLowerCase() === cropKey
        })
        setHistoryOptions(filtered)
      } catch {
        // Optional history dropdown only
      }
    }
    loadOptions()
    return () => {
      active = false
    }
  }, [session?.access_token, assessmentId, cropKey])

  useEffect(() => {
    let active = true
    async function loadOrCreate() {
      if (!assessmentId || !session?.access_token) return
      setLoading(true)
      setError(null)
      try {
        const existing = await fetchCropDoctorReport(
          assessmentId,
          session.access_token,
          language
        )
        if (!active) return
        if (existing && existing.report) {
          setDoctorResp(existing)
        } else {
          const generated = await generateCropDoctorReport(
            {
              assessmentId,
              cropName: resultData?.crop_name || null,
              farmerLocation: resultData?.farmer_location || null,
              farmerSymptoms: resultData?.farmer_symptoms || null,
              previousAssessmentId: resultData?.previous_assessment_id || null,
              language,
            },
            session.access_token
          )
          if (active) setDoctorResp(generated)
        }
      } catch (err) {
        if (active) {
          setDoctorResp(null)
          if (err?.isNetworkError === false) {
            setError(err?.message || t('cropDoctor.loadErrorTitle'))
          }
        }
      } finally {
        if (active) setLoading(false)
      }
    }
    loadOrCreate()
    return () => {
      active = false
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [assessmentId, session?.access_token, language])

  const handleGenerate = async (forceRegenerate = true) => {
    if (!assessmentId || !session?.access_token || generating) return
    setGenerating(true)
    setError(null)
    try {
      const generated = await generateCropDoctorReport(
        {
          assessmentId,
          cropName: resultData?.crop_name || null,
          farmerLocation: farmerLocation.trim() || null,
          farmerSymptoms: farmerSymptoms.trim() || null,
          previousAssessmentId: previousAssessmentId || null,
          language,
          regenerate: forceRegenerate,
        },
        session.access_token
      )
      setDoctorResp(generated)
    } catch (err) {
      setError(err?.message || t('cropDoctor.loadErrorTitle'))
    } finally {
      setGenerating(false)
    }
  }

  const report = doctorResp?.report || null
  const followup = doctorResp?.followup_comparison || null

  const speechText = useMemo(() => {
    if (!report) return ''
    const parts = [
      `${t('cropDoctor.sectionTitle')}.`,
      report.what_may_be_wrong?.plain_explanation,
      report.visible_damage_and_severity?.severity_summary,
      `${t('cropDoctor.immediateTitle')}: ${(report.immediate_actions || []).slice(0, 3).join('. ')}`,
      `${t('cropDoctor.sevenDayTitle')}: ${(report.seven_day_action_plan || [])
        .map((p) => `${p.day_range} ${p.title}: ${(p.tasks || [])[0] || ''}`)
        .join('. ')}`,
      report.sources_and_disclaimer?.disclaimer,
    ]
    return parts.filter(Boolean).join(' ')
  }, [report, t])

  const handleToggleListenPlan = () => {
    if (!ttsSupported || !speechText) return
    if (isSpeaking) {
      stopSpeaking()
      setIsSpeaking(false)
      return
    }
    const res = speakText(speechText, speechLocale, {
      onStart: () => setIsSpeaking(true),
      onEnd: () => setIsSpeaking(false),
      onError: () => setIsSpeaking(false),
    })
    if (!res.started) setIsSpeaking(false)
  }

  const trendLabel = (trend) => {
    if (trend === 'likely_improvement') return t('cropDoctor.trendImprovement')
    if (trend === 'possible_worsening') return t('cropDoctor.trendWorsening')
    return t('cropDoctor.trendInconclusive')
  }

  return (
    <section
      aria-labelledby="crop-doctor-heading"
      className="rounded-2xl border border-[#2d5016]/25 bg-white p-6 shadow-sm dark:border-[#2a332a] dark:bg-[#181c18]"
    >
      {/* Prominent Section Header */}
      <div className="flex flex-wrap items-start justify-between gap-4 border-b border-[#e5e7eb] pb-5 dark:border-[#2a332a]">
        <div className="flex items-start gap-3">
          <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-[#2d5016] text-white dark:bg-[#166534]">
            <Stethoscope className="h-5 w-5" />
          </div>
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h2
                id="crop-doctor-heading"
                className="font-heading text-xl font-bold text-[#1f291e] dark:text-white sm:text-2xl"
              >
                {t('cropDoctor.sectionTitle')}
              </h2>
              {doctorResp && (
                <span className="rounded-full bg-[#f4e4bc] px-2.5 py-0.5 text-[11px] font-semibold text-[#8a6d3b] dark:bg-[#166534] dark:text-white">
                  {doctorResp.generation_mode === 'gemini_grounded'
                    ? t('cropDoctor.geminiModeBadge')
                    : t('cropDoctor.fallbackModeBadge')}
                </span>
              )}
            </div>
            <p className="mt-1 text-xs text-[#556254] dark:text-[#a8b5a6] sm:text-sm">
              {t('cropDoctor.sectionSubtitle')}
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {report && (
            <button
              type="button"
              onClick={handleToggleListenPlan}
              disabled={!ttsSupported}
              aria-pressed={isSpeaking}
              className={`inline-flex items-center gap-1.5 rounded-xl border px-3.5 py-2 text-xs font-semibold transition disabled:opacity-50 ${
                isSpeaking
                  ? 'border-[#8b4513] bg-[#fdf6f3] text-[#8b4513] dark:border-[#fde68a] dark:bg-[#111311] dark:text-[#fde68a]'
                  : 'border-[#e5e7eb] bg-[#f9fafb] text-[#1f291e] hover:border-[#2d5016] dark:border-[#2a332a] dark:bg-[#111311] dark:text-white'
              }`}
            >
              {isSpeaking ? (
                <>
                  <Square className="h-3.5 w-3.5 fill-current" />
                  {t('common.stopListening')}
                </>
              ) : (
                <>
                  <Volume2 className="h-3.5 w-3.5 text-[#2d5016] dark:text-[#86efac]" />
                  {t('cropDoctor.listenPlan')}
                </>
              )}
            </button>
          )}
          <button
            type="button"
            onClick={() => handleGenerate(Boolean(report))}
            disabled={generating || !assessmentId}
            className="inline-flex items-center gap-1.5 rounded-xl bg-[#2d5016] px-4 py-2 text-xs font-semibold text-white transition hover:bg-[#234010] disabled:opacity-60 dark:bg-[#166534] dark:hover:bg-[#14532d]"
          >
            {generating ? (
              <>
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
                {t('cropDoctor.generatingBtn')}
              </>
            ) : (
              <>
                <RefreshCw className="h-3.5 w-3.5" />
                {report ? t('cropDoctor.regenerateBtn') : t('cropDoctor.generateBtn')}
              </>
            )}
          </button>
        </div>
      </div>

      {/* Optional Context & Follow-Up Linking Controls */}
      <div className="mt-5 grid gap-3 rounded-2xl border border-[#e5e7eb] bg-[#f9fafb] p-4 dark:border-[#2a332a] dark:bg-[#111311] md:grid-cols-3">
        <div>
          <label
            htmlFor="doctor-location"
            className="mb-1 block text-xs font-semibold text-[#1f291e] dark:text-white"
          >
            {t('cropDoctor.locationLabel')}
          </label>
          <input
            id="doctor-location"
            type="text"
            value={farmerLocation}
            onChange={(e) => setFarmerLocation(e.target.value)}
            placeholder={t('cropDoctor.locationPlaceholder')}
            className="w-full rounded-xl border border-[#e5e7eb] bg-white px-3 py-2 text-xs text-[#1f291e] outline-none focus:border-[#2d5016] dark:border-[#2a332a] dark:bg-[#181c18] dark:text-white"
          />
        </div>
        <div>
          <label
            htmlFor="doctor-symptoms"
            className="mb-1 block text-xs font-semibold text-[#1f291e] dark:text-white"
          >
            {t('cropDoctor.symptomsLabel')}
          </label>
          <input
            id="doctor-symptoms"
            type="text"
            value={farmerSymptoms}
            onChange={(e) => setFarmerSymptoms(e.target.value)}
            placeholder={t('cropDoctor.symptomsPlaceholder')}
            className="w-full rounded-xl border border-[#e5e7eb] bg-white px-3 py-2 text-xs text-[#1f291e] outline-none focus:border-[#2d5016] dark:border-[#2a332a] dark:bg-[#181c18] dark:text-white"
          />
        </div>
        <div>
          <label
            htmlFor="doctor-followup-select"
            className="mb-1 block text-xs font-semibold text-[#1f291e] dark:text-white"
          >
            {t('cropDoctor.compareSelectLabel')}
          </label>
          <select
            id="doctor-followup-select"
            value={previousAssessmentId}
            onChange={(e) => setPreviousAssessmentId(e.target.value)}
            className="w-full rounded-xl border border-[#e5e7eb] bg-white px-3 py-2 text-xs text-[#1f291e] outline-none focus:border-[#2d5016] dark:border-[#2a332a] dark:bg-[#181c18] dark:text-white"
          >
            <option value="">{t('cropDoctor.noFollowupOption')}</option>
            {historyOptions.map((opt) => (
              <option key={opt.id} value={opt.id}>
                {getLocalizedCropLabel(opt.crop_name, t)} ·{' '}
                {new Date(opt.created_at).toLocaleDateString(speechLocale)} ({opt.id.slice(0, 6)})
              </option>
            ))}
          </select>
        </div>
      </div>

      {error && (
        <div className="mt-4">
          <WarningBanner variant="error" title={t('cropDoctor.loadErrorTitle')} items={[error]} />
        </div>
      )}

      {loading && !report && (
        <div className="flex items-center justify-center gap-2.5 py-10 text-xs text-[#556254] dark:text-[#a8b5a6]">
          <Loader2 className="h-4 w-4 animate-spin text-[#2d5016] dark:text-[#86efac]" />
          <span>{t('cropDoctor.generatingBtn')}</span>
        </div>
      )}

      {report && (
        <div className="mt-6 space-y-6">
          {/* B & C: What May Be Wrong + Visible Damage & Severity */}
          <div className="grid gap-5 md:grid-cols-2">
            <div className="rounded-2xl border border-[#e5e7eb] bg-[#f9fafb] p-5 dark:border-[#2a332a] dark:bg-[#111311]">
              <div className="flex items-center gap-2 text-sm font-bold text-[#2d5016] dark:text-[#86efac]">
                <Sprout className="h-4 w-4" />
                <span>{t('cropDoctor.whatWrongTitle')}</span>
              </div>
              <p className="font-heading mt-2 text-lg font-bold text-[#1f291e] dark:text-white">
                {report.what_may_be_wrong?.primary_finding}
              </p>
              <p className="mt-2 text-sm leading-relaxed text-[#556254] dark:text-[#a8b5a6]">
                {report.what_may_be_wrong?.plain_explanation}
              </p>

              {(report.what_may_be_wrong?.supporting_evidence || []).length > 0 && (
                <div className="mt-3.5 border-t border-[#e5e7eb] pt-3 dark:border-[#2a332a]">
                  <p className="text-[11px] font-semibold uppercase tracking-wide text-[#556254] dark:text-[#a8b5a6]">
                    {t('cropDoctor.evidenceTitle')}
                  </p>
                  <ul className="mt-1.5 list-disc space-y-1 pl-4 text-xs text-[#556254] dark:text-[#a8b5a6]">
                    {report.what_may_be_wrong.supporting_evidence.map((ev, i) => (
                      <li key={i}>{ev}</li>
                    ))}
                  </ul>
                </div>
              )}

              <p className="mt-3 rounded-xl bg-[#f4e4bc]/45 px-3 py-2 text-xs text-[#8a6d3b] dark:bg-[#181c18] dark:text-[#fde68a]">
                {report.what_may_be_wrong?.uncertainty_disclaimer}
              </p>
            </div>

            <div className="rounded-2xl border border-[#e5e7eb] bg-[#f9fafb] p-5 dark:border-[#2a332a] dark:bg-[#111311]">
              <div className="flex items-center gap-2 text-sm font-bold text-[#8a6d3b] dark:text-[#fde68a]">
                <ShieldAlert className="h-4 w-4" />
                <span>{t('cropDoctor.damageTitle')}</span>
              </div>
              <p className="font-heading mt-2 text-lg font-bold text-[#1f291e] dark:text-white">
                {report.visible_damage_and_severity?.severity_summary}
              </p>
              <p className="mt-2 text-sm leading-relaxed text-[#556254] dark:text-[#a8b5a6]">
                {report.visible_damage_and_severity?.what_extent_means}
              </p>
              <p className="mt-3 rounded-xl border border-[#e5e7eb] bg-white px-3 py-2 text-xs text-[#556254] dark:border-[#2a332a] dark:bg-[#181c18] dark:text-[#a8b5a6]">
                {report.visible_damage_and_severity?.single_photo_limitations}
              </p>
            </div>
          </div>

          {/* Follow-Up Comparison Panel when linked to an earlier same-crop assessment */}
          {followup && (
            <div className="rounded-2xl border border-[#e5e7eb] bg-[#f9fafb] p-5 dark:border-[#2a332a] dark:bg-[#111311]">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="font-heading text-base font-bold text-[#1f291e] dark:text-white">
                  {t('cropDoctor.followupTitle')}
                </h3>
                <span
                  className={`rounded-full border px-3 py-0.5 text-xs font-semibold ${trendBadgeStyle(
                    followup.overall_trend
                  )}`}
                >
                  {trendLabel(followup.overall_trend)}
                </span>
              </div>
              <p className="mt-2 text-xs leading-relaxed text-[#556254] dark:text-[#a8b5a6] sm:text-sm">
                {followup.trend_explanation}
              </p>

              {(followup.metric_deltas || []).length > 0 && (
                <div className="mt-3 grid gap-2 sm:grid-cols-3">
                  {followup.metric_deltas.map((d) => (
                    <div
                      key={d.metric}
                      className="rounded-xl border border-[#e5e7eb] bg-white p-3 text-xs dark:border-[#2a332a] dark:bg-[#181c18]"
                    >
                      <p className="font-semibold text-[#1f291e] dark:text-white">{d.metric}</p>
                      <p className="mt-1 text-[#556254] dark:text-[#a8b5a6]">
                        {d.previous_value} → {d.current_value}
                      </p>
                      <p className="mt-1 font-medium text-[#2d5016] dark:text-[#86efac]">
                        {d.change_summary}
                      </p>
                    </div>
                  ))}
                </div>
              )}

              <p className="mt-3 text-xs text-[#8a6d3b] dark:text-[#fde68a]">
                {followup.scientific_caveat}
              </p>
            </div>
          )}

          {/* D & E: Immediate Actions + Crop Protection & Prevention */}
          <div className="grid gap-5 md:grid-cols-2">
            <div className="rounded-2xl border border-[#e5e7eb] bg-white p-5 dark:border-[#2a332a] dark:bg-[#111311]">
              <div className="flex items-center gap-2 text-sm font-bold text-[#2d5016] dark:text-[#86efac]">
                <ClipboardCheck className="h-4 w-4" />
                <span>{t('cropDoctor.immediateTitle')}</span>
              </div>
              <ul className="mt-3 space-y-2">
                {(report.immediate_actions || []).map((act, i) => (
                  <li
                    key={i}
                    className="flex items-start gap-2.5 text-xs leading-relaxed text-[#1f291e] dark:text-[#eef2ec] sm:text-sm"
                  >
                    <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-[#2d5016] dark:text-[#86efac]" />
                    <span>{act}</span>
                  </li>
                ))}
              </ul>
              <p className="mt-3 text-[11px] text-[#556254] dark:text-[#a8b5a6]">
                {report.immediate_actions_note}
              </p>
            </div>

            <div className="space-y-3 rounded-2xl border border-[#e5e7eb] bg-white p-5 dark:border-[#2a332a] dark:bg-[#111311]">
              <div className="flex items-center gap-2 text-sm font-bold text-[#2d5016] dark:text-[#86efac]">
                <ShieldCheck className="h-4 w-4" />
                <span>{t('cropDoctor.protectionTitle')}</span>
              </div>

              {(report.crop_protection_and_prevention?.preventive_practices || []).length > 0 && (
                <div>
                  <p className="text-xs font-semibold text-[#1f291e] dark:text-white">
                    {t('cropDoctor.preventiveLabel')}
                  </p>
                  <ul className="mt-1 list-disc space-y-1 pl-4 text-xs text-[#556254] dark:text-[#a8b5a6]">
                    {report.crop_protection_and_prevention.preventive_practices.map((item, idx) => (
                      <li key={idx}>{item}</li>
                    ))}
                  </ul>
                </div>
              )}

              {(report.crop_protection_and_prevention?.irrigation_and_hygiene || []).length > 0 && (
                <div>
                  <p className="text-xs font-semibold text-[#1f291e] dark:text-white">
                    {t('cropDoctor.irrigationLabel')}
                  </p>
                  <ul className="mt-1 list-disc space-y-1 pl-4 text-xs text-[#556254] dark:text-[#a8b5a6]">
                    {report.crop_protection_and_prevention.irrigation_and_hygiene.map(
                      (item, idx) => (
                        <li key={idx}>{item}</li>
                      )
                    )}
                  </ul>
                </div>
              )}

              {/* Verified Chemical Treatment Safety Notice */}
              <div className="rounded-xl border border-[#e5c983] bg-[#f4e4bc]/45 p-3 text-xs text-[#8a6d3b] dark:border-[#fde68a]/30 dark:bg-[#181c18] dark:text-[#fde68a]">
                <p className="font-semibold">{t('cropDoctor.chemicalNoticeTitle')}</p>
                <p className="mt-1 leading-relaxed">
                  {report.crop_protection_and_prevention?.chemical_treatment_notice}
                </p>
                {(report.crop_protection_and_prevention?.safe_chemical_recommendations || [])
                  .length > 0 && (
                  <ul className="mt-2 space-y-1 border-t border-[#e5c983]/60 pt-2">
                    {report.crop_protection_and_prevention.safe_chemical_recommendations.map(
                      (c, i) => (
                        <li key={i}>
                          <strong>{c.product_or_active_ingredient}</strong> ({c.target_condition}):{' '}
                          {c.verified_guidance_summary} — <em>{c.source_name}, {c.source_reference}</em>
                        </li>
                      )
                    )}
                  </ul>
                )}
              </div>
            </div>
          </div>

          {/* F: Personalized 7-Day Action Plan */}
          <div className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <CalendarDays className="h-5 w-5 text-[#2d5016] dark:text-[#86efac]" />
                <h3 className="font-heading text-lg font-bold text-[#1f291e] dark:text-white">
                  {t('cropDoctor.sevenDayTitle')}
                </h3>
              </div>
              <Link
                to={`/assessment/new?followUpOf=${encodeURIComponent(
                  assessmentId
                )}&crop=${encodeURIComponent(cropKey)}`}
                className="inline-flex items-center gap-1.5 rounded-xl border border-[#2d5016] bg-white px-3.5 py-1.5 text-xs font-semibold text-[#2d5016] transition hover:bg-[#f9fafb] dark:border-[#86efac] dark:bg-[#111311] dark:text-[#86efac]"
              >
                <Camera className="h-3.5 w-3.5" />
                {t('cropDoctor.uploadFollowupBtn')}
                <ArrowRight className="h-3.5 w-3.5" />
              </Link>
            </div>

            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              {(report.seven_day_action_plan || []).map((phase) => (
                <div
                  key={phase.day_range}
                  className="flex flex-col justify-between rounded-2xl border border-[#e5e7eb] bg-[#f9fafb] p-4 dark:border-[#2a332a] dark:bg-[#111311]"
                >
                  <div>
                    <span className="inline-block rounded-full bg-[#2d5016] px-2.5 py-0.5 text-[11px] font-semibold text-white dark:bg-[#166534]">
                      {phase.day_range}
                    </span>
                    <h4 className="mt-2.5 text-sm font-bold text-[#1f291e] dark:text-white">
                      {phase.title}
                    </h4>
                    <ul className="mt-2 list-disc space-y-1.5 pl-4 text-xs leading-relaxed text-[#556254] dark:text-[#a8b5a6]">
                      {(phase.tasks || []).map((task, idx) => (
                        <li key={idx}>{task}</li>
                      ))}
                    </ul>
                  </div>
                  <p className="mt-3 border-t border-[#e5e7eb] pt-2 text-[11px] text-[#2d5016] dark:border-[#2a332a] dark:text-[#86efac]">
                    <strong>{t('cropDoctor.monitoringFocusLabel')}</strong> {phase.monitoring_focus}
                  </p>
                </div>
              ))}
            </div>
            <p className="text-xs text-[#556254] dark:text-[#a8b5a6]">
              {report.seven_day_plan_note}
            </p>
          </div>

          {/* G & H: When to Seek Expert Help + Verified Agricultural References */}
          <div className="grid gap-5 md:grid-cols-2">
            <div className="rounded-2xl border border-[#e5e7eb] bg-[#f9fafb] p-5 dark:border-[#2a332a] dark:bg-[#111311]">
              <div className="flex items-center gap-2 text-sm font-bold text-[#8b4513] dark:text-[#fde68a]">
                <AlertTriangle className="h-4 w-4" />
                <span>{t('cropDoctor.expertHelpTitle')}</span>
              </div>
              <ul className="mt-3 list-disc space-y-1.5 pl-4 text-xs leading-relaxed text-[#556254] dark:text-[#a8b5a6]">
                {(report.when_to_seek_expert_help || []).map((item, idx) => (
                  <li key={idx}>{item}</li>
                ))}
              </ul>
            </div>

            <div className="rounded-2xl border border-[#e5e7eb] bg-[#f9fafb] p-5 dark:border-[#2a332a] dark:bg-[#111311]">
              <div className="flex items-center gap-2 text-sm font-bold text-[#1f291e] dark:text-white">
                <BookOpen className="h-4 w-4 text-[#2d5016] dark:text-[#86efac]" />
                <span>{t('cropDoctor.sourcesTitle')}</span>
              </div>
              <p className="mt-2 text-xs text-[#556254] dark:text-[#a8b5a6]">
                {report.sources_and_disclaimer?.verified_guidance_status}
              </p>

              {(report.sources_and_disclaimer?.retrieved_references || []).length > 0 && (
                <div className="mt-3 space-y-2">
                  {report.sources_and_disclaimer.retrieved_references.map((ref, idx) => (
                    <div
                      key={`${ref.chunk_id || ref.document_name}-${idx}`}
                      className="rounded-xl border border-[#e5e7eb] bg-white p-3 text-xs dark:border-[#2a332a] dark:bg-[#181c18]"
                    >
                      <p className="font-semibold text-[#1f291e] dark:text-white">
                        {ref.source_name} — {ref.source_reference}
                      </p>
                      <p className="mt-0.5 text-[11px] text-[#556254] dark:text-[#a8b5a6]">
                        {ref.applicable_crop ? `Crop: ${ref.applicable_crop} · ` : ''}
                        {ref.relevant_condition ? `Condition: ${ref.relevant_condition} · ` : ''}
                        {ref.region ? `Region: ${ref.region} · ` : ''}
                        {ref.last_verified_date ? `Verified: ${ref.last_verified_date}` : ''}
                      </p>
                    </div>
                  ))}
                </div>
              )}

              <p className="mt-3 border-t border-[#e5e7eb] pt-2.5 text-[11px] leading-relaxed text-[#556254] dark:border-[#2a332a] dark:text-[#a8b5a6]">
                {report.sources_and_disclaimer?.disclaimer}
              </p>
            </div>
          </div>
        </div>
      )}
    </section>
  )
}
