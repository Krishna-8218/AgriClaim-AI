import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom'

const mockSendPolicyQuestion = vi.fn()
const mockFetchPolicyHistory = vi.fn()

vi.mock('../lib/supabaseClient', () => ({
  isSupabaseConfigured: true,
  supabase: {
    auth: {
      getSession: async () => ({
        data: {
          session: {
            access_token: 'jwt-multi-1',
            user: { id: 'uid-multi-1', email: 'multi@example.com' },
          },
        },
        error: null,
      }),
      onAuthStateChange: () => ({ data: { subscription: { unsubscribe: vi.fn() } } }),
      signOut: vi.fn(async () => ({ error: null })),
    },
  },
}))

vi.mock('../services/assessmentApi', async (importOriginal) => {
  const actual = await importOriginal()
  return {
    ...actual,
    fetchBackendHealth: vi.fn(async () => ({
      status: 'healthy',
      active_device: 'cpu',
      cuda_available: false,
      models: {},
    })),
    fetchMyProfile: vi.fn(async () => ({
      id: 'uid-multi-1',
      email: 'multi@example.com',
      full_name: 'Ramesh Patil',
      phone: '+919876543210',
      role: 'farmer',
    })),
    fetchAssessmentById: vi.fn(async () => ({
      id: 'assess-tts-1',
      crop_name: 'maize',
      created_at: '2026-12-20T09:00:00Z',
      assessment_status: 'success',
      warnings: [
        '[Model A] Low prediction confidence (0.507 < 0.55); image may be out-of-distribution',
        '[Model C Notice] Model C was trained exclusively on Eyes on the Ground (Kenya, 2020-2021)',
      ],
      processing_status: {
        overall_status: 'success',
        total_latency_ms: 685,
        models: {
          disease_detection: { latency_ms: 624 },
          crop_damage: { latency_ms: 41 },
        },
      },
      model_a_result: {
        predicted_crop: 'maize',
        predicted_condition: 'maize__healthy',
        category: 'healthy',
        confidence: 0.45,
        conditioning_crop_used: 'maize',
        predicted_crop_confidence: 0.93,
        top_3_predictions: [],
      },
      model_b_result: {
        predicted_class: 'G',
        damage_label: 'Good',
        confidence: 0.42,
        estimated_extent_pct: 0,
        rounded_decile_extent_pct: 0,
        extent_severity_tier: 'none_0',
        unsupported_classes_notice: 'Model covers 6 primary classes (G, WD, DR, ND, PS, DS).',
        top_3_predictions: [],
      },
      model_c_result: {
        growth_stage: { label: 'Vegetative', predicted_code: 'V', confidence: 0.86 },
        drought: { probability: 0.12, predicted_drought: false },
        unsupported_domain_notice: 'Model C was trained exclusively on Eyes on the Ground.',
        disturbances: { details: [] },
      },
    })),
  }
})

vi.mock('../services/policyApi', () => ({
  fetchPolicyHistory: (...args) => mockFetchPolicyHistory(...args),
  sendPolicyQuestion: (...args) => mockSendPolicyQuestion(...args),
  submitPolicyFeedback: vi.fn(),
}))

import { AuthProvider } from '../context/AuthContext'
import { LanguageProvider, LANGUAGE_STORAGE_KEY } from '../context/LanguageContext'
import { ThemeProvider, THEME_STORAGE_KEY } from '../context/ThemeContext'
import LanguageSwitcher from '../components/LanguageSwitcher'
import VoiceControl from '../components/VoiceControl'
import LandingPage from '../pages/LandingPage'
import PolicyAssistantPage from '../pages/PolicyAssistantPage'
import AssessmentResultsPage from '../pages/AssessmentResultsPage'

function LocationDisplay() {
  const loc = useLocation()
  return <div data-testid="current-route">{loc.pathname}</div>
}

