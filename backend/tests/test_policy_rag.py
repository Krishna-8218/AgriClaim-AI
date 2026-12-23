"""Phase 5 test suite: PDF/DOCX/TXT extraction, chunking, vector search, grounded RAG, failures & isolation."""

from __future__ import annotations

import math
import uuid
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

from docx import Document as DocxDocument
from fastapi.testclient import TestClient
from fpdf import FPDF

from app.api.deps import get_current_user
from app.core.config import BackendSettings
from app.main import app
from app.services.policy_ingestion import (
    PolicyIngestionService,
    chunk_segments,
    extract_segments_from_file,
    format_pgvector,
)
from app.services.policy_rag_service import (
    POLICY_ASSISTANT_DISCLAIMER,
    PolicyRagService,
    get_policy_rag_service,
)
from app.services.supabase_service import AuthenticatedUser


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


def _parse_pgvector_literal(val: str) -> list[float]:
    return [float(x) for x in val.strip("[]").split(",") if x.strip()]


class _FakeQuery:
    def __init__(self, db: dict[str, list[dict]], table: str) -> None:
        self.db = db
        self.table = table
        self._op = "select"
        self._payload = None
        self._filters: list[tuple[str, object]] = []
        self._maybe_single = False
        self._order_col: str | None = None
        self._order_desc = False
        self._limit: int | None = None

    def select(self, *_args, **_kwargs):
        self._op = "select"
        return self

    def insert(self, payload):
        self._op = "insert"
        self._payload = payload
        return self

    def upsert(self, payload, **_kwargs):
        self._op = "upsert"
        self._payload = payload
        return self

    def update(self, payload):
        self._op = "update"
        self._payload = payload
        return self

    def delete(self):
        self._op = "delete"
        return self

    def eq(self, col, val):
        self._filters.append((col, val))
        return self

    def maybe_single(self):
        self._maybe_single = True
        return self

    def order(self, col, desc: bool = False):
        self._order_col = col
        self._order_desc = desc
        return self

    def limit(self, n: int):
        self._limit = n
        return self

    def _matches(self, row: dict) -> bool:
        return all(str(row.get(k)) == str(v) for k, v in self._filters)

    def execute(self):
        rows = self.db.setdefault(self.table, [])
        now = datetime.now(timezone.utc).isoformat()

        if self._op == "select":
            matched = [dict(r) for r in rows if self._matches(r)]
            if self._order_col:
                matched.sort(key=lambda r: r.get(self._order_col) or "", reverse=self._order_desc)
            if self._limit is not None:
                matched = matched[: self._limit]
            if self._maybe_single:
                return SimpleNamespace(data=matched[0] if matched else None, count=len(matched))
            return SimpleNamespace(data=matched, count=len(matched))

        if self._op == "insert":
            items = self._payload if isinstance(self._payload, list) else [self._payload]
            inserted = []
            for item in items:
                row = dict(item)
                row.setdefault("id", str(uuid.uuid4()))
                row.setdefault("created_at", now)
                row.setdefault("updated_at", now)
                rows.append(row)
                inserted.append(dict(row))
            return SimpleNamespace(data=inserted)

        if self._op == "upsert":
            item = dict(self._payload)
            key = None
            if self.table == "policy_documents":
                key = next((r for r in rows if r.get("document_name") == item.get("document_name")), None)
            elif self.table == "policy_feedback":
                key = next(
                    (
                        r
                        for r in rows
                        if r.get("message_id") == item.get("message_id")
                        and r.get("farmer_id") == item.get("farmer_id")
                    ),
                    None,
                )
            if key is not None:
                key.update(item)
                key["updated_at"] = now
                return SimpleNamespace(data=[dict(key)])
            item.setdefault("id", str(uuid.uuid4()))
            item.setdefault("created_at", now)
            item.setdefault("updated_at", now)
            rows.append(item)
            return SimpleNamespace(data=[dict(item)])

        if self._op == "update":
            updated = []
            for r in rows:
                if self._matches(r):
                    r.update(self._payload)
                    updated.append(dict(r))
            return SimpleNamespace(data=updated)

        if self._op == "delete":
            remaining = [r for r in rows if not self._matches(r)]
            deleted = [r for r in rows if self._matches(r)]
            self.db[self.table] = remaining
            return SimpleNamespace(data=deleted)

        return SimpleNamespace(data=[])


