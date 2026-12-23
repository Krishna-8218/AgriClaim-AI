import { API_BASE_URL, ApiConnectionError, ensureApiConfigured } from './assessmentApi'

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

function _authJsonHeaders(accessToken) {
  if (!accessToken) {
    throw new ApiConnectionError('Authentication token is missing. Please sign in again.', {
      status: 401,
    })
  }
  return {
    Authorization: `Bearer ${accessToken}`,
    'Content-Type': 'application/json',
    Accept: 'application/json',
  }
}

export async function fetchCropDoctorReport(assessmentId, accessToken, language = 'en') {
  const baseUrl = ensureApiConfigured()
  let response
  try {
    response = await fetch(
      `${baseUrl}/api/crop-doctor/${encodeURIComponent(assessmentId)}?language=${encodeURIComponent(
        language || 'en'
      )}`,
      {
        method: 'GET',
        headers: _authJsonHeaders(accessToken),
      }
    )
  } catch {
    throw new ApiConnectionError(
      `Unable to reach AgriClaim AI Crop Doctor at ${API_BASE_URL}.`,
      { isNetworkError: true }
    )
  }

  if (!response.ok) {
    throw new ApiConnectionError(
      await _parseError(response, `Failed to load AI Crop Doctor report (HTTP ${response.status}).`),
      { status: response.status }
    )
  }
  return response.json()
}

export async function generateCropDoctorReport(
  {
    assessmentId,
    cropName = null,
    farmerLocation = null,
    farmerSymptoms = null,
    previousAssessmentId = null,
    language = 'en',
    regenerate = false,
  },
  accessToken
) {
  const baseUrl = ensureApiConfigured()
  let response
  try {
    response = await fetch(`${baseUrl}/api/crop-doctor/generate`, {
      method: 'POST',
      headers: _authJsonHeaders(accessToken),
      body: JSON.stringify({
        assessment_id: assessmentId,
        crop_name: cropName || null,
        farmer_location: farmerLocation || null,
        farmer_symptoms: farmerSymptoms || null,
        previous_assessment_id: previousAssessmentId || null,
        language: language || 'en',
        regenerate: Boolean(regenerate),
      }),
    })
  } catch {
    throw new ApiConnectionError(
      `Unable to reach AgriClaim AI Crop Doctor at ${API_BASE_URL}.`,
      { isNetworkError: true }
    )
  }

  if (!response.ok) {
    throw new ApiConnectionError(
      await _parseError(response, `Could not generate AI Crop Doctor report (HTTP ${response.status}).`),
      { status: response.status }
    )
  }
  return response.json()
}

export async function fetchAgriKnowledgeStatus(accessToken) {
  const baseUrl = ensureApiConfigured()
  const response = await fetch(`${baseUrl}/api/crop-doctor/knowledge/status`, {
    method: 'GET',
    headers: _authJsonHeaders(accessToken),
  })
  if (!response.ok) {
    throw new ApiConnectionError(
      await _parseError(response, `Failed to check agricultural references (HTTP ${response.status}).`),
      { status: response.status }
    )
  }
  return response.json()
}
