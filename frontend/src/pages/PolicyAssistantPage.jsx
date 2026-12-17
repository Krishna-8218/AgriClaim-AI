import { useEffect, useRef, useState } from 'react'
import {
  AlertTriangle,
  ArrowRight,
  BookOpen,
  FileText,
  Info,
  Loader2,
  MessageSquarePlus,
  Send,
  ShieldAlert,
  Sprout,
  ThumbsDown,
  ThumbsUp,
} from 'lucide-react'
import DashboardLayout from '../components/DashboardLayout'
import { useAuth } from '../context/AuthContext'
import {
  fetchPolicyHistory,
  sendPolicyQuestion,
  submitPolicyFeedback,
} from '../services/policyApi'

export const POLICY_DISCLAIMER =
  'This AI assistant provides explanations based on available insurance policy documents. It does not make insurance decisions or replace official guidance from your insurance provider.'

export const DEFAULT_SUGGESTED_QUESTIONS = [
  'What types of crop losses are covered?',
  'What documents are needed?',
  'What is the process for reporting crop damage?',
  'What does the policy say about drought?',
  'What exclusions are mentioned in the policy?',
]

function CitationList({ citations }) {
  if (!Array.isArray(citations) || citations.length === 0) return null

  return (
    <div className="mt-3.5 space-y-2 border-t border-[#E7E4D9] pt-3">
      <div className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wide text-[#65705F]">
        <BookOpen className="h-3.5 w-3.5 text-[#75896B]" />
        <span>Cited Policy Sources ({citations.length})</span>
      </div>
      <div className="grid gap-2 sm:grid-cols-2">
        {citations.map((cit, idx) => (
          <div
            key={`${cit.chunk_id || cit.document_name}-${idx}`}
            className="rounded-xl border border-[#E7E4D9] bg-[#FAF8F1] p-2.5 text-xs"
          >
            <div className="flex flex-wrap items-center justify-between gap-1.5 font-semibold text-[#344536]">
              <span className="inline-flex items-center gap-1 truncate">
                <FileText className="h-3.5 w-3.5 shrink-0 text-[#75896B]" />
                {cit.document_name}
              </span>
              <span className="rounded-full bg-[#E9E8DC] px-2 py-0.5 text-[10px] font-semibold text-[#344536]">
                {cit.page_number != null ? `Page ${cit.page_number}` : 'Section'}
                {typeof cit.similarity === 'number'
                  ? ` · ${Math.round(cit.similarity * 100)}%`
                  : ''}
              </span>
            </div>
            {cit.section_heading && (
              <p className="mt-1 font-medium text-[#344536]">{cit.section_heading}</p>
            )}
            {cit.excerpt && (
              <p className="mt-1 line-clamp-3 leading-relaxed text-[#65705F]">
                “{cit.excerpt}”
              </p>
            )}
          </div>
        ))}
      </div>
    </div>
  )
}

export default function PolicyAssistantPage() {
  const { session } = useAuth()
  const [conversations, setConversations] = useState([])
  const [activeConversationId, setActiveConversationId] = useState(null)
  const [messages, setMessages] = useState([])
  const [documentsIndexed, setDocumentsIndexed] = useState(null)
  const [documents, setDocuments] = useState([])
  const [suggestedQuestions, setSuggestedQuestions] = useState(
    DEFAULT_SUGGESTED_QUESTIONS
  )
  const [disclaimer, setDisclaimer] = useState(POLICY_DISCLAIMER)

  const [input, setInput] = useState('')
  const [loadingHistory, setLoadingHistory] = useState(true)
  const [sending, setSending] = useState(false)
  const [error, setError] = useState(null)
  const [feedbackBusyId, setFeedbackBusyId] = useState(null)

  const messagesEndRef = useRef(null)

  const loadHistory = async (conversationId = null) => {
    if (!session?.access_token) {
      setLoadingHistory(false)
      return
    }
    setLoadingHistory(true)
    setError(null)
    try {
      const data = await fetchPolicyHistory(session.access_token, conversationId)
      setConversations(data.conversations || [])
      if (conversationId) {
        setActiveConversationId(data.active_conversation_id || null)
        setMessages(data.messages || [])
      }
      setDocumentsIndexed(
        typeof data.documents_indexed === 'number' ? data.documents_indexed : 0
      )
      setDocuments(data.documents || [])
      if (Array.isArray(data.suggested_questions) && data.suggested_questions.length) {
        setSuggestedQuestions(data.suggested_questions)
      }
      if (data.disclaimer) setDisclaimer(data.disclaimer)
    } catch (err) {
      setError(err?.message || 'Unable to load policy assistant history.')
    } finally {
      setLoadingHistory(false)
    }
  }

  useEffect(() => {
    loadHistory(null)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [session?.access_token])

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, sending])

  const handleNewConversation = () => {
    setActiveConversationId(null)
    setMessages([])
    setError(null)
  }

  const handleSelectConversation = async (convId) => {
    if (!convId || convId === activeConversationId) return
    await loadHistory(convId)
  }

  const handleSend = async (questionText = null) => {
    const clean = (questionText ?? input).trim()
    if (!clean || sending || !session?.access_token) return

    setError(null)
    if (questionText == null) setInput('')
    setSending(true)

    const optimisticUserMsg = {
      id: `temp-user-${Date.now()}`,
      role: 'user',
      content: clean,
      created_at: new Date().toISOString(),
    }
    setMessages((prev) => [...prev, optimisticUserMsg])

    try {
      const resp = await sendPolicyQuestion(
        {
          message: clean,
          conversationId: activeConversationId,
        },
        session.access_token
      )

      setActiveConversationId(resp.conversation_id)
      setDocumentsIndexed(resp.documents_indexed)
      if (resp.disclaimer) setDisclaimer(resp.disclaimer)

      const assistantMsg = {
        id: resp.message_id,
        conversation_id: resp.conversation_id,
        role: 'assistant',
        content: resp.answer,
        citations: resp.citations || [],
        grounded: Boolean(resp.grounded),
        retrieved_count: resp.retrieved_count || 0,
        model_name: resp.model_used,
        created_at: resp.created_at || new Date().toISOString(),
        feedback: null,
      }

      setMessages((prev) => [
        ...prev.map((m) =>
          m.id === optimisticUserMsg.id && resp.user_message_id
            ? { ...m, id: resp.user_message_id }
            : m
        ),
        assistantMsg,
      ])

      try {
        const refreshed = await fetchPolicyHistory(
          session.access_token,
          resp.conversation_id
        )
        setConversations(refreshed.conversations || [])
      } catch {
        // Ignore background refresh error
      }
    } catch (err) {
      setMessages((prev) => prev.filter((m) => m.id !== optimisticUserMsg.id))
      if (questionText == null) setInput(clean)
      setError(
        err?.message ||
          'Policy assistant failed to respond. Please check backend connectivity and try again.'
      )
    } finally {
      setSending(false)
    }
  }

  const handleFeedback = async (messageId, rating) => {
    if (!session?.access_token || !messageId || feedbackBusyId) return
    setFeedbackBusyId(messageId)
    try {
      const saved = await submitPolicyFeedback(
        { messageId, rating },
        session.access_token
      )
      setMessages((prev) =>
        prev.map((m) =>
          m.id === messageId
            ? {
                ...m,
                feedback: { rating: saved.rating, comment: saved.comment || null },
              }
            : m
        )
      )
    } catch (err) {
      setError(err?.message || 'Could not save feedback.')
    } finally {
      setFeedbackBusyId(null)
    }
  }

  return (
    <DashboardLayout
      title="Policy Assistant"
      subtitle="Ask anything about crop insurance policies, covered losses, documentation, and exclusions"
      actions={
        <button
          type="button"
          onClick={handleNewConversation}
          className="inline-flex items-center gap-2 rounded-xl bg-[#75896B] px-4 py-2 text-xs font-medium text-white shadow-2xs transition hover:bg-[#66785D] sm:text-sm"
        >
          <MessageSquarePlus className="h-4 w-4" />
          New Conversation
        </button>
      }
    >
      <div className="grid gap-5 lg:grid-cols-12">
        {/* Main Conversation Column */}
        <section className="flex min-h-[580px] flex-col rounded-2xl border border-[#E7E4D9] bg-white shadow-[0_1px_3px_rgba(52,69,54,0.03)] lg:col-span-8">
          {/* Mandatory Policy Disclaimer Banner */}
          <div className="flex items-start gap-2.5 border-b border-[#E7E4D9] bg-[#FAF8F1] px-5 py-3 text-xs text-[#65705F] sm:rounded-t-2xl">
            <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-[#B9785E]" />
            <p className="leading-relaxed">{disclaimer}</p>
          </div>

          {error && (
            <div className="mx-5 mt-3 flex items-start gap-2 rounded-xl border border-[#B9785E] bg-[#FDF6F3] px-3.5 py-2.5 text-xs text-[#344536]">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-[#B9785E]" />
              <span>{error}</span>
            </div>
          )}

          {/* Conversation Thread */}
          <div className="flex-1 space-y-4 overflow-y-auto p-5 sm:p-6">
            {messages.length === 0 ? (
              <div className="mx-auto max-w-lg py-10 text-center">
                <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-[#87977A] text-white">
                  <Sprout className="h-6 w-6" />
                </div>
                <h2 className="font-heading mt-4 text-xl font-semibold text-[#344536]">
                  Ask About Your Crop Insurance Policy
                </h2>
                <p className="mt-2 text-sm leading-relaxed text-[#65705F]">
                  Answers are grounded strictly in uploaded policy documents with inline
                  page citations. Pick a suggested question on the right or type your own below.
                </p>
              </div>
            ) : (
              messages.map((msg) => {
                const isUser = msg.role === 'user'
                return (
                  <div
                    key={msg.id}
                    className={`flex ${isUser ? 'justify-end' : 'justify-start'}`}
                  >
                    <div
                      className={`max-w-[92%] rounded-2xl px-4 py-3.5 sm:max-w-[85%] ${
                        isUser
                          ? 'bg-[#E9E8DC] text-[#344536]'
                          : 'border border-[#E7E4D9] bg-white text-[#344536] shadow-[0_1px_2px_rgba(52,69,54,0.03)]'
                      }`}
                    >
                      {!isUser && (
                        <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                          <span className="inline-flex items-center gap-2 text-xs font-semibold text-[#344536]">
                            <span className="flex h-6 w-6 items-center justify-center rounded-lg bg-[#87977A] text-white">
                              <Sprout className="h-3.5 w-3.5" />
                            </span>
                            Policy Assistant
                          </span>
                          <span
                            className={`rounded-full border px-2.5 py-0.5 text-[10px] font-medium ${
                              msg.grounded
                                ? 'border-[#A9B69A] bg-[#FAF8F1] text-[#344536]'
                                : 'border-[#B9785E]/50 bg-[#FDF9F5] text-[#B9785E]'
                            }`}
                          >
                            {msg.grounded
                              ? 'Grounded in Policy Sources'
                              : 'Insufficient Policy Match'}
                          </span>
                        </div>
                      )}

                      <div className="whitespace-pre-wrap text-sm leading-relaxed">
                        {msg.content}
                      </div>

                      {!isUser && <CitationList citations={msg.citations} />}

                      {!isUser && (
                        <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-[#E7E4D9] pt-2.5 text-[11px] text-[#65705F]">
                          <span className="inline-flex items-center gap-1">
                            <Info className="h-3 w-3" />
                            Advisory explanation only — verify with your insurer.
                          </span>

                          <div className="flex items-center gap-1.5">
                            <span>Helpful?</span>
                            <button
                              type="button"
                              aria-label="Mark answer helpful"
                              disabled={feedbackBusyId === msg.id}
                              onClick={() => handleFeedback(msg.id, 'helpful')}
                              className={`rounded-lg border p-1 transition ${
                                msg.feedback?.rating === 'helpful'
                                  ? 'border-[#75896B] bg-[#E9E8DC] text-[#344536]'
                                  : 'border-[#E7E4D9] text-[#65705F] hover:bg-[#FAF8F1]'
                              }`}
                            >
                              <ThumbsUp className="h-3.5 w-3.5" />
                            </button>
                            <button
                              type="button"
                              aria-label="Mark answer not helpful"
                              disabled={feedbackBusyId === msg.id}
                              onClick={() => handleFeedback(msg.id, 'not_helpful')}
                              className={`rounded-lg border p-1 transition ${
                                msg.feedback?.rating === 'not_helpful'
                                  ? 'border-[#B9785E] bg-[#FDF6F3] text-[#B9785E]'
                                  : 'border-[#E7E4D9] text-[#65705F] hover:bg-[#FAF8F1]'
                              }`}
                            >
                              <ThumbsDown className="h-3.5 w-3.5" />
                            </button>
                          </div>
                        </div>
                      )}
                    </div>
                  </div>
                )
              })
            )}

            {sending && (
              <div className="flex justify-start">
                <div className="inline-flex items-center gap-2 rounded-2xl border border-[#E7E4D9] bg-[#FAF8F1] px-4 py-3 text-xs font-medium text-[#344536]">
                  <Loader2 className="h-4 w-4 animate-spin text-[#75896B]" />
                  Searching policy documents and generating grounded explanation...
                </div>
              </div>
            )}
            <div ref={messagesEndRef} />
          </div>

          {/* Chat Composer */}
          <form
            onSubmit={(e) => {
              e.preventDefault()
              handleSend()
            }}
            className="flex items-center gap-2.5 border-t border-[#E7E4D9] bg-[#FAF8F1]/60 p-4 sm:rounded-b-2xl sm:px-5"
          >
            <input
              type="text"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder="Ask about crop insurance coverage, exclusions, documents, or reporting steps..."
              disabled={sending}
              className="flex-1 rounded-xl border border-[#E7E4D9] bg-white px-4 py-2.5 text-sm text-[#344536] placeholder:text-[#65705F]/75 focus:border-[#87977A] focus:outline-none"
            />
            <button
              type="submit"
              disabled={sending || input.trim().length < 2}
              className="inline-flex items-center gap-2 rounded-xl bg-[#75896B] px-4 py-2.5 text-sm font-medium text-white transition hover:bg-[#66785D] disabled:cursor-not-allowed disabled:opacity-50"
            >
              {sending ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <Send className="h-4 w-4" />
              )}
              <span className="hidden sm:inline">Send</span>
            </button>
          </form>
        </section>

        {/* Right Side Column: Suggested Questions, Policy Knowledge Base & History */}
        <aside className="space-y-5 lg:col-span-4">
          {/* Try Asking Card */}
          <div className="rounded-2xl border border-[#E7E4D9] bg-white p-5 shadow-[0_1px_3px_rgba(52,69,54,0.03)]">
            <h2 className="font-heading text-base font-semibold text-[#344536]">
              Try asking
            </h2>
            <p className="mt-1 text-xs text-[#65705F]">
              Click any common farmer question to search indexed policy documents:
            </p>
            <div className="mt-3.5 space-y-2">
              {suggestedQuestions.map((q) => (
                <button
                  key={q}
                  type="button"
                  onClick={() => handleSend(q)}
                  disabled={sending}
                  className="flex w-full items-center justify-between gap-2 rounded-xl border border-[#E7E4D9] bg-[#FAF8F1] px-3.5 py-2.5 text-left text-xs font-medium text-[#344536] transition hover:border-[#87977A] hover:bg-[#E9E8DC]/50 disabled:opacity-50"
                >
                  <span>{q}</span>
                  <ArrowRight className="h-3.5 w-3.5 shrink-0 text-[#75896B]" />
                </button>
              ))}
            </div>
          </div>

          {/* Indexed Policy Documents Status */}
          <div className="rounded-2xl border border-[#E7E4D9] bg-white p-5 shadow-[0_1px_3px_rgba(52,69,54,0.03)]">
            <div className="flex items-center justify-between gap-2">
              <h2 className="font-heading text-base font-semibold text-[#344536]">
                Policy Documents
              </h2>
              <span
                className={`rounded-full px-2.5 py-0.5 text-[11px] font-medium ${
                  documentsIndexed > 0
                    ? 'bg-[#E9E8DC] text-[#344536]'
                    : 'bg-[#FDF9F5] text-[#B9785E]'
                }`}
              >
                {documentsIndexed == null
                  ? 'Checking...'
                  : `${documentsIndexed} document${documentsIndexed === 1 ? '' : 's'}`}
              </span>
            </div>

            {documentsIndexed === 0 ? (
              <p className="mt-2.5 text-xs leading-relaxed text-[#65705F]">
                No policy documents are indexed yet. Upload and ingest your crop
                insurance PDF, DOCX, or TXT files before asking policy questions.
              </p>
            ) : documents.length > 0 ? (
              <ul className="mt-3 space-y-1.5">
                {documents.map((doc) => (
                  <li
                    key={doc.id}
                    className="flex items-center justify-between rounded-xl border border-[#E7E4D9] bg-[#FAF8F1] px-3 py-2 text-xs text-[#344536]"
                  >
                    <span className="truncate font-medium">{doc.document_name}</span>
                    <span className="ml-2 shrink-0 text-[11px] text-[#65705F]">
                      {doc.total_pages}p
                    </span>
                  </li>
                ))}
              </ul>
            ) : null}
          </div>

          {/* Past Conversations */}
          <div className="rounded-2xl border border-[#E7E4D9] bg-white p-5 shadow-[0_1px_3px_rgba(52,69,54,0.03)]">
            <div className="mb-3 flex items-center justify-between">
              <h2 className="font-heading text-base font-semibold text-[#344536]">
                Recent Chats
              </h2>
              <button
                type="button"
                onClick={handleNewConversation}
                className="text-xs font-semibold text-[#75896B] hover:text-[#344536]"
              >
                + New
              </button>
            </div>

            {loadingHistory && conversations.length === 0 ? (
              <div className="flex items-center gap-2 py-4 text-xs text-[#65705F]">
                <Loader2 className="h-4 w-4 animate-spin text-[#75896B]" />
                Loading history...
              </div>
            ) : conversations.length === 0 ? (
              <p className="py-2 text-xs text-[#65705F]">
                No saved conversations yet.
              </p>
            ) : (
              <div className="max-h-56 space-y-1.5 overflow-y-auto pr-1">
                {conversations.map((conv) => {
                  const isActive = conv.id === activeConversationId
                  return (
                    <button
                      key={conv.id}
                      type="button"
                      onClick={() => handleSelectConversation(conv.id)}
                      className={`w-full rounded-xl border px-3 py-2 text-left transition ${
                        isActive
                          ? 'border-[#87977A] bg-[#E9E8DC]/70 text-[#344536]'
                          : 'border-[#E7E4D9] bg-[#FAF8F1] text-[#65705F] hover:bg-[#E9E8DC]/40 hover:text-[#344536]'
                      }`}
                    >
                      <p className="truncate text-xs font-semibold">{conv.title}</p>
                      <p className="mt-0.5 text-[11px] opacity-80">
                        {new Date(conv.updated_at || conv.created_at).toLocaleDateString()}
                      </p>
                    </button>
                  )
                })}
              </div>
            )}
          </div>
        </aside>
      </div>
    </DashboardLayout>
  )
}