class _FakePgvectorSupabaseClient:
    def __init__(self) -> None:
        self.db: dict[str, list[dict]] = {
            "policy_documents": [],
            "policy_chunks": [],
            "policy_conversations": [],
            "policy_messages": [],
            "policy_feedback": [],
        }

    def table(self, name: str) -> _FakeQuery:
        return _FakeQuery(self.db, name)

    def rpc(self, fn_name: str, params: dict):
        assert fn_name == "match_policy_chunks"
        q_vec = _parse_pgvector_literal(params["query_embedding"])
        threshold = float(params.get("similarity_threshold", 0.45))
        match_count = int(params.get("match_count", 5))
        doc_filter = params.get("filter_document_name")

        scored = []
        for ch in self.db["policy_chunks"]:
            if doc_filter and ch.get("document_name") != doc_filter:
                continue
            c_vec = _parse_pgvector_literal(ch["embedding"])
            sim = _cosine(q_vec, c_vec)
            if sim >= threshold:
                scored.append(
                    {
                        "id": ch["id"],
                        "document_id": ch["document_id"],
                        "document_name": ch["document_name"],
                        "page_number": ch["page_number"],
                        "section_heading": ch["section_heading"],
                        "chunk_index": ch["chunk_index"],
                        "content": ch["content"],
                        "similarity": sim,
                        "metadata": ch.get("metadata", {}),
                    }
                )
        scored.sort(key=lambda r: r["similarity"], reverse=True)
        limited = scored[:match_count]
        return SimpleNamespace(execute=lambda: SimpleNamespace(data=limited))


class _FakeSupabaseServiceWrapper:
    def __init__(self, client: _FakePgvectorSupabaseClient) -> None:
        self._client = client

    def _get_client(self) -> _FakePgvectorSupabaseClient:
        return self._client


class _FakeGenAIClient:
    def __init__(self, fail_generate: bool = False, fail_embed: bool = False) -> None:
        self.fail_generate = fail_generate
        self.fail_embed = fail_embed
        self.last_prompt: str | None = None
        self.generate_calls = 0
        self.models = self

    def _keyword_vector(self, text: str) -> list[float]:
        low = text.lower()
        # 4-dim basis embeddings padded to 768 dims for deterministic unit tests
        v = [0.0] * 768
        v[0] = 1.0 if ("alpha" in low or "section 1" in low or "overview" in low) else 0.05
        v[1] = 1.0 if ("beta" in low or "appendix" in low or "checklist" in low) else 0.05
        v[2] = 1.0 if ("gamma" in low or "schedule" in low) else 0.05
        norm = math.sqrt(sum(x * x for x in v))
        return [x / norm for x in v]

    def embed_content(self, model: str, contents, config=None):
        if self.fail_embed:
            raise RuntimeError("Simulated Gemini embedding outage")
        items = [contents] if isinstance(contents, str) else list(contents)
        return SimpleNamespace(
            embeddings=[SimpleNamespace(values=self._keyword_vector(txt)) for txt in items]
        )

    def generate_content(self, model: str, contents: str, config=None):
        self.generate_calls += 1
        self.last_prompt = contents
        if self.fail_generate:
            raise RuntimeError("Simulated Gemini 503 generation failure")
        return SimpleNamespace(
            text=(
                "**Policy Facts**\n"
                "- Based strictly on the retrieved source, Section 1 Overview details structure alpha "
                "(neutral_sample.pdf, Page 1).\n\n"
                "**Plain-Language Explanation**\n"
                "- This summarizes the exact text present in Page 1 of the ingested file."
            )
        )


