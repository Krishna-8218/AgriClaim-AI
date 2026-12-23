"""Verified agricultural knowledge ingestion and pgvector retrieval (separate namespace from insurance policies)."""

from __future__ import annotations

import json
import logging
import threading
from pathlib import Path
from typing import Any, Callable

from google import genai
from google.genai import types

from app.core.config import BackendSettings, get_settings
from app.services.policy_ingestion import (
    SUPPORTED_POLICY_EXTENSIONS,
    chunk_segments,
    compute_file_sha256,
    extract_segments_from_file,
    format_pgvector,
)
from app.services.supabase_service import (
    SupabaseNotConfiguredError,
    SupabaseService,
    get_supabase_service,
)

logger = logging.getLogger(__name__)


def _short_excerpt(text: str, max_chars: int = 280) -> str:
    compact = " ".join((text or "").split())
    if len(compact) <= max_chars:
        return compact
    return compact[: max_chars - 3].rstrip() + "..."


class AgriKnowledgeService:
    """Manages ingestion and pgvector retrieval for verified ICAR / KVK / University crop guidance."""

    def __init__(
        self,
        settings: BackendSettings | None = None,
        supabase_service: SupabaseService | None = None,
        genai_client: Any | None = None,
        embed_fn: Callable[[list[str], str], list[list[float]]] | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.supabase_service = supabase_service or get_supabase_service()
        self._genai_client = genai_client
        self._embed_fn = embed_fn
        self._lock = threading.Lock()

    def _get_genai_client(self) -> Any:
        if self._genai_client is not None:
            return self._genai_client
        if not self.settings.is_gemini_configured:
            raise RuntimeError("GEMINI_API_KEY is not configured.")
        with self._lock:
            if self._genai_client is None:
                self._genai_client = genai.Client(api_key=self.settings.gemini_api_key)
            return self._genai_client

    def embed_texts(self, texts: list[str], task_type: str = "RETRIEVAL_DOCUMENT") -> list[list[float]]:
        if not texts:
            return []
        if self._embed_fn is not None:
            return self._embed_fn(texts, task_type)

        client = self._get_genai_client()
        vectors: list[list[float]] = []
        batch_size = 32
        for start in range(0, len(texts), batch_size):
            batch = texts[start : start + batch_size]
            resp = client.models.embed_content(
                model=self.settings.gemini_embedding_model,
                contents=batch,
                config=types.EmbedContentConfig(
                    output_dimensionality=self.settings.gemini_embedding_dim,
                    task_type=task_type,
                ),
            )
            embeddings = getattr(resp, "embeddings", None) or []
            for emb in embeddings:
                vectors.append([float(x) for x in emb.values])
        return vectors

    def count_indexed_documents(self) -> int:
        try:
            sb = self.supabase_service._get_client()
            resp = sb.table("agri_knowledge_documents").select("id", count="exact").limit(1).execute()
            count = getattr(resp, "count", None)
            if isinstance(count, int):
                return count
            return len(getattr(resp, "data", None) or [])
        except SupabaseNotConfiguredError:
            return 0
        except Exception as exc:
            logger.debug("agri_knowledge_documents count skipped: %s", exc)
            return 0

    def get_status(self) -> dict[str, Any]:
        try:
            sb = self.supabase_service._get_client()
            resp = (
                sb.table("agri_knowledge_documents")
                .select(
                    "id, document_name, source_name, source_reference, applicable_crop, "
                    "relevant_condition, region, last_verified_date, total_pages, chunk_count"
                )
                .order("updated_at", desc=True)
                .execute()
            )
            docs = getattr(resp, "data", None) or []
            if not docs:
                note = (
                    "No verified agricultural advisory documents are indexed yet. "
                    "Place ICAR/KVK/university advisories in agricultural_knowledge/ and run ingestion."
                )
            else:
                note = f"{len(docs)} verified agricultural advisory document(s) indexed."
            return {"documents_indexed": len(docs), "documents": docs, "status_note": note}
        except SupabaseNotConfiguredError:
            return {
                "documents_indexed": 0,
                "documents": [],
                "status_note": "Supabase is not configured; agricultural knowledge base is offline.",
            }
        except Exception:
            return {
                "documents_indexed": 0,
                "documents": [],
                "status_note": (
                    "Agricultural knowledge tables are not created yet. "
                    "Run supabase/migrations/005_crop_doctor_and_agri_rag.sql."
                ),
            }

    def ingest_file(
        self,
        file_path: Path,
        doc_metadata: dict[str, Any] | None = None,
        force: bool = False,
    ) -> dict[str, Any]:
        path = Path(file_path)
        ext = path.suffix.lower()
        if not path.exists() or not path.is_file():
            raise FileNotFoundError(f"Agricultural advisory file not found: {path}")
        if ext not in SUPPORTED_POLICY_EXTENSIONS:
            raise ValueError(f"Unsupported extension '{ext}' for {path.name}.")

        meta = doc_metadata or {}
        source_name = str(meta.get("source_name") or "Verified Agricultural Advisory").strip()
        source_reference = str(meta.get("source_reference") or path.name).strip()
        applicable_crop = (str(meta.get("applicable_crop") or "").strip() or None)
        relevant_condition = (str(meta.get("relevant_condition") or "").strip() or None)
        region = (str(meta.get("region") or "").strip() or None)
        last_verified_date = (str(meta.get("last_verified_date") or "").strip() or None)

        file_hash = compute_file_sha256(path)
        client = self.supabase_service._get_client()

        existing_resp = (
            client.table("agri_knowledge_documents")
            .select("id, file_hash, chunk_count, total_pages")
            .eq("document_name", path.name)
            .maybe_single()
            .execute()
        )
        existing = getattr(existing_resp, "data", None)
        if existing and existing.get("file_hash") == file_hash and not force:
            return {
                "document_name": path.name,
                "status": "skipped_unchanged",
                "total_pages": existing.get("total_pages", 1),
                "chunk_count": existing.get("chunk_count", 0),
            }

        segments, total_pages = extract_segments_from_file(path)
        chunks = chunk_segments(
            segments,
            chunk_size=self.settings.rag_chunk_size,
            chunk_overlap=self.settings.rag_chunk_overlap,
        )
        if not chunks:
            return {
                "document_name": path.name,
                "status": "skipped_empty",
                "total_pages": total_pages,
                "chunk_count": 0,
            }

        vectors = self.embed_texts([c.content for c in chunks], task_type="RETRIEVAL_DOCUMENT")
        if len(vectors) != len(chunks):
            raise RuntimeError(f"Embedding count mismatch for {path.name}.")

        doc_payload = {
            "document_name": path.name,
            "source_name": source_name,
            "source_reference": source_reference,
            "applicable_crop": applicable_crop,
            "relevant_condition": relevant_condition,
            "region": region,
            "last_verified_date": last_verified_date,
            "source_type": ext.lstrip("."),
            "file_hash": file_hash,
            "total_pages": total_pages,
            "chunk_count": len(chunks),
            "metadata": {
                "embedding_model": self.settings.gemini_embedding_model,
                "embedding_dim": self.settings.gemini_embedding_dim,
            },
        }
        doc_resp = (
            client.table("agri_knowledge_documents")
            .upsert(doc_payload, on_conflict="document_name")
            .execute()
        )
        doc_rows = getattr(doc_resp, "data", None) or []
        if not doc_rows:
            raise RuntimeError(f"Failed to upsert agri_knowledge_documents row for {path.name}.")
        doc_id = str(doc_rows[0]["id"])

        client.table("agri_knowledge_chunks").delete().eq("document_id", doc_id).execute()

        chunk_rows = [
            {
                "document_id": doc_id,
                "document_name": chunk.document_name,
                "source_name": source_name,
                "source_reference": source_reference,
                "applicable_crop": applicable_crop,
                "relevant_condition": relevant_condition,
                "region": region,
                "last_verified_date": last_verified_date,
                "page_number": chunk.page_number,
                "section_heading": chunk.section_heading,
                "chunk_index": chunk.chunk_index,
                "content": chunk.content,
                "token_estimate": chunk.token_estimate,
                "embedding": format_pgvector(vec),
                "metadata": chunk.metadata,
            }
            for chunk, vec in zip(chunks, vectors, strict=True)
        ]

        insert_batch = 50
        for start in range(0, len(chunk_rows), insert_batch):
            client.table("agri_knowledge_chunks").insert(chunk_rows[start : start + insert_batch]).execute()

        return {
            "document_name": path.name,
            "document_id": doc_id,
            "source_name": source_name,
            "status": "ingested",
            "total_pages": total_pages,
            "chunk_count": len(chunks),
        }

    def ingest_directory(self, directory: Path | None = None, force: bool = False) -> dict[str, Any]:
        target_dir = Path(directory) if directory else self.settings.agri_docs_dir
        if not target_dir.exists():
            return {
                "directory": str(target_dir),
                "status": "directory_missing",
                "files_found": 0,
                "results": [],
            }

        manifest: dict[str, dict[str, Any]] = {}
        manifest_path = target_dir / "metadata.json"
        if manifest_path.exists():
            try:
                loaded = json.loads(manifest_path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    manifest = loaded
            except Exception as exc:
                logger.warning("Failed to parse %s: %s", manifest_path, exc)

        files = sorted(
            p
            for p in target_dir.rglob("*")
            if p.is_file()
            and p.suffix.lower() in SUPPORTED_POLICY_EXTENSIONS
            and p.name.lower() != "readme.md"
        )
        if not files:
            return {
                "directory": str(target_dir),
                "status": "no_agri_documents_found",
                "files_found": 0,
                "results": [],
            }

        results = [
            self.ingest_file(p, doc_metadata=manifest.get(p.name), force=force)
            for p in files
        ]
        return {
            "directory": str(target_dir),
            "status": "completed",
            "files_found": len(files),
            "results": results,
        }

    def retrieve_guidance(
        self,
        crop_name: str | None,
        condition_name: str | None,
        extra_context: str | None = None,
        top_k: int | None = None,
    ) -> tuple[list[dict[str, Any]], int]:
        """Retrieve verified agricultural chunks matching crop and detected condition cleanly."""
        docs_count = self.count_indexed_documents()
        if docs_count == 0:
            return [], 0

        if not self.settings.is_gemini_configured and self._embed_fn is None and self._genai_client is None:
            return [], docs_count

        query_parts = []
        if crop_name:
            query_parts.append(f"Crop: {crop_name}")
        if condition_name:
            query_parts.append(f"Condition or stress: {condition_name}")
        if extra_context:
            query_parts.append(extra_context.strip())
        query_text = ". ".join(query_parts) or "crop disease damage management preventive practices"

        try:
            vectors = self.embed_texts([query_text], task_type="RETRIEVAL_QUERY")
            if not vectors:
                return [], docs_count
            q_vec = vectors[0]
        except Exception as exc:
            logger.warning("Agri knowledge query embedding failed: %s", exc)
            return [], docs_count

        k = top_k or self.settings.agri_rag_top_k
        min_sim = self.settings.agri_rag_min_similarity

        try:
            sb = self.supabase_service._get_client()
            resp = sb.rpc(
                "match_agri_knowledge_chunks",
                {
                    "query_embedding": format_pgvector(q_vec),
                    "match_count": k,
                    "similarity_threshold": min_sim,
                    "filter_crop": crop_name.strip().lower() if crop_name else None,
                    "filter_condition": None,
                },
            ).execute()
            rows = getattr(resp, "data", None) or []
        except Exception as exc:
            logger.warning("Agri knowledge RPC failed gracefully: %s", exc)
            return [], docs_count

        refs: list[dict[str, Any]] = []
        for row in rows:
            sim = float(row.get("similarity", 0.0))
            if sim < min_sim:
                continue
            refs.append(
                {
                    "chunk_id": str(row.get("id") or ""),
                    "document_name": str(row.get("document_name") or ""),
                    "source_name": str(row.get("source_name") or "Agricultural Advisory"),
                    "source_reference": str(row.get("source_reference") or row.get("document_name") or ""),
                    "applicable_crop": row.get("applicable_crop"),
                    "relevant_condition": row.get("relevant_condition"),
                    "region": row.get("region"),
                    "last_verified_date": (
                        str(row["last_verified_date"]) if row.get("last_verified_date") else None
                    ),
                    "page_number": row.get("page_number"),
                    "section_heading": row.get("section_heading"),
                    "similarity": round(sim, 4),
                    "excerpt": _short_excerpt(str(row.get("content") or "")),
                    "raw_content": str(row.get("content") or ""),
                }
            )
        refs.sort(key=lambda r: r["similarity"], reverse=True)
        return refs[:k], docs_count


_agri_singleton: AgriKnowledgeService | None = None
_agri_lock = threading.Lock()


def get_agri_knowledge_service() -> AgriKnowledgeService:
    global _agri_singleton
    with _agri_lock:
        if _agri_singleton is None:
            _agri_singleton = AgriKnowledgeService()
        return _agri_singleton
