"""RAG retrieval, Gemini grounded policy Q&A generation, conversation persistence, and safety guardrails."""

from __future__ import annotations

import logging
import threading
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from google import genai
from google.genai import types

from app.core.config import BackendSettings, get_settings
from app.services.policy_ingestion import format_pgvector
from app.services.supabase_service import (
    SupabaseNotConfiguredError,
    SupabaseService,
    get_supabase_service,
)

logger = logging.getLogger(__name__)

POLICY_ASSISTANT_DISCLAIMER = (
    "This AI assistant provides explanations based on available insurance policy documents. "
    "It does not make insurance decisions or replace official guidance from your insurance provider."
)

SUGGESTED_POLICY_QUESTIONS: tuple[str, ...] = (
    "What types of crop losses are covered?",
    "What documents are needed?",
    "What is the process for reporting crop damage?",
    "What does the policy say about drought?",
    "What exclusions are mentioned in the policy?",
)


class GeminiNotConfiguredError(RuntimeError):
    """Raised when GEMINI_API_KEY is missing or unset."""


class GeminiServiceError(RuntimeError):
    """Raised when Gemini embedding or generation fails."""


class PolicyStorageError(RuntimeError):
    """Raised when Supabase pgvector tables or RPC functions are unavailable."""


@dataclass(frozen=True)
class RetrievedCitation:
    chunk_id: str
    document_name: str
    page_number: int | None
    section_heading: str | None
    similarity: float
    excerpt: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "chunk_id": self.chunk_id,
            "document_name": self.document_name,
            "page_number": self.page_number,
            "section_heading": self.section_heading,
            "similarity": round(float(self.similarity), 4),
            "excerpt": self.excerpt,
        }


_SYSTEM_INSTRUCTION = """You are AgriClaim AI's Crop Insurance Policy Assistant helping farmers understand their insurance documents in clear, simple language.

STRICT GROUNDING & SAFETY RULES:
1. Answer ONLY using facts explicitly stated in the provided [Source N] policy document excerpts. Never invent, guess, extrapolate, or assume policy clauses, deadlines, coverage limits, deductibles, or compensation percentages.
2. Distinguish clearly between:
   - **Policy Facts**: direct rules, terms, requirements, and exclusions from the retrieved excerpts, always citing `(Document Name, Page N)` inline.
   - **Plain-Language Explanation**: simple clarification of what those cited words mean in everyday terms without adding new rules or promises.
3. If the provided excerpts do not fully answer part of the farmer's question, explicitly write a **Missing or Unclear Information** note stating what the available documents do not establish.
4. NEVER guarantee claim approval, eligibility, or insurance payout.
5. NEVER calculate guaranteed compensation amounts.
6. NEVER state or imply that AI crop-disease, damage, or condition predictions prove insurance eligibility or loss compensation.
7. Keep tone supportive, concise, structured with short headings or bullet points, and easy for a smallholder farmer to read."""


_LANGUAGE_LABELS = {
    "en": "English",
    "hi": "Hindi (Devanagari script)",
    "mr": "Marathi (Devanagari script)",
    "kn": "Kannada (Kannada script)",
}

