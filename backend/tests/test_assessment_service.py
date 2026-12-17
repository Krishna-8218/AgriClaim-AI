"""Service-level integration tests for AgriClaim AI Phase 2 CropAssessmentService."""

from __future__ import annotations

import pathlib
import sys

import pytest
import torch

BACKEND_DIR = pathlib.Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import get_settings
from app.services.crop_assessment_service import CropAssessmentService, generate_crop_assessment

ROOT = pathlib.Path(r"D:\main\all_projects\Resume_Project1\AgriClaim-AI")


def _sample_maize_drought_image() -> pathlib.Path:
    p = ROOT / "Datasets" / "processed" / "crop_damage" / "test" / "DR" / "101_repeat_2_1309_5365_3739.jpg"
    assert p.exists(), f"Missing sample image: {p}"
    return p


def _sample_disease_image() -> pathlib.Path:
    p = next((ROOT / "Datasets" / "processed" / "crop_disease" / "plantdoc" / "test").rglob("*.jpg"))
    assert p.exists()
    return p


def test_combined_and_independent_inference_with_model_reuse() -> None:
    svc = CropAssessmentService()
    handles = svc.load_models()
    assert all(h.loaded for h in handles.values())

    # Capture module identities to ensure repeated calls reuse loaded weights (no reload)
    mod_ids_before = {k: id(h.module) for k, h in handles.items()}
    img_path = _sample_maize_drought_image()

    res = svc.generate_crop_assessment(img_path, crop_name="maize")
    assert res["processing_status"]["overall_status"] == "success"
    assert res["crop_name"] == "maize"

    # Retain original fields for each model
    assert "predicted_condition" in res["disease_assessment"]
    assert "top_3_predictions" in res["disease_assessment"]
    assert "predicted_class" in res["damage_assessment"]
    assert "estimated_extent_pct" in res["damage_assessment"]
    assert "growth_stage" in res["condition_assessment"]
    assert "drought" in res["condition_assessment"]
    assert "disturbances" in res["condition_assessment"]

    # Strict separation of model confidences (no synthetic overall confidence)
    assert set(res["model_confidences"].keys()) == {"disease_detection", "crop_damage", "crop_condition"}
    assert "overall_confidence" not in res
    assert "overall_confidence" not in res["model_confidences"]

    # Domain notices preserved
    assert any("[Model B Notice]" in w for w in res["warnings"])
    assert any("[Model C Notice]" in w for w in res["warnings"])

    # Second call via module-level helper reuses cached models
    res2 = generate_crop_assessment(img_path, crop_name="maize")
    assert res2["processing_status"]["overall_status"] == "success"
    mod_ids_after = {k: id(h.module) for k, h in svc._handles.items()}
    assert mod_ids_before == mod_ids_after

    if torch.cuda.is_available():
        free_b, total_b = torch.cuda.mem_get_info(0)
        used_mib = (total_b - free_b) / (1024**2)
        assert used_mib < total_b / (1024**2) - 1000.0  # Substantial VRAM headroom kept


def test_unsupported_crop_name_and_low_confidence_warning() -> None:
    svc = CropAssessmentService()
    img_path = _sample_maize_drought_image()

    res = svc.generate_crop_assessment(img_path, crop_name="dragonfruit_unknown")
    assert res["processing_status"]["overall_status"] == "success"
    assert res["disease_assessment"]["declared_crop"] == "dragonfruit_unknown"
    assert any("outside the 15 supported crops" in w for w in res["warnings"])

    # On 101_repeat_2_1309_5365_3739.jpg, Model B had low confidence (0.3705 < 0.55)
    assert res["damage_assessment"]["confidence"] < 0.55
    assert any("[Model B] Low classification confidence" in w for w in res["warnings"])

    # PlantDoc unseen image check + declared disagreement
    pd_img = _sample_disease_image()
    res_pd = svc.generate_crop_assessment(pd_img)
    assert res_pd["processing_status"]["overall_status"] == "success"


def test_individual_model_failure_does_not_discard_other_models() -> None:
    svc = CropAssessmentService()
    svc.load_models()
    orig_fn = svc._handles["crop_damage"].predict_fn

    def _boom(**kwargs):
        raise RuntimeError("Simulated Model B runtime failure")

    try:
        svc._handles["crop_damage"].predict_fn = _boom
        res = svc.generate_crop_assessment(_sample_maize_drought_image(), crop_name="maize")

        assert res["processing_status"]["overall_status"] == "partial_success"
        assert res["damage_assessment"] is None
        assert res["model_confidences"]["crop_damage"] is None
        assert res["processing_status"]["models"]["crop_damage"]["status"] == "failed"
        assert "Simulated Model B runtime failure" in res["processing_status"]["models"]["crop_damage"]["error"]

        # Models A and C still succeeded with valid outputs
        assert res["processing_status"]["models"]["disease_detection"]["status"] == "success"
        assert res["processing_status"]["models"]["crop_condition"]["status"] == "success"
        assert res["disease_assessment"] is not None
        assert res["condition_assessment"] is not None
    finally:
        svc._handles["crop_damage"].predict_fn = orig_fn


def test_invalid_and_missing_image_files(tmp_path: pathlib.Path) -> None:
    svc = CropAssessmentService()
    with pytest.raises(FileNotFoundError):
        svc.generate_crop_assessment(tmp_path / "does_not_exist.jpg")

    bad_img = tmp_path / "corrupt.jpg"
    bad_img.write_bytes(b"definitely not jpeg data")
    res = svc.generate_crop_assessment(bad_img)
    assert res["processing_status"]["overall_status"] == "failed"
    assert res["disease_assessment"] is None
    assert res["damage_assessment"] is None
    assert res["condition_assessment"] is None
    assert all(m["status"] == "failed" for m in res["processing_status"]["models"].values())


def test_cpu_execution_and_cuda_oom_fallback() -> None:
    svc = CropAssessmentService(settings=get_settings())
    img_path = _sample_maize_drought_image()

    # 1. Explicit CPU selection
    res_cpu = svc.generate_crop_assessment(img_path, crop_name="maize", device="cpu")
    assert res_cpu["processing_status"]["overall_status"] == "success"
    assert res_cpu["processing_status"]["device_requested"] == "cpu"
    assert all(m["device"] == "cpu" for m in res_cpu["processing_status"]["models"].values())

    # 2. Simulated CUDA OOM triggers safe CPU fallback on GPU if CUDA available
    if torch.cuda.is_available():
        svc.load_models(device_preference="cuda")
        real_fn = svc._handles["crop_condition"].predict_fn
        calls = {"n": 0}

        def _oom_once(**kwargs):
            calls["n"] += 1
            if calls["n"] == 1:
                raise RuntimeError("CUDA out of memory. Tried to allocate 128.00 MiB")
            return real_fn(**kwargs)

        try:
            svc._handles["crop_condition"].predict_fn = _oom_once
            res_fb = svc.generate_crop_assessment(img_path, crop_name="maize", device="cuda")
            assert res_fb["processing_status"]["overall_status"] == "success"
            assert res_fb["processing_status"]["models"]["crop_condition"]["device"] == "cpu"
            assert any("CPU fallback after CUDA runtime error" in w for w in res_fb["warnings"])
        finally:
            svc._handles["crop_condition"].predict_fn = real_fn
            svc.load_models(device_preference="auto", force_reload=True)
