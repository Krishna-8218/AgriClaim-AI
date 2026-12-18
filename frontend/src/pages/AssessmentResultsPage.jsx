import { useEffect, useState } from 'react'
import { Link, useLocation, useParams } from 'react-router-dom'
import {
  AlertCircle,
  ArrowLeft,
  Camera,
  CheckCircle2,
  Clock,
  CloudRain,
  Download,
  Loader2,
  Microscope,
  ShieldAlert,
  ShieldCheck,
  Sprout,
} from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import {
  downloadAssessmentPdf,
  fetchAssessmentById,
  historyRowToBundle,
} from '../services/assessmentApi'
import DashboardLayout from '../components/DashboardLayout'
import ConfidenceBar from '../components/ConfidenceBar'
import WarningBanner from '../components/WarningBanner'

function formatLabel(str) {
  if (!str) return '—'
  return String(str)
    .replaceAll('__', ' — ')
    .replaceAll('_', ' ')
    .replace(/\b\w/g, (m) => m.toUpperCase())
}

function StatusPill({ status }) {
  if (status === 'success') {
    return (
      <span className="inline-flex items-center gap-1 rounded-full border border-[#A9B69A] bg-[#FAF8F1] px-3 py-1 text-xs font-medium text-[#344536]">
        <CheckCircle2 className="h-3.5 w-3.5 text-[#75896B]" />
        Complete
      </span>
    )
  }
  if (status === 'partial_success') {
    return (
      <span className="inline-flex items-center gap-1 rounded-full border border-[#B9785E]/50 bg-[#FDF9F5] px-3 py-1 text-xs font-medium text-[#B9785E]">
        <AlertCircle className="h-3.5 w-3.5" />
        Partial Success
      </span>
    )
  }
  return (
    <span className="inline-flex items-center gap-1 rounded-full border border-[#B9785E] bg-[#FDF6F3] px-3 py-1 text-xs font-medium text-[#B9785E]">
      <AlertCircle className="h-3.5 w-3.5" />
      Failed
    </span>
  )
}

