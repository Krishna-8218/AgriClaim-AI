"""FastAPI endpoint integration tests for AgriClaim AI Phase 2."""

from __future__ import annotations

import pathlib
import sys

from fastapi.testclient import TestClient

BACKEND_DIR = pathlib.Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import get_settings
from app.main import app
from app.services.crop_assessment_service import get_assessment_service

ROOT = pathlib.Path(r"D:\main\all_projects\Resume_Project1\AgriClaim-AI")
SAMPLE_IMG = ROOT / "Datasets" / "processed" / "crop_damage" / "test" / "DR" / "101_repeat_2_1309_5365_3739.jpg"


def test_health_endpoint() -> None:
    with TestClient(app) as client:
        resp = client.get("/api/assessment/health")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "healthy"
        assert set(data["models"].keys()) == {"disease_detection", "crop_damage", "crop_condition"}
        for info in data["models"].values():
            assert info["loaded"] is True
            assert info["checkpoint_available"] is True
        # Ensure no sensitive filesystem paths leak in health payload
        raw_str = resp.text
        assert "Users\\" not in raw_str
        assert "D:\\" not in raw_str


def test_predict_endpoint_valid_upload_and_cleanup() -> None:
    settings = get_settings()
    with TestClient(app) as client:
        with open(SAMPLE_IMG, "rb") as f:
            resp = client.post(
                "/api/assessment/predict",
                files={"file": ("maize_sample.jpg", f, "image/jpeg")},
                data={"crop_name": "maize"},
            )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["crop_name"] == "maize"
        assert body["processing_status"]["overall_status"] == "success"
        assert body["disease_assessment"]["predicted_condition"] is not None
        assert body["damage_assessment"]["predicted_class"] is not None
        assert body["condition_assessment"]["growth_stage"]["predicted_code"] in {"S", "V", "F", "M"}

    leftover = list(settings.temp_upload_dir.glob("*")) if settings.temp_upload_dir.exists() else []
    assert leftover == [], f"Temporary upload files not cleaned up: {leftover}"


def test_predict_endpoint_validation_rejects_bad_uploads() -> None:
    settings = get_settings()
    with TestClient(app) as client:
        # 1. Invalid extension
        r_ext = client.post(
            "/api/assessment/predict",
            files={"file": ("notes.txt", b"hello", "text/plain")},
        )
        assert r_ext.status_code == 400

        # 2. Corrupt image bytes with .jpg extension
        r_corrupt = client.post(
            "/api/assessment/predict",
            files={"file": ("fake.jpg", b"not_a_real_jpeg", "image/jpeg")},
        )
        assert r_corrupt.status_code == 400

        # 3. Empty file
        r_empty = client.post(
            "/api/assessment/predict",
            files={"file": ("empty.jpg", b"", "image/jpeg")},
        )
        assert r_empty.status_code == 400

        # 4. Oversized file (> max_upload_bytes = 10 MiB)
        oversized = b"x" * (settings.max_upload_bytes + 1024)
        r_big = client.post(
            "/api/assessment/predict",
            files={"file": ("huge.jpg", oversized, "image/jpeg")},
        )
        assert r_big.status_code == 413

    leftover = list(settings.temp_upload_dir.glob("*")) if settings.temp_upload_dir.exists() else []
    assert leftover == []


def test_predict_endpoint_partial_failure_keeps_successful_models() -> None:
    with TestClient(app) as client:
        svc = get_assessment_service()
        orig_fn = svc._handles["crop_condition"].predict_fn

        def _fail_c(**kwargs):
            raise RuntimeError("Simulated Model C endpoint fault")

        try:
            svc._handles["crop_condition"].predict_fn = _fail_c
            with open(SAMPLE_IMG, "rb") as f:
                resp = client.post(
                    "/api/assessment/predict",
                    files={"file": ("maize_sample.jpg", f, "image/jpeg")},
                )
            assert resp.status_code == 200
            body = resp.json()
            assert body["processing_status"]["overall_status"] == "partial_success"
            assert body["condition_assessment"] is None
            assert body["processing_status"]["models"]["crop_condition"]["status"] == "failed"
            assert body["disease_assessment"] is not None
            assert body["damage_assessment"] is not None
        finally:
            svc._handles["crop_condition"].predict_fn = orig_fn
