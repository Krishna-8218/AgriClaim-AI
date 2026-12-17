"""Authenticated user profile endpoints backed by Supabase Auth & profiles table."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.deps import get_current_user
from app.schemas.supabase_models import ProfileUpdateRequest, UserProfileResponse
from app.services.supabase_service import AuthenticatedUser, get_supabase_service

router = APIRouter(prefix="/api/auth", tags=["Authentication & Profiles"])


@router.get("/me", response_model=UserProfileResponse)
def get_me(current_user: AuthenticatedUser = Depends(get_current_user)) -> UserProfileResponse:
    """Return verified profile and authoritative database role for the signed-in user."""
    return UserProfileResponse(
        id=current_user.id,
        email=current_user.email,
        full_name=current_user.full_name,
        phone=current_user.phone,
        role="officer" if current_user.role == "officer" else "farmer",
        created_at=current_user.created_at,
    )


@router.patch("/profile", response_model=UserProfileResponse)
def update_my_profile(
    body: ProfileUpdateRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
) -> UserProfileResponse:
    """Update permitted profile fields (`full_name`, `phone`) for the current user only."""
    svc = get_supabase_service()
    try:
        updated = svc.update_own_profile(
            user_id=current_user.id,
            full_name=body.full_name,
            phone=body.phone,
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    return UserProfileResponse(
        id=current_user.id,
        email=current_user.email,
        full_name=str(updated.get("full_name", body.full_name)),
        phone=updated.get("phone"),
        role="officer" if updated.get("role") == "officer" else "farmer",
        created_at=updated.get("created_at", current_user.created_at),
    )
