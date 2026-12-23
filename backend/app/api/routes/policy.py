"""FastAPI endpoints for the Gemini-powered Crop Insurance Policy Assistant (RAG)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.api.deps import get_current_user
from app.schemas.policy import (
    PolicyChatRequest,
    PolicyChatResponse,
    PolicyFeedbackRequest,
    PolicyFeedbackResponse,
    PolicyHistoryResponse,
)
from app.services.policy_rag_service import (
    GeminiNotConfiguredError,
    GeminiServiceError,
    PolicyStorageError,
    get_policy_rag_service,
)
from app.services.supabase_service import AuthenticatedUser, SupabaseNotConfiguredError

router = APIRouter(prefix="/api/policy", tags=["policy-assistant"])


@router.post("/chat", response_model=PolicyChatResponse)
async def chat_with_policy_assistant(
    payload: PolicyChatRequest,
    user: AuthenticatedUser = Depends(get_current_user),
) -> PolicyChatResponse:
    """Answer a farmer's crop-insurance policy question grounded in retrieved pgvector chunks."""
    svc = get_policy_rag_service()
    try:
        result = svc.chat(
            farmer_id=user.id,
            message=payload.message,
            conversation_id=payload.conversation_id,
            top_k=payload.top_k,
            document_name=payload.document_name,
            language=payload.language,
        )
        return PolicyChatResponse(**result)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except (SupabaseNotConfiguredError, GeminiNotConfiguredError, PolicyStorageError) as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    except GeminiServiceError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc


@router.get("/history", response_model=PolicyHistoryResponse)
async def get_policy_chat_history(
    conversation_id: str | None = Query(default=None),
    user: AuthenticatedUser = Depends(get_current_user),
) -> PolicyHistoryResponse:
    """List the authenticated farmer's conversations and optionally messages for one conversation."""
    svc = get_policy_rag_service()
    try:
        data = svc.get_history(farmer_id=user.id, conversation_id=conversation_id)
        return PolicyHistoryResponse(**data)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except (SupabaseNotConfiguredError, PolicyStorageError) as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc


@router.post("/feedback", response_model=PolicyFeedbackResponse)
async def submit_policy_answer_feedback(
    payload: PolicyFeedbackRequest,
    user: AuthenticatedUser = Depends(get_current_user),
) -> PolicyFeedbackResponse:
    """Record helpful/not-helpful farmer feedback on an assistant response."""
    svc = get_policy_rag_service()
    try:
        saved = svc.submit_feedback(
            farmer_id=user.id,
            message_id=payload.message_id,
            rating=payload.rating,
            comment=payload.comment,
        )
        return PolicyFeedbackResponse(**saved)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except (SupabaseNotConfiguredError, PolicyStorageError) as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