def test_pdf_docx_txt_extraction_and_chunk_metadata(tmp_path: Path):
    # 1. PDF extraction with 2 pages (neutral structural content, NOT invented insurance terms)
    pdf_path = tmp_path / "neutral_sample.pdf"
    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()
    pdf.set_font("Helvetica", size=12)
    pdf.multi_cell(0, 8, "SECTION 1 OVERVIEW\nNeutral reference item alpha appears on page one for parser testing.")
    pdf.add_page()
    pdf.multi_cell(0, 8, "2. APPENDIX CHECKLIST\nChecklist item beta and schedule notes appear on page two.")
    pdf.output(str(pdf_path))

    pdf_segments, pdf_pages = extract_segments_from_file(pdf_path)
    assert pdf_pages == 2
    assert any(s.page_number == 1 and "alpha" in s.text for s in pdf_segments)
    assert any(s.page_number == 2 and s.section_heading == "2. APPENDIX CHECKLIST" and "beta" in s.text for s in pdf_segments)

    # 2. DOCX extraction with headings, page break & table
    docx_path = tmp_path / "neutral_guide.docx"
    doc = DocxDocument()
    doc.add_heading("1. Document Scope", level=1)
    doc.add_paragraph("First page paragraph describing structural unit alpha.")
    doc.add_page_break()
    doc.add_heading("2. Reference Table", level=1)
    tbl = doc.add_table(rows=2, cols=2)
    tbl.cell(0, 0).text = "Code"
    tbl.cell(0, 1).text = "Description"
    tbl.cell(1, 0).text = "R-01"
    tbl.cell(1, 1).text = "Reference item beta"
    doc.save(str(docx_path))

    docx_segments, docx_pages = extract_segments_from_file(docx_path)
    assert docx_pages >= 2
    assert any(s.document_name == "neutral_guide.docx" and s.section_heading == "1. Document Scope" for s in docx_segments)
    assert any("R-01 | Reference item beta" in s.text for s in docx_segments)

    # 3. TXT extraction with form-feed pages & chunk overlap
    txt_path = tmp_path / "neutral_notes.txt"
    long_para = ("Sentence alpha explains document structure clearly. " * 30).strip()
    txt_path.write_text(f"SECTION 1 INTRO\n{long_para}\x0cSECTION 2 END\nPage two gamma note.", encoding="utf-8")

    txt_segments, txt_pages = extract_segments_from_file(txt_path)
    assert txt_pages == 2
    chunks = chunk_segments(txt_segments, chunk_size=300, chunk_overlap=60)
    assert len(chunks) >= 3
    assert chunks[0].document_name == "neutral_notes.txt"
    assert chunks[0].page_number == 1
    assert chunks[0].section_heading == "SECTION 1 INTRO"
    assert chunks[-1].page_number == 2
    assert chunks[-1].section_heading == "SECTION 2 END"
    assert all(ch.chunk_index == idx for idx, ch in enumerate(chunks))


def test_rag_ingestion_retrieval_grounding_citations_and_empty_guardrail(tmp_path: Path):
    pdf_path = tmp_path / "neutral_sample.pdf"
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=12)
    pdf.multi_cell(0, 8, "SECTION 1 OVERVIEW\nNeutral document alpha explains structural record verification.")
    pdf.add_page()
    pdf.multi_cell(0, 8, "SECTION 2 APPENDIX\nChecklist item beta covers neutral attachment steps.")
    pdf.output(str(pdf_path))

    fake_sb = _FakePgvectorSupabaseClient()
    fake_genai = _FakeGenAIClient()
    settings = BackendSettings(
        supabase_url="https://example.supabase.co",
        supabase_service_role_key="service-role-test",
        gemini_api_key="gemini-test-key",
        rag_min_similarity=0.50,
    )

    rag = PolicyRagService(
        settings=settings,
        supabase_service=_FakeSupabaseServiceWrapper(fake_sb),
        genai_client=fake_genai,
    )

    # Case A: Empty knowledge base (0 documents) -> refuses cleanly without calling Gemini
    empty_resp = rag.chat(farmer_id="farmer-1", message="Explain section alpha")
    assert empty_resp["grounded"] is False
    assert empty_resp["citations"] == []
    assert empty_resp["documents_indexed"] == 0
    assert POLICY_ASSISTANT_DISCLAIMER in empty_resp["disclaimer"]
    assert fake_genai.generate_calls == 0

    # Ingest real extracted PDF segments with deterministic mock embeddings
    ingestion = PolicyIngestionService(
        settings=settings,
        supabase_service=_FakeSupabaseServiceWrapper(fake_sb),
        embed_fn=lambda texts, task: [fake_genai._keyword_vector(t) for t in texts],
    )
    ingest_res = ingestion.ingest_file(pdf_path)
    assert ingest_res["status"] == "ingested"
    assert ingest_res["chunk_count"] >= 2
    assert ingestion.ingest_file(pdf_path)["status"] == "skipped_unchanged"

    # Case B: Relevant query -> retrieves matching chunk & returns accurate citations
    resp = rag.chat(farmer_id="farmer-1", message="Tell me about section 1 overview alpha")
    assert resp["grounded"] is True
    assert resp["documents_indexed"] == 1
    assert len(resp["citations"]) >= 1
    top_cit = resp["citations"][0]
    assert top_cit["document_name"] == "neutral_sample.pdf"
    assert top_cit["page_number"] == 1
    assert top_cit["section_heading"] == "SECTION 1 OVERVIEW"
    assert fake_genai.generate_calls == 1
    assert "[Source 1] Document: neutral_sample.pdf | Page: 1" in (fake_genai.last_prompt or "")

    # Case C: Completely unrelated query below similarity threshold -> does NOT hallucinate
    calls_before = fake_genai.generate_calls
    high_thresh_rag = PolicyRagService(
        settings=BackendSettings(
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="service-role-test",
            gemini_api_key="gemini-test-key",
            rag_min_similarity=0.95,
        ),
        supabase_service=_FakeSupabaseServiceWrapper(fake_sb),
        genai_client=fake_genai,
    )
    no_match = high_thresh_rag.chat(farmer_id="farmer-1", message="What does unrelated topic zzz say?")
    assert no_match["grounded"] is False
    assert no_match["citations"] == []
    assert "cannot be established" in no_match["answer"].lower()
    assert fake_genai.generate_calls == calls_before