export default function AssessmentResultsPage({ latestAssessment }) {
  const { assessmentId } = useParams()
  const { state } = useLocation()
  const { session } = useAuth()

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
        setFetchError(err?.message || 'Unable to load assessment report.')
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [assessmentId, state, latestAssessment, session?.access_token])

  if (loading) {
    return (
      <DashboardLayout
        title="Assessment Report"
        subtitle="Loading saved predictions from Supabase..."
      >
        <div className="flex items-center justify-center gap-3 rounded-2xl border border-[#E7E4D9] bg-white py-16 text-sm text-[#65705F]">
          <Loader2 className="h-5 w-5 animate-spin text-[#75896B]" />
          <span>Loading stored assessment report...</span>
        </div>
      </DashboardLayout>
    )
  }

  if (fetchError) {
    return (
      <DashboardLayout
        title="Assessment Report Unavailable"
        subtitle="Could not retrieve this stored report"
      >
        <div className="space-y-4">
          <WarningBanner variant="error" title="Report Access Error" items={[fetchError]} />
          <Link
            to="/assessment/history"
            className="inline-flex items-center gap-2 rounded-xl border border-[#E7E4D9] bg-white px-4 py-2 text-xs font-medium text-[#344536] hover:bg-[#E9E8DC]/50"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            Back to Assessment History
          </Link>
        </div>
      </DashboardLayout>
    )
  }

  if (!bundle?.result) {
    return (
      <DashboardLayout
        title="Assessment Report"
        subtitle="Inspect AI predictions returned by Models A, B, and C"
      >
        <div className="rounded-2xl border border-[#E7E4D9] bg-white p-10 text-center shadow-[0_1px_3px_rgba(52,69,54,0.03)]">
          <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-[#E9E8DC] text-[#75896B]">
            <Camera className="h-6 w-6" />
          </div>
          <h2 className="font-heading mt-4 text-xl font-semibold text-[#344536]">
            No Crop Assessment Selected
          </h2>
          <p className="mx-auto mt-1.5 max-w-md text-sm text-[#65705F]">
            Select an assessment from your history or upload a new photograph to inspect stored predictions and download a PDF report.
          </p>
          <div className="mt-6 flex flex-wrap justify-center gap-3">
            <Link
              to="/assessment/history"
              className="inline-flex items-center gap-2 rounded-xl border border-[#E7E4D9] bg-white px-5 py-2.5 text-sm font-medium text-[#344536] hover:bg-[#E9E8DC]/50"
            >
              View Assessment History
            </Link>
            <Link
              to="/assessment/new"
              className="inline-flex items-center gap-2 rounded-xl bg-[#75896B] px-5 py-2.5 text-sm font-medium text-white hover:bg-[#66785D]"
            >
              <Camera className="h-4 w-4" />
              Start New Assessment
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
    warnings = [],
    processing_status: proc,
  } = data

  const reportId = assessment_id || image_id
  const modelStatuses = proc?.models || {}
  const previewSrc = bundle.previewUrl || data.signed_image_url

  const handleDownloadPdf = async () => {
    if (!reportId || !session?.access_token) return
    setPdfError(null)
    setPdfLoading(true)
    try {
      await downloadAssessmentPdf(reportId, session.access_token)
    } catch (err) {
      setPdfError(err?.message || 'Failed to generate PDF report.')
    } finally {
      setPdfLoading(false)
    }
  }

  return (
    <DashboardLayout
      title="Preliminary Crop Assessment Report"
      subtitle={`Assessment ID: ${reportId}${created_at ? ` · ${new Date(created_at).toLocaleString()}` : ''}`}
      actions={
        <div className="flex flex-wrap items-center gap-2">
          <Link
            to="/assessment/history"
            className="inline-flex items-center gap-1.5 rounded-xl border border-[#E7E4D9] bg-white px-3.5 py-2 text-xs font-medium text-[#344536] hover:bg-[#E9E8DC]/50"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            History
          </Link>
          {reportId && (
            <button
              type="button"
              onClick={handleDownloadPdf}
              disabled={pdfLoading}
              className="inline-flex items-center gap-1.5 rounded-xl border border-[#E7E4D9] bg-white px-4 py-2 text-xs font-semibold text-[#344536] transition hover:border-[#87977A] hover:bg-[#E9E8DC]/40 disabled:opacity-60"
            >
              <Download className="h-3.5 w-3.5 text-[#75896B]" />
              {pdfLoading ? 'Generating PDF...' : 'Download PDF Report'}
            </button>
          )}
          <Link
            to="/assessment/new"
            className="inline-flex items-center gap-1.5 rounded-xl bg-[#75896B] px-4 py-2 text-xs font-medium text-white transition hover:bg-[#66785D]"
          >
            <Camera className="h-3.5 w-3.5" />
            New Assessment
          </Link>
        </div>
      }
    >
      <div className="space-y-6">
        {/* Mandatory Disclaimer */}
        <WarningBanner
          variant="info"
          title="Preliminary Crop-Condition Information — Not a Verified Diagnosis"
          items={[
            'This report contains preliminary AI-generated crop-condition assessments based on uploaded photographs. It is not a verified agricultural diagnosis, physical farm inspection, insurance eligibility determination, or guarantee of crop loss or compensation. Consult a qualified agricultural expert for further evaluation.',
          ]}
        />

        {pdfError && (
          <WarningBanner variant="error" title="PDF Export Error" items={[pdfError]} />
        )}

        {/* Top Row: Photo Card + Crop Metadata & Overall Summary */}
        <div className="rounded-3xl border border-[#E7E4D9] bg-white p-5 shadow-[0_2px_10px_rgba(52,69,54,0.04)] sm:p-6">
          <div className="grid gap-6 lg:grid-cols-12">
            {/* Uploaded Photograph */}
            <div className="lg:col-span-5">
              <div className="overflow-hidden rounded-2xl border border-[#E7E4D9] bg-[#FAF8F1]">
                {previewSrc ? (
                  <img
                    src={previewSrc}
                    alt={bundle.fileName || 'Assessed crop'}
                    className="h-64 w-full object-cover sm:h-72"
                  />
                ) : (
                  <div className="flex h-64 items-center justify-center text-xs text-[#65705F] sm:h-72">
                    Private image preview unavailable
                  </div>
                )}
              </div>
              <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2 text-xs text-[#65705F]">
                <span>{bundle.fileName || 'Stored field photograph'}</span>
                {data.image_path && <span>Stored privately via Signed URL</span>}
              </div>
            </div>

            {/* Crop Info & Compact 3-Model Summary Strip */}
            <div className="flex flex-col justify-between space-y-5 lg:col-span-7">
              <div className="flex flex-wrap items-start justify-between gap-3 border-b border-[#E7E4D9] pb-4">
                <div>
                  <p className="text-xs font-medium text-[#65705F]">Crop Information</p>
                  <h2 className="font-heading mt-0.5 text-2xl font-semibold text-[#344536]">
                    {formatLabel(crop_name || modelA?.predicted_crop)}
                  </h2>
                  <p className="mt-1 text-xs text-[#65705F]">
                    Assessed:{' '}
                    {created_at ? new Date(created_at).toLocaleString() : 'Current session'}
                    {proc?.total_latency_ms != null
                      ? ` · Processing time: ${(proc.total_latency_ms / 1000).toFixed(2)}s (${proc.total_latency_ms.toFixed(0)} ms)`
                      : ''}
                  </p>
                </div>
                <StatusPill status={proc?.overall_status} />
              </div>

              {/* Three High-Level Highlights */}
              <div className="grid gap-3 sm:grid-cols-3">
                <div className="min-w-0 rounded-2xl border border-[#E7E4D9] bg-[#FAF8F1] p-4">
                  <p className="text-[11px] font-semibold uppercase tracking-wider text-[#65705F]">
                    Model A · Disease &amp; Pest
                  </p>
                  <p className="mt-1.5 text-sm font-semibold text-[#344536]">
                    {modelA ? formatLabel(modelA.predicted_condition) : 'Unavailable'}
                  </p>
                  <p className="mt-1 text-xs text-[#65705F] tabular-nums [overflow-wrap:anywhere]">
                    {confs?.disease_detection?.condition_confidence != null
                      ? `Confidence: ${(confs.disease_detection.condition_confidence * 100).toFixed(1)}%`
                      : modelStatuses.disease_detection?.error || '—'}
                  </p>
                </div>

                <div className="min-w-0 rounded-2xl border border-[#E7E4D9] bg-[#FAF8F1] p-4">
                  <p className="text-[11px] font-semibold uppercase tracking-wider text-[#65705F]">
                    Model B · Damage
                  </p>
                  <p className="mt-1.5 text-sm font-semibold text-[#344536]">
                    {modelB ? modelB.damage_label : 'Unavailable'}
                  </p>
                  <p className="mt-1 text-xs text-[#65705F] tabular-nums [overflow-wrap:anywhere]">
                    {modelB
                      ? `Extent: ${modelB.estimated_extent_pct}% (${modelB.rounded_decile_extent_pct}% decile)`
                      : modelStatuses.crop_damage?.error || '—'}
                  </p>
                </div>

                <div className="min-w-0 rounded-2xl border border-[#E7E4D9] bg-[#FAF8F1] p-4">
                  <p className="text-[11px] font-semibold uppercase tracking-wider text-[#65705F]">
                    Model C · Condition
                  </p>
                  <p className="mt-1.5 text-sm font-semibold text-[#344536]">
                    {modelC ? `${modelC.growth_stage?.label} Stage` : 'Unavailable'}
                  </p>
                  <p className="mt-1 text-xs text-[#65705F] tabular-nums [overflow-wrap:anywhere]">
                    {modelC?.drought?.probability != null
                      ? `Drought Prob: ${(modelC.drought.probability * 100).toFixed(1)}%`
                      : modelStatuses.crop_condition?.error || '—'}
                  </p>
                </div>
              </div>

              {warnings.length > 0 && (
                <WarningBanner
                  variant={proc?.overall_status === 'success' ? 'warning' : 'error'}
                  title={`Important Warnings & Notices (${warnings.length})`}
                  items={warnings}
                />
              )}
            </div>
          </div>
        </div>

        {/* Distinct Model A Section */}
        <section className="rounded-2xl border border-[#E7E4D9] bg-white p-6 shadow-[0_1px_3px_rgba(52,69,54,0.03)]">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#E7E4D9] pb-4">
            <div className="flex items-center gap-2.5">
              <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-[#E9E8DC] text-[#75896B]">
                <Microscope className="h-5 w-5" />
              </div>
              <div>
                <h3 className="font-heading text-lg font-semibold text-[#344536]">
                  Model A — Disease and Pest Classification
                </h3>
                <p className="text-xs text-[#65705F]">
                  Leaf pathology &amp; insect-pest identification across 15 crop classes
                </p>
              </div>
            </div>
            {modelStatuses.disease_detection?.latency_ms != null && (
              <span className="inline-flex items-center gap-1 rounded-full bg-[#FAF8F1] px-3 py-1 text-xs text-[#65705F] border border-[#E7E4D9]">
                <Clock className="h-3 w-3" />
                {modelStatuses.disease_detection.latency_ms.toFixed(0)} ms
              </span>
            )}
          </div>

          {modelA ? (
            <div className="mt-5 grid gap-6 md:grid-cols-2">
              <div className="space-y-4">
                <div className="rounded-2xl border border-[#E7E4D9] bg-[#FAF8F1] p-4">
                  <div className="flex items-center justify-between gap-2">
                    <span
                      className={`rounded-full px-2.5 py-0.5 text-xs font-semibold ${
                        modelA.category === 'healthy'
                          ? 'bg-[#E9E8DC] text-[#344536]'
                          : 'bg-[#FDF6F3] text-[#B9785E] border border-[#B9785E]/40'
                      }`}
                    >
                      {formatLabel(modelA.category)}
                    </span>
                    <span className="text-xs text-[#65705F]">
                      Conditioning crop: {formatLabel(modelA.conditioning_crop_used)}
                    </span>
                  </div>
                  <p className="font-heading mt-2.5 text-xl font-semibold text-[#344536]">
                    {formatLabel(modelA.predicted_condition)}
                  </p>
                  {modelA.pathogen_or_agent && modelA.pathogen_or_agent !== 'None' && (
                    <p className="mt-1 text-xs text-[#65705F]">
                      Suspected agent: {modelA.pathogen_or_agent}
                    </p>
                  )}
                </div>

                <div className="space-y-3">
                  <ConfidenceBar
                    label="Primary Condition Confidence"
                    value={modelA.confidence}
                    tone={modelA.confidence < 0.55 ? 'terracotta' : 'sage'}
                  />
                  <ConfidenceBar
                    label={`Vision Crop Prediction (${formatLabel(modelA.predicted_crop)})`}
                    value={modelA.predicted_crop_confidence}
                    tone="secondary"
                  />
                </div>

                {modelA.crop_disagreement && (
                  <WarningBanner
                    variant="warning"
                    title="Crop Disagreement Detected"
                    items={[
                      `Declared crop "${modelA.declared_crop}" differs from vision prediction "${modelA.predicted_crop}".`,
                    ]}
                  />
                )}
              </div>

              <div className="space-y-3">
                <p className="text-xs font-semibold uppercase tracking-wider text-[#65705F]">
                  Top-3 Disease &amp; Pest Candidates
                </p>
                <div className="space-y-3 rounded-2xl border border-[#E7E4D9] bg-[#FAF8F1] p-4">
                  {(modelA.top_3_predictions || []).map((cand) => (
                    <ConfidenceBar
                      key={cand.condition}
                      label={formatLabel(cand.condition)}
                      value={cand.confidence}
                      sublabel={formatLabel(cand.category)}
                      tone="sage"
                    />
                  ))}
                </div>
                {modelA.note && (
                  <p className="text-xs text-[#65705F]">{modelA.note}</p>
                )}
              </div>
            </div>
          ) : (
            <p className="mt-4 text-sm text-[#B9785E]">
              Model A results unavailable: {modelStatuses.disease_detection?.error || 'Not recorded'}
            </p>
          )}
        </section>

        {/* Distinct Model B Section */}
        <section className="rounded-2xl border border-[#E7E4D9] bg-white p-6 shadow-[0_1px_3px_rgba(52,69,54,0.03)]">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#E7E4D9] pb-4">
            <div className="flex items-center gap-2.5">
              <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-[#E9E8DC] text-[#75896B]">
                <ShieldAlert className="h-5 w-5" />
              </div>
              <div>
                <h3 className="font-heading text-lg font-semibold text-[#344536]">
                  Model B — Damage Category and Estimated Extent
                </h3>
                <p className="text-xs text-[#65705F]">
                  Physical plot damage classification &amp; ordinal severity estimation
                </p>
              </div>
            </div>
            {modelStatuses.crop_damage?.latency_ms != null && (
              <span className="inline-flex items-center gap-1 rounded-full bg-[#FAF8F1] px-3 py-1 text-xs text-[#65705F] border border-[#E7E4D9]">
                <Clock className="h-3 w-3" />
                {modelStatuses.crop_damage.latency_ms.toFixed(0)} ms
              </span>
            )}
          </div>

          {modelB ? (
            <div className="mt-5 grid gap-6 md:grid-cols-2">
              <div className="space-y-4">
                <div className="grid grid-cols-2 gap-3">
                  <div className="rounded-2xl border border-[#E7E4D9] bg-[#FAF8F1] p-4">
                    <p className="text-xs text-[#65705F]">Predicted Category</p>
                    <p className="font-heading mt-1 text-lg font-semibold text-[#344536]">
                      {modelB.damage_label}
                    </p>
                    <p className="mt-0.5 text-xs text-[#65705F]">Code: {modelB.predicted_class}</p>
                  </div>
                  <div className="rounded-2xl border border-[#E7E4D9] bg-[#FAF8F1] p-4">
                    <p className="text-xs text-[#65705F]">Estimated Extent</p>
                    <p className="font-heading mt-1 text-2xl font-semibold text-[#344536] tabular-nums">
                      {modelB.estimated_extent_pct}%
                    </p>
                    <p className="mt-0.5 text-xs text-[#65705F]">
                      {modelB.rounded_decile_extent_pct}% decile · {formatLabel(modelB.extent_severity_tier)}
                    </p>
                  </div>
                </div>

                <ConfidenceBar
                  label="Damage Category Confidence"
                  value={modelB.confidence}
                  tone={modelB.confidence < 0.55 ? 'terracotta' : 'sage'}
                />
                <ConfidenceBar
                  label="Estimated Affected Area"
                  value={(Number(modelB.estimated_extent_pct) || 0) / 100}
                  sublabel={`${modelB.rounded_decile_extent_pct}% decile`}
                  tone={modelB.estimated_extent_pct >= 50 ? 'terracotta' : 'secondary'}
                />
              </div>

              <div className="space-y-3">
                <p className="text-xs font-semibold uppercase tracking-wider text-[#65705F]">
                  Top-3 Damage Categories
                </p>
                <div className="space-y-3 rounded-2xl border border-[#E7E4D9] bg-[#FAF8F1] p-4">
                  {(modelB.top_3_predictions || []).map((cand) => (
                    <ConfidenceBar
                      key={cand.code}
                      label={`${cand.label} (${cand.code})`}
                      value={cand.confidence}
                      tone="secondary"
                    />
                  ))}
                </div>
                {modelB.unsupported_classes_notice && (
                  <p className="rounded-xl border border-[#B9785E]/30 bg-[#FDF9F5] p-3 text-xs leading-relaxed text-[#65705F]">
                    <strong className="font-semibold text-[#344536]">Domain Limitation:</strong>{' '}
                    {modelB.unsupported_classes_notice}
                  </p>
                )}
              </div>
            </div>
          ) : (
            <p className="mt-4 text-sm text-[#B9785E]">
              Model B results unavailable: {modelStatuses.crop_damage?.error || 'Not recorded'}
            </p>
          )}
        </section>

        {/* Distinct Model C Section */}
        <section className="rounded-2xl border border-[#E7E4D9] bg-white p-6 shadow-[0_1px_3px_rgba(52,69,54,0.03)]">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#E7E4D9] pb-4">
            <div className="flex items-center gap-2.5">
              <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-[#E9E8DC] text-[#75896B]">
                <CloudRain className="h-5 w-5" />
              </div>
              <div>
                <h3 className="font-heading text-lg font-semibold text-[#344536]">
                  Model C — Growth Stage, Drought and Disturbance Assessment
                </h3>
                <p className="text-xs text-[#65705F]">
                  Crop phenology stage, binary drought probability, and 4 field disturbance signals
                </p>
              </div>
            </div>
            {modelStatuses.crop_condition?.latency_ms != null && (
              <span className="inline-flex items-center gap-1 rounded-full bg-[#FAF8F1] px-3 py-1 text-xs text-[#65705F] border border-[#E7E4D9]">
                <Clock className="h-3 w-3" />
                {modelStatuses.crop_condition.latency_ms.toFixed(0)} ms
              </span>
            )}
          </div>

          {modelC ? (
            <div className="mt-5 grid gap-6 md:grid-cols-2">
              <div className="space-y-4">
                <div className="grid grid-cols-2 gap-3">
                  <div className="rounded-2xl border border-[#E7E4D9] bg-[#FAF8F1] p-4">
                    <p className="flex items-center gap-1 text-xs text-[#65705F]">
                      <Sprout className="h-3.5 w-3.5 text-[#75896B]" />
                      Growth Stage
                    </p>
                    <p className="font-heading mt-1 text-lg font-semibold text-[#344536]">
                      {modelC.growth_stage?.label} ({modelC.growth_stage?.predicted_code})
                    </p>
                    <p className="mt-0.5 text-xs text-[#65705F] tabular-nums">
                      Confidence:{' '}
                      {modelC.growth_stage?.confidence != null
                        ? `${(modelC.growth_stage.confidence * 100).toFixed(1)}%`
                        : '—'}
                    </p>
                  </div>

                  <div className="rounded-2xl border border-[#E7E4D9] bg-[#FAF8F1] p-4">
                    <p className="flex items-center gap-1 text-xs text-[#65705F]">
                      <CloudRain className="h-3.5 w-3.5 text-[#B9785E]" />
                      Drought Signal
                    </p>
                    <p className="font-heading mt-1 text-lg font-semibold text-[#344536] tabular-nums">
                      {modelC.drought?.probability != null
                        ? `${(modelC.drought.probability * 100).toFixed(1)}%`
                        : '—'}
                    </p>
                    <p className="mt-0.5 text-xs text-[#65705F]">
                      {modelC.drought?.severity_applicable &&
                      modelC.drought?.estimated_drought_extent_pct != null
                        ? `Severity: ${modelC.drought.estimated_drought_extent_pct}%`
                        : modelC.drought?.predicted_drought
                          ? 'Drought indicated'
                          : 'Below 50% threshold'}
                    </p>
                  </div>
                </div>

                {modelC.unsupported_domain_notice && (
                  <p className="rounded-xl border border-[#B9785E]/30 bg-[#FDF9F5] p-3 text-xs leading-relaxed text-[#65705F]">
                    <strong className="font-semibold text-[#344536]">Domain Limitation:</strong>{' '}
                    {modelC.unsupported_domain_notice}
                  </p>
                )}
              </div>

              <div className="space-y-3">
                <p className="text-xs font-semibold uppercase tracking-wider text-[#65705F]">
                  Crop Disturbance Signals
                </p>
                <div className="space-y-3 rounded-2xl border border-[#E7E4D9] bg-[#FAF8F1] p-4">
                  {(modelC.disturbances?.details || []).map((d) => (
                    <ConfidenceBar
                      key={d.target}
                      label={d.label}
                      value={d.confidence}
                      sublabel={d.predicted ? 'Active' : 'Low'}
                      tone={d.predicted && d.target !== 'is_good_condition' ? 'terracotta' : 'sage'}
                    />
                  ))}
                </div>
              </div>
            </div>
          ) : (
            <p className="mt-4 text-sm text-[#B9785E]">
              Model C results unavailable: {modelStatuses.crop_condition?.error || 'Not recorded'}
            </p>
          )}
        </section>

        <div className="flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-[#E7E4D9] bg-white px-5 py-3.5 text-xs text-[#65705F]">
          <div className="flex items-center gap-2">
            <ShieldCheck className="h-4 w-4 text-[#75896B]" />
            <span>AgriClaim AI · Stored Predictions (Models not re-run on view)</span>
          </div>
          <Link to="/policy-assistant" className="font-semibold text-[#75896B] hover:text-[#344536]">
            Ask Policy Assistant about next steps →
          </Link>
        </div>
      </div>
    </DashboardLayout>
  )
}
