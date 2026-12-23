"""Tests for AI Crop Doctor, 7-Day Action Plan, Verified Agri RAG, Chemical Safety Gate & Follow-Up Comparison."""

from __future__ import annotations

import json
import math
import uuid
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.api.deps import get_current_user
from app.core.config import BackendSettings
from app.main import app
from app.services.agri_knowledge_service import AgriKnowledgeService
from app.services.crop_doctor_service import CropDoctorService
from app.services.supabase_service import AuthenticatedUser


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return (dot / (na * nb)) if na and nb else 0.0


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
            if self.table == "agri_knowledge_documents":
                key = next((r for r in rows if r.get("document_name") == item.get("document_name")), None)
            elif self.table == "crop_doctor_reports":
                key = next(
                    (
                        r
                        for r in rows
                        if r.get("assessment_id") == item.get("assessment_id")
                        and r.get("language") == item.get("language")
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

        if self._op == "delete":
            remaining = [r for r in rows if not self._matches(r)]
            deleted = [r for r in rows if self._matches(r)]
            self.db[self.table] = remaining
            return SimpleNamespace(data=deleted)

        return SimpleNamespace(data=[])


class _FakeAgriSupabase:
    def __init__(self) -> None:
        self.db: dict[str, list[dict]] = {
            "assessments": [],
            "crop_doctor_reports": [],
            "agri_knowledge_documents": [],
            "agri_knowledge_chunks": [],
        }

    def _get_client(self):
        return self

    def table(self, name: str) -> _FakeQuery:
        return _FakeQuery(self.db, name)

    def get_assessment_for_owner(self, assessment_id: str, requester_id: str) -> dict:
        row = next((r for r in self.db["assessments"] if str(r["id"]) == str(assessment_id)), None)
        if not row:
            raise LookupError("Assessment report not found.")
        if str(row["farmer_id"]) != str(requester_id):
            raise PermissionError("Forbidden: you cannot access another farmer's assessment report.")
        return dict(row)

    def rpc(self, fn_name: str, params: dict):
        assert fn_name == "match_agri_knowledge_chunks"
        q_vec = _parse_pgvector_literal(params["query_embedding"])
        threshold = float(params.get("similarity_threshold", 0.45))
        match_count = int(params.get("match_count", 5))
        filter_crop = (params.get("filter_crop") or "").strip().lower() or None

        scored = []
        for ch in self.db["agri_knowledge_chunks"]:
            ch_crop = (ch.get("applicable_crop") or "").strip().lower() or None
            if filter_crop and ch_crop and ch_crop not in {filter_crop, "general"}:
                continue
            sim = _cosine(q_vec, _parse_pgvector_literal(ch["embedding"]))
            if sim >= threshold:
                scored.append({**ch, "similarity": sim})
        scored.sort(key=lambda r: r["similarity"], reverse=True)
        return SimpleNamespace(execute=lambda: SimpleNamespace(data=scored[:match_count]))


class _FakeGeminiDoctorClient:
    def __init__(self, fail_generate: bool = False, try_hallucinate_chemical: bool = False) -> None:
        self.fail_generate = fail_generate
        self.try_hallucinate_chemical = try_hallucinate_chemical
        self.last_prompt: str | None = None
        self.models = self

    def _vec(self, text: str) -> list[float]:
        low = text.lower()
        v = [0.0] * 768
        v[0] = 1.0 if ("maize" in low or "blight" in low) else 0.05
        v[1] = 1.0 if ("drought" in low or "water" in low) else 0.05
        norm = math.sqrt(sum(x * x for x in v))
        return [x / norm for x in v]

    def embed_content(self, model: str, contents, config=None):
        items = [contents] if isinstance(contents, str) else list(contents)
        return SimpleNamespace(embeddings=[SimpleNamespace(values=self._vec(t)) for t in items])

    def generate_content(self, model: str, contents: str, config=None):
        self.last_prompt = contents
        if self.fail_generate:
            raise RuntimeError("Simulated Gemini outage")

        chems = []
        if self.try_hallucinate_chemical:
            chems.append(
                {
                    "product_or_active_ingredient": "UnverifiedSpray 50EC",
                    "target_condition": "Northern Leaf Blight",
                    "verified_guidance_summary": "Apply 2ml/L",
                    "source_name": "Invented Source",
                    "source_reference": "fake_unverified.pdf",
                }
            )
        payload = {
            "plain_explanation": "Field leaves show spots matching northern leaf blight screening.",
            "uncertainty_disclaimer": "Visual AI clue only — confirm with your local KVK advisor.",
            "what_extent_means": "About 35% of the visible canopy inside this single photograph shows stress.",
            "single_photo_limitations": "One photo cannot represent the entire plot.",
            "immediate_actions": ["Inspect neighboring maize rows carefully.", "Avoid evening overhead irrigation."],
            "preventive_practices": ["Maintain field hygiene and remove weeds around borders."],
            "spread_management": ["Inspect healthy rows before entering affected patches."],
            "irrigation_and_hygiene": ["Irrigate near roots in morning hours."],
            "crop_specific_notes": ["Keep sowing date ready for KVK consultation."],
            "safe_chemical_recommendations": chems,
            "chemical_treatment_notice": "Only use approved sprays verified by a KVK officer.",
            "seven_day_action_plan": [
                {"day_range": "Day 1", "title": "Inspect nearby rows", "tasks": ["Count affected plants"], "monitoring_focus": "Lower leaves"},
                {"day_range": "Days 2-3", "title": "Check spread", "tasks": ["Keep foliage dry"], "monitoring_focus": "Upper leaves"},
                {"day_range": "Days 4-5", "title": "Consult KVK if spreading", "tasks": ["Review Day 1 notes"], "monitoring_focus": "Lesion growth"},
                {"day_range": "Days 6-7", "title": "Upload follow-up photo", "tasks": ["Take daylight photo and compare"], "monitoring_focus": "New growth"},
            ],
            "when_to_seek_expert_help": ["If lesions spread rapidly or before spraying chemicals."],
        }
        return SimpleNamespace(text=json.dumps(payload))


def _sample_assessment(aid: str, farmer_id: str, crop: str = "maize", cond: str = "maize__northern_leaf_blight", cat: str = "disease", extent: float = 35.0, drought_prob: float = 0.25, created: str = "2026-12-20T10:00:00Z", missing_b: bool = False) -> dict:
    return {
        "id": aid,
        "farmer_id": farmer_id,
        "image_path": f"{farmer_id}/assessments/{aid}.jpg",
        "crop_name": crop,
        "assessment_status": "partial_success" if missing_b else "success",
        "created_at": created,
        "model_a_result": {
            "predicted_crop": crop,
            "predicted_crop_confidence": 0.91,
            "conditioning_crop_used": crop,
            "predicted_condition": cond,
            "category": cat,
            "confidence": 0.81,
            "top_3_predictions": [{"condition": cond, "category": cat, "confidence": 0.81}],
        },
        "model_b_result": None if missing_b else {
            "predicted_class": "DS",
            "damage_label": "Disease Damage",
            "confidence": 0.77,
            "estimated_extent_pct": extent,
        },
        "model_c_result": {
            "growth_stage": {"predicted_code": "V", "label": "Vegetative", "confidence": 0.85},
            "drought": {"predicted_drought": drought_prob >= 0.5, "probability": drought_prob},
            "disturbances": {"predicted_flags": ["None"], "details": []},
        },
    }


def test_chemical_safety_gate_and_missing_agri_docs_and_fallback():
    supa = _FakeAgriSupabase()
    farmer_a = AuthenticatedUser(id="uid-doc-a", email="a@ex.com", full_name="Farmer A", phone=None, role="farmer")
    aid = "11111111-1111-4111-8111-111111111111"
    supa.db["assessments"].append(_sample_assessment(aid, farmer_a.id, missing_b=True))

    settings = BackendSettings(supabase_url="https://example.supabase.co", supabase_service_role_key="srv", gemini_api_key="g-key")
    gemini = _FakeGeminiDoctorClient(try_hallucinate_chemical=True)
    agri = AgriKnowledgeService(settings=settings, supabase_service=supa, genai_client=gemini)
    doctor = CropDoctorService(settings=settings, supabase_service=supa, agri_knowledge_service=agri, genai_client=gemini)

    res = doctor.generate_report(farmer_id=farmer_a.id, assessment_id=aid, farmer_location="Nashik", language="mr")
    assert res["verified_guidance_available"] is False
    assert res["generation_mode"] == "gemini_grounded"
    assert res["persisted"] is True
    # Hallucinated chemical recommendation MUST be stripped when verified_agri_references is empty
    assert res["report"]["crop_protection_and_prevention"]["safe_chemical_recommendations"] == []
    # Partial model B failure handled cleanly without inventing extent
    assert res["report"]["visible_damage_and_severity"]["available"] is False
    assert res["report"]["what_may_be_wrong"]["per_model_confidences"]

    # When Gemini fails, graceful structured_fallback keeps system usable without crashing
    gemini_down = _FakeGeminiDoctorClient(fail_generate=True)
    doctor_fb = CropDoctorService(settings=settings, supabase_service=supa, agri_knowledge_service=agri, genai_client=gemini_down)
    res_fb = doctor_fb.generate_report(farmer_id=farmer_a.id, assessment_id=aid, language="hi", regenerate=True)
    assert res_fb["generation_mode"] == "structured_fallback"
    assert res_fb["report"]["crop_protection_and_prevention"]["safe_chemical_recommendations"] == []
    assert len(res_fb["report"]["seven_day_action_plan"]) == 4


def test_agri_rag_retrieval_followup_comparison_and_owner_isolation(tmp_path: Path):
    advisory_txt = tmp_path / "icar_maize_blight.txt"
    advisory_txt.write_text(
        "SECTION 1 MANAGEMENT\nICAR advises removing lower severely blighted maize leaves carefully and avoiding dense canopy wetness.",
        encoding="utf-8",
    )

    supa = _FakeAgriSupabase()
    farmer_a = AuthenticatedUser(id="uid-a", email="a@ex.com", full_name="Farmer A", phone=None, role="farmer")
    farmer_b = AuthenticatedUser(id="uid-b", email="b@ex.com", full_name="Farmer B", phone=None, role="farmer")

    aid_prev = "aaaaaaaa-1111-4111-8111-111111111111"
    aid_curr = "bbbbbbbb-2222-4222-8222-222222222222"
    aid_tomato = "cccccccc-3333-4333-8333-333333333333"
    supa.db["assessments"].extend([
        _sample_assessment(aid_prev, farmer_a.id, extent=45.0, drought_prob=0.2, created="2026-12-10T09:00:00Z"),
        _sample_assessment(aid_curr, farmer_a.id, extent=25.0, drought_prob=0.2, created="2026-12-17T09:00:00Z"),
        _sample_assessment(aid_tomato, farmer_a.id, crop="tomato", cond="tomato__healthy", cat="healthy", extent=5.0),
    ])

    settings = BackendSettings(supabase_url="https://example.supabase.co", supabase_service_role_key="srv", gemini_api_key="g-key", agri_rag_min_similarity=0.4)
    gemini = _FakeGeminiDoctorClient()
    agri = AgriKnowledgeService(settings=settings, supabase_service=supa, genai_client=gemini)
    ingested = agri.ingest_file(
        advisory_txt,
        doc_metadata={
            "source_name": "ICAR Maize Directorate",
            "source_reference": "ICAR Maize Protection Guide 2025",
            "applicable_crop": "maize",
            "relevant_condition": "northern leaf blight",
            "region": "India",
            "last_verified_date": "2025-10-01",
        },
    )
    assert ingested["status"] == "ingested"

    doctor = CropDoctorService(settings=settings, supabase_service=supa, agri_knowledge_service=agri, genai_client=gemini)

    current_user = {"user": farmer_a}
    app.dependency_overrides[get_current_user] = lambda: current_user["user"]
    import app.api.routes.crop_doctor as route_mod

    orig_doc = route_mod.get_crop_doctor_service
    orig_agri = route_mod.get_agri_knowledge_service
    route_mod.get_crop_doctor_service = lambda: doctor
    route_mod.get_agri_knowledge_service = lambda: agri
    try:
        client = TestClient(app)

        r_status = client.get("/api/crop-doctor/knowledge/status")
        assert r_status.status_code == 200
        assert r_status.json()["documents_indexed"] == 1

        # Generate report with follow-up comparison & verified agri citation
        r_gen = client.post(
            "/api/crop-doctor/generate",
            json={
                "assessment_id": aid_curr,
                "previous_assessment_id": aid_prev,
                "farmer_location": "Pune, Maharashtra",
                "farmer_symptoms": "Spots appear smaller after clearing lower leaves",
                "language": "en",
            },
        )
        assert r_gen.status_code == 200, r_gen.text
        data = r_gen.json()
        assert data["verified_guidance_available"] is True
        refs = data["report"]["sources_and_disclaimer"]["retrieved_references"]
        assert refs[0]["source_name"] == "ICAR Maize Directorate"
        assert refs[0]["last_verified_date"] == "2025-10-01"
        assert data["followup_comparison"]["overall_trend"] == "likely_improvement"
        assert "do NOT prove biological recovery" in data["followup_comparison"]["scientific_caveat"]

        # Cross-crop follow-up is rejected cleanly with 400
        r_cross = client.post(
            "/api/crop-doctor/generate",
            json={"assessment_id": aid_curr, "previous_assessment_id": aid_tomato},
        )
        assert r_cross.status_code == 400

        # Farmer B is strictly blocked (403) from reading or regenerating Farmer A's report
        current_user["user"] = farmer_b
        r_b_get = client.get(f"/api/crop-doctor/{aid_curr}")
        assert r_b_get.status_code == 403
        r_b_post = client.post("/api/crop-doctor/generate", json={"assessment_id": aid_curr})
        assert r_b_post.status_code == 403
    finally:
        route_mod.get_crop_doctor_service = orig_doc
        route_mod.get_agri_knowledge_service = orig_agri
        app.dependency_overrides.clear()


def test_migration_005_defines_crop_doctor_and_agri_rls():
    sql = (
        Path(__file__).resolve().parents[2]
        / "supabase"
        / "migrations"
        / "005_crop_doctor_and_agri_rag.sql"
    ).read_text(encoding="utf-8")
    assert "CREATE TABLE IF NOT EXISTS public.crop_doctor_reports" in sql
    assert "CREATE TABLE IF NOT EXISTS public.agri_knowledge_documents" in sql
    assert "CREATE TABLE IF NOT EXISTS public.agri_knowledge_chunks" in sql
    assert "match_agri_knowledge_chunks" in sql
    assert "ALTER TABLE public.crop_doctor_reports ENABLE ROW LEVEL SECURITY" in sql
    assert "ALTER TABLE public.agri_knowledge_documents ENABLE ROW LEVEL SECURITY" in sql
    assert "ALTER TABLE public.agri_knowledge_chunks ENABLE ROW LEVEL SECURITY" in sql
