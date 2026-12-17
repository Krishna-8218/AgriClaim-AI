import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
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
} from '../constants/crops'
import { useAuth } from '../context/AuthContext'
import { API_BASE_URL, submitPersistedAssessment } from '../services/assessmentApi'

function formatBytes(bytes) {
  if (!bytes) return '0 B'
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`
}

export default function NewAssessmentPage({ onAssessmentComplete }) {
  const navigate = useNavigate()
  const { session } = useAuth()
  const fileInputRef = useRef(null)

  const [file, setFile] = useState(null)
  const [previewUrl, setPreviewUrl] = useState(null)
  const [imgDims, setImgDims] = useState(null)
  const [dragActive, setDragActive] = useState(false)
  const [selectedCrop, setSelectedCrop] = useState('')
  const [customCrop, setCustomCrop] = useState('')
  const [validationError, setValidationError] = useState(null)
  const [apiError, setApiError] = useState(null)
  const [submitting, setSubmitting] = useState(false)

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
        `Unsupported file extension "${ext || 'none'}". Supported formats: JPG, JPEG, PNG, WEBP, BMP.`
      )
      return
    }

    if (candidate.type && !SUPPORTED_MIME_TYPES.includes(candidate.type.toLowerCase())) {
      setValidationError(
        `Unsupported file type "${candidate.type}". Please select a valid crop image.`
      )
      return
    }

    if (candidate.size === 0) {
      setValidationError('Selected file is empty (0 bytes).')
      return
    }

    if (candidate.size > MAX_UPLOAD_BYTES) {
      setValidationError(
        `Image exceeds maximum size of 10 MB (${formatBytes(candidate.size)} selected).`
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
      setValidationError('Please select a crop or leaf photograph before running assessment.')
      return
    }
    if (selectedCrop === '__custom__' && !customCrop.trim()) {
      setValidationError('Please enter a crop name or switch back to Auto-detect.')
      return
    }

    setSubmitting(true)
    try {
      const result = await submitPersistedAssessment(
        file,
        effectiveCropName || null,
        session?.access_token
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
          `Failed to complete crop assessment via ${API_BASE_URL}.`
      )
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <DashboardLayout
      title="New Crop Assessment"
      subtitle="Upload a clear photograph of your crop for unified AI analysis across disease, damage, and condition"
    >
      <form onSubmit={handleAssessSubmit} className="space-y-5">
        <div className="rounded-3xl border border-[#E7E4D9] bg-white p-6 shadow-[0_2px_12px_rgba(52,69,54,0.04)] sm:p-8">
          <div className="grid gap-7 lg:grid-cols-12">
            {/* Left: Subtle Dashed Sage Upload Zone & Preview */}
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
                      ? 'border-[#75896B] bg-[#E9E8DC]/60'
                      : 'border-[#A9B69A] bg-[#FAF8F1] hover:border-[#75896B] hover:bg-[#E9E8DC]/35'
                  }`}
                >
                  <div className="flex h-14 w-14 items-center justify-center rounded-2xl bg-[#E9E8DC] text-[#75896B]">
                    <UploadCloud className="h-7 w-7" />
                  </div>
                  <p className="mt-4 text-base font-semibold text-[#344536]">
                    Drag &amp; drop your crop image here or click to browse
                  </p>
                  <p className="mt-1.5 max-w-md text-xs leading-relaxed text-[#65705F]">
                    Close-up leaf photos help detect diseases; wider canopy photos support
                    damage extent, growth stage, and drought estimates.
                  </p>
                  <button
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation()
                      fileInputRef.current?.click()
                    }}
                    className="mt-5 inline-flex items-center gap-2 rounded-xl border border-[#E7E4D9] bg-white px-5 py-2.5 text-xs font-semibold text-[#344536] shadow-2xs transition hover:border-[#87977A] hover:bg-[#E9E8DC]/40"
                  >
                    <FileImage className="h-4 w-4 text-[#75896B]" />
                    Browse Files
                  </button>
                  <p className="mt-4 text-[11px] text-[#65705F]">
                    Supports: JPG, JPEG, PNG, WEBP, BMP · Max file size: 10 MB
                  </p>
                </div>
              ) : (
                <div className="space-y-3">
                  <div className="overflow-hidden rounded-2xl border border-[#E7E4D9] bg-[#FAF8F1]">
                    <img
                      src={previewUrl}
                      alt="Selected crop preview"
                      onLoad={(e) =>
                        setImgDims({
                          width: e.currentTarget.naturalWidth,
                          height: e.currentTarget.naturalHeight,
                        })
                      }
                      className="mx-auto max-h-80 w-full object-contain"
                    />
                  </div>
                  <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[#E7E4D9] bg-[#FAF8F1] px-4 py-2.5 text-xs">
                    <div className="min-w-0">
                      <p className="truncate font-semibold text-[#344536]">{file.name}</p>
                      <p className="text-[#65705F]">
                        {formatBytes(file.size)}
                        {imgDims ? ` · ${imgDims.width} × ${imgDims.height} px` : ''}
                      </p>
                    </div>
                    <div className="flex items-center gap-2">
                      <button
                        type="button"
                        onClick={() => fileInputRef.current?.click()}
                        disabled={submitting}
                        className="rounded-lg border border-[#E7E4D9] bg-white px-3 py-1.5 font-medium text-[#344536] hover:bg-[#E9E8DC]/50 disabled:opacity-50"
                      >
                        Change
                      </button>
                      <button
                        type="button"
                        onClick={clearSelectedFile}
                        disabled={submitting}
                        className="inline-flex items-center gap-1 rounded-lg border border-[#B9785E]/40 bg-white px-3 py-1.5 font-medium text-[#B9785E] hover:bg-[#FDF6F3] disabled:opacity-50"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                        Remove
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

            {/* Right: Minimal Crop Form & Analyze CTA */}
            <div className="flex flex-col justify-between space-y-5 lg:col-span-5">
              <div className="space-y-4">
                <div>
                  <label
                    htmlFor="crop-select"
                    className="mb-1.5 block text-xs font-semibold text-[#344536]"
                  >
                    Crop Type (Optional · Passed to Model A)
                  </label>
                  <select
                    id="crop-select"
                    value={selectedCrop}
                    onChange={(e) => {
                      setSelectedCrop(e.target.value)
                      setValidationError(null)
                    }}
                    disabled={submitting}
                    className="w-full rounded-xl border border-[#E7E4D9] bg-[#FAF8F1]/60 px-3.5 py-2.5 text-sm text-[#344536] outline-none transition focus:border-[#87977A] focus:bg-white"
                  >
                    <option value="">Auto-detect crop (Vision Prediction)</option>
                    {SUPPORTED_CROPS.map((c) => (
                      <option key={c.value} value={c.value}>
                        {c.label}
                      </option>
                    ))}
                    <option value="__custom__">Other / Unlisted crop name...</option>
                  </select>
                </div>

                {selectedCrop === '__custom__' && (
                  <div>
                    <label className="mb-1.5 block text-xs font-semibold text-[#344536]">
                      Enter Crop Name
                    </label>
                    <input
                      type="text"
                      value={customCrop}
                      onChange={(e) => {
                        setCustomCrop(e.target.value)
                        setValidationError(null)
                      }}
                      placeholder="e.g. sorghum, wheat, green gram"
                      disabled={submitting}
                      className="w-full rounded-xl border border-[#E7E4D9] bg-[#FAF8F1]/60 px-3.5 py-2.5 text-sm text-[#344536] outline-none focus:border-[#87977A] focus:bg-white"
                    />
                    <p className="mt-1 text-[11px] text-[#B9785E]">
                      Crops outside the 15 supported classes include an explicit Model A domain notice.
                    </p>
                  </div>
                )}

                <div className="rounded-2xl border border-[#E7E4D9] bg-[#FAF8F1] p-4 text-xs leading-relaxed text-[#65705F]">
                  <p className="font-semibold text-[#344536]">What runs automatically</p>
                  <ul className="mt-2 space-y-1.5">
                    <li>• Model A: Disease &amp; insect-pest screening</li>
                    <li>• Model B: Physical damage type &amp; decile extent (%)</li>
                    <li>• Model C: Growth stage, drought &amp; field disturbances</li>
                  </ul>
                </div>
              </div>

              <div className="space-y-3">
                <button
                  type="submit"
                  disabled={submitting}
                  className="flex w-full items-center justify-center gap-2 rounded-xl bg-[#75896B] px-5 py-3 text-sm font-medium text-white shadow-2xs transition hover:bg-[#66785D] disabled:cursor-not-allowed disabled:opacity-65"
                >
                  {submitting ? (
                    <>
                      <Loader2 className="h-4 w-4 animate-spin" />
                      Analyzing Crop with Models A, B &amp; C...
                    </>
                  ) : (
                    <>
                      Analyze Crop
                      <ArrowRight className="h-4 w-4" />
                    </>
                  )}
                </button>
                <p className="text-center text-[11px] text-[#65705F]">
                  Results are saved privately to your account and never guarantee claim approval.
                </p>
              </div>
            </div>
          </div>
        </div>

        {validationError && (
          <WarningBanner
            variant="error"
            title="Invalid Image Selection"
            items={[validationError]}
          />
        )}

        {apiError && (
          <WarningBanner
            variant="error"
            title="Backend Assessment Error"
            items={[
              apiError,
              `Target endpoint: POST ${API_BASE_URL}/api/assessment/submit`,
              'No demo or simulated predictions were substituted.',
            ]}
          />
        )}
      </form>
    </DashboardLayout>
  )
}
