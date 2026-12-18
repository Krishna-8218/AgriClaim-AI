"""Modal serverless ASGI entrypoint for AgriClaim AI FastAPI + Models A/B/C + Gemini RAG.

Usage (from AgriClaim-AI/):
  1. Authenticate once (free Starter plan, no credit card):
       .venv\\Scripts\\python.exe -m modal setup
  2. Create Modal Secret `agriclaim-secrets` (from backend/.env values without exposing keys).
  3. Deploy:
       .venv\\Scripts\\python.exe -m modal deploy backend/modal_app.py
"""

from __future__ import annotations

import os
from pathlib import Path

import modal

ROOT_DIR = Path(__file__).resolve().parents[1]
REMOTE_ROOT = "/root/AgriClaim-AI"

app = modal.App("agriclaim-api")

image = (
    modal.Image.debian_slim(python_version="3.12")
    .pip_install_from_requirements(str(ROOT_DIR / "backend" / "requirements.txt"))
    .add_local_dir(
        ROOT_DIR / "backend",
        remote_path=f"{REMOTE_ROOT}/backend",
        ignore=[
            ".env",
            ".env.*",
            "__pycache__",
            "**/__pycache__",
            "*.pyc",
            ".pytest_cache",
            "tmp_uploads",
        ],
    )
    .add_local_dir(
        ROOT_DIR / "ml",
        remote_path=f"{REMOTE_ROOT}/ml",
        ignore=[
            "__pycache__",
            "**/__pycache__",
            "*.pyc",
            "epoch_*.pt",
            "stage*.pt",
            "arm_*.pt",
            "last_model.pt",
        ],
    )
    .add_local_file(
        ROOT_DIR / "Datasets" / "reports" / "final_disease_class_mapping.csv",
        remote_path=f"{REMOTE_ROOT}/Datasets/reports/final_disease_class_mapping.csv",
    )
    .add_local_dir(
        ROOT_DIR / "policy_documents",
        remote_path=f"{REMOTE_ROOT}/policy_documents",
    )
)


@app.function(
    image=image,
    cpu=2.0,
    memory=4096,
    timeout=300,
    startup_timeout=300,
    scaledown_window=120,
    env={
        "AGRICLAIM_ROOT": REMOTE_ROOT,
        "AGRICLAIM_DEVICE": "cpu",
        "POLICY_DOCS_DIR": f"{REMOTE_ROOT}/policy_documents",
    },
    secrets=[modal.Secret.from_name("agriclaim-secrets")],
)
@modal.asgi_app()
def fastapi_app():
    import sys

    backend_dir = Path(REMOTE_ROOT) / "backend"
    if str(backend_dir) not in sys.path:
        sys.path.insert(0, str(backend_dir))

    os.makedirs(Path(REMOTE_ROOT) / "backend" / "tmp_uploads", exist_ok=True)
    os.makedirs(Path(REMOTE_ROOT) / "reports", exist_ok=True)

    from app.main import app as web_app
    from app.services.crop_assessment_service import get_assessment_service

    # Warm Models A, B, and C once per container spin-up inside 4 GB RAM
    get_assessment_service().load_models(device_preference="cpu")
    return web_app