def test_policy_endpoints_failures_and_farmer_isolation(tmp_path: Path):
    pdf_path = tmp_path / "neutral_doc.pdf"
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=12)
    pdf.multi_cell(0, 8, "SECTION 1 OVERVIEW\nNeutral document alpha entry.")
    pdf.output(str(pdf_path))

    fake_sb = _FakePgvectorSupabaseClient()
    fake_genai = _FakeGenAIClient()
    settings = BackendSettings(
        supabase_url="https://example.supabase.co",
        supabase_service_role_key="service-role-test",
        gemini_api_key="gemini-test-key",
        rag_min_similarity=0.50,
    )
    ingestion = PolicyIngestionService(
        settings=settings,
        supabase_service=_FakeSupabaseServiceWrapper(fake_sb),
        embed_fn=lambda texts, task: [fake_genai._keyword_vector(t) for t in texts],
    )
    ingestion.ingest_file(pdf_path)

    rag = PolicyRagService(
        settings=settings,
        supabase_service=_FakeSupabaseServiceWrapper(fake_sb),
        genai_client=fake_genai,
    )

    farmer_a = AuthenticatedUser(id="uid-a", email="a@example.com", full_name="Farmer A", phone=None, role="farmer")
    farmer_b = AuthenticatedUser(id="uid-b", email="b@example.com", full_name="Farmer B", phone=None, role="farmer")
    current_user = {"user": farmer_a}

    app.dependency_overrides[get_current_user] = lambda: current_user["user"]

    import app.api.routes.policy as policy_route

    orig_getter = policy_route.get_policy_rag_service
    policy_route.get_policy_rag_service = lambda: rag
    try:
        client = TestClient(app)

        # Farmer A asks a grounded question
        r_chat_a = client.post("/api/policy/chat", json={"message": "Explain overview alpha"})
        assert r_chat_a.status_code == 200, r_chat_a.text
        chat_a = r_chat_a.json()
        conv_id = chat_a["conversation_id"]
        msg_id = chat_a["message_id"]
        assert chat_a["grounded"] is True
        assert chat_a["citations"][0]["document_name"] == "neutral_doc.pdf"

        # Farmer A submits feedback
        r_fb_a = client.post("/api/policy/feedback", json={"message_id": msg_id, "rating": "helpful"})
        assert r_fb_a.status_code == 200
        assert r_fb_a.json()["rating"] == "helpful"

        # Farmer A reads own history
        r_hist_a = client.get(f"/api/policy/history?conversation_id={conv_id}")
        assert r_hist_a.status_code == 200
        assert len(r_hist_a.json()["messages"]) == 2

        # Farmer B MUST be blocked from accessing Farmer A's conversation or feedback
        current_user["user"] = farmer_b
        r_hist_b = client.get(f"/api/policy/history?conversation_id={conv_id}")
        assert r_hist_b.status_code == 403

        r_chat_b_hijack = client.post(
            "/api/policy/chat",
            json={"message": "Overview alpha", "conversation_id": conv_id},
        )
        assert r_chat_b_hijack.status_code == 403

        r_fb_b = client.post(
            "/api/policy/feedback",
            json={"message_id": msg_id, "rating": "not_helpful"},
        )
        assert r_fb_b.status_code == 403

        # Gemini failure handling returns HTTP 502 cleanly without fabricating messages
        fake_genai.fail_generate = True
        msg_count_before = len(fake_sb.db["policy_messages"])
        r_fail = client.post("/api/policy/chat", json={"message": "Explain overview alpha"})
        assert r_fail.status_code == 502
        assert len(fake_sb.db["policy_messages"]) == msg_count_before
    finally:
        policy_route.get_policy_rag_service = orig_getter
        app.dependency_overrides.clear()


