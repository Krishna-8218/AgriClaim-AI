"""Structured Pydantic response models for unified crop assessment and health."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class ModelExecutionStatus(BaseModel):
    status: Literal["success", "failed", "skipped"]
    device: str
    latency_ms: float
    error: str | None = None


class ProcessingStatus(BaseModel):
    overall_status: Literal["success", "partial_success", "failed"]
    device_requested: str
    total_latency_ms: float
    models: dict[str, ModelExecutionStatus]


class ModelConfidences(BaseModel):
    """Per-model confidence scores kept strictly separate (never blended)."""

    disease_detection: dict[str, float] | None = None
    crop_damage: dict[str, float] | None = None
    crop_condition: dict[str, Any] | None = None


class CropAssessmentResponse(BaseModel):
    image_id: str
    crop_name: str | None = None
    disease_assessment: dict[str, Any] | None = None
    damage_assessment: dict[str, Any] | None = None
    condition_assessment: dict[str, Any] | None = None
    model_confidences: ModelConfidences
    warnings: list[str] = Field(default_factory=list)
    processing_status: ProcessingStatus


class ModelHealthInfo(BaseModel):
    loaded: bool
    checkpoint_available: bool
    device: str | None = None
    load_error: str | None = None


class AssessmentHealthResponse(BaseModel):
    status: Literal["healthy", "degraded", "unhealthy"]
    active_device: str
    cuda_available: bool
    gpu_name: str | None = None
    gpu_memory_free_mib: float | None = None
    gpu_memory_total_mib: float | None = None
    models: dict[str, ModelHealthInfo]
