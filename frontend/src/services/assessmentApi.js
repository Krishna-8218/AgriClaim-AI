const ENV_API_URL = (import.meta.env.VITE_API_BASE_URL || '').trim()
const RAW_BASE_URL =
  ENV_API_URL || (import.meta.env.PROD ? '' : 'http://127.0.0.1:8010')
export const API_BASE_URL = RAW_BASE_URL.replace(/\/+$/, '')

export function ensureApiConfigured() {
  if (!API_BASE_URL) {
    throw new ApiConnectionError(
      'Backend API URL is not configured. Set VITE_API_BASE_URL in your Vercel environment variables.'
    )
  }
  return API_BASE_URL
}

export class ApiConnectionError extends Error {
  constructor(message, { status = null, isNetworkError = false } = {}) {
    super(message)
    this.name = 'ApiConnectionError'
    this.status = status
    this.isNetworkError = isNetworkError
  }
}

async function _parseError(response, fallbackMsg) {
  let detail = fallbackMsg
  try {
    const body = await response.json()
    if (body?.detail) {
      detail = Array.isArray(body.detail)
        ? body.detail.map((d) => d.msg || String(d)).join('; ')
        : String(body.detail)
    }
  } catch {
    // ignore non-JSON body
  }
  return detail
}

function _authHeaders(accessToken, extra = {}) {
  if (!accessToken) {
    throw new ApiConnectionError('Authentication token is missing. Please sign in again.', {
      status: 401,
    })
  }
  return {
    Authorization: `Bearer ${accessToken}`,
    ...extra,
  }
}

export async function fetchBackendHealth() {
  const baseUrl = ensureApiConfigured()
  let response
  try {
    response = await fetch(`${baseUrl}/api/assessment/health`, {
      method: 'GET',
      headers: { Accept: 'application/json' },
    })
  } catch {
    throw new ApiConnectionError(
      `Cannot connect to AgriClaim AI backend at ${API_BASE_URL}. Ensure the FastAPI server is running.`,
      { isNetworkError: true }
    )
  }

  if (!response.ok) {
    throw new ApiConnectionError(
      await _parseError(response, `Backend health check failed (HTTP ${response.status}).`),
      { status: response.status }
    )
  }
  return response.json()
}

export async function predictCropAssessment(file, cropName = null) {
  const formData = new FormData()
  formData.append('file', file)
  if (cropName && cropName.trim() !== '') {
    formData.append('crop_name', cropName.trim())
  }

  let response
  try {
    response = await fetch(`${API_BASE_URL}/api/assessment/predict`, {
      method: 'POST',
      body: formData,
    })
  } catch {
    throw new ApiConnectionError(
      `Unable to reach the FastAPI assessment service at ${API_BASE_URL}. Start the backend server before running an assessment.`,
      { isNetworkError: true }
    )
  }

  if (!response.ok) {
    throw new ApiConnectionError(
      await _parseError(response, `Assessment request rejected (HTTP ${response.status}).`),
      { status: response.status }
    )
  }
  return response.json()
}

export async function submitPersistedAssessment(
  file,
  cropName,
  accessToken,
  extra = {}
) {
  const baseUrl = ensureApiConfigured()
  const formData = new FormData()
  formData.append('file', file)
  if (cropName && cropName.trim() !== '') {
    formData.append('crop_name', cropName.trim())
  }
  if (extra?.farmerLocation && String(extra.farmerLocation).trim() !== '') {
    formData.append('farmer_location', String(extra.farmerLocation).trim())
  }
  if (extra?.farmerSymptoms && String(extra.farmerSymptoms).trim() !== '') {
    formData.append('farmer_symptoms', String(extra.farmerSymptoms).trim())
  }
  if (extra?.previousAssessmentId && String(extra.previousAssessmentId).trim() !== '') {
    formData.append('previous_assessment_id', String(extra.previousAssessmentId).trim())
  }

  let response
  try {
    response = await fetch(`${baseUrl}/api/assessment/submit`, {
      method: 'POST',
      headers: _authHeaders(accessToken),
      body: formData,
    })
  } catch {
    throw new ApiConnectionError(
      `Unable to reach the FastAPI assessment service at ${API_BASE_URL}.`,
      { isNetworkError: true }
    )
  }

  if (!response.ok) {
    throw new ApiConnectionError(
      await _parseError(response, `Authenticated assessment submission failed (HTTP ${response.status}).`),
      { status: response.status }
    )
  }
  return response.json()
}

