"""FastAPI routes for unified crop assessment and model health checks."""

from __future__ import annotations

import copy
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from fastapi.responses import Response
from PIL import Image, UnidentifiedImageError

from app.api.deps import get_current_user
from app.core.config import get_settings
from app.schemas.assessment import AssessmentHealthResponse, CropAssessmentResponse
from app.schemas.supabase_models import AssessmentHistoryItem, PersistedAssessmentResponse
from app.services.crop_assessment_service import get_assessment_service
from app.services.report_pdf_service import build_assessment_pdf
from app.services.supabase_service import AuthenticatedUser, get_supabase_service

router = APIRouter(prefix="/api/assessment", tags=["Crop Assessment"])


async def _read_bounded_upload(upload: UploadFile, max_bytes: int) -> bytes:
    chunks: list[bytes] = []
    total = 0
    chunk_size = 256 * 1024
    while True:
        chunk = await upload.read(chunk_size)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise HTTPException(
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                detail=f"Uploaded image exceeds maximum allowed size of {max_bytes // (1024 * 1024)} MiB.",
            )
        chunks.append(chunk)
    data = b"".join(chunks)
    if not data:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is empty.",
        )
    return data


@router.get("/health", response_model=AssessmentHealthResponse)
def assessment_health() -> AssessmentHealthResponse:
    """Report loading state and device telemetry for Models A, B, and C."""
    svc = get_assessment_service()
    return AssessmentHealthResponse(**svc.get_health_status())


@router.post("/predict", response_model=CropAssessmentResponse)
async def predict_assessment(
    file: UploadFile = File(..., description="Crop/leaf photograph (JPEG, PNG, WEBP, BMP)"),
    crop_name: str | None = Form(default=None, description="Optional farmer-declared crop name passed to Model A"),
) -> CropAssessmentResponse:
    """Validate an uploaded image, run Models A/B/C cleanly, and return structured results."""
    settings = get_settings()

    orig_name = Path(file.filename or "upload.jpg").name
    ext = Path(orig_name).suffix.lower()
    if ext not in settings.allowed_extensions:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported file extension '{ext or 'none'}'. Allowed extensions: {list(settings.allowed_extensions)}.",
        )

    ctype = (file.content_type or "").lower().strip()
    if ctype and ctype not in settings.allowed_content_types:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported content type '{ctype}'. Expected an image upload.",
        )

    payload = await _read_bounded_upload(file, settings.max_upload_bytes)
    await file.close()

    image_id = str(uuid.uuid4())
    settings.temp_upload_dir.mkdir(parents=True, exist_ok=True)
    tmp_path = settings.temp_upload_dir / f"{image_id}{ext}"

    try:
        tmp_path.write_bytes(payload)

        # Verify actual image integrity with PIL before dispatching to models
        try:
            with Image.open(tmp_path) as img:
                img.verify()
            with Image.open(tmp_path) as img:
                img.convert("RGB").load()
        except (UnidentifiedImageError, OSError, ValueError) as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid or corrupted image file: {type(exc).__name__}.",
            ) from exc

        svc = get_assessment_service()
        result = svc.generate_crop_assessment(
            image_path=tmp_path,
            crop_name=crop_name,
            image_id=image_id,
        )
        return CropAssessmentResponse(**result)
    finally:
        tmp_path.unlink(missing_ok=True)