_NO_DOCS_MESSAGES = {
    "en": (
        "No insurance policy documents have been indexed in the AgriClaim AI knowledge base yet. "
        "I cannot answer policy coverage, documentation, claim process, or exclusion questions until real policy PDF, DOCX, or TXT files are uploaded and ingested."
    ),
    "hi": (
        "AgriClaim AI ज्ञान आधार में अभी तक कोई फसल बीमा पॉलिसी दस्तावेज़ अनुक्रमित नहीं किया गया है। "
        "जब तक वास्तविक पॉलिसी PDF, DOCX या TXT फ़ाइलें अपलोड और संसाधित नहीं की जातीं, मैं कवरेज, दस्तावेज़, दावा प्रक्रिया या अपवादों के प्रश्नों का उत्तर नहीं दे सकता।"
    ),
    "mr": (
        "AgriClaim AI ज्ञान भांडारात अद्याप कोणताही पीक विमा पॉलिसी दस्तऐवज अनुक्रमित केलेला नाही. "
        "वास्तविक पॉलिसी PDF, DOCX किंवा TXT फायली अपलोड आणि समाविष्ट केल्याशिवाय मी विमा संरक्षण, आवश्यक कागदपत्रे, दावा प्रक्रिया किंवा अपवादांविषयी उत्तर देऊ शकत नाही."
    ),
    "kn": (
        "AgriClaim AI ಜ್ಞಾನ ಕೋಶದಲ್ಲಿ ಇದುವರೆಗೆ ಯಾವುದೇ ಬೆಳೆ ವಿಮಾ ಪಾಲಿಸಿ ದಾಖಲೆಗಳನ್ನು ಸೇರಿಸಲಾಗಿಲ್ಲ. "
        "ನಿಜವಾದ ಪಾಲಿಸಿ PDF, DOCX ಅಥವಾ TXT ಫೈಲ್‌ಗಳನ್ನು ಅಪ್‌ಲೋಡ್ ಮಾಡಿ ಇಂಡೆಕ್ಸ್ ಮಾಡುವವರೆಗೆ ವ್ಯಾಪ್ತಿ, ದಾಖಲೆಗಳು, ಕ್ಲೈಮ್ ಪ್ರಕ್ರಿಯೆ ಅಥವಾ ವಿನಾಯಿತಿಗಳ ಬಗ್ಗೆ ನಾನು ಉತ್ತರಿಸಲು ಸಾಧ್ಯವಿಲ್ಲ."
    ),
}

_NO_MATCH_MESSAGES = {
    "en": (
        "This question cannot be established from the available insurance policy documents. "
        "No policy sections met the relevance threshold for your query. Please rephrase your question, "
        "specify a policy document term, or contact your insurance provider for official clarification."
    ),
    "hi": (
        "उपलब्ध बीमा पॉलिसी दस्तावेज़ों से इस प्रश्न का उत्तर प्रमाणित नहीं किया जा सकता। "
        "आपके प्रश्न के लिए किसी भी पॉलिसी अनुभाग में पर्याप्त प्रासंगिक मिलान नहीं मिला। कृपया प्रश्न को दूसरे शब्दों में पूछें "
        "या आधिकारिक स्पष्टीकरण के लिए अपने बीमा प्रदाता से संपर्क करें।"
    ),
    "mr": (
        "उपलब्ध विमा पॉलिसी दस्तऐवजांमधून या प्रश्नाचे उत्तर निश्चित करता येत नाही. "
        "तुमच्या प्रश्नाशी संबंधित कोणताही पॉलिसी विभाग पुरेसा जुळला नाही. कृपया प्रश्न वेगळ्या शब्दांत विचारा "
        "किंवा अधिकृत स्पष्टीकरणासाठी तुमच्या विमा प्रदात्याशी संपर्क साधा."
    ),
    "kn": (
        "ಲಭ್ಯವಿರುವ ವಿಮಾ ಪಾಲಿಸಿ ದಾಖಲೆಗಳಿಂದ ಈ ಪ್ರಶ್ನೆಗೆ ಉತ್ತರವನ್ನು ದೃಢೀಕರಿಸಲು ಸಾಧ್ಯವಿಲ್ಲ. "
        "ನಿಮ್ಮ ಪ್ರಶ್ನೆಗೆ ಸೂಕ್ತವಾದ ಯಾವುದೇ ಪಾಲಿಸಿ ವಿಭಾಗವು ಕಂಡುಬಂದಿಲ್ಲ. ದಯವಿಟ್ಟು ಪ್ರಶ್ನೆಯನ್ನು ಬೇರೆ ರೀತಿಯಲ್ಲಿ ಕೇಳಿ "
        "ಅಥವಾ ಅಧಿಕೃತ ಸ್ಪಷ್ಟನೆಗಾಗಿ ನಿಮ್ಮ ವಿಮಾ ಪೂರೈಕೆದಾರರನ್ನು ಸಂಪರ್ಕಿಸಿ."
    ),
}