export async function fetchMyProfile(accessToken) {
  const baseUrl = ensureApiConfigured()
  let response
  try {
    response = await fetch(`${baseUrl}/api/auth/me`, {
      method: 'GET',
      headers: _authHeaders(accessToken, { Accept: 'application/json' }),
    })
  } catch {
    throw new ApiConnectionError(`Unable to reach backend at ${API_BASE_URL}.`, {
      isNetworkError: true,
    })
  }
  if (!response.ok) {
    throw new ApiConnectionError(
      await _parseError(response, `Failed to load user profile (HTTP ${response.status}).`),
      { status: response.status }
    )
  }
  return response.json()
}

export async function updateMyProfile(payload, accessToken) {
  const baseUrl = ensureApiConfigured()
  let response
  try {
    response = await fetch(`${baseUrl}/api/auth/profile`, {
      method: 'PATCH',
      headers: _authHeaders(accessToken, { 'Content-Type': 'application/json' }),
      body: JSON.stringify(payload),
    })
  } catch {
    throw new ApiConnectionError(`Unable to reach backend at ${API_BASE_URL}.`, {
      isNetworkError: true,
    })
  }
  if (!response.ok) {
    throw new ApiConnectionError(
      await _parseError(response, `Profile update failed (HTTP ${response.status}).`),
      { status: response.status }
    )
  }
  return response.json()
}

export async function fetchAssessmentHistory(accessToken) {
  const baseUrl = ensureApiConfigured()
  const response = await fetch(`${baseUrl}/api/assessment/history`, {
    method: 'GET',
    headers: _authHeaders(accessToken, { Accept: 'application/json' }),
  })
  if (!response.ok) {
    throw new ApiConnectionError(
      await _parseError(response, `Failed to load assessments (HTTP ${response.status}).`),
      { status: response.status }
    )
  }
  return response.json()
}

export async function fetchAssessmentById(assessmentId, accessToken) {
  const baseUrl = ensureApiConfigured()
  const response = await fetch(
    `${baseUrl}/api/assessment/history/${encodeURIComponent(assessmentId)}`,
    {
      method: 'GET',
      headers: _authHeaders(accessToken, { Accept: 'application/json' }),
    }
  )
  if (!response.ok) {
    throw new ApiConnectionError(
      await _parseError(response, `Failed to load assessment report (HTTP ${response.status}).`),
      { status: response.status }
    )
  }
  return response.json()
}

export async function downloadAssessmentPdf(assessmentId, accessToken) {
  const baseUrl = ensureApiConfigured()
  const response = await fetch(
    `${baseUrl}/api/assessment/history/${encodeURIComponent(assessmentId)}/report.pdf`,
    {
      method: 'GET',
      headers: _authHeaders(accessToken, { Accept: 'application/pdf' }),
    }
  )
  if (!response.ok) {
    throw new ApiConnectionError(
      await _parseError(response, `Failed to download PDF report (HTTP ${response.status}).`),
      { status: response.status }
    )
  }
  const blob = await response.blob()
  const filename = `agriclaim_report_${String(assessmentId).slice(0, 8)}.pdf`
  const url = URL.createObjectURL(blob)
  try {
    const a = document.createElement('a')
    a.href = url
    a.download = filename
    document.body.appendChild(a)
    a.click()
    a.remove()
  } finally {
    URL.revokeObjectURL(url)
  }
  return { filename, sizeBytes: blob.size }
}

