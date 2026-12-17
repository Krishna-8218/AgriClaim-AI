"""Policy document extraction, chunking, embedding generation, and pgvector ingestion."""

from __future__ import annotations

import hashlib
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from docx import Document as DocxDocument
from google import genai
from google.genai import types
from pypdf import PdfReader

from app.core.config import BackendSettings, get_settings
from app.services.supabase_service import SupabaseService, get_supabase_service

logger = logging.getLogger(__name__)

SUPPORTED_POLICY_EXTENSIONS = {".pdf", ".docx", ".txt"}

_NUMBERED_HEADING_RE = re.compile(
    r"^(?:(?:section|clause|article|part|chapter)\s+\d+[\w.\-]*[:.\s]+.+|\d+(?:\.\d+){0,3}\s+[A-Z][^\n]{2,90})$",
    re.IGNORECASE,
)


def format_pgvector(values: list[float]) -> str:
    """Format an embedding vector as a PostgreSQL vector literal string."""
    return "[" + ",".join(f"{float(v):.8f}" for v in values) + "]"


@dataclass(frozen=True)
class ExtractedSegment:
    document_name: str
    source_type: str
    page_number: int
    section_heading: str | None
    text: str


@dataclass(frozen=True)
class PolicyChunkRecord:
    chunk_index: int
    document_name: str
    page_number: int
    section_heading: str | None
    content: str
    token_estimate: int
    metadata: dict[str, Any] = field(default_factory=dict)


def _clean_text(text: str) -> str:
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in text.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    compact = "\n".join(ln for ln in lines if ln)
    return compact.strip()


def _looks_like_heading(line: str) -> bool:
    s = line.strip()
    if len(s) < 3 or len(s) > 110:
        return False
    if s.endswith(".") and not re.match(r"^\d+(\.\d+)*\.", s):
        return False
    if _NUMBERED_HEADING_RE.match(s):
        return True
    if s.isupper() and len(s.split()) <= 10 and any(ch.isalpha() for ch in s):
        return True
    if s.startswith("#"):
        return True
    return False


def _extract_pdf_segments(file_path: Path) -> tuple[list[ExtractedSegment], int]:
    reader = PdfReader(str(file_path))
    total_pages = max(1, len(reader.pages))
    segments: list[ExtractedSegment] = []
    active_heading: str | None = None

    for idx, page in enumerate(reader.pages, start=1):
        raw_text = page.extract_text() or ""
        cleaned = _clean_text(raw_text)
        if not cleaned:
            continue

        # Detect headings per paragraph/line block while tracking page continuity
        current_lines: list[str] = []
        for ln in cleaned.split("\n"):
            if _looks_like_heading(ln):
                if current_lines:
                    segments.append(
                        ExtractedSegment(
                            document_name=file_path.name,
                            source_type="pdf",
                            page_number=idx,
                            section_heading=active_heading,
                            text="\n".join(current_lines).strip(),
                        )
                    )
                    current_lines = []
                active_heading = ln.lstrip("#").strip()
            else:
                current_lines.append(ln)

        if current_lines:
            segments.append(
                ExtractedSegment(
                    document_name=file_path.name,
                    source_type="pdf",
                    page_number=idx,
                    section_heading=active_heading,
                    text="\n".join(current_lines).strip(),
                )
            )
    return segments, total_pages


def _paragraph_has_page_break(paragraph: Any) -> bool:
    xml_el = getattr(paragraph, "_element", None)
    if xml_el is None:
        return False
    for br in xml_el.findall(".//{http://schemas.openxmlformats.org/wordprocessingml/2006/main}br"):
        if br.get("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}type") == "page":
            return True
    return False


def _extract_docx_segments(file_path: Path) -> tuple[list[ExtractedSegment], int]:
    doc = DocxDocument(str(file_path))
    segments: list[ExtractedSegment] = []
    current_page = 1
    active_heading: str | None = None
    buffer: list[str] = []

    def _flush() -> None:
        nonlocal buffer
        joined = _clean_text("\n".join(buffer))
        buffer = []
        if joined:
            segments.append(
                ExtractedSegment(
                    document_name=file_path.name,
                    source_type="docx",
                    page_number=current_page,
                    section_heading=active_heading,
                    text=joined,
                )
            )

    for para in doc.paragraphs:
        if _paragraph_has_page_break(para):
            _flush()
            current_page += 1

        txt = para.text.strip()
        if not txt:
            continue

        style_name = str(getattr(getattr(para, "style", None), "name", "") or "")
        is_heading = style_name.lower().startswith("heading") or _looks_like_heading(txt)
        if is_heading:
            _flush()
            active_heading = txt.lstrip("#").strip()
        else:
            buffer.append(txt)

    _flush()

    for tbl in doc.tables:
        rows_text: list[str] = []
        for row in tbl.rows:
            cells = [re.sub(r"\s+", " ", c.text).strip() for c in row.cells]
            if any(cells):
                rows_text.append(" | ".join(cells))
        if rows_text:
            segments.append(
                ExtractedSegment(
                    document_name=file_path.name,
                    source_type="docx",
                    page_number=current_page,
                    section_heading=active_heading or "Table",
                    text="\n".join(rows_text),
                )
            )

    return segments, max(1, current_page)


