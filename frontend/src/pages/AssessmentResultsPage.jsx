import { useEffect, useState } from 'react'
import { Link, useLocation, useParams } from 'react-router-dom'
import {
  AlertCircle,
  ArrowLeft,
  Camera,
  CheckCircle2,
  CloudRain,
  Download,
  Loader2,
  Microscope,
  ShieldAlert,
  ShieldCheck,
  Sprout,
  Square,
  Volume2,
} from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import { useLanguage } from '../context/LanguageContext'
import { getLocalizedCropLabel } from '../constants/crops'
import {
  downloadAssessmentPdf,
  fetchAssessmentById,
  historyRowToBundle,
} from '../services/assessmentApi'
import {
  isSpeechSynthesisSupported,
  speakText,
  stopSpeaking,
} from '../utils/speech'
import DashboardLayout from '../components/DashboardLayout'
import ConfidenceBar from '../components/ConfidenceBar'
import CropDoctorSection from '../components/CropDoctorSection'
import WarningBanner from '../components/WarningBanner'

function formatLabel(str) {
  if (!str) return '—'
  return String(str)
    .replaceAll('__', ' — ')
    .replaceAll('_', ' ')
    .replace(/\b\w/g, (m) => m.toUpperCase())
}

function StatusPill({ status, t }) {
  if (status === 'success') {
    return (
      <span className="inline-flex items-center gap-1 rounded-full border border-[#2d5016]/30 bg-[#f9fafb] px-3 py-1 text-xs font-semibold text-[#2d5016] dark:border-[#86efac]/35 dark:bg-[#111311] dark:text-[#86efac]">
        <CheckCircle2 className="h-3.5 w-3.5" />
        {t('common.complete')}
      </span>
    )
  }
  if (status === 'partial_success') {
    return (
      <span className="inline-flex items-center gap-1 rounded-full border border-[#e5c983] bg-[#f4e4bc]/50 px-3 py-1 text-xs font-semibold text-[#8a6d3b] dark:border-[#fde68a]/35 dark:bg-[#111311] dark:text-[#fde68a]">
        <AlertCircle className="h-3.5 w-3.5" />
        {t('common.partialSuccess')}
      </span>
    )
  }
  return (
    <span className="inline-flex items-center gap-1 rounded-full border border-[#8b4513]/45 bg-[#fdf6f3] px-3 py-1 text-xs font-semibold text-[#8b4513] dark:border-[#f87171]/40 dark:bg-[#221616] dark:text-[#fca5a5]">
      <AlertCircle className="h-3.5 w-3.5" />
      {t('common.failed')}
    </span>
  )
}

