"""Runtime configuration for AgriClaim AI FastAPI backend."""

from __future__ import annotations

import logging
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

logger = logging.getLogger(__name__)
DEFAULT_AGRICLAIM_ROOT = Path(__file__).resolve().parents[3]
_BACKEND_ENV_PATH = Path(__file__).resolve().parents[2] / ".env"
if _BACKEND_ENV_PATH.exists():
    load_dotenv(_BACKEND_ENV_PATH, override=False)

_PLACEHOLDER_PREFIXES = ("your-", "<your-")
_WINDOWS_PATH_RE = re.compile(r"^[A-Za-z]:[\\/]")


def _resolve_agriclaim_root() -> Path:
    raw = os.environ.get("AGRICLAIM_ROOT", "").strip()
    if not raw:
        return DEFAULT_AGRICLAIM_ROOT
    if os.name != "nt" and (_WINDOWS_PATH_RE.match(raw) or "\\" in raw):
        logger.warning(
            "Ignoring Windows-style AGRICLAIM_ROOT=%r on non-Windows host; using %s",
            raw,
            DEFAULT_AGRICLAIM_ROOT,
        )
        return DEFAULT_AGRICLAIM_ROOT
    candidate = Path(raw)
    if not (candidate / "ml").is_dir() and (DEFAULT_AGRICLAIM_ROOT / "ml").is_dir():
        logger.warning(
            "AGRICLAIM_ROOT=%r has no 'ml' directory; falling back to %s",
            raw,
            DEFAULT_AGRICLAIM_ROOT,
        )
        return DEFAULT_AGRICLAIM_ROOT
    return candidate


def _resolve_policy_docs_dir() -> Path:
    root = _resolve_agriclaim_root()
    raw = os.environ.get("POLICY_DOCS_DIR", "").strip()
    if not raw:
        return root / "policy_documents"
    if os.name != "nt" and (_WINDOWS_PATH_RE.match(raw) or "\\" in raw):
        logger.warning(
            "Ignoring Windows-style POLICY_DOCS_DIR=%r on non-Windows host; using %s",
            raw,
            root / "policy_documents",
        )
        return root / "policy_documents"
    return Path(raw)


def _resolve_agri_docs_dir() -> Path:
    root = _resolve_agriclaim_root()
    raw = os.environ.get("AGRI_DOCS_DIR", "").strip()
    if not raw:
        return root / "agricultural_knowledge"
    if os.name != "nt" and (_WINDOWS_PATH_RE.match(raw) or "\\" in raw):
        logger.warning(
            "Ignoring Windows-style AGRI_DOCS_DIR=%r on non-Windows host; using %s",
            raw,
            root / "agricultural_knowledge",
        )
        return root / "agricultural_knowledge"
    return Path(raw)


def _clean_secret(val: str | None) -> str:
    s = (val or "").strip()
    if not s or any(s.lower().startswith(p) for p in _PLACEHOLDER_PREFIXES):
        return ""
    return s


def _clean_url(val: str | None) -> str:
    s = (val or "").strip().rstrip("/")
    if not s or "your-project-ref.supabase.co" in s.lower():
        return ""
    return s


def _parse_cors_origins() -> tuple[str, ...]:
    raw = os.environ.get(
        "CORS_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173,http://localhost:5174,http://127.0.0.1:5174,http://localhost:4173,http://127.0.0.1:4173",
    )
    items = [o.strip().rstrip("/") for o in raw.split(",") if o.strip()]
    return tuple(items)


def _env_int(name: str, default: int) -> int:
    raw = (os.environ.get(name) or "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _env_float(name: str, default: float) -> float:
    raw = (os.environ.get(name) or "").strip()
    if not raw:
        return default
    try:
        return float(raw)
    except ValueError:
        return default


@dataclass(frozen=True)
class BackendSettings:
    """Central settings for FastAPI API validation, paths, ML device, Supabase, and Gemini RAG."""

    agriclaim_root: Path = field(default_factory=_resolve_agriclaim_root)
    device_preference: str = field(
        default_factory=lambda: os.environ.get("AGRICLAIM_DEVICE", "auto").strip().lower()
    )
    allow_cpu_fallback: bool = True
    max_upload_bytes: int = 10 * 1024 * 1024  # 10 MiB
    allowed_extensions: tuple[str, ...] = (".jpg", ".jpeg", ".png", ".webp", ".bmp")
    allowed_content_types: tuple[str, ...] = (
        "image/jpeg",
        "image/jpg",
        "image/png",
        "image/webp",
        "image/bmp",
        "application/octet-stream",
    )
    cors_origins: tuple[str, ...] = field(default_factory=_parse_cors_origins)

    # Supabase backend credentials (service role NEVER sent to frontend)
    supabase_url: str = field(default_factory=lambda: _clean_url(os.environ.get("SUPABASE_URL")))
    supabase_anon_key: str = field(default_factory=lambda: _clean_secret(os.environ.get("SUPABASE_ANON_KEY")))
    supabase_service_role_key: str = field(
        default_factory=lambda: _clean_secret(os.environ.get("SUPABASE_SERVICE_ROLE_KEY"))
    )
    supabase_storage_bucket: str = field(
        default_factory=lambda: os.environ.get("SUPABASE_STORAGE_BUCKET", "crop-evidence").strip() or "crop-evidence"
    )
    signed_url_ttl_seconds: int = 3600

    # Gemini API & RAG settings (GEMINI_API_KEY MUST remain server-side only)
    gemini_api_key: str = field(default_factory=lambda: _clean_secret(os.environ.get("GEMINI_API_KEY")))
    gemini_model: str = field(
        default_factory=lambda: os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite").strip() or "gemini-3.5-flash-lite"
    )
    gemini_embedding_model: str = field(
        default_factory=lambda: os.environ.get("GEMINI_EMBEDDING_MODEL", "gemini-embedding-001").strip()
        or "gemini-embedding-001"
    )
    gemini_embedding_dim: int = field(default_factory=lambda: _env_int("GEMINI_EMBEDDING_DIM", 768))
    rag_top_k: int = field(default_factory=lambda: _env_int("RAG_TOP_K", 5))
    rag_min_similarity: float = field(default_factory=lambda: _env_float("RAG_MIN_SIMILARITY", 0.45))
    rag_chunk_size: int = field(default_factory=lambda: _env_int("RAG_CHUNK_SIZE", 1000))
    rag_chunk_overlap: int = field(default_factory=lambda: _env_int("RAG_CHUNK_OVERLAP", 180))
    policy_docs_dir: Path = field(default_factory=_resolve_policy_docs_dir)
    agri_docs_dir: Path = field(default_factory=_resolve_agri_docs_dir)
    agri_rag_top_k: int = field(default_factory=lambda: _env_int("AGRI_RAG_TOP_K", 5))
    agri_rag_min_similarity: float = field(default_factory=lambda: _env_float("AGRI_RAG_MIN_SIMILARITY", 0.45))

    @property
    def ml_root(self) -> Path:
        return self.agriclaim_root / "ml"

    @property
    def temp_upload_dir(self) -> Path:
        return self.agriclaim_root / "backend" / "tmp_uploads"

    @property
    def is_supabase_configured(self) -> bool:
        return bool(self.supabase_url and self.supabase_service_role_key)

    @property
    def is_gemini_configured(self) -> bool:
        return bool(self.gemini_api_key)


def get_settings() -> BackendSettings:
    return BackendSettings()
