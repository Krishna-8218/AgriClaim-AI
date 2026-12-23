"""FastAPI application entrypoint for AgriClaim AI Phase 4A."""

from __future__ import annotations

from contextlib import asynccontextmanager

import torch
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes.assessment import router as assessment_router
from app.api.routes.auth import router as auth_router
from app.api.routes.claims import router as claims_router
from app.api.routes.crop_doctor import router as crop_doctor_router
from app.api.routes.policy import router as policy_router
from app.core.config import get_settings
from app.services.crop_assessment_service import get_assessment_service


@asynccontextmanager
async def lifespan(app: FastAPI):
    print("AgriClaim AI backend starting...")
    yield
    if torch.cuda.is_available():
        torch.cuda.empty_cache()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="AgriClaim AI – Crop Assessment API",
        version="2.1.0",
        description=(
            "Unified inference backend combining Model A (Crop Disease), Model B (Crop Damage), "
            "Model C (Crop Condition), and Supabase Auth/RLS/Storage integration."
        ),
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "OPTIONS"],
        allow_headers=["*"],
    )
    app.include_router(assessment_router)
    app.include_router(auth_router)
    app.include_router(claims_router)
    app.include_router(crop_doctor_router)
    app.include_router(policy_router)

    @app.get("/", tags=["Health"])
    def root_status() -> dict[str, str]:
        return {
            "service": "AgriClaim AI Backend",
            "status": "ok",
            "health": "/api/assessment/health",
        }

    return app


app = create_app()