describe('Multilingual i18n, Theme Toggle, Voice Control, TTS, and RAG Language Support', () => {
  const origSpeechRecognition = window.SpeechRecognition
  const origWebkitSpeechRecognition = window.webkitSpeechRecognition
  const origSpeechSynthesis = window.speechSynthesis
  const origUtterance = window.SpeechSynthesisUtterance
  const origNavLanguages = navigator.languages
  const origNavLanguage = navigator.language

  beforeEach(() => {
    vi.clearAllMocks()
    localStorage.clear()
    document.documentElement.lang = 'en'
    document.documentElement.classList.remove('dark')
    window.HTMLElement.prototype.scrollIntoView = vi.fn()

    mockFetchPolicyHistory.mockResolvedValue({
      conversations: [],
      active_conversation_id: null,
      messages: [],
      documents_indexed: 1,
      documents: [
        { id: 'doc-1', document_name: 'pmfby.pdf', total_pages: 10 },
      ],
    })

    mockSendPolicyQuestion.mockResolvedValue({
      conversation_id: 'conv-hi-1',
      conversation_title: 'Test Hindi',
      user_message_id: 'u-hi-1',
      message_id: 'a-hi-1',
      answer: 'पॉलिसी तथ्य: सूखा कवरेज धारा 2 में दर्ज है (pmfby.pdf, Page 3)।',
      citations: [
        {
          chunk_id: 'c-1',
          document_name: 'pmfby.pdf',
          page_number: 3,
          section_heading: 'Section 2',
          similarity: 0.89,
          excerpt: 'Drought loss coverage applies per threshold.',
        },
      ],
      grounded: true,
      retrieved_count: 1,
      documents_indexed: 1,
      model_used: 'gemini-3.5-flash-lite',
      disclaimer: 'Disclaimer',
      language: 'hi',
    })
  })

  afterEach(() => {
    window.SpeechRecognition = origSpeechRecognition
    window.webkitSpeechRecognition = origWebkitSpeechRecognition
    Object.defineProperty(window, 'speechSynthesis', {
      configurable: true,
      writable: true,
      value: origSpeechSynthesis,
    })
    window.SpeechSynthesisUtterance = origUtterance
    Object.defineProperty(navigator, 'languages', {
      configurable: true,
      value: origNavLanguages,
    })
    Object.defineProperty(navigator, 'language', {
      configurable: true,
      value: origNavLanguage,
    })
  })

  it('switches across en, hi, mr, kn, persists in localStorage/html lang, and renders farmer-friendly copy', () => {
    render(
      <ThemeProvider>
        <LanguageProvider>
          <AuthProvider>
            <MemoryRouter initialEntries={['/']}>
              <LandingPage />
            </MemoryRouter>
          </AuthProvider>
        </LanguageProvider>
      </ThemeProvider>
    )

    expect(screen.getByText('Check Your Crop.')).toBeInTheDocument()
    expect(screen.getByText('Protect Your Harvest.')).toBeInTheDocument()
    // Zero ML/dev jargon on landing page
    expect(screen.queryByText(/Model A|Model B|Model C|decile|EfficientNet|Supabase/i)).not.toBeInTheDocument()

    // Light / Dark theme toggle
    fireEvent.click(screen.getByTestId('theme-toggle-btn'))
    expect(document.documentElement.classList.contains('dark')).toBe(true)
    expect(localStorage.getItem(THEME_STORAGE_KEY)).toBe('dark')
    fireEvent.click(screen.getByTestId('theme-toggle-btn'))
    expect(document.documentElement.classList.contains('dark')).toBe(false)
    expect(localStorage.getItem(THEME_STORAGE_KEY)).toBe('light')

    // Switch to Hindi
    fireEvent.click(screen.getAllByTestId('lang-btn-hi')[0])
    expect(localStorage.getItem(LANGUAGE_STORAGE_KEY)).toBe('hi')
    expect(document.documentElement.lang).toBe('hi')
    expect(screen.getByText('अपनी फसल जांचें।')).toBeInTheDocument()

    // Switch to Marathi
    fireEvent.click(screen.getAllByTestId('lang-btn-mr')[0])
    expect(localStorage.getItem(LANGUAGE_STORAGE_KEY)).toBe('mr')
    expect(document.documentElement.lang).toBe('mr')
    expect(screen.getByText('तुमचे पीक तपासा.')).toBeInTheDocument()

    // Switch to Kannada
    fireEvent.click(screen.getAllByTestId('lang-btn-kn')[0])
    expect(localStorage.getItem(LANGUAGE_STORAGE_KEY)).toBe('kn')
    expect(document.documentElement.lang).toBe('kn')
    expect(screen.getByText('ನಿಮ್ಮ ಬೆಳೆಯನ್ನು ಪರಿಶೀಲಿಸಿ.')).toBeInTheDocument()

    // Back to English
    fireEvent.click(screen.getAllByTestId('lang-btn-en')[0])
    expect(localStorage.getItem(LANGUAGE_STORAGE_KEY)).toBe('en')
    expect(document.documentElement.lang).toBe('en')
    expect(screen.getByText('Check Your Crop.')).toBeInTheDocument()
  })

  it('auto-detects supported browser language on first visit when localStorage is empty', () => {
    Object.defineProperty(navigator, 'languages', {
      configurable: true,
      value: ['mr-IN', 'en-US'],
    })

    render(
      <LanguageProvider>
        <LanguageSwitcher />
      </LanguageProvider>
    )

    expect(document.documentElement.lang).toBe('mr')
    expect(screen.getByTestId('lang-btn-mr')).toHaveAttribute('aria-pressed', 'true')
  })

  it('renders graceful fallback in VoiceControl when SpeechRecognition is unsupported', () => {
    delete window.SpeechRecognition
    delete window.webkitSpeechRecognition

    render(
      <LanguageProvider>
        <AuthProvider>
          <MemoryRouter initialEntries={['/dashboard']}>
            <VoiceControl />
          </MemoryRouter>
        </AuthProvider>
      </LanguageProvider>
    )

    expect(screen.getByTestId('voice-unsupported-notice')).toBeInTheDocument()
    expect(screen.getByText(/Voice unsupported/i)).toBeInTheDocument()
  })

  it('navigates routes on Hindi voice command when SpeechRecognition is available', async () => {
    localStorage.setItem(LANGUAGE_STORAGE_KEY, 'hi')

    let capturedInstance = null
    window.SpeechRecognition = class MockRecognition {
      constructor() {
        capturedInstance = this
        this.lang = ''
      }
      start() {
        this.onstart?.()
      }
      stop() {
        this.onend?.()
      }
    }

    render(
      <LanguageProvider>
        <AuthProvider>
          <MemoryRouter initialEntries={['/dashboard']}>
            <LocationDisplay />
            <VoiceControl />
          </MemoryRouter>
        </AuthProvider>
      </LanguageProvider>
    )

    fireEvent.click(screen.getByRole('button', { name: /आवाज़ से चुनें/i }))
    expect(capturedInstance.lang).toBe('hi-IN')

    capturedInstance.onresult({
      results: [[{ transcript: 'नया मूल्यांकन' }]],
    })

    await waitFor(() => {
      expect(screen.getByTestId('current-route')).toHaveTextContent('/assessment/new')
    })
  })

  it('sends active UI language in PolicyAssistantPage and supports TTS Listen/Stop on results', async () => {
    localStorage.setItem(LANGUAGE_STORAGE_KEY, 'hi')

    const speakMock = vi.fn((utterance) => {
      utterance.onstart?.()
    })
    const cancelMock = vi.fn()
    Object.defineProperty(window, 'speechSynthesis', {
      configurable: true,
      writable: true,
      value: {
        speak: speakMock,
        cancel: cancelMock,
        getVoices: () => [{ lang: 'hi-IN', name: 'Hindi Voice' }],
      },
    })
    window.SpeechSynthesisUtterance = class MockUtterance {
      constructor(text) {
        this.text = text
        this.lang = ''
      }
    }

    // 1. Policy Assistant sends language: 'hi'
    const { unmount } = render(
      <LanguageProvider>
        <AuthProvider>
          <MemoryRouter initialEntries={['/policy-assistant']}>
            <PolicyAssistantPage />
          </MemoryRouter>
        </AuthProvider>
      </LanguageProvider>
    )

    await waitFor(() => {
      expect(
        screen.getByPlaceholderText(/कवर फसल नुकसान/i)
      ).toBeInTheDocument()
    })

    const input = screen.getByPlaceholderText(/कवर फसल नुकसान/i)
    fireEvent.change(input, { target: { value: 'क्या सूखा कवर है?' } })
    fireEvent.click(screen.getByRole('button', { name: /भेजें/i }))

    await waitFor(() => {
      expect(mockSendPolicyQuestion).toHaveBeenCalledWith(
        {
          message: 'क्या सूखा कवर है?',
          conversationId: null,
          language: 'hi',
        },
        'jwt-multi-1'
      )
    })
    expect(
      await screen.findByText(/पॉलिसी तथ्य: सूखा कवरेज धारा 2 में दर्ज है/i)
    ).toBeInTheDocument()
    unmount()

    // 2. AssessmentResultsPage reads summary in hi-IN via speechSynthesis
    render(
      <LanguageProvider>
        <AuthProvider>
          <MemoryRouter initialEntries={['/assessment/history/assess-tts-1']}>
            <Routes>
              <Route
                path="/assessment/history/:assessmentId"
                element={<AssessmentResultsPage />}
              />
            </Routes>
          </MemoryRouter>
        </AuthProvider>
      </LanguageProvider>
    )

    const listenBtn = await screen.findByRole('button', { name: /सुनें/i })
    expect(
      screen.queryByText(/624 ms|41 ms|Eyes on the Ground|out-of-distribution|कम निश्चितता|Low Certainty/i)
    ).not.toBeInTheDocument()
    fireEvent.click(listenBtn)

    expect(speakMock).toHaveBeenCalledTimes(1)
    expect(speakMock.mock.calls[0][0].lang).toBe('hi-IN')
  })
})
