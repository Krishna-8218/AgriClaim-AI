import { useEffect, useRef, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import {
  ArrowRight,
  FileImage,
  Loader2,
  Trash2,
  UploadCloud,
} from 'lucide-react'
import DashboardLayout from '../components/DashboardLayout'
import WarningBanner from '../components/WarningBanner'
import {
  MAX_UPLOAD_BYTES,
  SUPPORTED_CROPS,
  SUPPORTED_EXTENSIONS,
  SUPPORTED_MIME_TYPES,
  getLocalizedCropLabel,
} from '../constants/crops'
import { useAuth } from '../context/AuthContext'
import { useLanguage } from '../context/LanguageContext'
import {
  API_BASE_URL,
  fetchAssessmentHistory,
  submitPersistedAssessment,
} from '../services/assessmentApi'

function formatBytes(bytes) {
  if (!bytes) return '0 B'
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`
}

export default function NewAssessmentPage({ onAssessmentComplete }) {
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const { session } = useAuth()
  const { t, speechLocale } = useLanguage()
  const fileInputRef = useRef(null)

  const initialFollowUpId = searchParams.get('followUpOf') || ''
  const initialCropParam = searchParams.get('crop') || ''
  const isPresetSupportedCrop = SUPPORTED_CROPS.some(
    (c) => c.value === initialCropParam.toLowerCase()
  )

  const [file, setFile] = useState(null)
  const [previewUrl, setPreviewUrl] = useState(null)
  const [imgDims, setImgDims] = useState(null)
  const [dragActive, setDragActive] = useState(false)
  const [selectedCrop, setSelectedCrop] = useState(
    isPresetSupportedCrop ? initialCropParam.toLowerCase() : ''
  )
  const [customCrop, setCustomCrop] = useState('')
  const [farmerLocation, setFarmerLocation] = useState('')
  const [farmerSymptoms, setFarmerSymptoms] = useState('')
  const [previousAssessmentId, setPreviousAssessmentId] = useState(initialFollowUpId)
  const [historyRows, setHistoryRows] = useState([])
  const [validationError, setValidationError] = useState(null)
  const [apiError, setApiError] = useState(null)
  const [submitting, setSubmitting] = useState(false)

  useEffect(() => {
    let active = true
    async function loadHistory() {
      if (!session?.access_token) return
      try {
        const rows = await fetchAssessmentHistory(session.access_token)
        if (active && Array.isArray(rows)) setHistoryRows(rows)
      } catch {
        // Optional follow-up selector
      }
    }
    loadHistory()
    return () => {
      active = false
    }
  }, [session?.access_token])

  useEffect(() => {
    return () => {
      if (previewUrl) URL.revokeObjectURL(previewUrl)
    }
  }, [previewUrl])

  const validateAndSelectFile = (candidate) => {
    setValidationError(null)
    setApiError(null)
    if (!candidate) return

    const dotIdx = candidate.name.lastIndexOf('.')
    const ext = dotIdx >= 0 ? candidate.name.slice(dotIdx).toLowerCase() : ''
    if (!SUPPORTED_EXTENSIONS.includes(ext)) {
      setValidationError(
        `Unsupported file extension "${ext || 'none'}". ${t('newAssessment.supportsLine')}`
      )
      return
    }

    if (candidate.type && !SUPPORTED_MIME_TYPES.includes(candidate.type.toLowerCase())) {
      setValidationError(
        `Unsupported file type "${candidate.type}". ${t('newAssessment.supportsLine')}`
      )
      return
    }

    if (candidate.size === 0) {
      setValidationError(t('newAssessment.errEmpty'))
      return
    }

    if (candidate.size > MAX_UPLOAD_BYTES) {
      setValidationError(
        `Image exceeds maximum size of 10 MB (${formatBytes(candidate.size)}).`
      )
      return
    }

    if (previewUrl) URL.revokeObjectURL(previewUrl)
    const nextUrl = URL.createObjectURL(candidate)
    setFile(candidate)
    setPreviewUrl(nextUrl)
    setImgDims(null)
  }

  const clearSelectedFile = () => {
    if (previewUrl) URL.revokeObjectURL(previewUrl)
    setFile(null)
    setPreviewUrl(null)
    setImgDims(null)
    setValidationError(null)
    setApiError(null)
    if (fileInputRef.current) fileInputRef.current.value = ''
  }

  const handleDrop = (e) => {
    e.preventDefault()
    e.stopPropagation()
    setDragActive(false)
    const dropped = e.dataTransfer?.files?.[0]
    if (dropped) validateAndSelectFile(dropped)
  }

  const effectiveCropName =
    selectedCrop === '__custom__' ? customCrop.trim() : selectedCrop

  const handleAssessSubmit = async (e) => {
    e.preventDefault()
    setApiError(null)
    if (!file) {
      setValidationError(t('newAssessment.errNoFile'))
      return
    }
    if (selectedCrop === '__custom__' && !customCrop.trim()) {
      setValidationError(t('newAssessment.errCustomCrop'))
      return
    }

    setSubmitting(true)
    try {
      const result = await submitPersistedAssessment(
        file,
        effectiveCropName || null,
        session?.access_token,
        {
          farmerLocation: farmerLocation.trim() || null,
          farmerSymptoms: farmerSymptoms.trim() || null,
          previousAssessmentId: previousAssessmentId || null,
        }
      )

      const persistentPreview = await new Promise((resolve) => {
        const reader = new FileReader()
        reader.onload = () => resolve(reader.result)
        reader.onerror = () => resolve(null)
        reader.readAsDataURL(file)
      })

      const bundle = {
        result,
        previewUrl: persistentPreview,
        fileName: file.name,
        fileSizeBytes: file.size,
        declaredCropInput: effectiveCropName || null,
        assessedAt: new Date().toISOString(),
      }
      if (onAssessmentComplete) onAssessmentComplete(bundle)
      const dest = result?.assessment_id
        ? `/assessment/history/${result.assessment_id}`
        : '/results'
      navigate(dest, { state: bundle })
    } catch (err) {
      setApiError(
        err?.message ||
          `Failed to complete crop check via ${API_BASE_URL}.`
      )
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <DashboardLayout
      title={t('newAssessment.title')}
      subtitle={t('newAssessment.subtitle')}
    >
      <form onSubmit={handleAssessSubmit} className="space-y-5">
        <div className="rounded-2xl border border-[#e5e7eb] bg-white p-6 shadow-xs dark:border-[#2a332a] dark:bg-[#181c18] sm:p-8">
          <div className="grid gap-7 lg:grid-cols-12">
            {/* Left: Upload Zone & Preview */}
            <div className="space-y-4 lg:col-span-7">
              {!file ? (
                <div
                  onDragOver={(e) => {
                    e.preventDefault()
                    setDragActive(true)
                  }}
                  onDragLeave={() => setDragActive(false)}
                  onDrop={handleDrop}
                  onClick={() => fileInputRef.current?.click()}
                  role="button"
                  tabIndex={0}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' || e.key === ' ') {
                      e.preventDefault()
                      fileInputRef.current?.click()
                    }
                  }}
                  className={`flex min-h-[290px] cursor-pointer flex-col items-center justify-center rounded-2xl border-2 border-dashed px-6 py-10 text-center transition ${
                    dragActive
                      ? 'border-[#2d5016] bg-[#f4e4bc]/35 dark:border-[#86efac] dark:bg-[#166534]/20'
                      : 'border-[#2d5016]/35 bg-[#f9fafb] hover:border-[#2d5016] hover:bg-[#f4e4bc]/20 dark:border-[#2a332a] dark:bg-[#111311] dark:hover:border-[#86efac]'
                  }`}
                >
                  <div className="flex h-14 w-14 items-center justify-center rounded-2xl bg-[#f4e4bc] text-[#2d5016] dark:bg-[#166534] dark:text-white">
                    <UploadCloud className="h-7 w-7" />
                  </div>
                  <p className="mt-4 text-base font-semibold text-[#1f291e] dark:text-white">
                    {t('newAssessment.dropTitle')}
                  </p>
                  <p className="mt-1.5 max-w-md text-xs leading-relaxed text-[#556254] dark:text-[#a8b5a6]">
                    {t('newAssessment.dropHint')}
                  </p>
                  <button
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation()
                      fileInputRef.current?.click()
                    }}
                    className="mt-5 inline-flex items-center gap-2 rounded-xl border border-[#2d5016] bg-white px-5 py-2.5 text-xs font-semibold text-[#2d5016] shadow-2xs transition hover:bg-[#f9fafb] dark:border-[#86efac] dark:bg-[#181c18] dark:text-[#86efac]"
                  >
                    <FileImage className="h-4 w-4" />
                    {t('newAssessment.browseFiles')}
                  </button>
                  <p className="mt-4 text-[11px] text-[#556254] dark:text-[#a8b5a6]">
                    {t('newAssessment.supportsLine')}
                  </p>
                </div>
              ) : (
                <div className="space-y-3">
                  <div className="overflow-hidden rounded-2xl border border-[#e5e7eb] bg-[#f9fafb] dark:border-[#2a332a] dark:bg-[#111311]">
                    <img
                      src={previewUrl}
                      alt={t('newAssessment.previewAlt')}
                      onLoad={(e) =>
                        setImgDims({
                          width: e.currentTarget.naturalWidth,
                          height: e.currentTarget.naturalHeight,
                        })
                      }
                      className="mx-auto max-h-80 w-full object-contain"
                    />
                  </div>
                  <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[#e5e7eb] bg-[#f9fafb] px-4 py-2.5 text-xs dark:border-[#2a332a] dark:bg-[#111311]">
                    <div className="min-w-0">
                      <p className="truncate font-semibold text-[#1f291e] dark:text-white">
                        {file.name}
                      </p>
                      <p className="text-[#556254] dark:text-[#a8b5a6]">
                        {formatBytes(file.size)}
                        {imgDims ? ` · ${imgDims.width} × ${imgDims.height} px` : ''}
                      </p>
                    </div>
                    <div className="flex items-center gap-2">
                      <button
                        type="button"
                        onClick={() => fileInputRef.current?.click()}
                        disabled={submitting}
                        className="rounded-lg border border-[#e5e7eb] bg-white px-3 py-1.5 font-medium text-[#1f291e] hover:bg-[#f9fafb] disabled:opacity-50 dark:border-[#2a332a] dark:bg-[#181c18] dark:text-white"
                      >
                        {t('newAssessment.change')}
                      </button>
                      <button
                        type="button"
                        onClick={clearSelectedFile}
                        disabled={submitting}
                        className="inline-flex items-center gap-1 rounded-lg border border-[#8b4513]/40 bg-white px-3 py-1.5 font-medium text-[#8b4513] hover:bg-[#fdf6f3] disabled:opacity-50 dark:border-[#f87171]/40 dark:bg-[#181c18] dark:text-[#fca5a5]"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                        {t('newAssessment.remove')}
                      </button>
                    </div>
                  </div>
                </div>
              )}

              <input
                ref={fileInputRef}
                type="file"
                accept=".jpg,.jpeg,.png,.webp,.bmp,image/jpeg,image/png,image/webp,image/bmp"
                onChange={(e) => validateAndSelectFile(e.target.files?.[0])}
                className="hidden"
              />
            </div>

            {/* Right: Crop Selection & Check Button */}
            <div className="flex flex-col justify-between space-y-5 lg:col-span-5">
              <div className="space-y-4">
                <div>
                  <label
                    htmlFor="crop-select"
                    className="mb-1.5 block text-xs font-semibold text-[#1f291e] dark:text-white"
                  >
                    {t('newAssessment.cropLabel')}
                  </label>
                  <select
                    id="crop-select"
                    value={selectedCrop}
                    onChange={(e) => {
                      setSelectedCrop(e.target.value)
                      setValidationError(null)
                    }}
                    disabled={submitting}
                    className="w-full rounded-xl border border-[#e5e7eb] bg-[#f9fafb] px-3.5 py-2.5 text-sm text-[#1f291e] outline-none transition focus:border-[#2d5016] focus:bg-white dark:border-[#2a332a] dark:bg-[#111311] dark:text-white dark:focus:border-[#86efac]"
                  >
                    <option value="">{t('newAssessment.autoDetect')}</option>
                    {SUPPORTED_CROPS.map((c) => (
                      <option key={c.value} value={c.value}>
                        {getLocalizedCropLabel(c.value, t)}
                      </option>
                    ))}
                    <option value="__custom__">{t('newAssessment.customOption')}</option>
                  </select>
                </div>

                {selectedCrop === '__custom__' && (
                  <div>
                    <label className="mb-1.5 block text-xs font-semibold text-[#1f291e] dark:text-white">
                      {t('newAssessment.enterCropLabel')}
                    </label>
                    <input
                      type="text"
                      value={customCrop}
                      onChange={(e) => {
                        setCustomCrop(e.target.value)
                        setValidationError(null)
                      }}
                      placeholder={t('newAssessment.enterCropPlaceholder')}
                      disabled={submitting}
                      className="w-full rounded-xl border border-[#e5e7eb] bg-[#f9fafb] px-3.5 py-2.5 text-sm text-[#1f291e] outline-none focus:border-[#2d5016] focus:bg-white dark:border-[#2a332a] dark:bg-[#111311] dark:text-white"
                    />
                    <p className="mt-1 text-[11px] text-[#8a6d3b] dark:text-[#fde68a]">
                      {t('newAssessment.unlistedNotice')}
                    </p>
                  </div>
                )}

                <div className="grid gap-3 sm:grid-cols-2">
                  <div>
                    <label
                      htmlFor="farmer-location"
                      className="mb-1 block text-xs font-semibold text-[#1f291e] dark:text-white"
                    >
                      {t('cropDoctor.locationLabel')}
                    </label>
                    <input
                      id="farmer-location"
                      type="text"
                      value={farmerLocation}
                      onChange={(e) => setFarmerLocation(e.target.value)}
                      placeholder={t('cropDoctor.locationPlaceholder')}
                      disabled={submitting}
                      className="w-full rounded-xl border border-[#e5e7eb] bg-[#f9fafb] px-3 py-2 text-xs text-[#1f291e] outline-none focus:border-[#2d5016] focus:bg-white dark:border-[#2a332a] dark:bg-[#111311] dark:text-white"
                    />
                  </div>
                  <div>
                    <label
                      htmlFor="followup-prev-select"
                      className="mb-1 block text-xs font-semibold text-[#1f291e] dark:text-white"
                    >
                      {t('cropDoctor.compareSelectLabel')}
                    </label>
                    <select
                      id="followup-prev-select"
                      value={previousAssessmentId}
                      onChange={(e) => setPreviousAssessmentId(e.target.value)}
                      disabled={submitting}
                      className="w-full rounded-xl border border-[#e5e7eb] bg-[#f9fafb] px-3 py-2 text-xs text-[#1f291e] outline-none focus:border-[#2d5016] focus:bg-white dark:border-[#2a332a] dark:bg-[#111311] dark:text-white"
                    >
                      <option value="">{t('cropDoctor.noFollowupOption')}</option>
                      {historyRows.map((row) => (
                        <option key={row.id} value={row.id}>
                          {getLocalizedCropLabel(row.crop_name, t)} ·{' '}
                          {new Date(row.created_at).toLocaleDateString(speechLocale)} ({row.id.slice(0, 6)})
                        </option>
                      ))}
                    </select>
                  </div>
                </div>

                <div>
                  <label
                    htmlFor="farmer-symptoms"
                    className="mb-1 block text-xs font-semibold text-[#1f291e] dark:text-white"
                  >
                    {t('cropDoctor.symptomsLabel')}
                  </label>
                  <input
                    id="farmer-symptoms"
                    type="text"
                    value={farmerSymptoms}
                    onChange={(e) => setFarmerSymptoms(e.target.value)}
                    placeholder={t('cropDoctor.symptomsPlaceholder')}
                    disabled={submitting}
                    className="w-full rounded-xl border border-[#e5e7eb] bg-[#f9fafb] px-3 py-2 text-xs text-[#1f291e] outline-none focus:border-[#2d5016] focus:bg-white dark:border-[#2a332a] dark:bg-[#111311] dark:text-white"
                  />
                </div>

                <div className="rounded-2xl border border-[#e5e7eb] bg-[#f9fafb] p-4 text-xs leading-relaxed text-[#556254] dark:border-[#2a332a] dark:bg-[#111311] dark:text-[#a8b5a6]">
                  <p className="font-semibold text-[#1f291e] dark:text-white">
                    {t('newAssessment.whatRunsTitle')}
                  </p>
                  <ul className="mt-2 space-y-1.5">
                    <li>{t('newAssessment.whatRunsA')}</li>
                    <li>{t('newAssessment.whatRunsB')}</li>
                    <li>{t('newAssessment.whatRunsC')}</li>
                  </ul>
                </div>
              </div>

              <div className="space-y-3">
                <button
                  type="submit"
                  disabled={submitting}
                  className="flex w-full items-center justify-center gap-2 rounded-xl bg-[#2d5016] px-5 py-3 text-sm font-semibold text-white shadow-xs transition hover:bg-[#234010] disabled:cursor-not-allowed disabled:opacity-65 dark:bg-[#166534] dark:hover:bg-[#14532d]"
                >
                  {submitting ? (
                    <>
                      <Loader2 className="h-4 w-4 animate-spin" />
                      {t('newAssessment.analyzingBtn')}
                    </>
                  ) : (
                    <>
                      {t('newAssessment.analyzeBtn')}
                      <ArrowRight className="h-4 w-4" />
                    </>
                  )}
                </button>
                <p className="text-center text-[11px] text-[#556254] dark:text-[#a8b5a6]">
                  {t('newAssessment.privacyNote')}
                </p>
              </div>
            </div>
          </div>
        </div>

        {validationError && (
          <WarningBanner
            variant="error"
            title={t('newAssessment.invalidTitle')}
            items={[validationError]}
          />
        )}

        {apiError && (
          <WarningBanner
            variant="error"
            title={t('newAssessment.backendErrorTitle')}
            items={[apiError, t('newAssessment.noSimulatedMsg')]}
          />
        )}
      </form>
    </DashboardLayout>
  )
}
