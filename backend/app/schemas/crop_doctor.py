"""Pydantic schemas for AI Crop Doctor, Verified Agricultural RAG, and 7-Day Action Plans."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

SupportedDoctorLanguage = Literal["en", "hi", "mr", "kn"]


class AgriKnowledgeReference(BaseModel):
    chunk_id: str = ""
    document_name: str
    source_name: str
    source_reference: str
    applicable_crop: str | None = None
    relevant_condition: str | None = None
    region: str | None = None
    last_verified_date: str | None = None
    page_number: int | None = None
    section_heading: str | None = None
    similarity: float = 0.0
    excerpt: str = ""


class CropDoctorModelAvailability(BaseModel):
    disease_detection_available: bool
    crop_damage_available: bool
    crop_condition_available: bool


class CropDoctorOverviewSection(BaseModel):
    crop_name: str | None = None
    crop_source: Literal["farmer_declared", "model_a_vision", "unidentified"] = "unidentified"
    assessment_date: str | None = None
    image_reference: str | None = None
    overall_status: str
    model_availability: CropDoctorModelAvailability
    farmer_location: str | None = None


class PerModelConfidenceItem(BaseModel):
    model_label: str
    metric_label: str
    score: float
    note: str | None = None


class CropDoctorConditionSection(BaseModel):
    primary_finding: str
    condition_category: str
    secondary_findings: list[str] = Field(default_factory=list)
    plain_explanation: str
    supporting_evidence: list[str] = Field(default_factory=list)
    per_model_confidences: list[PerModelConfidenceItem] = Field(default_factory=list)
    uncertainty_disclaimer: str


class CropDoctorDamageSection(BaseModel):
    available: bool
    damage_category: str | None = None
    damage_code: str | None = None
    estimated_visible_extent_pct: float | None = None
    severity_summary: str
    what_extent_means: str
    single_photo_limitations: str


class SafeChemicalRecommendation(BaseModel):
    product_or_active_ingredient: str
    target_condition: str
    verified_guidance_summary: str
    source_name: str
    source_reference: str
    applicable_crop: str | None = None
    region: str | None = None
    last_verified_date: str | None = None


class CropDoctorProtectionSection(BaseModel):
    verified_guidance_available: bool
    preventive_practices: list[str] = Field(default_factory=list)
    spread_management: list[str] = Field(default_factory=list)
    irrigation_and_hygiene: list[str] = Field(default_factory=list)
    crop_specific_notes: list[str] = Field(default_factory=list)
    safe_chemical_recommendations: list[SafeChemicalRecommendation] = Field(default_factory=list)
    chemical_treatment_notice: str
    expert_consultation_required: bool = True


class ActionPlanPhase(BaseModel):
    day_range: str
    title: str
    tasks: list[str] = Field(default_factory=list)
    monitoring_focus: str


class CropDoctorSourcesSection(BaseModel):
    verified_guidance_status: str
    retrieved_references: list[AgriKnowledgeReference] = Field(default_factory=list)
    disclaimer: str


class CropDoctorStructuredReport(BaseModel):
    crop_overview: CropDoctorOverviewSection
    what_may_be_wrong: CropDoctorConditionSection
    visible_damage_and_severity: CropDoctorDamageSection
    immediate_actions: list[str] = Field(default_factory=list)
    immediate_actions_note: str
    crop_protection_and_prevention: CropDoctorProtectionSection
    seven_day_action_plan: list[ActionPlanPhase] = Field(default_factory=list)
    seven_day_plan_note: str
    when_to_seek_expert_help: list[str] = Field(default_factory=list)
    sources_and_disclaimer: CropDoctorSourcesSection


class FollowUpMetricDelta(BaseModel):
    metric: str
    previous_value: str
    current_value: str
    change_summary: str


class FollowUpComparisonSummary(BaseModel):
    previous_assessment_id: str
    current_assessment_id: str
    crop_name: str | None = None
    previous_date: str | None = None
    current_date: str | None = None
    overall_trend: Literal["likely_improvement", "possible_worsening", "inconclusive"]
    trend_explanation: str
    metric_deltas: list[FollowUpMetricDelta] = Field(default_factory=list)
    scientific_caveat: str


class CropDoctorGenerateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    assessment_id: str = Field(..., min_length=8)
    crop_name: str | None = Field(default=None, max_length=120)
    farmer_location: str | None = Field(default=None, max_length=200)
    farmer_symptoms: str | None = Field(default=None, max_length=1500)
    previous_assessment_id: str | None = Field(default=None, min_length=8)
    language: SupportedDoctorLanguage = Field(default="en")
    regenerate: bool = Field(default=False)


class CropDoctorResponse(BaseModel):
    report_id: str | None = None
    assessment_id: str
    previous_assessment_id: str | None = None
    language: str = "en"
    farmer_location: str | None = None
    farmer_symptoms: str | None = None
    verified_guidance_available: bool
    generation_mode: Literal["gemini_grounded", "structured_fallback"]
    model_used: str
    persisted: bool = False
    persistence_note: str | None = None
    report: CropDoctorStructuredReport
    followup_comparison: FollowUpComparisonSummary | None = None
    created_at: str | None = None
    updated_at: str | None = None


class AgriKnowledgeStatusResponse(BaseModel):
    documents_indexed: int
    documents: list[dict[str, Any]] = Field(default_factory=list)
    status_note: str
