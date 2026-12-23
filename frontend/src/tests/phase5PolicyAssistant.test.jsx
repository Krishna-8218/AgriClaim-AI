import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { MemoryRouter } from 'react-router-dom'

const mockFetchPolicyHistory = vi.fn()
const mockSendPolicyQuestion = vi.fn()
const mockSubmitPolicyFeedback = vi.fn()

vi.mock('../lib/supabaseClient', () => ({
  isSupabaseConfigured: true,
  supabase: {
    auth: {
      getSession: async () => ({
        data: {
          session: {
            access_token: 'jwt-farmer-1',
            user: { id: 'uid-farmer-1', email: 'farmer@example.com' },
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
    fetchBackendHealth: vi.fn(async () => ({
      status: 'healthy',
      active_device: 'cuda',
      cuda_available: true,
      models: {},
    })),
    fetchMyProfile: vi.fn(async () => ({
      id: 'uid-farmer-1',
      email: 'farmer@example.com',
      full_name: 'Daniel Mwangi',
      phone: '+254712345678',
      role: 'farmer',
    })),
  }
})

vi.mock('../services/policyApi', () => ({
  fetchPolicyHistory: (...args) => mockFetchPolicyHistory(...args),
  sendPolicyQuestion: (...args) => mockSendPolicyQuestion(...args),
  submitPolicyFeedback: (...args) => mockSubmitPolicyFeedback(...args),
}))

import { AuthProvider } from '../context/AuthContext'
import PolicyAssistantPage, {
  DEFAULT_SUGGESTED_QUESTIONS,
  POLICY_DISCLAIMER,
} from '../pages/PolicyAssistantPage'

describe('Phase 5 Policy Assistant RAG UI', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    window.HTMLElement.prototype.scrollIntoView = vi.fn()

    mockFetchPolicyHistory.mockResolvedValue({
      conversations: [],
      active_conversation_id: null,
      messages: [],
      documents_indexed: 1,
      documents: [
        {
          id: 'doc-1',
          document_name: 'sample_policy.pdf',
          source_type: 'pdf',
          total_pages: 12,
          chunk_count: 24,
        },
      ],
      suggested_questions: DEFAULT_SUGGESTED_QUESTIONS,
      disclaimer: POLICY_DISCLAIMER,
    })

    mockSendPolicyQuestion.mockResolvedValue({
      conversation_id: 'conv-101',
      conversation_title: 'What types of crop losses are covered?',
      user_message_id: 'msg-u-1',
      message_id: 'msg-a-1',
      answer:
        'Policy Facts: Covered causes appear in Section 2 (sample_policy.pdf, Page 3).',
      citations: [
        {
          chunk_id: 'chk-1',
          document_name: 'sample_policy.pdf',
          page_number: 3,
          section_heading: 'Section 2 Coverage',
          similarity: 0.87,
          excerpt: 'Covered events listed under Section 2 require timely notification.',
        },
      ],
      grounded: true,
      retrieved_count: 1,
      documents_indexed: 1,
      model_used: 'gemini-3.5-flash-lite',
      disclaimer: POLICY_DISCLAIMER,
      created_at: '2026-12-17T01:20:00Z',
    })

    mockSubmitPolicyFeedback.mockResolvedValue({
      id: 'fb-1',
      message_id: 'msg-a-1',
      conversation_id: 'conv-101',
      rating: 'helpful',
      comment: null,
    })
  })

  it('displays mandatory disclaimer, suggested questions, grounded answer with citations, and feedback', async () => {
    render(
      <AuthProvider>
        <MemoryRouter initialEntries={['/policy-assistant']}>
          <PolicyAssistantPage />
        </MemoryRouter>
      </AuthProvider>
    )

    await waitFor(() => {
      expect(screen.getByText(POLICY_DISCLAIMER)).toBeInTheDocument()
      expect(screen.getByText('1 document')).toBeInTheDocument()
    })

    for (const q of DEFAULT_SUGGESTED_QUESTIONS) {
      expect(screen.getAllByRole('button', { name: q }).length).toBeGreaterThan(0)
    }

    fireEvent.click(
      screen.getAllByRole('button', { name: 'What crop losses are covered?' })[0]
    )

    await waitFor(() => {
      expect(mockSendPolicyQuestion).toHaveBeenCalledWith(
        {
          message: 'What crop losses are covered?',
          conversationId: null,
        },
        'jwt-farmer-1'
      )
    })

    expect(
      await screen.findByText(/Policy Facts: Covered causes appear in Section 2/i)
    ).toBeInTheDocument()
    expect(screen.getByText(/Source: sample_policy\.pdf/i)).toBeInTheDocument()
    expect(screen.getByText('Page 3')).toBeInTheDocument()
    expect(screen.getByText('Section 2 Coverage')).toBeInTheDocument()
    expect(screen.getByText('Based on Policy Documents')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'Mark answer helpful' }))

    await waitFor(() => {
      expect(mockSubmitPolicyFeedback).toHaveBeenCalledWith(
        { messageId: 'msg-a-1', rating: 'helpful' },
        'jwt-farmer-1'
      )
    })
  })

  it('displays honest error banner when backend or Gemini fails instead of fake answers', async () => {
    mockSendPolicyQuestion.mockRejectedValueOnce(
      new Error('Gemini answer generation failed: service unavailable')
    )

    render(
      <AuthProvider>
        <MemoryRouter initialEntries={['/policy-assistant']}>
          <PolicyAssistantPage />
        </MemoryRouter>
      </AuthProvider>
    )

    await waitFor(() => {
      expect(screen.getByPlaceholderText(/Ask about covered crop losses/i)).toBeInTheDocument()
    })

    const input = screen.getByPlaceholderText(/Ask about covered crop losses/i)
    fireEvent.change(input, { target: { value: 'What exclusions are mentioned in the policy?' } })
    fireEvent.click(screen.getByRole('button', { name: /Send/i }))

    expect(
      await screen.findByText(/Gemini answer generation failed: service unavailable/i)
    ).toBeInTheDocument()
    expect(screen.queryByText(/Based on Policy Documents/i)).not.toBeInTheDocument()
  })
})