def test_multilingual_policy_chat_languages_and_citations(tmp_path: Path):
    txt_path = tmp_path / "neutral_multi.txt"
    txt_path.write_text(
        "SECTION 1 OVERVIEW\nNeutral reference item alpha appears on page one for multilingual testing.",
        encoding="utf-8",
    )

    fake_sb = _FakePgvectorSupabaseClient()
    fake_genai = _FakeGenAIClient()
    settings = BackendSettings(
        supabase_url="https://example.supabase.co",
        supabase_service_role_key="service-role-test",
        gemini_api_key="gemini-test-key",
        rag_min_similarity=0.50,
    )
    ingestion = PolicyIngestionService(
        settings=settings,
        supabase_service=_FakeSupabaseServiceWrapper(fake_sb),
        embed_fn=lambda texts, task: [fake_genai._keyword_vector(t) for t in texts],
    )
    ingestion.ingest_file(txt_path)

    rag = PolicyRagService(
        settings=settings,
        supabase_service=_FakeSupabaseServiceWrapper(fake_sb),
        genai_client=fake_genai,
    )

    farmer = AuthenticatedUser(
        id="uid-multi", email="multi@example.com", full_name="Multi Farmer", phone=None, role="farmer"
    )
    app.dependency_overrides[get_current_user] = lambda: farmer

    import app.api.routes.policy as policy_route

    orig_getter = policy_route.get_policy_rag_service
    policy_route.get_policy_rag_service = lambda: rag
    try:
        client = TestClient(app)

        # Default omits language -> defaults to "en" cleanly
        r_default = client.post("/api/policy/chat", json={"message": "Explain overview alpha"})
        assert r_default.status_code == 200, r_default.text
        d_default = r_default.json()
        assert d_default["language"] == "en"
        assert d_default["grounded"] is True
        assert d_default["citations"][0]["document_name"] == "neutral_multi.txt"
        assert "OUTPUT LANGUAGE: English" in (fake_genai.last_prompt or "")

        # Explicit hi / mr / kn pass target language instructions while keeping citations intact
        expected_labels = {
            "hi": "Hindi (Devanagari script)",
            "mr": "Marathi (Devanagari script)",
            "kn": "Kannada (Kannada script)",
        }
        for lang_code, lang_label in expected_labels.items():
            r_lang = client.post(
                "/api/policy/chat",
                json={"message": "Explain overview alpha", "language": lang_code},
            )
            assert r_lang.status_code == 200, r_lang.text
            payload = r_lang.json()
            assert payload["language"] == lang_code
            assert payload["grounded"] is True
            assert payload["citations"][0]["document_name"] == "neutral_multi.txt"
            assert lang_label in (fake_genai.last_prompt or "")

        # Invalid language code is rejected by Pydantic
        r_bad = client.post(
            "/api/policy/chat",
            json={"message": "Explain overview alpha", "language": "fr"},
        )
        assert r_bad.status_code == 422

        # Empty knowledge base returns localized guardrail notice in Hindi without calling Gemini generate
        empty_sb = _FakePgvectorSupabaseClient()
        empty_rag = PolicyRagService(
            settings=settings,
            supabase_service=_FakeSupabaseServiceWrapper(empty_sb),
            genai_client=fake_genai,
        )
        policy_route.get_policy_rag_service = lambda: empty_rag
        calls_before = fake_genai.generate_calls
        r_empty_hi = client.post(
            "/api/policy/chat",
            json={"message": "Explain overview alpha", "language": "hi"},
        )
        assert r_empty_hi.status_code == 200
        assert r_empty_hi.json()["grounded"] is False
        assert r_empty_hi.json()["language"] == "hi"
        assert "AgriClaim AI ज्ञान आधार" in r_empty_hi.json()["answer"]
        assert fake_genai.generate_calls == calls_before
    finally:
        policy_route.get_policy_rag_service = orig_getter
        app.dependency_overrides.clear()


def test_pgvector_migration_and_rls_present():
    mig_path = (
        Path(__file__).resolve().parents[2]
        / "supabase"
        / "migrations"
        / "004_policy_rag_pgvector.sql"
    )
    sql = mig_path.read_text(encoding="utf-8")
    assert "CREATE EXTENSION IF NOT EXISTS vector" in sql
    assert "VECTOR(768)" in sql
    assert "match_policy_chunks" in sql
    for tbl in (
        "public.policy_documents",
        "public.policy_chunks",
        "public.policy_conversations",
        "public.policy_messages",
        "public.policy_feedback",
    ):
        assert f"ALTER TABLE {tbl} ENABLE ROW LEVEL SECURITY" in sql
