"""Pydantic schemas for Supabase profiles, stored assessments, and claims."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.assessment import CropAssessmentResponse


class UserProfileResponse(BaseModel):
    id: str
    email: str | None = None
    full_name: str
    phone: str | None = None
    role: Literal["farmer", "officer"]
    created_at: datetime | str | None = None


class ProfileUpdateRequest(BaseModel):
    """Permitted farmer profile fields only; extra fields (such as `role`) are strictly forbidden."""

    model_config = ConfigDict(extra="forbid")

    full_name: str = Field(..., min_length=2, max_length=120)
    phone: str | None = Field(default=None, max_length=40)


class PersistedAssessmentResponse(CropAssessmentResponse):
    assessment_id: str
    farmer_id: str
    image_path: str
    signed_image_url: str | None = None
    previous_assessment_id: str | None = None
    farmer_location: str | None = None
    farmer_symptoms: str | None = None
    created_at: str | None = None


class AssessmentHistoryItem(BaseModel):
    id: str
    farmer_id: str
    image_path: str
    signed_image_url: str | None = None
    crop_name: str | None = None
    previous_assessment_id: str | None = None
    farmer_location: str | None = None
    farmer_symptoms: str | None = None
    model_a_result: dict[str, Any] | None = None
    model_b_result: dict[str, Any] | None = None
    model_c_result: dict[str, Any] | None = None
    assessment_status: Literal["success", "partial_success", "failed"]
    created_at: str


class CreateClaimRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    assessment_id: str = Field(..., min_length=8)
    policy_number: str = Field(..., min_length=3, max_length=64)
    farm_location: str = Field(..., min_length=2, max_length=200)
    crop_type: str = Field(..., min_length=2, max_length=80)
    incident_date: date
    description: str = Field(..., min_length=5, max_length=2000)


class ClaimEvidenceItem(BaseModel):
    id: str
    claim_id: str
    file_path: str
    file_type: str
    signed_url: str | None = None
    uploaded_at: str


class ClaimRecordResponse(BaseModel):
    id: str
    farmer_id: str
    assessment_id: str
    policy_number: str
    farm_location: str
    crop_type: str
    incident_date: str
    description: str
    claim_status: str
    officer_notes: str | None = None
    created_at: str
    updated_at: str
    evidence: list[ClaimEvidenceItem] = Field(default_factory=list)
