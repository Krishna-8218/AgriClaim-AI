"""Protected farmer claim endpoints and officer role-guard stub (Phase 4A)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.deps import get_current_user, require_officer
from app.schemas.supabase_models import ClaimRecordResponse, CreateClaimRequest
from app.services.supabase_service import AuthenticatedUser, get_supabase_service

router = APIRouter(prefix="/api/claims", tags=["Claims"])


@router.post("", response_model=ClaimRecordResponse, status_code=status.HTTP_201_CREATED)
def submit_claim(
    body: CreateClaimRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
) -> ClaimRecordResponse:
    """Submit a new crop insurance claim linked strictly to the farmer's own assessment."""
    svc = get_supabase_service()
    try:
        claim = svc.create_claim(
            farmer_id=current_user.id,
            assessment_id=body.assessment_id,
            policy_number=body.policy_number,
            farm_location=body.farm_location,
            crop_type=body.crop_type,
            incident_date=body.incident_date.isoformat(),
            description=body.description,
        )
        return ClaimRecordResponse(**claim)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc


@router.get("", response_model=list[ClaimRecordResponse])
def list_my_claims(
    current_user: AuthenticatedUser = Depends(get_current_user),
) -> list[ClaimRecordResponse]:
    """Return claims belonging solely to the authenticated farmer."""
    svc = get_supabase_service()
    rows = svc.list_claims_for_farmer(current_user.id)
    return [ClaimRecordResponse(**row) for row in rows]


@router.get("/officer/access-check")
def officer_role_check(
    officer: AuthenticatedUser = Depends(require_officer),
) -> dict[str, str]:
    """Verify server-side role enforcement; officer dashboard arrives in a later phase."""
    return {
        "status": "authorized",
        "officer_id": officer.id,
        "role": officer.role,
    }