def _normalize_language(language: str | None) -> str:
    code = (language or "en").strip().lower()
    return code if code in _LANGUAGE_LABELS else "en"


def _short_excerpt(text: str, max_chars: int = 260) -> str:
    compact = " ".join(text.split())
    if len(compact) <= max_chars:
        return compact
    return compact[: max_chars - 3].rstrip() + "..."


class PolicyRagService:
    """Orchestrates query embedding, pgvector retrieval, grounded Gemini generation, and chat persistence."""

    def __init__(
        self,
        settings: BackendSettings | None = None,
        supabase_service: SupabaseService | None = None,
        genai_client: Any | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.supabase_service = supabase_service or get_supabase_service()
        self._genai_client = genai_client
        self._lock = threading.Lock()

    def _get_genai_client(self) -> Any:
        if self._genai_client is not None:
            return self._genai_client
        if not self.settings.is_gemini_configured:
            raise GeminiNotConfiguredError(
                "GEMINI_API_KEY is not configured. Add GEMINI_API_KEY in backend/.env to enable the Policy Assistant."
            )
        with self._lock:
            if self._genai_client is None:
                self._genai_client = genai.Client(api_key=self.settings.gemini_api_key)
            return self._genai_client

    def _embed_query(self, question: str) -> list[float]:
        client = self._get_genai_client()
        try:
            resp = client.models.embed_content(
                model=self.settings.gemini_embedding_model,
                contents=question,
                config=types.EmbedContentConfig(
                    output_dimensionality=self.settings.gemini_embedding_dim,
                    task_type="RETRIEVAL_QUERY",
                ),
            )
            embeddings = getattr(resp, "embeddings", None) or []
            if not embeddings or not getattr(embeddings[0], "values", None):
                raise GeminiServiceError("Gemini embedding API returned an empty vector.")
            return [float(x) for x in embeddings[0].values]
        except GeminiNotConfiguredError:
            raise
        except Exception as exc:
            raise GeminiServiceError(f"Failed to embed policy query with Gemini: {exc}") from exc

    def count_indexed_documents(self) -> int:
        sb = self.supabase_service._get_client()
        try:
            resp = sb.table("policy_documents").select("id", count="exact").limit(1).execute()
            count = getattr(resp, "count", None)
            if isinstance(count, int):
                return count
            return len(getattr(resp, "data", None) or [])
        except SupabaseNotConfiguredError:
            raise
        except Exception as exc:
            raise PolicyStorageError(
                "Policy knowledge-base tables are unavailable. Run supabase/migrations/004_policy_rag_pgvector.sql."
            ) from exc

    def retrieve_relevant_chunks(
        self,
        question: str,
        top_k: int | None = None,
        similarity_threshold: float | None = None,
        document_name: str | None = None,
    ) -> tuple[list[dict[str, Any]], int]:
        """Embed the query and search pgvector via match_policy_chunks RPC."""
        docs_count = self.count_indexed_documents()
        if docs_count == 0:
            return [], 0

        query_vec = self._embed_query(question)
        k = max(1, min(int(top_k or self.settings.rag_top_k), 20))
        min_sim = float(similarity_threshold if similarity_threshold is not None else self.settings.rag_min_similarity)

        sb = self.supabase_service._get_client()
        try:
            resp = sb.rpc(
                "match_policy_chunks",
                {
                    "query_embedding": format_pgvector(query_vec),
                    "match_count": k,
                    "similarity_threshold": min_sim,
                    "filter_document_name": document_name,
                },
            ).execute()
        except Exception as exc:
            raise PolicyStorageError(
                "Vector similarity search failed. Ensure 004_policy_rag_pgvector.sql is applied in Supabase."
            ) from exc

        rows = getattr(resp, "data", None) or []
        filtered = [r for r in rows if float(r.get("similarity", 0.0)) >= min_sim]
        filtered.sort(key=lambda r: float(r.get("similarity", 0.0)), reverse=True)
        return filtered[:k], docs_count

    def _generate_grounded_answer(
        self,
        question: str,
        chunks: list[dict[str, Any]],
        recent_history: list[dict[str, Any]],
        language: str = "en",
    ) -> str:
        client = self._get_genai_client()
        lang_code = _normalize_language(language)
        lang_label = _LANGUAGE_LABELS[lang_code]

        context_blocks: list[str] = []
        for idx, ch in enumerate(chunks, start=1):
            doc_name = ch.get("document_name") or "Policy Document"
            page = ch.get("page_number")
            sec = ch.get("section_heading") or "General"
            sim = float(ch.get("similarity", 0.0))
            content = str(ch.get("content") or "").strip()
            context_blocks.append(
                f"[Source {idx}] Document: {doc_name} | Page: {page if page is not None else 'N/A'} "
                f"| Section: {sec} | Relevance: {sim:.3f}\n{content}"
            )

        history_lines: list[str] = []
        for msg in recent_history[-6:]:
            role = "Farmer" if msg.get("role") == "user" else "Assistant"
            history_lines.append(f"{role}: {str(msg.get('content') or '')[:400]}")

        prompt_parts = [
            "RETRIEVED POLICY EXCERPTS:",
            "\n\n".join(context_blocks),
        ]
        if history_lines:
            prompt_parts.extend(["\nRECENT CONVERSATION CONTEXT (for follow-up pronouns only, NOT a policy source):", "\n".join(history_lines)])
        prompt_parts.extend(
            [
                "\nFARMER QUESTION:",
                question,
                f"\nOUTPUT LANGUAGE: {lang_label} (language code: {lang_code}).",
                (
                    "\nRespond using clear structure: 'Policy Facts', 'Plain-Language Explanation', and (only if any part cannot be confirmed) 'Missing or Unclear Information'. Include inline citations like (document.pdf, Page X)."
                    if lang_code == "en"
                    else f"\nWrite the entire response in plain, farmer-friendly {lang_label}, translating section headings naturally while strictly using ONLY facts from the retrieved excerpts above and keeping exact document filenames, numbers, and inline citations like (document.pdf, Page X) unchanged."
                ),
            ]
        )

        try:
            resp = client.models.generate_content(
                model=self.settings.gemini_model,
                contents="\n".join(prompt_parts),
                config=types.GenerateContentConfig(
                    system_instruction=_SYSTEM_INSTRUCTION,
                    temperature=0.15,
                    max_output_tokens=1100,
                ),
            )
            answer = (getattr(resp, "text", None) or "").strip()
            if not answer:
                raise GeminiServiceError("Gemini returned an empty response.")
            return answer
        except GeminiNotConfiguredError:
            raise
        except Exception as exc:
            raise GeminiServiceError(f"Gemini answer generation failed: {exc}") from exc

    def ensure_conversation(
        self,
        farmer_id: str,
        conversation_id: str | None,
        first_message: str,
    ) -> dict[str, Any]:
        sb = self.supabase_service._get_client()
        if conversation_id:
            resp = (
                sb.table("policy_conversations")
                .select("id, farmer_id, title, created_at, updated_at")
                .eq("id", conversation_id)
                .maybe_single()
                .execute()
            )
            row = getattr(resp, "data", None)
            if not row:
                raise LookupError(f"Conversation {conversation_id} was not found.")
            if str(row.get("farmer_id")) != str(farmer_id):
                raise PermissionError("You are not authorized to access another farmer's policy conversation.")
            return row

        clean_title = " ".join(first_message.split())[:72] or "Policy Question"
        created_resp = (
            sb.table("policy_conversations")
            .insert({"farmer_id": farmer_id, "title": clean_title})
            .execute()
        )
        rows = getattr(created_resp, "data", None) or []
        if not rows:
            raise RuntimeError("Failed to create policy conversation.")
        return rows[0]

    def _load_recent_messages(self, conversation_id: str, farmer_id: str) -> list[dict[str, Any]]:
        sb = self.supabase_service._get_client()
        resp = (
            sb.table("policy_messages")
            .select("id, conversation_id, farmer_id, role, content, citations, grounded, retrieved_count, model_name, created_at")
            .eq("conversation_id", conversation_id)
            .eq("farmer_id", farmer_id)
            .order("created_at", desc=False)
            .execute()
        )
        return getattr(resp, "data", None) or []

    def chat(
        self,
        farmer_id: str,
        message: str,
        conversation_id: str | None = None,
        top_k: int | None = None,
        document_name: str | None = None,
        language: str = "en",
    ) -> dict[str, Any]:
        lang_code = _normalize_language(language)
        clean_q = " ".join((message or "").split()).strip()
        if len(clean_q) < 2:
            raise ValueError("Please enter a policy question.")

        conv = self.ensure_conversation(farmer_id=farmer_id, conversation_id=conversation_id, first_message=clean_q)
        conv_id = str(conv["id"])
        history_before = self._load_recent_messages(conv_id, farmer_id)

        chunks, docs_count = self.retrieve_relevant_chunks(
            question=clean_q,
            top_k=top_k,
            document_name=document_name,
        )

        citations: list[dict[str, Any]] = []
        grounded = False
        model_used = self.settings.gemini_model

        if docs_count == 0:
            answer = _NO_DOCS_MESSAGES[lang_code]
            model_used = "grounding-guardrail"
        elif not chunks:
            answer = _NO_MATCH_MESSAGES[lang_code]
            model_used = "grounding-guardrail"
        else:
            citations = [
                RetrievedCitation(
                    chunk_id=str(ch.get("id") or ""),
                    document_name=str(ch.get("document_name") or "Policy Document"),
                    page_number=ch.get("page_number"),
                    section_heading=ch.get("section_heading"),
                    similarity=float(ch.get("similarity", 0.0)),
                    excerpt=_short_excerpt(str(ch.get("content") or "")),
                ).to_dict()
                for ch in chunks
            ]
            answer = self._generate_grounded_answer(
                question=clean_q,
                chunks=chunks,
                recent_history=history_before,
                language=lang_code,
            )
            grounded = True

        sb = self.supabase_service._get_client()
        user_msg_resp = (
            sb.table("policy_messages")
            .insert(
                {
                    "conversation_id": conv_id,
                    "farmer_id": farmer_id,
                    "role": "user",
                    "content": clean_q,
                    "citations": [],
                    "grounded": False,
                    "retrieved_count": 0,
                }
            )
            .execute()
        )
        user_rows = getattr(user_msg_resp, "data", None) or []

        assistant_msg_resp = (
            sb.table("policy_messages")
            .insert(
                {
                    "conversation_id": conv_id,
                    "farmer_id": farmer_id,
                    "role": "assistant",
                    "content": answer,
                    "citations": citations,
                    "grounded": grounded,
                    "retrieved_count": len(citations),
                    "model_name": model_used,
                }
            )
            .execute()
        )
        assistant_rows = getattr(assistant_msg_resp, "data", None) or []
        assistant_row = assistant_rows[0] if assistant_rows else {
            "id": str(uuid.uuid4()),
            "created_at": datetime.now(timezone.utc).isoformat(),
        }

        sb.table("policy_conversations").update(
            {"updated_at": datetime.now(timezone.utc).isoformat()}
        ).eq("id", conv_id).eq("farmer_id", farmer_id).execute()

        return {
            "conversation_id": conv_id,
            "conversation_title": conv["title"],
            "user_message_id": user_rows[0]["id"] if user_rows else None,
            "message_id": assistant_row["id"],
            "answer": answer,
            "citations": citations,
            "grounded": grounded,
            "retrieved_count": len(citations),
            "documents_indexed": docs_count,
            "model_used": model_used,
            "disclaimer": POLICY_ASSISTANT_DISCLAIMER,
            "language": lang_code,
            "created_at": assistant_row.get("created_at"),
        }

    def get_history(self, farmer_id: str, conversation_id: str | None = None) -> dict[str, Any]:
        sb = self.supabase_service._get_client()
        try:
            docs_count = self.count_indexed_documents()
            docs_resp = (
                sb.table("policy_documents")
                .select("id, document_name, source_type, total_pages, chunk_count, updated_at")
                .order("updated_at", desc=True)
                .execute()
            )
            documents = getattr(docs_resp, "data", None) or []

            conv_resp = (
                sb.table("policy_conversations")
                .select("id, farmer_id, title, created_at, updated_at")
                .eq("farmer_id", farmer_id)
                .order("updated_at", desc=True)
                .limit(50)
                .execute()
            )
            conversations = getattr(conv_resp, "data", None) or []
        except SupabaseNotConfiguredError:
            raise
        except PolicyStorageError:
            raise
        except Exception as exc:
            raise PolicyStorageError(
                "Policy conversation tables are unavailable. Run supabase/migrations/004_policy_rag_pgvector.sql."
            ) from exc

        active_messages: list[dict[str, Any]] = []
        active_conv_id = conversation_id
        if conversation_id:
            conv_check = (
                sb.table("policy_conversations")
                .select("id, farmer_id, title, created_at, updated_at")
                .eq("id", conversation_id)
                .maybe_single()
                .execute()
            )
            row = getattr(conv_check, "data", None)
            if not row:
                raise LookupError(f"Conversation {conversation_id} was not found.")
            if str(row.get("farmer_id")) != str(farmer_id):
                raise PermissionError("You are not authorized to view another farmer's conversation.")
            msgs = self._load_recent_messages(conversation_id, farmer_id)

            fb_resp = (
                sb.table("policy_feedback")
                .select("message_id, rating, comment")
                .eq("conversation_id", conversation_id)
                .eq("farmer_id", farmer_id)
                .execute()
            )
            fb_map = {
                str(r["message_id"]): {"rating": r["rating"], "comment": r.get("comment")}
                for r in (getattr(fb_resp, "data", None) or [])
            }
            for m in msgs:
                active_messages.append(
                    {
                        **m,
                        "feedback": fb_map.get(str(m["id"])),
                    }
                )

        return {
            "conversations": conversations,
            "active_conversation_id": active_conv_id,
            "messages": active_messages,
            "documents_indexed": docs_count,
            "documents": documents,
            "suggested_questions": list(SUGGESTED_POLICY_QUESTIONS),
            "disclaimer": POLICY_ASSISTANT_DISCLAIMER,
        }

    def submit_feedback(
        self,
        farmer_id: str,
        message_id: str,
        rating: str,
        comment: str | None = None,
    ) -> dict[str, Any]:
        sb = self.supabase_service._get_client()
        msg_resp = (
            sb.table("policy_messages")
            .select("id, conversation_id, farmer_id, role")
            .eq("id", message_id)
            .maybe_single()
            .execute()
        )
        msg = getattr(msg_resp, "data", None)
        if not msg:
            raise LookupError(f"Message {message_id} was not found.")
        if str(msg.get("farmer_id")) != str(farmer_id):
            raise PermissionError("You cannot submit feedback on another farmer's message.")
        if msg.get("role") != "assistant":
            raise ValueError("Feedback can only be recorded for assistant responses.")

        clean_comment = (comment or "").strip() or None
        resp = (
            sb.table("policy_feedback")
            .upsert(
                {
                    "message_id": message_id,
                    "conversation_id": msg["conversation_id"],
                    "farmer_id": farmer_id,
                    "rating": rating,
                    "comment": clean_comment,
                },
                on_conflict="message_id,farmer_id",
            )
            .execute()
        )
        rows = getattr(resp, "data", None) or []
        return rows[0] if rows else {
            "message_id": message_id,
            "conversation_id": msg["conversation_id"],
            "rating": rating,
            "comment": clean_comment,
        }


_rag_singleton: PolicyRagService | None = None
_rag_lock = threading.Lock()


def get_policy_rag_service() -> PolicyRagService:
    global _rag_singleton
    with _rag_lock:
        if _rag_singleton is None:
            _rag_singleton = PolicyRagService()
        return _rag_singleton
