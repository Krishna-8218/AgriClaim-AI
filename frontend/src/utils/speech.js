/**
 * Browser Web Speech Text-to-Speech (TTS) utilities — zero external/paid APIs.
 */

export function isSpeechSynthesisSupported() {
  return (
    typeof window !== 'undefined' &&
    'speechSynthesis' in window &&
    typeof window.SpeechSynthesisUtterance !== 'undefined'
  )
}

export function stopSpeaking() {
  try {
    if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
      window.speechSynthesis.cancel()
    }
  } catch {
    // Ignore browser speech cleanup failures
  }
}

export function speakText(text, locale = 'en-US', callbacks = {}) {
  const { onStart, onEnd, onError } = callbacks || {}
  if (!isSpeechSynthesisSupported()) {
    onError?.('unsupported')
    return false
  }

  const cleanText = String(text || '').replace(/\*\*|__|\*/g, '').trim()
  if (!cleanText) {
    onEnd?.()
    return false
  }

  try {
    window.speechSynthesis.cancel()

    const utterance = new window.SpeechSynthesisUtterance(cleanText)
    utterance.lang = locale
    utterance.rate = 0.96
    utterance.pitch = 1.0

    const voices = window.speechSynthesis.getVoices ? window.speechSynthesis.getVoices() : []
    if (Array.isArray(voices) && voices.length > 0) {
      const langPrefix = String(locale).split('-')[0].toLowerCase()
      const exactMatch = voices.find(
        (v) => String(v.lang || '').toLowerCase() === String(locale).toLowerCase()
      )
      const prefixMatch = voices.find((v) =>
        String(v.lang || '').toLowerCase().startsWith(langPrefix)
      )
      if (exactMatch || prefixMatch) {
        utterance.voice = exactMatch || prefixMatch
      } else if (langPrefix !== 'en') {
        // Inform caller softly while still letting OS try utterance.lang
        onError?.('missing_voice_pack')
      }
    }

    utterance.onstart = () => onStart?.()
    utterance.onend = () => onEnd?.()
    utterance.onerror = () => onEnd?.()

    onStart?.()
    window.speechSynthesis.speak(utterance)
    return true
  } catch {
    onError?.('error')
    onEnd?.()
    return false
  }
}
