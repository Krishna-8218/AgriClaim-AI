"""FastAPI endpoints for AI Crop Doctor, 7-Day Action Plans, and Verified Agri Knowledge."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.api.deps import get_current_user
from app.schemas.crop_doctor import (
    AgriKnowledgeStatusResponse,
    CropDoctorGenerateRequest,
    CropDoctorResponse,
    SupportedDoctorLanguage,
)
from app.services.agri_knowledge_service import get_agri_knowledge_service
from app.services.crop_doctor_service import get_crop_doctor_service
from app.services.supabase_service import AuthenticatedUser, SupabaseNotConfiguredError

router = APIRouter(prefix="/api/crop-doctor", tags=["ai-crop-doctor"])


@router.get("/knowledge/status", response_model=AgriKnowledgeStatusResponse)
def get_agri_knowledge_status(
    _user: AuthenticatedUser = Depends(get_current_user),
) -> AgriKnowledgeStatusResponse:
    """Report verified ICAR/KVK/agricultural university documents currently indexed."""
    svc = get_agri_knowledge_service()
    return AgriKnowledgeStatusResponse(**svc.get_status())


@router.post("/generate", response_model=CropDoctorResponse)
def generate_crop_doctor_report(
    payload: CropDoctorGenerateRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
) -> CropDoctorResponse:
    """Generate and persist a structured AI Crop Doctor & 7-Day Action Plan for an existing assessment."""
    svc = get_crop_doctor_service()
    try:
        result = svc.generate_report(
            farmer_id=current_user.id,
            assessment_id=payload.assessment_id,
            crop_name=payload.crop_name,
            farmer_location=payload.farmer_location,
            farmer_symptoms=payload.farmer_symptoms,
            previous_assessment_id=payload.previous_assessment_id,
            language=payload.language,
            regenerate=payload.regenerate,
        )
        return CropDoctorResponse(**result)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except SupabaseNotConfiguredError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc


@router.get("/{assessment_id}", response_model=CropDoctorResponse | None)
def get_saved_crop_doctor_report(
    assessment_id: str,
    language: SupportedDoctorLanguage = Query(default="en"),
    current_user: AuthenticatedUser = Depends(get_current_user),
) -> CropDoctorResponse | None:
    """Retrieve an existing AI Crop Doctor report owned strictly by the authenticated farmer."""
    svc = get_crop_doctor_service()
    try:
        row = svc.get_saved_report_for_owner(
            farmer_id=current_user.id,
            assessment_id=assessment_id,
            language=language,
        )
        return CropDoctorResponse(**row) if row else None
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except SupabaseNotConfiguredError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