def _extract_txt_segments(file_path: Path) -> tuple[list[ExtractedSegment], int]:
    raw_bytes = file_path.read_bytes()
    text: str
    for encoding in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            text = raw_bytes.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        text = raw_bytes.decode("utf-8", errors="replace")

    pages = text.split("\x0c") if "\x0c" in text else [text]
    segments: list[ExtractedSegment] = []
    active_heading: str | None = None

    for idx, page_raw in enumerate(pages, start=1):
        cleaned = _clean_text(page_raw)
        if not cleaned:
            continue
        buffer: list[str] = []
        for ln in cleaned.split("\n"):
            if _looks_like_heading(ln):
                if buffer:
                    segments.append(
                        ExtractedSegment(
                            document_name=file_path.name,
                            source_type="txt",
                            page_number=idx,
                            section_heading=active_heading,
                            text="\n".join(buffer).strip(),
                        )
                    )
                    buffer = []
                active_heading = ln.lstrip("#").strip()
            else:
                buffer.append(ln)
        if buffer:
            segments.append(
                ExtractedSegment(
                    document_name=file_path.name,
                    source_type="txt",
                    page_number=idx,
                    section_heading=active_heading,
                    text="\n".join(buffer).strip(),
                )
            )

    return segments, max(1, len(pages))


def extract_segments_from_file(file_path: Path) -> tuple[list[ExtractedSegment], int]:
    """Extract normalized page/section text segments from PDF, DOCX, or TXT files."""
    path = Path(file_path)
    if not path.is_file():
        raise FileNotFoundError(f"Policy document not found: {path}")

    ext = path.suffix.lower()
    if ext == ".pdf":
        return _extract_pdf_segments(path)
    if ext == ".docx":
        return _extract_docx_segments(path)
    if ext == ".txt":
        return _extract_txt_segments(path)
    raise ValueError(f"Unsupported policy file extension '{ext}'. Supported: PDF, DOCX, TXT.")


