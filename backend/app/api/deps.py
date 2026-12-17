"""FastAPI authentication and role-authorization dependencies."""

from __future__ import annotations

from fastapi import Depends, Header, HTTPException, status

from app.services.supabase_service import (
    AuthenticatedUser,
    InvalidTokenError,
    SupabaseNotConfiguredError,
    get_supabase_service,
)


def _extract_bearer_token(authorization: str | None) -> str:
    if not authorization:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authorization header with Bearer token is required.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    parts = authorization.strip().split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].strip():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authorization header must use Bearer <token> format.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return parts[1].strip()


def get_current_user(authorization: str | None = Header(default=None)) -> AuthenticatedUser:
    """Verify Supabase JWT token server-side and return verified database profile/role."""
    token = _extract_bearer_token(authorization)
    svc = get_supabase_service()
    try:
        return svc.verify_access_token(token)
    except SupabaseNotConfiguredError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    except InvalidTokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc


def require_officer(user: AuthenticatedUser = Depends(get_current_user)) -> AuthenticatedUser:
    """Restrict access strictly to users whose verified database profile role is `officer`."""
    if user.role != "officer":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Officer role required. Farmers cannot access officer endpoints.",
        )
    return user
