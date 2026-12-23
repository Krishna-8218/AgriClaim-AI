import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { MemoryRouter, Route, Routes } from 'react-router-dom'

const mockFetchDoctor = vi.fn()
const mockGenerateDoctor = vi.fn()
const mockSubmitAssessment = vi.fn()

vi.mock('../lib/supabaseClient', () => ({
  isSupabaseConfigured: true,
  supabase: {
    auth: {
      getSession: async () => ({
        data: {
          session: {
            access_token: 'jwt-farmer-doc',
            user: { id: 'uid-farmer-doc', email: 'doc@example.com' },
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
    fetchBackendHealth: vi.fn(async () => ({ status: 'healthy', active_device: 'cpu', cuda_available: false, models: {} })),
    fetchMyProfile: vi.fn(async () => ({ id: 'uid-farmer-doc', email: 'doc@example.com', full_name: 'Suresh Kale', role: 'farmer' })),
    fetchAssessmentHistory: vi.fn(async () => [
      { id: 'prev-1111-4111-8111-111111111111', crop_name: 'maize', created_at: '2026-12-10T09:00:00Z', assessment_status: 'success' },
    ]),
    fetchAssessmentById: vi.fn(async () => ({
      id: 'curr-2222-4222-8222-222222222222',
      crop_name: 'maize',
      created_at: '2026-12-20T09:00:00Z',
      assessment_status: 'success',
      model_a_result: { predicted_crop: 'maize', predicted_condition: 'maize__northern_leaf_blight', category: 'disease', confidence: 0.82, top_3_predictions: [] },
      model_b_result: { predicted_class: 'DS', damage_label: 'Disease Damage', confidence: 0.78, estimated_extent_pct: 25, top_3_predictions: [] },
      model_c_result: { growth_stage: { label: 'Flowering', predicted_code: 'F', confidence: 0.86 }, drought: { probability: 0.18, predicted_drought: false }, disturbances: { details: [] } },
    })),
    submitPersistedAssessment: (...args) => mockSubmitAssessment(...args),
  }
})

vi.mock('../services/cropDoctorApi', () => ({
  fetchCropDoctorReport: (...args) => mockFetchDoctor(...args),
  generateCropDoctorReport: (...args) => mockGenerateDoctor(...args),
}))

import { AuthProvider } from '../context/AuthContext'
import { LanguageProvider, LANGUAGE_STORAGE_KEY } from '../context/LanguageContext'
import AssessmentResultsPage from '../pages/AssessmentResultsPage'
import NewAssessmentPage from '../pages/NewAssessmentPage'

const MOCK_DOCTOR_RESPONSE = {
  report_id: 'doc-rep-1',
  assessment_id: 'curr-2222-4222-8222-222222222222',
  previous_assessment_id: 'prev-1111-4111-8111-111111111111',
  language: 'en',
  verified_guidance_available: false,
  generation_mode: 'gemini_grounded',
  model_used: 'gemini-3.5-flash-lite',
  persisted: true,
  followup_comparison: {
    previous_assessment_id: 'prev-1111-4111-8111-111111111111',
    current_assessment_id: 'curr-2222-4222-8222-222222222222',
    crop_name: 'maize',
    overall_trend: 'likely_improvement',
    trend_explanation: 'Visible damage dropped from 40% to 25%.',
    metric_deltas: [
      { metric: 'Visible Damage', previous_value: '40%', current_value: '25%', change_summary: '-15 percentage pts' },
    ],
    scientific_caveat: 'Changes in AI predictions alone do not prove biological recovery.',
  },
  report: {
    crop_overview: {
      crop_name: 'Maize',
      crop_source: 'farmer_declared',
      overall_status: 'success',
      model_availability: { disease_detection_available: true, crop_damage_available: true, crop_condition_available: true },
    },
    what_may_be_wrong: {
      primary_finding: 'Maize — Northern Leaf Blight',
      condition_category: 'disease',
      secondary_findings: [],
      plain_explanation: 'Cigar-shaped leaf spots suggest possible northern leaf blight.',
      supporting_evidence: ['Detected foliar blight pattern on maize leaf.'],
      per_model_confidences: [],
      uncertainty_disclaimer: 'Preliminary AI check only; verify before treatment.',
    },
    visible_damage_and_severity: {
      available: true,
      damage_category: 'Disease Damage',
      damage_code: 'DS',
      estimated_visible_extent_pct: 25,
      severity_summary: 'Disease Damage — about 25% visible impact',
      what_extent_means: 'Roughly a quarter of the visible leaves show stress.',
      single_photo_limitations: 'One photo cannot measure the whole field.',
    },
    immediate_actions: ['Inspect nearby maize rows carefully.'],
    immediate_actions_note: 'General field hygiene steps only.',
    crop_protection_and_prevention: {
      verified_guidance_available: false,
      preventive_practices: ['Keep field borders weed-free.'],
      spread_management: ['Inspect healthy patches first.'],
      irrigation_and_hygiene: ['Avoid evening overhead watering.'],
      crop_specific_notes: [],
      safe_chemical_recommendations: [],
      chemical_treatment_notice: 'No verified ICAR/KVK spray guide uploaded yet. Consult your local KVK officer before spraying.',
      expert_consultation_required: true,
    },
    seven_day_action_plan: [
      { day_range: 'Day 1', title: 'Field Check', tasks: ['Walk 5 rows'], monitoring_focus: 'Lower leaves' },
      { day_range: 'Days 2–3', title: 'Hygiene', tasks: ['Avoid wet foliage'], monitoring_focus: 'Upper leaves' },
      { day_range: 'Days 4–5', title: 'Reassess', tasks: ['Check spread speed'], monitoring_focus: 'Spot count' },
      { day_range: 'Days 6–7', title: 'Follow-Up', tasks: ['Upload new photo'], monitoring_focus: 'New growth' },
    ],
    seven_day_plan_note: 'Does not claim recovery within 7 days.',
    when_to_seek_expert_help: ['If spots spread rapidly across rows.'],
    sources_and_disclaimer: {
      verified_guidance_status: 'No verified agricultural documents uploaded yet.',
      retrieved_references: [],
      disclaimer: 'AI-assisted preliminary assessment only.',
    },
  },
}

describe('AI Crop Doctor & Follow-Up Integration', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    localStorage.clear()
    mockFetchDoctor.mockResolvedValue(null)
    mockGenerateDoctor.mockResolvedValue(MOCK_DOCTOR_RESPONSE)
    mockSubmitAssessment.mockResolvedValue({
      assessment_id: 'curr-2222-4222-8222-222222222222',
      crop_name: 'maize',
    })
  })

  it('renders AI Crop Doctor, 7-day plan, follow-up comparison, and safe chemical notice on AssessmentResultsPage', async () => {
    render(
      <LanguageProvider>
        <AuthProvider>
          <MemoryRouter initialEntries={['/assessment/history/curr-2222-4222-8222-222222222222']}>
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

    expect(
      await screen.findByText(/AI Crop Doctor & Personalized Action Plan/i)
    ).toBeInTheDocument()
    expect(await screen.findByText(/Cigar-shaped leaf spots suggest possible northern leaf blight/i)).toBeInTheDocument()
    expect(screen.getByText(/Personalized 7-Day Action Plan/i)).toBeInTheDocument()
    expect(screen.getByText('Day 1')).toBeInTheDocument()
    expect(screen.getByText('Days 6–7')).toBeInTheDocument()
    expect(screen.getByText(/Likely Improvement/i)).toBeInTheDocument()
    expect(screen.getByText(/No verified ICAR\/KVK spray guide uploaded yet/i)).toBeInTheDocument()
  })

  it('renders Marathi Crop Doctor heading and forwards location, symptoms & followUpOf on NewAssessmentPage', async () => {
    localStorage.setItem(LANGUAGE_STORAGE_KEY, 'mr')

    render(
      <LanguageProvider>
        <AuthProvider>
          <MemoryRouter initialEntries={['/assessment/new?followUpOf=prev-1111-4111-8111-111111111111&crop=maize']}>
            <Routes>
              <Route path="/assessment/new" element={<NewAssessmentPage />} />
              <Route path="/assessment/history/:assessmentId" element={<div data-testid="navigated-report">Done</div>} />
            </Routes>
          </MemoryRouter>
        </AuthProvider>
      </LanguageProvider>
    )

    await waitFor(() => {
      expect(screen.getAllByText(/नवीन पीक तपासणी/i).length).toBeGreaterThan(0)
    })

    // Location & symptoms inputs + follow-up select should be pre-wired
    fireEvent.change(screen.getByLabelText(/ठिकाण/i), { target: { value: 'नाशिक' } })
    fireEvent.change(screen.getByLabelText(/अतिरिक्त लक्षणे/i), { target: { value: 'पाने पिवळी' } })
    const fileInput = document.querySelector('input[type="file"]')
    const imgFile = new File([new Uint8Array([137, 80, 78, 71])], 'leaf.png', { type: 'image/png' })
    fireEvent.change(fileInput, { target: { files: [imgFile] } })
    fireEvent.click(screen.getByRole('button', { name: /माझे पीक तपासा/i }))

    await waitFor(() => {
      expect(mockSubmitAssessment).toHaveBeenCalledTimes(1)
    })
    expect(mockSubmitAssessment.mock.calls[0][1]).toBe('maize')
    expect(mockSubmitAssessment.mock.calls[0][3]).toEqual({
      farmerLocation: 'नाशिक',
      farmerSymptoms: 'पाने पिवळी',
      previousAssessmentId: 'prev-1111-4111-8111-111111111111',
    })
  })
})
