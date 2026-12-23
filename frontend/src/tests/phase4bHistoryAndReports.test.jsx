import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const MOCK_ASSESSMENTS = [
  {
    id: 'aaaaaaaa-1111-4111-8111-111111111111',
    farmer_id: 'uid-farmer-1',
    image_path: 'uid-farmer-1/assessments/aaaaaaaa.jpg',
    signed_image_url: 'https://signed.example/crop1.jpg',
    crop_name: 'maize',
    assessment_status: 'success',
    created_at: '2026-12-16T10:00:00Z',
    model_a_result: {
      predicted_crop: 'maize',
      predicted_crop_confidence: 0.91,
      conditioning_crop_used: 'maize',
      predicted_condition: 'maize__northern_leaf_blight',
      category: 'disease',
      confidence: 0.78,
      crop_disagreement: false,
      warnings: [],
      top_3_predictions: [{ condition: 'maize__northern_leaf_blight', category: 'disease', confidence: 0.78 }],
    },
    model_b_result: {
      predicted_class: 'DR',
      damage_label: 'Drought Stress',
      is_damage: true,
      confidence: 0.85,
      estimated_extent_pct: 40.0,
      rounded_decile_extent_pct: 40,
      extent_severity_tier: 'moderate_30_50',
      warnings: [],
      top_3_predictions: [{ code: 'DR', label: 'Drought Stress', confidence: 0.85 }],
    },
    model_c_result: {
      growth_stage: { predicted_code: 'M', label: 'Maturity', confidence: 0.92 },
      drought: { predicted_drought: true, probability: 0.88, severity_applicable: true, estimated_drought_extent_pct: 38.0, rounded_decile_extent_pct: 40 },
      disturbances: { predicted_flags: ['Drought Disturbance'], details: [{ target: 'is_drought_disturbance', label: 'Drought Disturbance', predicted: true, confidence: 0.86 }] },
      warnings: [],
    },
  },
  {
    id: 'bbbbbbbb-2222-4222-8222-222222222222',
    farmer_id: 'uid-farmer-1',
    image_path: 'uid-farmer-1/assessments/bbbbbbbb.jpg',
    signed_image_url: 'https://signed.example/crop2.jpg',
    crop_name: 'maize',
    assessment_status: 'success',
    created_at: '2026-12-10T10:00:00Z',
    model_a_result: {
      predicted_crop: 'maize',
      predicted_crop_confidence: 0.89,
      conditioning_crop_used: 'maize',
      predicted_condition: 'maize__healthy',
      category: 'healthy',
      confidence: 0.82,
      crop_disagreement: false,
      warnings: [],
      top_3_predictions: [{ condition: 'maize__healthy', category: 'healthy', confidence: 0.82 }],
    },
    model_b_result: {
      predicted_class: 'G',
      damage_label: 'Good (Healthy / No Damage)',
      is_damage: false,
      confidence: 0.84,
      estimated_extent_pct: 4.5,
      rounded_decile_extent_pct: 0,
      extent_severity_tier: 'none_0',
      warnings: [],
      top_3_predictions: [{ code: 'G', label: 'Good (Healthy / No Damage)', confidence: 0.84 }],
    },
    model_c_result: {
      growth_stage: { predicted_code: 'F', label: 'Flowering', confidence: 0.81 },
      drought: { predicted_drought: false, probability: 0.14, severity_applicable: false, estimated_drought_extent_pct: null },
      disturbances: { predicted_flags: ['None / Good Condition'], details: [] },
      warnings: [],
    },
  },
  {
    id: 'cccccccc-3333-4333-8333-333333333333',
    farmer_id: 'uid-farmer-1',
    image_path: 'uid-farmer-1/assessments/cccccccc.jpg',
    signed_image_url: 'https://signed.example/crop3.jpg',
    crop_name: 'tomato',
    assessment_status: 'partial_success',
    created_at: '2026-12-12T10:00:00Z',
    model_a_result: {
      predicted_crop: 'tomato',
      predicted_crop_confidence: 0.94,
      conditioning_crop_used: 'tomato',
      predicted_condition: 'tomato__early_blight',
      category: 'disease',
      confidence: 0.48,
      crop_disagreement: false,
      warnings: ['Low prediction confidence (0.480 < 0.55)'],
      top_3_predictions: [{ condition: 'tomato__early_blight', category: 'disease', confidence: 0.48 }],
    },
    model_b_result: null,
    model_c_result: null,
  },
]

const mockDownloadPdf = vi.fn(async () => ({ filename: 'agriclaim_report_aaaaaaaa.pdf', sizeBytes: 4096 }))
const mockFetchById = vi.fn(async (id) => MOCK_ASSESSMENTS.find((a) => a.id === id))
const mockFetchHistory = vi.fn(async () => MOCK_ASSESSMENTS)

