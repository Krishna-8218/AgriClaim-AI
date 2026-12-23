import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Mic, MicOff } from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import { useLanguage } from '../context/LanguageContext'

const VOICE_ROUTE_RULES = [
  {
    key: 'signOut',
    action: 'signOut',
    labelKey: 'common.signOut',
    phrases: [
      'sign out',
      'log out',
      'logout',
      'साइन आउट',
      'लॉग आउट',
      'लॉगआउट',
      'बाहर निकलें',
      'साइन आउट करा',
      'लॉग आउट करा',
      'ಸೈನ್ ಔಟ್',
      'ಲಾಗ್ ಔಟ್',
    ],
  },
  {
    key: 'newAssessment',
    to: '/assessment/new',
    labelKey: 'nav.newAssessment',
    phrases: [
      'new assessment',
      'start assessment',
      'assess crop',
      'crop assessment',
      'upload photo',
      'नया मूल्यांकन',
      'फसल मूल्यांकन',
      'मूल्यांकन शुरू करें',
      'नवीन मूल्यांकन',
      'पीक मूल्यांकन',
      'ಹೊಸ ಮೌಲ್ಯಮಾಪನ',
      'ಬೆಳೆ ಮೌಲ್ಯಮಾಪನ',
    ],
  },
  {
    key: 'history',
    to: '/assessment/history',
    labelKey: 'nav.assessmentHistory',
    phrases: [
      'assessment history',
      'history',
      'reports',
      'past assessments',
      'इतिहास',
      'मूल्यांकन इतिहास',
      'रिपोर्ट',
      'तपासणी इतिहास',
      'ಇತಿಹಾಸ',
      'ವರದಿಗಳು',
    ],
  },
  {
    key: 'policy',
    to: '/policy-assistant',
    labelKey: 'nav.policyAssistant',
    phrases: [
      'policy assistant',
      'policy',
      'insurance',
      'assistant',
      'बीमा सहायक',
      'पॉलिसी सहायक',
      'बीमा',
      'पॉलिसी सहाय्यक',
      'विमा सहाय्यक',
      'ವಿಮಾ ಸಹಾಯಕ',
      'ಪಾಲಿಸಿ ಸಹಾಯಕ',
    ],
  },
  {
    key: 'profile',
    to: '/profile',
    labelKey: 'nav.profile',
    phrases: [
      'profile',
      'account',
      'my profile',
      'प्रोफ़ाइल',
      'प्रोफाइल',
      'खाता',
      'माझे खाते',
      'ಪ್ರೊಫೈಲ್',
      'ಖಾತೆ',
    ],
  },
  {
    key: 'dashboard',
    to: '/dashboard',
    labelKey: 'nav.dashboard',
    phrases: [
      'dashboard',
      'farmer dashboard',
      'डैशबोर्ड',
      'मुख्य पृष्ठ',
      'डॅशबोर्ड',
      'ಡ್ಯಾಶ್‌ಬೋರ್ಡ್',
      'ಡ್ಯಾಶ್ಬೋರ್ಡ್',
    ],
  },
  {
    key: 'home',
    to: '/',
    labelKey: 'nav.home',
    phrases: [
      'home',
      'landing',
      'होम',
      'घर',
      'मुख्यपृष्ठ',
      'ಮುಖಪುಟ',
    ],
  },
]

export function matchVoiceCommand(transcript) {
  const normalized = String(transcript || '')
    .trim()
    .toLowerCase()
  if (!normalized) return null

  for (const rule of VOICE_ROUTE_RULES) {
    for (const phrase of rule.phrases) {
      if (normalized.includes(phrase.toLowerCase())) {
        return rule
      }
    }
  }
  return null
}