def _split_long_text(text: str, chunk_size: int, chunk_overlap: int) -> list[str]:
    if len(text) <= chunk_size:
        return [text]

    overlap = max(0, min(chunk_overlap, chunk_size // 2))
    chunks: list[str] = []
    start = 0
    n = len(text)

    while start < n:
        end = min(n, start + chunk_size)
        if end < n:
            # Prefer clean break at sentence boundary or newline near the end of window
            window = text[start:end]
            best_break = -1
            for sep in ("\n", ". ", "; ", ", ", " "):
                pos = window.rfind(sep)
                if pos >= int(chunk_size * 0.55):
                    best_break = pos + len(sep)
                    break
            if best_break > 0:
                end = start + best_break

        piece = text[start:end].strip()
        if piece:
            chunks.append(piece)
        if end >= n:
            break
        start = max(start + 1, end - overlap)
    return chunks


def chunk_segments(
    segments: list[ExtractedSegment],
    chunk_size: int = 1000,
    chunk_overlap: int = 180,
) -> list[PolicyChunkRecord]:
    """Group and split extracted segments into retrieval chunks while preserving page & section metadata."""
    if not segments:
        return []

    chunk_size = max(200, int(chunk_size))
    chunk_overlap = max(0, int(chunk_overlap))

    # First group adjacent segments sharing the exact same (page_number, section_heading) if small enough
    grouped: list[ExtractedSegment] = []
    for seg in segments:
        if (
            grouped
            and grouped[-1].document_name == seg.document_name
            and grouped[-1].page_number == seg.page_number
            and grouped[-1].section_heading == seg.section_heading
            and len(grouped[-1].text) + 2 + len(seg.text) <= chunk_size
        ):
            prev = grouped[-1]
            grouped[-1] = ExtractedSegment(
                document_name=prev.document_name,
                source_type=prev.source_type,
                page_number=prev.page_number,
                section_heading=prev.section_heading,
                text=f"{prev.text}\n\n{seg.text}",
            )
        else:
            grouped.append(seg)

    records: list[PolicyChunkRecord] = []
    idx = 0
    for seg in grouped:
        pieces = _split_long_text(seg.text, chunk_size=chunk_size, chunk_overlap=chunk_overlap)
        for piece in pieces:
            token_est = max(1, len(piece.split()))
            records.append(
                PolicyChunkRecord(
                    chunk_index=idx,
                    document_name=seg.document_name,
                    page_number=seg.page_number,
                    section_heading=seg.section_heading,
                    content=piece,
                    token_estimate=token_est,
                    metadata={
                        "document_name": seg.document_name,
                        "source_type": seg.source_type,
                        "page_number": seg.page_number,
                        "section_heading": seg.section_heading,
                    },
                )
            )
            idx += 1
    return records


def compute_file_sha256(file_path: Path) -> str:
    h = hashlib.sha256()
    with Path(file_path).open("rb") as fh:
        for block in iter(lambda: fh.read(65536), b""):
            h.update(block)
    return h.hexdigest()


class PolicyIngestionService:
    """Ingests PDF/DOCX/TXT policy documents into Supabase pgvector with Gemini embeddings."""

    def __init__(
        self,
        settings: BackendSettings | None = None,
        supabase_service: SupabaseService | None = None,
        embed_fn: Callable[[list[str], str], list[list[float]]] | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.supabase_service = supabase_service or get_supabase_service()
        self._embed_fn = embed_fn

    def embed_texts(self, texts: list[str], task_type: str = "RETRIEVAL_DOCUMENT") -> list[list[float]]:
        if not texts:
            return []
        if self._embed_fn is not None:
            return self._embed_fn(texts, task_type)

        if not self.settings.is_gemini_configured:
            raise RuntimeError("GEMINI_API_KEY is not configured in backend/.env.")

        client = genai.Client(api_key=self.settings.gemini_api_key)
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
            for emb in resp.embeddings:
                vectors.append(list(emb.values))
        return vectors

    def ingest_file(self, file_path: Path, force: bool = False) -> dict[str, Any]:
        path = Path(file_path)
        ext = path.suffix.lower()
        if ext not in SUPPORTED_POLICY_EXTENSIONS:
            raise ValueError(f"Unsupported extension '{ext}' for {path.name}.")

        file_hash = compute_file_sha256(path)
        client = self.supabase_service._get_client()

        existing_resp = (
            client.table("policy_documents")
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
            raise RuntimeError(
                f"Embedding count mismatch for {path.name}: expected {len(chunks)}, got {len(vectors)}."
            )

        doc_payload = {
            "document_name": path.name,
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
            client.table("policy_documents")
            .upsert(doc_payload, on_conflict="document_name")
            .execute()
        )
        doc_rows = getattr(doc_resp, "data", None) or []
        if not doc_rows:
            raise RuntimeError(f"Failed to upsert policy_documents row for {path.name}.")
        doc_id = str(doc_rows[0]["id"])

        # Replace prior chunks for updated documents cleanly
        client.table("policy_chunks").delete().eq("document_id", doc_id).execute()

        chunk_rows = [
            {
                "document_id": doc_id,
                "document_name": chunk.document_name,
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
            client.table("policy_chunks").insert(chunk_rows[start : start + insert_batch]).execute()

        return {
            "document_name": path.name,
            "document_id": doc_id,
            "status": "ingested",
            "total_pages": total_pages,
            "chunk_count": len(chunks),
        }

    def ingest_directory(self, directory: Path | None = None, force: bool = False) -> dict[str, Any]:
        target_dir = Path(directory) if directory else self.settings.policy_docs_dir
        if not target_dir.exists():
            return {
                "directory": str(target_dir),
                "status": "directory_missing",
                "files_found": 0,
                "results": [],
            }

        files = sorted(
            p for p in target_dir.rglob("*") if p.is_file() and p.suffix.lower() in SUPPORTED_POLICY_EXTENSIONS
        )
        if not files:
            return {
                "directory": str(target_dir),
                "status": "no_policy_documents_found",
                "files_found": 0,
                "results": [],
            }

        results = [self.ingest_file(p, force=force) for p in files]
        return {
            "directory": str(target_dir),
            "status": "completed",
            "files_found": len(files),
            "results": results,
        }