export default function AssessmentResultsPage({ latestAssessment }) {
  const { assessmentId } = useParams()
  const { state } = useLocation()
  const { session } = useAuth()
  const { t, speechLocale } = useLanguage()

  const initialBundle =
    state?.result && (!assessmentId || state.result.assessment_id === assessmentId)
      ? state
      : !assessmentId
        ? latestAssessment
        : null

  const [bundle, setBundle] = useState(initialBundle)
  const [loading, setLoading] = useState(Boolean(assessmentId && !initialBundle))
  const [fetchError, setFetchError] = useState(null)
  const [pdfLoading, setPdfLoading] = useState(false)
  const [pdfError, setPdfError] = useState(null)
  const [isSpeaking, setIsSpeaking] = useState(false)
  const [ttsNotice, setTtsNotice] = useState(null)

  const ttsSupported = isSpeechSynthesisSupported()

  useEffect(() => {
    stopSpeaking()
    setIsSpeaking(false)
    setTtsNotice(null)
    return () => {
      stopSpeaking()
    }
  }, [speechLocale, assessmentId])

  useEffect(() => {
    if (state?.result) {
      setBundle(state)
      setLoading(false)
      setFetchError(null)
      return
    }
    if (!assessmentId) {
      setBundle(latestAssessment || null)
      setLoading(false)
      return
    }
    if (!session?.access_token) return

    let active = true
    setLoading(true)
    setFetchError(null)
    fetchAssessmentById(assessmentId, session.access_token)
      .then((row) => {
        if (!active) return
        setBundle(historyRowToBundle(row))
      })
      .catch((err) => {
        if (!active) return
        setFetchError(err?.message || t('results.accessErrorTitle'))
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [assessmentId, state, latestAssessment, session?.access_token])

  const getDamageDisplay = (code, fallback) => {
    if (code) {
      const key = `mlCodes.damage.${code}`
      const translated = t(key)
      if (translated !== key) return translated
    }
    return fallback || '—'
  }

  const getGrowthDisplay = (code, fallback) => {
    if (code) {
      const key = `mlCodes.growthStage.${code}`
      const translated = t(key)
      if (translated !== key) return translated
    }
    return fallback || '—'
  }

  const getSeverityTierDisplay = (tier) => {
    if (!tier) return '—'
    const key = `mlCodes.severityTier.${tier}`
    const translated = t(key)
    return translated !== key ? translated : formatLabel(tier)
  }

  if (loading) {
    return (
      <DashboardLayout
        title={t('results.pageTitle')}
        subtitle={t('results.loadingSubtitle')}
      >
        <div className="flex items-center justify-center gap-3 rounded-2xl border border-[#e5e7eb] bg-white py-16 text-sm text-[#556254] dark:border-[#2a332a] dark:bg-[#181c18] dark:text-[#a8b5a6]">
          <Loader2 className="h-5 w-5 animate-spin text-[#2d5016] dark:text-[#86efac]" />
          <span>{t('results.loadingMsg')}</span>
        </div>
      </DashboardLayout>
    )
  }

  if (fetchError) {
    return (
      <DashboardLayout
        title={t('results.unavailableTitle')}
        subtitle={t('results.unavailableSub')}
      >
        <div className="space-y-4">
          <WarningBanner variant="error" title={t('results.accessErrorTitle')} items={[fetchError]} />
          <Link
            to="/assessment/history"
            className="inline-flex items-center gap-2 rounded-xl border border-[#e5e7eb] bg-white px-4 py-2 text-xs font-medium text-[#1f291e] hover:bg-[#f9fafb] dark:border-[#2a332a] dark:bg-[#181c18] dark:text-white"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            {t('results.backToHistory')}
          </Link>
        </div>
      </DashboardLayout>
    )
  }

  if (!bundle?.result) {
    return (
      <DashboardLayout
        title={t('results.pageTitle')}
        subtitle={t('results.emptySubtitle')}
      >
        <div className="rounded-2xl border border-[#e5e7eb] bg-white p-10 text-center shadow-xs dark:border-[#2a332a] dark:bg-[#181c18]">
          <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-[#f4e4bc] text-[#2d5016] dark:bg-[#166534] dark:text-white">
            <Camera className="h-6 w-6" />
          </div>
          <h2 className="font-heading mt-4 text-xl font-bold text-[#1f291e] dark:text-white">
            {t('results.emptyHeading')}
          </h2>
          <p className="mx-auto mt-1.5 max-w-md text-sm text-[#556254] dark:text-[#a8b5a6]">
            {t('results.emptyDesc')}
          </p>
          <div className="mt-6 flex flex-wrap justify-center gap-3">
            <Link
              to="/assessment/history"
              className="inline-flex items-center gap-2 rounded-xl border border-[#e5e7eb] bg-white px-5 py-2.5 text-sm font-medium text-[#1f291e] hover:bg-[#f9fafb] dark:border-[#2a332a] dark:bg-[#111311] dark:text-white"
            >
              {t('results.viewHistoryBtn')}
            </Link>
            <Link
              to="/assessment/new"
              className="inline-flex items-center gap-2 rounded-xl bg-[#2d5016] px-5 py-2.5 text-sm font-semibold text-white hover:bg-[#234010] dark:bg-[#166534]"
            >
              <Camera className="h-4 w-4" />
              {t('nav.startAssessment')}
            </Link>
          </div>
        </div>
      </DashboardLayout>
    )
  }

  const data = bundle.result
  const {
    image_id,
    assessment_id,
    created_at,
    crop_name,
    disease_assessment: modelA,
    damage_assessment: modelB,
    condition_assessment: modelC,
    model_confidences: confs,
    processing_status: proc,
  } = data

  const reportId = assessment_id || image_id
  const previewSrc = bundle.previewUrl || data.signed_image_url
  const approxDamagePct =
    modelB?.estimated_extent_pct != null
      ? Math.round(Number(modelB.estimated_extent_pct))
      : null

  const handleDownloadPdf = async () => {
    if (!reportId || !session?.access_token) return
    setPdfError(null)
    setPdfLoading(true)
    try {
      await downloadAssessmentPdf(reportId, session.access_token)
    } catch (err) {
      setPdfError(err?.message || t('results.pdfErrorTitle'))
    } finally {
      setPdfLoading(false)
    }
  }

  const buildSummarySpeechText = () => {
    const cropLabel = getLocalizedCropLabel(crop_name || modelA?.predicted_crop, t)
    const parts = [`${t('results.loadedTitle')}. ${t('results.cropInfoLabel')}: ${cropLabel}.`]
    if (modelA) {
      const confVal = confs?.disease_detection?.condition_confidence ?? modelA.confidence
      const confPct = confVal != null ? `${(confVal * 100).toFixed(0)}%` : ''
      parts.push(
        `${t('results.modelACard')}: ${formatLabel(modelA.predicted_condition)}. ${confPct}.`
      )
    }
    if (modelB) {
      const dmg = getDamageDisplay(modelB.predicted_class, modelB.damage_label)
      parts.push(
        `${t('results.modelBCard')}: ${dmg}. ${t('results.extentPrefix')} ${approxDamagePct ?? modelB.estimated_extent_pct}% ${t('results.damagedSuffix')}.`
      )
    }
    if (modelC) {
      const gs = getGrowthDisplay(modelC.growth_stage?.predicted_code, modelC.growth_stage?.label)
      const dr =
        modelC.drought?.probability != null
          ? `${(modelC.drought.probability * 100).toFixed(0)}%`
          : ''
      parts.push(
        `${t('results.modelCCard')}: ${gs}. ${t('results.droughtProbPrefix')} ${dr}.`
      )
    }
    parts.push(t('results.disclaimerBody'))
    return parts.join(' ')
  }

  const handleToggleListen = () => {
    setTtsNotice(null)
    if (!ttsSupported) {
      setTtsNotice(t('common.voiceUnavailable'))
      return
    }
    if (isSpeaking) {
      stopSpeaking()
      setIsSpeaking(false)
      return
    }

    const res = speakText(buildSummarySpeechText(), speechLocale, {
      onStart: () => setIsSpeaking(true),
      onEnd: () => setIsSpeaking(false),
      onError: (reason) => {
        setIsSpeaking(false)
        setTtsNotice(
          reason === 'missing-voice'
            ? t('common.voiceMissingPack')
            : t('common.voiceUnavailable')
        )
      },
    })
    if (!res.started && res.reason === 'unsupported') {
      setTtsNotice(t('common.voiceUnavailable'))
    }
  }

  const confAVal = confs?.disease_detection?.condition_confidence ?? modelA?.confidence

  return (
    <DashboardLayout
      title={t('results.loadedTitle')}
      subtitle={`${t('results.assessmentIdPrefix')} ${reportId}${created_at ? ` · ${new Date(created_at).toLocaleString(speechLocale)}` : ''}`}
      actions={
        <div className="flex flex-wrap items-center gap-2">
          <Link
            to="/assessment/history"
            className="inline-flex items-center gap-1.5 rounded-xl border border-[#e5e7eb] bg-white px-3.5 py-2 text-xs font-medium text-[#1f291e] hover:bg-[#f9fafb] dark:border-[#2a332a] dark:bg-[#111311] dark:text-white"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            {t('results.historyBtn')}
          </Link>
          <button
            type="button"
            onClick={handleToggleListen}
            disabled={!ttsSupported}
            aria-pressed={isSpeaking}
            title={!ttsSupported ? t('common.voiceUnavailable') : t('results.listenSummary')}
            className={`inline-flex items-center gap-1.5 rounded-xl border px-3.5 py-2 text-xs font-semibold transition disabled:cursor-not-allowed disabled:opacity-50 ${
              isSpeaking
                ? 'border-[#8b4513] bg-[#fdf6f3] text-[#8b4513] dark:border-[#fde68a] dark:bg-[#181c18] dark:text-[#fde68a]'
                : 'border-[#e5e7eb] bg-white text-[#1f291e] hover:border-[#2d5016] dark:border-[#2a332a] dark:bg-[#111311] dark:text-white'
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
                {t('results.listenSummary')}
              </>
            )}
          </button>
          {reportId && (
            <button
              type="button"
              onClick={handleDownloadPdf}
              disabled={pdfLoading}
              className="inline-flex items-center gap-1.5 rounded-xl border border-[#2d5016] bg-white px-4 py-2 text-xs font-semibold text-[#2d5016] transition hover:bg-[#f9fafb] disabled:opacity-60 dark:border-[#86efac] dark:bg-[#111311] dark:text-[#86efac]"
            >
              <Download className="h-3.5 w-3.5" />
              {pdfLoading ? t('results.generatingPdf') : t('results.downloadPdf')}
            </button>
          )}
          <Link
            to="/assessment/new"
            className="inline-flex items-center gap-1.5 rounded-xl bg-[#2d5016] px-4 py-2 text-xs font-semibold text-white transition hover:bg-[#234010] dark:bg-[#166534]"
          >
            <Camera className="h-3.5 w-3.5" />
            {t('nav.newAssessment')}
          </Link>
        </div>
      }
    >
      <div className="space-y-6">
        {ttsNotice && <WarningBanner variant="warning" items={[ttsNotice]} />}

        {pdfError && (
          <WarningBanner variant="error" title={t('results.pdfErrorTitle')} items={[pdfError]} />
        )}

        {/* Top Card: Photo + "Your Crop Summary" 3-Card Row */}
        <div className="rounded-2xl border border-[#e5e7eb] bg-white p-5 shadow-xs dark:border-[#2a332a] dark:bg-[#181c18] sm:p-6">
          <div className="grid gap-6 lg:grid-cols-12">
            {/* Uploaded Photograph */}
            <div className="lg:col-span-5">
              <div className="overflow-hidden rounded-2xl border border-[#e5e7eb] bg-[#f9fafb] dark:border-[#2a332a] dark:bg-[#111311]">
                {previewSrc ? (
                  <img
                    src={previewSrc}
                    alt={bundle.fileName || getLocalizedCropLabel(crop_name, t)}
                    className="h-64 w-full object-cover sm:h-72"
                  />
                ) : (
                  <div className="flex h-64 items-center justify-center text-xs text-[#556254] dark:text-[#a8b5a6] sm:h-72">
                    {t('results.previewUnavailable')}
                  </div>
                )}
              </div>
              <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2 text-xs text-[#556254] dark:text-[#a8b5a6]">
                <span>{bundle.fileName || t('results.storedPhotoFallback')}</span>
                {data.image_path && <span>{t('results.signedUrlNote')}</span>}
              </div>
            </div>

            {/* Crop Summary Header & 3 Clean Farmer-Friendly Cards */}
            <div className="flex flex-col justify-between space-y-5 lg:col-span-7">
              <div className="flex flex-wrap items-start justify-between gap-3 border-b border-[#e5e7eb] pb-4 dark:border-[#2a332a]">
                <div>
                  <p className="text-xs font-semibold uppercase tracking-wide text-[#556254] dark:text-[#a8b5a6]">
                    {t('results.summaryHeading')} · {t('results.cropInfoLabel')}
                  </p>
                  <h2 className="font-heading mt-0.5 text-2xl font-bold text-[#1f291e] dark:text-white">
                    {getLocalizedCropLabel(crop_name || modelA?.predicted_crop, t)}
                  </h2>
                  <p className="mt-1 text-xs text-[#556254] dark:text-[#a8b5a6]">
                    {t('results.assessedLabel')}{' '}
                    {created_at
                      ? new Date(created_at).toLocaleString(speechLocale)
                      : t('results.currentSession')}
                  </p>
                </div>
                <StatusPill status={proc?.overall_status} t={t} />
              </div>

              {/* Clean 3-Card "Your Crop Summary" without technical jargon or low certainty labels */}
              <div className="grid gap-3 sm:grid-cols-3">
                <div className="min-w-0 rounded-2xl border border-[#e5e7eb] bg-[#f9fafb] p-4 dark:border-[#2a332a] dark:bg-[#111311]">
                  <p className="text-[11px] font-semibold uppercase tracking-wider text-[#556254] dark:text-[#a8b5a6]">
                    {t('results.modelACard')}
                  </p>
                  <p className="mt-1.5 text-sm font-bold text-[#1f291e] dark:text-white">
                    {modelA ? formatLabel(modelA.predicted_condition) : t('common.unavailable')}
                  </p>
                  <p className="mt-1 text-xs text-[#556254] tabular-nums [overflow-wrap:anywhere] dark:text-[#a8b5a6]">
                    {confAVal != null ? `${(confAVal * 100).toFixed(0)}%` : '—'}
                  </p>
                </div>

                <div className="min-w-0 rounded-2xl border border-[#e5e7eb] bg-[#f9fafb] p-4 dark:border-[#2a332a] dark:bg-[#111311]">
                  <p className="text-[11px] font-semibold uppercase tracking-wider text-[#556254] dark:text-[#a8b5a6]">
                    {t('results.modelBCard')}
                  </p>
                  <p className="mt-1.5 text-sm font-bold text-[#1f291e] dark:text-white">
                    {modelB
                      ? getDamageDisplay(modelB.predicted_class, modelB.damage_label)
                      : t('common.unavailable')}
                  </p>
                  <p className="mt-1 text-xs text-[#556254] tabular-nums [overflow-wrap:anywhere] dark:text-[#a8b5a6]">
                    {modelB ? (
                      <>
                        {t('results.extentPrefix')}{' '}
                        <strong className="text-[#1f291e] dark:text-white">
                          {approxDamagePct}%
                        </strong>{' '}
                        {t('results.damagedSuffix')}
                      </>
                    ) : (
                      t('common.unavailable')
                    )}
                  </p>
                </div>

                <div className="min-w-0 rounded-2xl border border-[#e5e7eb] bg-[#f9fafb] p-4 dark:border-[#2a332a] dark:bg-[#111311]">
                  <p className="text-[11px] font-semibold uppercase tracking-wider text-[#556254] dark:text-[#a8b5a6]">
                    {t('results.modelCCard')}
                  </p>
                  <p className="mt-1.5 text-sm font-bold text-[#1f291e] dark:text-white">
                    {modelC
                      ? `${getGrowthDisplay(modelC.growth_stage?.predicted_code, modelC.growth_stage?.label)} ${t('results.stageSuffix')}`
                      : t('common.unavailable')}
                  </p>
                  <p className="mt-1 text-xs text-[#556254] tabular-nums [overflow-wrap:anywhere] dark:text-[#a8b5a6]">
                    {modelC?.drought?.probability != null ? (
                      <>
                        {t('results.droughtProbPrefix')}{' '}
                        <strong className="text-[#087ec3] dark:text-[#87ceeb]">
                          {(modelC.drought.probability * 100).toFixed(0)}%
                        </strong>
                      </>
                    ) : (
                      t('common.unavailable')
                    )}
                  </p>
                </div>
              </div>
            </div>
          </div>
        </div>

        {/* Leaf & Crop Health Check Detail Section */}
        <section className="rounded-2xl border border-[#e5e7eb] bg-white p-6 shadow-xs dark:border-[#2a332a] dark:bg-[#181c18]">
          <div className="flex flex-wrap items-center gap-2.5 border-b border-[#e5e7eb] pb-4 dark:border-[#2a332a]">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-[#f4e4bc] text-[#2d5016] dark:bg-[#166534]/40 dark:text-[#86efac]">
              <Microscope className="h-5 w-5" />
            </div>
            <div>
              <h3 className="font-heading text-lg font-bold text-[#1f291e] dark:text-white">
                {t('results.modelAHeading')}
              </h3>
              <p className="text-xs text-[#556254] dark:text-[#a8b5a6]">{t('results.modelASub')}</p>
            </div>
          </div>

          {modelA ? (
            <div className="mt-5 grid gap-6 md:grid-cols-2">
              <div className="space-y-4">
                <div className="rounded-2xl border border-[#e5e7eb] bg-[#f9fafb] p-4 dark:border-[#2a332a] dark:bg-[#111311]">
                  <div className="flex items-center justify-between gap-2">
                    <span
                      className={`rounded-full px-2.5 py-0.5 text-xs font-semibold ${
                        modelA.category === 'healthy'
                          ? 'bg-[#f4e4bc]/75 text-[#2d5016] dark:bg-[#166534] dark:text-white'
                          : 'bg-[#f4e4bc] text-[#8a6d3b] dark:bg-[#fde68a]/20 dark:text-[#fde68a]'
                      }`}
                    >
                      {formatLabel(modelA.category)}
                    </span>
                    <span className="text-xs text-[#556254] dark:text-[#a8b5a6]">
                      {t('results.conditioningCrop')} {getLocalizedCropLabel(modelA.conditioning_crop_used, t)}
                    </span>
                  </div>
                  <p className="font-heading mt-2.5 text-xl font-bold text-[#1f291e] dark:text-white">
                    {formatLabel(modelA.predicted_condition)}
                  </p>
                  {modelA.pathogen_or_agent && modelA.pathogen_or_agent !== 'None' && (
                    <p className="mt-1 text-xs text-[#556254] dark:text-[#a8b5a6]">
                      {t('results.suspectedAgent')} {modelA.pathogen_or_agent}
                    </p>
                  )}
                </div>

                <div className="space-y-3">
                  <ConfidenceBar
                    label={t('results.primaryCondConf')}
                    value={modelA.confidence}
                    tone="forest"
                  />
                  <ConfidenceBar
                    label={`${t('results.visionCropPred')} (${getLocalizedCropLabel(modelA.predicted_crop, t)})`}
                    value={modelA.predicted_crop_confidence}
                    tone="secondary"
                  />
                </div>

                {modelA.crop_disagreement && (
                  <WarningBanner
                    variant="warning"
                    title={t('results.cropDisagreementTitle')}
                    items={[
                      `${getLocalizedCropLabel(modelA.declared_crop, t)} vs ${getLocalizedCropLabel(modelA.predicted_crop, t)}`,
                    ]}
                  />
                )}
              </div>

              <div className="space-y-3">
                <p className="text-xs font-semibold uppercase tracking-wider text-[#556254] dark:text-[#a8b5a6]">
                  {t('results.top3Disease')}
                </p>
                <div className="space-y-3 rounded-2xl border border-[#e5e7eb] bg-[#f9fafb] p-4 dark:border-[#2a332a] dark:bg-[#111311]">
                  {(modelA.top_3_predictions || []).map((cand) => (
                    <ConfidenceBar
                      key={cand.condition}
                      label={formatLabel(cand.condition)}
                      value={cand.confidence}
                      sublabel={formatLabel(cand.category)}
                      tone="forest"
                    />
                  ))}
                </div>
              </div>
            </div>
          ) : (
            <p className="mt-4 text-sm text-[#8b4513] dark:text-[#fca5a5]">
              {t('results.modelAUnavailable')}
            </p>
          )}
        </section>

        {/* Crop Damage Check Detail Section */}
        <section className="rounded-2xl border border-[#e5e7eb] bg-white p-6 shadow-xs dark:border-[#2a332a] dark:bg-[#181c18]">
          <div className="flex flex-wrap items-center gap-2.5 border-b border-[#e5e7eb] pb-4 dark:border-[#2a332a]">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-[#f4e4bc] text-[#8a6d3b] dark:bg-[#fde68a]/20 dark:text-[#fde68a]">
              <ShieldAlert className="h-5 w-5" />
            </div>
            <div>
              <h3 className="font-heading text-lg font-bold text-[#1f291e] dark:text-white">
                {t('results.modelBHeading')}
              </h3>
              <p className="text-xs text-[#556254] dark:text-[#a8b5a6]">{t('results.modelBSub')}</p>
            </div>
          </div>

          {modelB ? (
            <div className="mt-5 grid gap-6 md:grid-cols-2">
              <div className="space-y-4">
                <div className="grid grid-cols-2 gap-3">
                  <div className="rounded-2xl border border-[#e5e7eb] bg-[#f9fafb] p-4 dark:border-[#2a332a] dark:bg-[#111311]">
                    <p className="text-xs text-[#556254] dark:text-[#a8b5a6]">
                      {t('results.predictedCategory')}
                    </p>
                    <p className="font-heading mt-1 text-lg font-bold text-[#1f291e] dark:text-white">
                      {getDamageDisplay(modelB.predicted_class, modelB.damage_label)}
                    </p>
                  </div>
                  <div className="rounded-2xl border border-[#e5e7eb] bg-[#f9fafb] p-4 dark:border-[#2a332a] dark:bg-[#111311]">
                    <p className="text-xs text-[#556254] dark:text-[#a8b5a6]">
                      {t('results.estimatedExtent')}
                    </p>
                    <p className="font-heading mt-1 text-2xl font-bold text-[#1f291e] tabular-nums dark:text-white">
                      ~{approxDamagePct}%
                    </p>
                    <p className="mt-0.5 text-xs text-[#556254] dark:text-[#a8b5a6]">
                      {getSeverityTierDisplay(modelB.extent_severity_tier)}
                    </p>
                  </div>
                </div>

                <ConfidenceBar
                  label={t('results.damageConfLabel')}
                  value={modelB.confidence}
                  tone="forest"
                />
                <ConfidenceBar
                  label={t('results.affectedAreaLabel')}
                  value={(Number(modelB.estimated_extent_pct) || 0) / 100}
                  sublabel={getSeverityTierDisplay(modelB.extent_severity_tier)}
                  tone={modelB.estimated_extent_pct >= 50 ? 'terracotta' : 'secondary'}
                />
              </div>

              <div className="space-y-3">
                <p className="text-xs font-semibold uppercase tracking-wider text-[#556254] dark:text-[#a8b5a6]">
                  {t('results.top3Damage')}
                </p>
                <div className="space-y-3 rounded-2xl border border-[#e5e7eb] bg-[#f9fafb] p-4 dark:border-[#2a332a] dark:bg-[#111311]">
                  {(modelB.top_3_predictions || []).map((cand) => (
                    <ConfidenceBar
                      key={cand.code}
                      label={getDamageDisplay(cand.code, cand.label)}
                      value={cand.confidence}
                      tone="secondary"
                    />
                  ))}
                </div>
              </div>
            </div>
          ) : (
            <p className="mt-4 text-sm text-[#8b4513] dark:text-[#fca5a5]">
              {t('results.modelBUnavailable')}
            </p>
          )}
        </section>

        {/* Growth Stage & Drought Check Detail Section */}
        <section className="rounded-2xl border border-[#e5e7eb] bg-white p-6 shadow-xs dark:border-[#2a332a] dark:bg-[#181c18]">
          <div className="flex flex-wrap items-center gap-2.5 border-b border-[#e5e7eb] pb-4 dark:border-[#2a332a]">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-[#87ceeb]/35 text-[#087ec3] dark:bg-[#087ec3]/25 dark:text-[#87ceeb]">
              <CloudRain className="h-5 w-5" />
            </div>
            <div>
              <h3 className="font-heading text-lg font-bold text-[#1f291e] dark:text-white">
                {t('results.modelCHeading')}
              </h3>
              <p className="text-xs text-[#556254] dark:text-[#a8b5a6]">{t('results.modelCSub')}</p>
            </div>
          </div>

          {modelC ? (
            <div className="mt-5 grid gap-6 md:grid-cols-2">
              <div className="grid grid-cols-2 gap-3 self-start">
                <div className="rounded-2xl border border-[#e5e7eb] bg-[#f9fafb] p-4 dark:border-[#2a332a] dark:bg-[#111311]">
                  <p className="flex items-center gap-1 text-xs text-[#556254] dark:text-[#a8b5a6]">
                    <Sprout className="h-3.5 w-3.5 text-[#2d5016] dark:text-[#86efac]" />
                    {t('results.growthStageLabel')}
                  </p>
                  <p className="font-heading mt-1 text-lg font-bold text-[#1f291e] dark:text-white">
                    {getGrowthDisplay(modelC.growth_stage?.predicted_code, modelC.growth_stage?.label)}
                  </p>
                </div>

                <div className="rounded-2xl border border-[#e5e7eb] bg-[#f9fafb] p-4 dark:border-[#2a332a] dark:bg-[#111311]">
                  <p className="flex items-center gap-1 text-xs text-[#556254] dark:text-[#a8b5a6]">
                    <CloudRain className="h-3.5 w-3.5 text-[#087ec3] dark:text-[#87ceeb]" />
                    {t('results.droughtSignalLabel')}
                  </p>
                  <p className="font-heading mt-1 text-lg font-bold text-[#1f291e] tabular-nums dark:text-white">
                    {modelC.drought?.probability != null
                      ? `${(modelC.drought.probability * 100).toFixed(0)}%`
                      : '—'}
                  </p>
                  <p className="mt-0.5 text-xs text-[#556254] dark:text-[#a8b5a6]">
                    {modelC.drought?.severity_applicable &&
                    modelC.drought?.estimated_drought_extent_pct != null
                      ? `${t('results.severityPrefix')} ~${Math.round(modelC.drought.estimated_drought_extent_pct)}%`
                      : modelC.drought?.predicted_drought
                        ? t('results.droughtIndicated')
                        : t('results.belowThreshold')}
                  </p>
                </div>
              </div>

              <div className="space-y-3">
                <p className="text-xs font-semibold uppercase tracking-wider text-[#556254] dark:text-[#a8b5a6]">
                  {t('results.disturbancesTitle')}
                </p>
                <div className="space-y-3 rounded-2xl border border-[#e5e7eb] bg-[#f9fafb] p-4 dark:border-[#2a332a] dark:bg-[#111311]">
                  {(modelC.disturbances?.details || []).map((d) => (
                    <ConfidenceBar
                      key={d.target}
                      label={d.label}
                      value={d.confidence}
                      sublabel={d.predicted ? t('common.active') : t('common.low')}
                      tone={d.predicted && d.target !== 'is_good_condition' ? 'terracotta' : 'forest'}
                    />
                  ))}
                </div>
              </div>
            </div>
          ) : (
            <p className="mt-4 text-sm text-[#8b4513] dark:text-[#fca5a5]">
              {t('results.modelCUnavailable')}
            </p>
          )}
        </section>

        {/* AI Crop Doctor & Personalized 7-Day Action Plan */}
        {reportId && <CropDoctorSection assessmentId={reportId} resultData={data} />}

        <div className="flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-[#e5e7eb] bg-white px-5 py-3.5 text-xs text-[#556254] dark:border-[#2a332a] dark:bg-[#181c18] dark:text-[#a8b5a6]">
          <div className="flex items-center gap-2">
            <ShieldCheck className="h-4 w-4 shrink-0 text-[#2d5016] dark:text-[#86efac]" />
            <span>{t('results.disclaimerBody')}</span>
          </div>
          <Link
            to="/policy-assistant"
            className="font-semibold text-[#2d5016] hover:underline dark:text-[#86efac]"
          >
            {t('results.askPolicyNext')}
          </Link>
        </div>
      </div>
    </DashboardLayout>
  )
}
