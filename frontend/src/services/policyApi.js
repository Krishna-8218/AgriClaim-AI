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

export async function fetchPolicyHistory(accessToken, conversationId = null) {
  const baseUrl = ensureApiConfigured()
  const qs = conversationId
    ? `?conversation_id=${encodeURIComponent(conversationId)}`
    : ''
  let response
  try {
    response = await fetch(`${baseUrl}/api/policy/history${qs}`, {
      method: 'GET',
      headers: _authJsonHeaders(accessToken),
    })
  } catch {
    throw new ApiConnectionError(
      `Unable to reach AgriClaim AI Policy Assistant at ${API_BASE_URL}.`,
      { isNetworkError: true }
    )
  }

  if (!response.ok) {
    throw new ApiConnectionError(
      await _parseError(response, `Failed to load policy conversation history (HTTP ${response.status}).`),
      { status: response.status }
    )
  }
  return response.json()
}

export async function sendPolicyQuestion(
  { message, conversationId = null, documentName = null, language = 'en' },
  accessToken
) {
  const baseUrl = ensureApiConfigured()
  let response
  try {
    response = await fetch(`${baseUrl}/api/policy/chat`, {
      method: 'POST',
      headers: _authJsonHeaders(accessToken),
      body: JSON.stringify({
        message,
        conversation_id: conversationId || null,
        document_name: documentName || null,
        language: language || 'en',
      }),
    })
  } catch {
    throw new ApiConnectionError(
      `Unable to reach AgriClaim AI Policy Assistant at ${API_BASE_URL}. Check that the FastAPI server is running.`,
      { isNetworkError: true }
    )
  }

  if (!response.ok) {
    throw new ApiConnectionError(
      await _parseError(response, `Policy assistant request failed (HTTP ${response.status}).`),
      { status: response.status }
    )
  }
  return response.json()
}

export async function submitPolicyFeedback(
  { messageId, rating, comment = null },
  accessToken
) {
  const baseUrl = ensureApiConfigured()
  let response
  try {
    response = await fetch(`${baseUrl}/api/policy/feedback`, {
      method: 'POST',
      headers: _authJsonHeaders(accessToken),
      body: JSON.stringify({
        message_id: messageId,
        rating,
        comment: comment || null,
      }),
    })
  } catch {
    throw new ApiConnectionError(
      `Unable to submit feedback to ${API_BASE_URL}.`,
      { isNetworkError: true }
    )
  }

  if (!response.ok) {
    throw new ApiConnectionError(
      await _parseError(response, `Failed to record feedback (HTTP ${response.status}).`),
      { status: response.status }
    )
  }
  return response.json()
}