@router.post("/submit", response_model=PersistedAssessmentResponse, status_code=status.HTTP_201_CREATED)
async def submit_and_persist_assessment(
    file: UploadFile = File(..., description="Crop/leaf photograph (JPEG, PNG, WEBP, BMP)"),
    crop_name: str | None = Form(default=None, description="Optional farmer-declared crop name passed to Model A"),
    farmer_location: str | None = Form(default=None, description="Optional farmer village/district"),
    farmer_symptoms: str | None = Form(default=None, description="Optional farmer-observed symptoms"),
    previous_assessment_id: str | None = Form(default=None, description="Optional earlier assessment ID for follow-up tracking"),
    current_user: AuthenticatedUser = Depends(get_current_user),
) -> PersistedAssessmentResponse:
    """Authenticated crop assessment: validates image, uploads privately to crop-evidence, runs Models A/B/C, and persists to Supabase."""
    settings = get_settings()

    orig_name = Path(file.filename or "upload.jpg").name
    ext = Path(orig_name).suffix.lower()
    if ext not in settings.allowed_extensions:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported file extension '{ext or 'none'}'. Allowed extensions: {list(settings.allowed_extensions)}.",
        )

    ctype = (file.content_type or "").lower().strip()
    if ctype and ctype not in settings.allowed_content_types:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported content type '{ctype}'. Expected an image upload.",
        )

    payload = await _read_bounded_upload(file, settings.max_upload_bytes)
    await file.close()

    assessment_id = str(uuid.uuid4())
    settings.temp_upload_dir.mkdir(parents=True, exist_ok=True)
    tmp_path = settings.temp_upload_dir / f"{assessment_id}{ext}"

    try:
        tmp_path.write_bytes(payload)
        try:
            with Image.open(tmp_path) as img:
                img.verify()
            with Image.open(tmp_path) as img:
                img.convert("RGB").load()
        except (UnidentifiedImageError, OSError, ValueError) as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid or corrupted image file: {type(exc).__name__}.",
            ) from exc

        supa = get_supabase_service()
        clean_prev_id = (previous_assessment_id or "").strip() or None
        if clean_prev_id:
            try:
                supa.get_assessment_for_owner(clean_prev_id, current_user.id)
            except LookupError as exc:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
            except PermissionError as exc:
                raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc

        mime_type = ctype if ctype and ctype != "application/octet-stream" else f"image/{ext.lstrip('.').replace('jpg', 'jpeg')}"
        storage_info = supa.upload_private_image(
            farmer_id=current_user.id,
            assessment_id=assessment_id,
            ext=ext,
            payload=payload,
            content_type=mime_type,
        )

        ml_svc = get_assessment_service()
        result = ml_svc.generate_crop_assessment(
            image_path=tmp_path,
            crop_name=crop_name,
            image_id=assessment_id,
        )

        # Store clean storage key in DB JSONB payloads rather than ephemeral server tmp path
        def _clean_json(model_dict: dict | None) -> dict | None:
            if model_dict is None:
                return None
            copied = copy.deepcopy(model_dict)
            copied["image_path"] = storage_info["image_path"]
            return copied

        clean_loc = (farmer_location or "").strip() or None
        clean_sym = (farmer_symptoms or "").strip() or None

        saved = supa.save_assessment(
            assessment_id=assessment_id,
            farmer_id=current_user.id,
            image_path=str(storage_info["image_path"]),
            crop_name=result.get("crop_name"),
            model_a_result=_clean_json(result.get("disease_assessment")),
            model_b_result=_clean_json(result.get("damage_assessment")),
            model_c_result=_clean_json(result.get("condition_assessment")),
            assessment_status=result["processing_status"]["overall_status"],
            previous_assessment_id=clean_prev_id,
            farmer_location=clean_loc,
            farmer_symptoms=clean_sym,
        )

        return PersistedAssessmentResponse(
            **result,
            assessment_id=str(saved.get("id", assessment_id)),
            farmer_id=current_user.id,
            image_path=str(storage_info["image_path"]),
            signed_image_url=storage_info.get("signed_image_url"),
            previous_assessment_id=clean_prev_id,
            farmer_location=clean_loc,
            farmer_symptoms=clean_sym,
            created_at=saved.get("created_at"),
        )
    finally:
        tmp_path.unlink(missing_ok=True)


@router.get("/history", response_model=list[AssessmentHistoryItem])
def get_my_assessments(
    current_user: AuthenticatedUser = Depends(get_current_user),
) -> list[AssessmentHistoryItem]:
    """Return stored crop assessments belonging solely to the authenticated farmer."""
    supa = get_supabase_service()
    rows = supa.list_assessments_for_farmer(current_user.id)
    return [AssessmentHistoryItem(**row) for row in rows]


@router.get("/history/{assessment_id}", response_model=AssessmentHistoryItem)
def get_my_assessment_detail(
    assessment_id: str,
    current_user: AuthenticatedUser = Depends(get_current_user),
) -> AssessmentHistoryItem:
    """Return a single saved assessment report strictly for its authenticated owner."""
    supa = get_supabase_service()
    try:
        row = supa.get_assessment_for_owner(assessment_id=assessment_id, requester_id=current_user.id)
        return AssessmentHistoryItem(**row)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc


@router.get("/history/{assessment_id}/report.pdf")
def download_my_assessment_pdf(
    assessment_id: str,
    current_user: AuthenticatedUser = Depends(get_current_user),
) -> Response:
    """Generate and stream a preliminary PDF assessment report for the authenticated farmer."""
    supa = get_supabase_service()
    try:
        row = supa.get_assessment_for_owner(assessment_id=assessment_id, requester_id=current_user.id)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc

    img_bytes: bytes | None = None
    try:
        img_bytes = supa.download_private_image(str(row.get("image_path") or ""))
    except Exception:
        img_bytes = None

    pdf_bytes = build_assessment_pdf(
        assessment=row,
        farmer_name=current_user.full_name,
        image_bytes=img_bytes,
    )
    short_id = assessment_id[:8]
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="agriclaim_report_{short_id}.pdf"'},
    )


@router.get("/evidence-url")
def get_signed_evidence_url(
    path: str = Query(..., min_length=5, description="Private storage object key inside crop-evidence"),
    current_user: AuthenticatedUser = Depends(get_current_user),
) -> dict[str, str | int | None]:
    """Generate a temporary signed URL only for the owner farmer or an authorized officer."""
    clean_path = path.strip().lstrip("/")
    if ".." in clean_path:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid storage path.")
    if current_user.role != "officer" and not clean_path.startswith(f"{current_user.id}/"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Forbidden: you do not have access to another farmer's crop evidence.",
        )
    supa = get_supabase_service()
    settings = get_settings()
    return {
        "image_path": clean_path,
        "signed_url": supa.create_signed_url(clean_path, expires_in=settings.signed_url_ttl_seconds),
        "expires_in_seconds": settings.signed_url_ttl_seconds,
    }
