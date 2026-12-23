import { useEffect, useMemo, useRef, useState } from 'react'
import {
  AlertTriangle,
  ArrowRight,
  BookOpen,
  FileText,
  Info,
  Loader2,
  MessageSquarePlus,
  Mic,
  Send,
  ShieldAlert,
  Sprout,
  Square,
  ThumbsDown,
  ThumbsUp,
  Volume2,
} from 'lucide-react'
import DashboardLayout from '../components/DashboardLayout'
import { useAuth } from '../context/AuthContext'
import { useLanguage } from '../context/LanguageContext'
import {
  fetchPolicyHistory,
  sendPolicyQuestion,
  submitPolicyFeedback,
} from '../services/policyApi'
import {
  isSpeechSynthesisSupported,
  speakText,
  stopSpeaking,
} from '../utils/speech'

export const POLICY_DISCLAIMER =
  'This helper explains rules found in your uploaded crop insurance documents. It does not approve claims or replace official guidance from your insurer.'

export const DEFAULT_SUGGESTED_QUESTIONS = [
  'What crop losses are covered?',
  'What documents do I need for a claim?',
  'How do I report crop damage on time?',
  'What does my policy say about drought?',
]

function CitationList({ citations, t }) {
  if (!Array.isArray(citations) || citations.length === 0) return null

  return (
    <div className="mt-3.5 space-y-2 border-t border-[#e5e7eb] pt-3 dark:border-[#2a332a]">
      <div className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wide text-[#556254] dark:text-[#a8b5a6]">
        <BookOpen className="h-3.5 w-3.5 text-[#2d5016] dark:text-[#86efac]" />
        <span>
          {t('policy.citedSources')} ({citations.length})
        </span>
      </div>
      <div className="grid gap-2 sm:grid-cols-2">
        {citations.map((cit, idx) => (
          <div
            key={`${cit.chunk_id || cit.document_name}-${idx}`}
            className="rounded-xl border border-[#e5e7eb] bg-[#f9fafb] p-2.5 text-xs dark:border-[#2a332a] dark:bg-[#111311]"
          >
            <div className="flex flex-wrap items-center justify-between gap-1.5 font-semibold text-[#1f291e] dark:text-white">
              <span className="inline-flex items-center gap-1 truncate">
                <FileText className="h-3.5 w-3.5 shrink-0 text-[#2d5016] dark:text-[#86efac]" />
                {t('policy.sourcePrefix')} {cit.document_name}
              </span>
              <span className="rounded-full bg-[#f4e4bc] px-2 py-0.5 text-[10px] font-semibold text-[#8a6d3b] dark:bg-[#166534] dark:text-white">
                {cit.page_number != null
                  ? `${t('policy.pageWord')} ${cit.page_number}`
                  : t('policy.sectionWord')}
              </span>
            </div>
            {cit.section_heading && (
              <p className="mt-1 font-medium text-[#1f291e] dark:text-white">
                {cit.section_heading}
              </p>
            )}
            {cit.excerpt && (
              <p className="mt-1 line-clamp-3 leading-relaxed text-[#556254] dark:text-[#a8b5a6]">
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
  const { language, speechLocale, t } = useLanguage()

  const [conversations, setConversations] = useState([])
  const [activeConversationId, setActiveConversationId] = useState(null)
  const [messages, setMessages] = useState([])
  const [documentsIndexed, setDocumentsIndexed] = useState(null)
  const [documents, setDocuments] = useState([])

  const [input, setInput] = useState('')
  const [loadingHistory, setLoadingHistory] = useState(true)
  const [sending, setSending] = useState(false)
  const [error, setError] = useState(null)
  const [feedbackBusyId, setFeedbackBusyId] = useState(null)
  const [speakingMsgId, setSpeakingMsgId] = useState(null)
  const [voiceListening, setVoiceListening] = useState(false)

  const messagesEndRef = useRef(null)
  const micRecognitionRef = useRef(null)

  const ttsSupported = isSpeechSynthesisSupported()
  const SpeechRecognitionImpl =
    typeof window !== 'undefined'
      ? window.SpeechRecognition || window.webkitSpeechRecognition
      : null
  const sttSupported = Boolean(SpeechRecognitionImpl)

  const suggestedQuestions = useMemo(
    () => [
      t('policy.suggestedQ1'),
      t('policy.suggestedQ2'),
      t('policy.suggestedQ3'),
      t('policy.suggestedQ4'),
    ],
    [t]
  )

  const disclaimer = t('policy.disclaimer')

  useEffect(() => {
    stopSpeaking()
    setSpeakingMsgId(null)
    return () => {
      stopSpeaking()
      if (micRecognitionRef.current) {
        try {
          micRecognitionRef.current.stop()
        } catch {
          // Ignore cleanup errors
        }
      }
    }
  }, [speechLocale])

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
    } catch (err) {
      setError(err?.message || t('policy.loadingHistory'))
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
    stopSpeaking()
    setSpeakingMsgId(null)
    setActiveConversationId(null)
    setMessages([])
    setError(null)
  }

  const handleSelectConversation = async (convId) => {
    if (!convId || convId === activeConversationId) return
    stopSpeaking()
    setSpeakingMsgId(null)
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
          ...(language && language !== 'en' ? { language } : {}),
        },
        session.access_token
      )

      setActiveConversationId(resp.conversation_id)
      setDocumentsIndexed(resp.documents_indexed)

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
          'Insurance Helper could not answer right now. Please try again.'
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

  const handleToggleSpeakMessage = (msg) => {
    if (!ttsSupported) {
      setError(t('common.voiceUnavailable'))
      return
    }
    if (speakingMsgId === msg.id) {
      stopSpeaking()
      setSpeakingMsgId(null)
      return
    }

    setError(null)
    const res = speakText(msg.content, speechLocale, {
      onStart: () => setSpeakingMsgId(msg.id),
      onEnd: () => setSpeakingMsgId(null),
      onError: (reason) => {
        setSpeakingMsgId(null)
        setError(
          reason === 'missing-voice'
            ? t('common.voiceMissingPack')
            : t('common.voiceUnavailable')
        )
      },
    })
    if (!res.started && res.reason === 'unsupported') {
      setError(t('common.voiceUnavailable'))
    }
  }

  const handleToggleMicInput = () => {
    if (!sttSupported) return
    if (voiceListening && micRecognitionRef.current) {
      try {
        micRecognitionRef.current.stop()
      } catch {
        // Ignore stop errors
      }
      setVoiceListening(false)
      return
    }

    const recognition = new SpeechRecognitionImpl()
    recognition.lang = speechLocale
    recognition.interimResults = false
    recognition.maxAlternatives = 1
    micRecognitionRef.current = recognition

    recognition.onstart = () => setVoiceListening(true)
    recognition.onresult = (event) => {
      const spoken = (event?.results?.[0]?.[0]?.transcript || '').trim()
      if (spoken) {
        setInput((prev) => (prev ? `${prev} ${spoken}` : spoken))
      }
    }
    recognition.onerror = (event) => {
      if (event?.error === 'not-allowed') {
        setError(t('voice.micDenied'))
      }
      setVoiceListening(false)
    }
    recognition.onend = () => setVoiceListening(false)

    try {
      recognition.start()
    } catch {
      setVoiceListening(false)
    }
  }

  return (
    <DashboardLayout
      title={t('policy.title')}
      subtitle={t('policy.subtitle')}
      actions={
        <button
          type="button"
          onClick={handleNewConversation}
          className="inline-flex items-center gap-2 rounded-xl bg-[#2d5016] px-4 py-2 text-xs font-semibold text-white shadow-xs transition hover:bg-[#234010] sm:text-sm dark:bg-[#166534]"
        >
          <MessageSquarePlus className="h-4 w-4" />
          {t('policy.newConversation')}
        </button>
      }
    >
      <div className="grid gap-5 lg:grid-cols-12">
        {/* Main Conversation Column */}
        <section className="flex min-h-[580px] flex-col rounded-2xl border border-[#e5e7eb] bg-white shadow-xs dark:border-[#2a332a] dark:bg-[#181c18] lg:col-span-8">
          <div className="flex items-start gap-2.5 border-b border-[#e5e7eb] bg-[#f4e4bc]/45 px-5 py-3 text-xs text-[#8a6d3b] sm:rounded-t-2xl dark:border-[#2a332a] dark:bg-[#111311] dark:text-[#fde68a]">
            <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0" />
            <p className="leading-relaxed">{disclaimer}</p>
          </div>

          {error && (
            <div className="mx-5 mt-3 flex items-start gap-2 rounded-xl border border-[#8b4513]/45 bg-[#fdf6f3] px-3.5 py-2.5 text-xs text-[#1f291e] dark:border-[#f87171]/40 dark:bg-[#221616] dark:text-white">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-[#8b4513] dark:text-[#fca5a5]" />
              <span>{error}</span>
            </div>
          )}

          {/* Conversation Thread */}
          <div className="flex-1 space-y-4 overflow-y-auto p-5 sm:p-6">
            {messages.length === 0 ? (
              <div className="mx-auto max-w-lg py-8 text-center">
                <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-[#2d5016] text-white dark:bg-[#166534]">
                  <Sprout className="h-6 w-6" />
                </div>
                <h2 className="font-heading mt-4 text-xl font-bold text-[#1f291e] dark:text-white">
                  {t('policy.emptyHeading')}
                </h2>
                <p className="mt-2 text-sm leading-relaxed text-[#556254] dark:text-[#a8b5a6]">
                  {t('policy.emptyDesc')}
                </p>
                <div className="mt-5 flex flex-wrap justify-center gap-2">
                  {suggestedQuestions.map((q) => (
                    <button
                      key={`chip-${q}`}
                      type="button"
                      onClick={() => handleSend(q)}
                      disabled={sending}
                      className="rounded-full border border-[#e5e7eb] bg-[#f9fafb] px-3.5 py-1.5 text-xs font-medium text-[#2d5016] transition hover:border-[#2d5016] hover:bg-[#f4e4bc]/40 dark:border-[#2a332a] dark:bg-[#111311] dark:text-[#86efac]"
                    >
                      {q}
                    </button>
                  ))}
                </div>
              </div>
            ) : (
              messages.map((msg) => {
                const isUser = msg.role === 'user'
                const msgSpeaking = speakingMsgId === msg.id
                return (
                  <div
                    key={msg.id}
                    className={`flex ${isUser ? 'justify-end' : 'justify-start'}`}
                  >
                    <div
                      className={`max-w-[92%] rounded-2xl px-4 py-3.5 sm:max-w-[85%] ${
                        isUser
                          ? 'bg-[#2d5016] text-white dark:bg-[#166534]'
                          : 'border border-[#e5e7eb] bg-white text-[#1f291e] shadow-2xs dark:border-[#2a332a] dark:bg-[#111311] dark:text-white'
                      }`}
                    >
                      {!isUser && (
                        <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                          <span className="inline-flex items-center gap-2 text-xs font-semibold text-[#1f291e] dark:text-white">
                            <span className="flex h-6 w-6 items-center justify-center rounded-lg bg-[#2d5016] text-white dark:bg-[#166534]">
                              <Sprout className="h-3.5 w-3.5" />
                            </span>
                            {t('policy.assistantBadge')}
                          </span>
                          <div className="flex items-center gap-2">
                            <button
                              type="button"
                              onClick={() => handleToggleSpeakMessage(msg)}
                              disabled={!ttsSupported}
                              aria-pressed={msgSpeaking}
                              title={
                                !ttsSupported
                                  ? t('common.voiceUnavailable')
                                  : msgSpeaking
                                    ? t('common.stopListening')
                                    : t('common.listen')
                              }
                              className={`inline-flex items-center gap-1 rounded-lg border px-2 py-0.5 text-[11px] font-medium transition disabled:cursor-not-allowed disabled:opacity-45 ${
                                msgSpeaking
                                  ? 'border-[#8b4513] bg-[#fdf6f3] text-[#8b4513] dark:border-[#fde68a] dark:bg-[#181c18] dark:text-[#fde68a]'
                                  : 'border-[#e5e7eb] bg-[#f9fafb] text-[#1f291e] hover:bg-white dark:border-[#2a332a] dark:bg-[#181c18] dark:text-white'
                              }`}
                            >
                              {msgSpeaking ? (
                                <>
                                  <Square className="h-3 w-3 fill-current" />
                                  <span>{t('common.stopListening')}</span>
                                </>
                              ) : (
                                <>
                                  <Volume2 className="h-3 w-3 text-[#2d5016] dark:text-[#86efac]" />
                                  <span>{t('common.listen')}</span>
                                </>
                              )}
                            </button>
                            <span
                              className={`rounded-full border px-2.5 py-0.5 text-[10px] font-semibold ${
                                msg.grounded
                                  ? 'border-[#2d5016]/30 bg-[#f9fafb] text-[#2d5016] dark:border-[#86efac]/35 dark:bg-[#181c18] dark:text-[#86efac]'
                                  : 'border-[#e5c983] bg-[#f4e4bc]/50 text-[#8a6d3b] dark:border-[#fde68a]/35 dark:bg-[#181c18] dark:text-[#fde68a]'
                              }`}
                            >
                              {msg.grounded
                                ? t('policy.groundedBadge')
                                : t('policy.insufficientBadge')}
                            </span>
                          </div>
                        </div>
                      )}

                      <div className="whitespace-pre-wrap text-sm leading-relaxed">
                        {msg.content}
                      </div>

                      {!isUser && <CitationList citations={msg.citations} t={t} />}

                      {!isUser && (
                        <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-[#e5e7eb] pt-2.5 text-[11px] text-[#556254] dark:border-[#2a332a] dark:text-[#a8b5a6]">
                          <span className="inline-flex items-center gap-1">
                            <Info className="h-3 w-3" />
                            {t('policy.advisoryFooter')}
                          </span>

                          <div className="flex items-center gap-1.5">
                            <span>{t('policy.helpfulPrompt')}</span>
                            <button
                              type="button"
                              aria-label={t('policy.helpfulAria')}
                              disabled={feedbackBusyId === msg.id}
                              onClick={() => handleFeedback(msg.id, 'helpful')}
                              className={`rounded-lg border p-1 transition ${
                                msg.feedback?.rating === 'helpful'
                                  ? 'border-[#2d5016] bg-[#f4e4bc]/60 text-[#2d5016] dark:border-[#86efac] dark:bg-[#166534] dark:text-white'
                                  : 'border-[#e5e7eb] text-[#556254] hover:bg-[#f9fafb] dark:border-[#2a332a] dark:text-[#a8b5a6]'
                              }`}
                            >
                              <ThumbsUp className="h-3.5 w-3.5" />
                            </button>
                            <button
                              type="button"
                              aria-label={t('policy.notHelpfulAria')}
                              disabled={feedbackBusyId === msg.id}
                              onClick={() => handleFeedback(msg.id, 'not_helpful')}
                              className={`rounded-lg border p-1 transition ${
                                msg.feedback?.rating === 'not_helpful'
                                  ? 'border-[#8b4513] bg-[#fdf6f3] text-[#8b4513] dark:border-[#fca5a5]'
                                  : 'border-[#e5e7eb] text-[#556254] hover:bg-[#f9fafb] dark:border-[#2a332a] dark:text-[#a8b5a6]'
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
                <div className="inline-flex items-center gap-2 rounded-2xl border border-[#e5e7eb] bg-[#f9fafb] px-4 py-3 text-xs font-medium text-[#1f291e] dark:border-[#2a332a] dark:bg-[#111311] dark:text-white">
                  <Loader2 className="h-4 w-4 animate-spin text-[#2d5016] dark:text-[#86efac]" />
                  {t('policy.searchingMsg')}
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
            className="flex items-center gap-2.5 border-t border-[#e5e7eb] bg-[#f9fafb] p-4 sm:rounded-b-2xl sm:px-5 dark:border-[#2a332a] dark:bg-[#111311]"
          >
            <input
              type="text"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder={t('policy.inputPlaceholder')}
              disabled={sending}
              className="flex-1 rounded-xl border border-[#e5e7eb] bg-white px-4 py-2.5 text-sm text-[#1f291e] placeholder:text-[#556254]/75 focus:border-[#2d5016] focus:outline-none dark:border-[#2a332a] dark:bg-[#181c18] dark:text-white"
            />
            {sttSupported && (
              <button
                type="button"
                onClick={handleToggleMicInput}
                disabled={sending}
                aria-label={t('policy.speakQuestion')}
                title={
                  voiceListening
                    ? t('policy.listeningQuestion')
                    : t('policy.speakQuestion')
                }
                className={`inline-flex items-center justify-center rounded-xl border p-2.5 transition disabled:opacity-50 ${
                  voiceListening
                    ? 'border-[#8b4513] bg-[#8b4513] text-white'
                    : 'border-[#e5e7eb] bg-white text-[#1f291e] hover:bg-[#f9fafb] dark:border-[#2a332a] dark:bg-[#181c18] dark:text-white'
                }`}
              >
                <Mic className={`h-4 w-4 ${voiceListening ? 'animate-pulse' : ''}`} />
              </button>
            )}
            <button
              type="submit"
              disabled={sending || input.trim().length < 2}
              className="inline-flex items-center gap-2 rounded-xl bg-[#2d5016] px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-[#234010] disabled:cursor-not-allowed disabled:opacity-50 dark:bg-[#166534]"
            >
              {sending ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <Send className="h-4 w-4" />
              )}
              <span className="hidden sm:inline">{t('policy.sendBtn')}</span>
            </button>
          </form>
        </section>

        {/* Right Side Column */}
        <aside className="space-y-5 lg:col-span-4">
          <div className="rounded-2xl border border-[#e5e7eb] bg-white p-5 shadow-xs dark:border-[#2a332a] dark:bg-[#181c18]">
            <h2 className="font-heading text-base font-bold text-[#1f291e] dark:text-white">
              {t('policy.tryAskingTitle')}
            </h2>
            <p className="mt-1 text-xs text-[#556254] dark:text-[#a8b5a6]">
              {t('policy.tryAskingDesc')}
            </p>
            <div className="mt-3.5 space-y-2">
              {suggestedQuestions.map((q) => (
                <button
                  key={q}
                  type="button"
                  onClick={() => handleSend(q)}
                  disabled={sending}
                  className="flex w-full items-center justify-between gap-2 rounded-xl border border-[#e5e7eb] bg-[#f9fafb] px-3.5 py-2.5 text-left text-xs font-medium text-[#1f291e] transition hover:border-[#2d5016] hover:bg-[#f4e4bc]/30 disabled:opacity-50 dark:border-[#2a332a] dark:bg-[#111311] dark:text-white dark:hover:border-[#86efac]"
                >
                  <span>{q}</span>
                  <ArrowRight className="h-3.5 w-3.5 shrink-0 text-[#2d5016] dark:text-[#86efac]" />
                </button>
              ))}
            </div>
          </div>

          <div className="rounded-2xl border border-[#e5e7eb] bg-white p-5 shadow-xs dark:border-[#2a332a] dark:bg-[#181c18]">
            <div className="flex items-center justify-between gap-2">
              <h2 className="font-heading text-base font-bold text-[#1f291e] dark:text-white">
                {t('policy.policyDocsTitle')}
              </h2>
              <span
                className={`rounded-full px-2.5 py-0.5 text-[11px] font-semibold ${
                  documentsIndexed > 0
                    ? 'bg-[#f4e4bc] text-[#8a6d3b] dark:bg-[#166534] dark:text-white'
                    : 'bg-[#fdf6f3] text-[#8b4513] dark:bg-[#221616] dark:text-[#fca5a5]'
                }`}
              >
                {documentsIndexed == null
                  ? t('policy.checkingDocs')
                  : `${documentsIndexed} ${
                      documentsIndexed === 1
                        ? t('policy.docSingular')
                        : t('policy.docPlural')
                    }`}
              </span>
            </div>

            {documentsIndexed === 0 ? (
              <p className="mt-2.5 text-xs leading-relaxed text-[#556254] dark:text-[#a8b5a6]">
                {t('policy.noDocsNotice')}
              </p>
            ) : documents.length > 0 ? (
              <ul className="mt-3 space-y-1.5">
                {documents.map((doc) => (
                  <li
                    key={doc.id}
                    className="flex items-center justify-between rounded-xl border border-[#e5e7eb] bg-[#f9fafb] px-3 py-2 text-xs text-[#1f291e] dark:border-[#2a332a] dark:bg-[#111311] dark:text-white"
                  >
                    <span className="truncate font-medium">{doc.document_name}</span>
                    <span className="ml-2 shrink-0 text-[11px] text-[#556254] dark:text-[#a8b5a6]">
                      {doc.total_pages}p
                    </span>
                  </li>
                ))}
              </ul>
            ) : null}
          </div>

          <div className="rounded-2xl border border-[#e5e7eb] bg-white p-5 shadow-xs dark:border-[#2a332a] dark:bg-[#181c18]">
            <div className="mb-3 flex items-center justify-between">
              <h2 className="font-heading text-base font-bold text-[#1f291e] dark:text-white">
                {t('policy.recentChatsTitle')}
              </h2>
              <button
                type="button"
                onClick={handleNewConversation}
                className="text-xs font-semibold text-[#2d5016] hover:underline dark:text-[#86efac]"
              >
                {t('policy.newChatShort')}
              </button>
            </div>

            {loadingHistory && conversations.length === 0 ? (
              <div className="flex items-center gap-2 py-4 text-xs text-[#556254] dark:text-[#a8b5a6]">
                <Loader2 className="h-4 w-4 animate-spin text-[#2d5016] dark:text-[#86efac]" />
                {t('policy.loadingHistory')}
              </div>
            ) : conversations.length === 0 ? (
              <p className="py-2 text-xs text-[#556254] dark:text-[#a8b5a6]">
                {t('policy.noChatsYet')}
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
                          ? 'border-[#2d5016] bg-[#f4e4bc]/40 text-[#1f291e] dark:border-[#86efac] dark:bg-[#166534]/35 dark:text-white'
                          : 'border-[#e5e7eb] bg-[#f9fafb] text-[#556254] hover:bg-white hover:text-[#1f291e] dark:border-[#2a332a] dark:bg-[#111311] dark:text-[#a8b5a6]'
                      }`}
                    >
                      <p className="truncate text-xs font-semibold">{conv.title}</p>
                      <p className="mt-0.5 text-[11px] opacity-80">
                        {new Date(conv.updated_at || conv.created_at).toLocaleDateString(
                          speechLocale
                        )}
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