/**
 * Normalize a stored `assessments` row into the bundle shape rendered by AssessmentResultsPage.
 * Never re-runs models or invents missing scores.
 */
export function historyRowToBundle(row) {
  if (!row) return null
  const ma = row.model_a_result || null
  const mb = row.model_b_result || null
  const mc = row.model_c_result || null

  const warnings = []
  if (ma?.warnings) ma.warnings.forEach((w) => warnings.push(`[Model A] ${w}`))
  if (mb?.warnings) mb.warnings.forEach((w) => warnings.push(`[Model B] ${w}`))
  if (mb?.unsupported_classes_notice) warnings.push(`[Model B Notice] ${mb.unsupported_classes_notice}`)
  if (mc?.warnings) mc.warnings.forEach((w) => warnings.push(`[Model C] ${w}`))
  if (mc?.unsupported_domain_notice) warnings.push(`[Model C Notice] ${mc.unsupported_domain_notice}`)

  return {
    result: {
      image_id: row.id,
      assessment_id: row.id,
      farmer_id: row.farmer_id,
      image_path: row.image_path,
      signed_image_url: row.signed_image_url,
      created_at: row.created_at,
      crop_name: row.crop_name,
      previous_assessment_id: row.previous_assessment_id || null,
      farmer_location: row.farmer_location || null,
      farmer_symptoms: row.farmer_symptoms || null,
      disease_assessment: ma,
      damage_assessment: mb,
      condition_assessment: mc,
      model_confidences: {
        disease_detection: ma
          ? {
              crop_confidence: ma.predicted_crop_confidence,
              condition_confidence: ma.confidence,
            }
          : null,
        crop_damage: mb ? { damage_confidence: mb.confidence } : null,
        crop_condition: mc
          ? {
              growth_stage_confidence: mc.growth_stage?.confidence,
              drought_probability: mc.drought?.probability,
              disturbance_scores: mc.disturbances?.scores,
            }
          : null,
      },
      warnings,
      processing_status: {
        overall_status: row.assessment_status,
        device_requested: 'stored',
        total_latency_ms: null,
        models: {
          disease_detection: {
            status: ma ? 'success' : 'failed',
            device: 'stored',
            latency_ms: null,
            error: ma ? null : 'Not recorded',
          },
          crop_damage: {
            status: mb ? 'success' : 'failed',
            device: 'stored',
            latency_ms: null,
            error: mb ? null : 'Not recorded',
          },
          crop_condition: {
            status: mc ? 'success' : 'failed',
            device: 'stored',
            latency_ms: null,
            error: mc ? null : 'Not recorded',
          },
        },
      },
    },
    previewUrl: row.signed_image_url || null,
    fileName: row.image_path ? row.image_path.split('/').pop() : 'Stored crop photo',
  }
}

export async function createClaimRecord(payload, accessToken) {
  const baseUrl = ensureApiConfigured()
  const response = await fetch(`${baseUrl}/api/claims`, {
    method: 'POST',
    headers: _authHeaders(accessToken, { 'Content-Type': 'application/json' }),
    body: JSON.stringify(payload),
  })
  if (!response.ok) {
    throw new ApiConnectionError(
      await _parseError(response, `Failed to submit claim (HTTP ${response.status}).`),
      { status: response.status }
    )
  }
  return response.json()
}

export async function fetchMyClaims(accessToken) {
  const baseUrl = ensureApiConfigured()
  const response = await fetch(`${baseUrl}/api/claims`, {
    method: 'GET',
    headers: _authHeaders(accessToken, { Accept: 'application/json' }),
  })
  if (!response.ok) {
    throw new ApiConnectionError(
      await _parseError(response, `Failed to load claims (HTTP ${response.status}).`),
      { status: response.status }
    )
  }
  return response.json()
}