vi.mock('../lib/supabaseClient', () => ({
  isSupabaseConfigured: true,
  supabase: {
    auth: {
      getSession: async () => ({
        data: {
          session: {
            access_token: 'jwt-farmer-1',
            user: { id: 'uid-farmer-1', email: 'daniel@example.com' },
          },
        },
        error: null,
      }),
      onAuthStateChange: () => ({ data: { subscription: { unsubscribe: vi.fn() } } }),
      signOut: async () => ({ error: null }),
    },
  },
}))

vi.mock('../services/assessmentApi', async (importOriginal) => {
  const actual = await importOriginal()
  return {
    ...actual,
    fetchBackendHealth: vi.fn(async () => ({ status: 'healthy', active_device: 'cuda', cuda_available: true, models: {} })),
    fetchMyProfile: vi.fn(async () => ({
      id: 'uid-farmer-1',
      email: 'daniel@example.com',
      full_name: 'Daniel Mwangi',
      phone: '+254712345678',
      role: 'farmer',
    })),
    fetchAssessmentHistory: (...args) => mockFetchHistory(...args),
    fetchAssessmentById: (...args) => mockFetchById(...args),
    downloadAssessmentPdf: (...args) => mockDownloadPdf(...args),
  }
})

import App from '../App'

describe('Phase 4B Farmer Assessment History, Comparison, Detail & PDF', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('displays actual saved report stats and crop-wise counts on Farmer Dashboard', async () => {
    window.history.pushState({}, '', '/dashboard')
    render(<App />)

    await waitFor(() => {
      expect(screen.getAllByText(/Saved Reports/i).length).toBeGreaterThan(0)
      expect(screen.getByText('3')).toBeInTheDocument()
    })
    expect(screen.getByText(/Checks by Crop/i)).toBeInTheDocument()
    expect(screen.getAllByText('Maize').length).toBeGreaterThan(0)
    expect(screen.getAllByText('Tomato').length).toBeGreaterThan(0)
  })

  it('supports search, crop filtering, and same-crop assessment comparison on /assessment/history', async () => {
    window.history.pushState({}, '', '/assessment/history')
    render(<App />)

    await waitFor(() => {
      expect(screen.getByText(/Showing 3 of 3 report/i)).toBeInTheDocument()
    })

    // Filter by crop search
    const searchInput = screen.getByLabelText(/Search reports by crop name/i)
    fireEvent.change(searchInput, { target: { value: 'tomato' } })
    expect(screen.getByText(/Showing 1 of 3 report/i)).toBeInTheDocument()

    // Clear search and verify cross-crop comparison is rejected cleanly
    fireEvent.change(searchInput, { target: { value: '' } })
    expect(screen.getByText(/Showing 3 of 3 report/i)).toBeInTheDocument()

    const cbTomato = screen.getByLabelText(/Select report cccccccc/i)
    const cbMaize1 = screen.getByLabelText(/Select report aaaaaaaa/i)
    const cbMaize2 = screen.getByLabelText(/Select report bbbbbbbb/i)

    fireEvent.click(cbMaize1)
    fireEvent.click(cbTomato)
    expect(screen.getByText(/Please choose two reports for the same crop/i)).toBeInTheDocument()

    fireEvent.click(cbMaize2)
    expect(screen.getByText(/Side-by-Side Crop Comparison/i)).toBeInTheDocument()
    expect(screen.getByText(/do not prove that your field improved or worsened/i)).toBeInTheDocument()
  })

  it('loads a stored report without re-running checks and triggers PDF download', async () => {
    window.history.pushState({}, '', '/assessment/history/aaaaaaaa-1111-4111-8111-111111111111')
    render(<App />)

    await waitFor(() => {
      expect(screen.getByText(/Crop Condition Report/i)).toBeInTheDocument()
    })

    expect(mockFetchById).toHaveBeenCalledWith('aaaaaaaa-1111-4111-8111-111111111111', 'jwt-farmer-1')
    expect(screen.getByText(/Your Crop Summary/i)).toBeInTheDocument()
    expect(screen.getByText(/Please consult a qualified agriculture officer for confirmation/i)).toBeInTheDocument()
    expect(screen.queryByText(/624 ms|Check time:|Low Certainty|Helpful Notices & Warnings|Important Scope Note|Eyes on the Ground/i)).not.toBeInTheDocument()
    expect(screen.getAllByText(/Maize — Northern Leaf Blight/i).length).toBeGreaterThan(0)

    fireEvent.click(screen.getByRole('button', { name: /Download PDF Report/i }))
    await waitFor(() => {
      expect(mockDownloadPdf).toHaveBeenCalledWith('aaaaaaaa-1111-4111-8111-111111111111', 'jwt-farmer-1')
    })
  })
})