export default function VoiceControl({ variant = 'light' }) {
  const navigate = useNavigate()
  const { isAuthenticated, signOut } = useAuth()
  const { speechLocale, t } = useLanguage()

  const [listening, setListening] = useState(false)
  const [feedback, setFeedback] = useState(null)
  const recognitionRef = useRef(null)

  const SpeechRecognitionImpl =
    typeof window !== 'undefined'
      ? window.SpeechRecognition || window.webkitSpeechRecognition
      : null
  const isSupported = Boolean(SpeechRecognitionImpl)

  useEffect(() => {
    return () => {
      if (recognitionRef.current) {
        try {
          recognitionRef.current.stop()
        } catch {
          // Ignore cleanup errors
        }
      }
    }
  }, [])

  const stopListening = () => {
    if (recognitionRef.current) {
      try {
        recognitionRef.current.stop()
      } catch {
        // Ignore stop errors
      }
    }
    setListening(false)
  }

  const handleToggleVoice = () => {
    if (!isSupported) {
      setFeedback({ type: 'error', text: t('voice.unsupportedTooltip') })
      return
    }

    if (listening) {
      stopListening()
      return
    }

    setFeedback({ type: 'info', text: t('voice.listeningHint') })

    const recognition = new SpeechRecognitionImpl()
    recognition.lang = speechLocale
    recognition.interimResults = false
    recognition.maxAlternatives = 1
    recognitionRef.current = recognition

    recognition.onstart = () => {
      setListening(true)
    }

    recognition.onresult = async (event) => {
      const transcript = event?.results?.[0]?.[0]?.transcript || ''
      const matched = matchVoiceCommand(transcript)
      if (!matched) {
        setFeedback({
          type: 'error',
          text: `${t('voice.unrecognizedPrefix')} "${transcript}"`,
        })
        return
      }

      if (matched.action === 'signOut') {
        if (isAuthenticated) {
          await signOut()
        }
        setFeedback({ type: 'success', text: t('voice.signedOutNotice') })
        navigate('/login')
        return
      }

      const label = t(matched.labelKey)
      setFeedback({
        type: 'success',
        text: `${t('voice.matchedPrefix')} ${label}`,
      })
      navigate(matched.to)
    }

    recognition.onerror = (event) => {
      const code = event?.error
      let message = `${t('voice.errorPrefix')} ${code || t('common.unknown')}`
      if (code === 'not-allowed' || code === 'service-not-allowed') {
        message = t('voice.micDenied')
      } else if (code === 'no-speech') {
        message = t('voice.noSpeech')
      }
      setFeedback({ type: 'error', text: message })
      setListening(false)
    }

    recognition.onend = () => {
      setListening(false)
    }

    try {
      recognition.start()
    } catch {
      setListening(false)
      setFeedback({
        type: 'error',
        text: `${t('voice.errorPrefix')} ${t('voice.unsupported')}`,
      })
    }
  }

  if (!isSupported) {
    return (
      <span
        className={`inline-flex items-center gap-1.5 rounded-xl border px-2.5 py-1.5 text-xs ${
          variant === 'sidebar'
            ? 'border-white/20 bg-white/10 text-white/75'
            : 'border-[#e5e7eb] bg-[#f9fafb] text-[#556254] dark:border-[#2a332a] dark:bg-[#181c18] dark:text-[#a8b5a6]'
        }`}
        title={t('voice.unsupportedTooltip')}
        data-testid="voice-unsupported-notice"
      >
        <MicOff className="h-3.5 w-3.5" />
        <span>{t('voice.unsupported')}</span>
      </span>
    )
  }

  const buttonStyles =
    variant === 'sidebar'
      ? listening
        ? 'border-white bg-white text-[#2d5016] dark:bg-[#166534] dark:text-white'
        : 'border-white/25 bg-white/10 text-white hover:bg-white/20'
      : listening
        ? 'border-[#8b4513] bg-[#8b4513] text-white'
        : 'border-[#e5e7eb] bg-white text-[#1f291e] hover:bg-[#f9fafb] dark:border-[#2a332a] dark:bg-[#181c18] dark:text-white'

  return (
    <div className="relative inline-flex flex-col items-start">
      <button
        type="button"
        onClick={handleToggleVoice}
        aria-pressed={listening}
        className={`inline-flex items-center gap-1.5 rounded-xl border px-3 py-1.5 text-xs font-medium transition ${buttonStyles}`}
      >
        {listening ? (
          <Mic className="h-3.5 w-3.5 animate-pulse" />
        ) : (
          <Mic className="h-3.5 w-3.5" />
        )}
        <span>
          {listening ? t('voice.buttonListening') : t('voice.buttonIdle')}
        </span>
      </button>

      {feedback && (
        <div
          role="status"
          className={`mt-1.5 rounded-lg border px-2.5 py-1 text-[11px] leading-snug ${
            feedback.type === 'error'
              ? 'border-[#8b4513]/40 bg-[#fdf6f3] text-[#8b4513] dark:border-[#fca5a5]/40 dark:bg-[#221616] dark:text-[#fca5a5]'
              : 'border-[#e5e7eb] bg-white text-[#1f291e] dark:border-[#2a332a] dark:bg-[#181c18] dark:text-white'
          }`}
        >
          {feedback.text}
        </div>
      )}
    </div>
  )
}
