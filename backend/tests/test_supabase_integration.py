"""Phase 4A tests: Supabase token verification, profile role security, private storage, claims, and SQL RLS checks."""

from __future__ import annotations

import io
import pathlib
import sys
import uuid
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfReader

BACKEND_DIR = pathlib.Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.main import app
from app.services import supabase_service as supa_mod

ROOT = pathlib.Path(r"D:\main\all_projects\Resume_Project1\AgriClaim-AI")
SAMPLE_IMG = ROOT / "Datasets" / "processed" / "crop_damage" / "test" / "DR" / "101_repeat_2_1309_5365_3739.jpg"


class _FakeStorageBucket:
    def __init__(self, store: dict[str, dict]) -> None:
        self.store = store

    def upload(self, path: str, file: bytes, file_options: dict | None = None) -> dict:
        if path in self.store and (file_options or {}).get("upsert") != "true":
            raise RuntimeError("Object already exists")
        self.store[path] = {"bytes": file, "options": file_options or {}}
        return {"Key": f"crop-evidence/{path}"}

    def create_signed_url(self, path: str, expires_in: int) -> dict:
        return {"signedURL": f"https://fake-project.supabase.co/storage/v1/object/sign/crop-evidence/{path}?token=sig_{expires_in}"}

    def download(self, path: str) -> bytes:
        if path not in self.store:
            raise FileNotFoundError(path)
        return self.store[path]["bytes"]


class _FakeQuery:
    def __init__(self, rows: list[dict], op: str = "select") -> None:
        self.rows = rows
        self.op = op
        self.filters: list[tuple[str, object]] = []
        self.payload: dict | list[dict] | None = None
        self.single = False
        self.lim: int | None = None

    def select(self, *_args):
        self.op = "select"
        return self

    def insert(self, data):
        self.op = "insert"
        self.payload = data
        return self

    def upsert(self, data, on_conflict: str | None = None):
        self.op = "upsert"
        self.payload = data
        return self

    def update(self, data):
        self.op = "update"
        self.payload = data
        return self

    def eq(self, col: str, val):
        self.filters.append((col, val))
        return self

    def order(self, *_args, **_kwargs):
        return self

    def limit(self, n: int):
        self.lim = n
        return self

    def maybe_single(self):
        self.single = True
        return self

    def execute(self):
        def _matches(r: dict) -> bool:
            return all(str(r.get(k)) == str(v) for k, v in self.filters)

        if self.op == "select":
            matched = [dict(r) for r in self.rows if _matches(r)]
            if self.lim is not None:
                matched = matched[: self.lim]
            if self.single:
                return SimpleNamespace(data=matched[0] if matched else None)
            return SimpleNamespace(data=matched)

        if self.op == "insert":
            item = dict(self.payload)
            item.setdefault("id", str(uuid.uuid4()))
            item.setdefault("created_at", "2026-12-16T16:00:00Z")
            item.setdefault("updated_at", "2026-12-16T16:00:00Z")
            item.setdefault("uploaded_at", "2026-12-16T16:00:00Z")
            self.rows.append(item)
            return SimpleNamespace(data=[dict(item)])

        if self.op == "upsert":
            item = dict(self.payload)
            item.setdefault("created_at", "2026-12-16T16:00:00Z")
            existing = next((r for r in self.rows if r["id"] == item["id"]), None)
            if existing:
                existing.update(item)
                return SimpleNamespace(data=[dict(existing)])
            self.rows.append(item)
            return SimpleNamespace(data=[dict(item)])

        if self.op == "update":
            updated = []
            for r in self.rows:
                if _matches(r):
                    r.update(dict(self.payload))
                    updated.append(dict(r))
            return SimpleNamespace(data=updated)

        return SimpleNamespace(data=[])


class _FakeAuth:
    def __init__(self, tokens: dict[str, SimpleNamespace]) -> None:
        self.tokens = tokens

    def get_user(self, jwt_token: str):
        if jwt_token not in self.tokens:
            raise ValueError("Invalid JWT")
        return SimpleNamespace(user=self.tokens[jwt_token])


class _FakeStorage:
    def __init__(self, buckets: dict[str, dict]) -> None:
        self.buckets = buckets

    def from_(self, name: str):
        return _FakeStorageBucket(self.buckets.setdefault(name, {}))


class _FakeSupabaseClient:
    def __init__(self) -> None:
        self.tokens: dict[str, SimpleNamespace] = {
            "tok_farmer_a": SimpleNamespace(
                id="11111111-1111-4111-8111-111111111111",
                email="farmer.a@example.com",
                # Maliciously includes role='officer' in metadata to prove server ignores it
                user_metadata={"full_name": "Farmer Alpha", "phone": "+254700111222", "role": "officer"},
            ),
            "tok_farmer_b": SimpleNamespace(
                id="22222222-2222-4222-8222-222222222222",
                email="farmer.b@example.com",
                user_metadata={"full_name": "Farmer Beta"},
            ),
            "tok_officer": SimpleNamespace(
                id="33333333-3333-4333-8333-333333333333",
                email="officer@agriclaim.example",
                user_metadata={"full_name": "Chief Officer"},
            ),
        }
        self.tables: dict[str, list[dict]] = {
            "profiles": [
                {
                    "id": "33333333-3333-4333-8333-333333333333",
                    "full_name": "Chief Officer",
                    "phone": None,
                    "role": "officer",
                    "created_at": "2026-12-16T15:00:00Z",
                }
            ],
            "assessments": [],
            "claims": [],
            "claim_evidence": [],
        }
        self.buckets: dict[str, dict] = {"crop-evidence": {}}
        self.auth = _FakeAuth(self.tokens)
        self.storage = _FakeStorage(self.buckets)

    def table(self, name: str):
        return _FakeQuery(self.tables[name])


@pytest.fixture()
def fake_supabase(monkeypatch):
    fake_client = _FakeSupabaseClient()
    svc = supa_mod.SupabaseService()
    monkeypatch.setattr(svc, "_get_client", lambda: fake_client)
    monkeypatch.setattr(supa_mod, "_SUPABASE_SVC", svc)
    return fake_client


def test_sql_migrations_and_rls_security_present() -> None:
    mig_dir = ROOT / "supabase" / "migrations"
    s1 = (mig_dir / "001_initial_schema.sql").read_text(encoding="utf-8")
    s2 = (mig_dir / "002_row_level_security.sql").read_text(encoding="utf-8")
    s3 = (mig_dir / "003_storage_crop_evidence.sql").read_text(encoding="utf-8")

    # Schema & role escalation triggers
    for tbl in ("profiles", "assessments", "claims", "claim_evidence"):
        assert f"CREATE TABLE IF NOT EXISTS public.{tbl}" in s1
        assert f"ALTER TABLE public.{tbl} ENABLE ROW LEVEL SECURITY" in s2
    assert "VALUES (NEW.id, safe_name, raw_phone, 'farmer')" in s1
    assert "prevent_role_self_escalation" in s1
    assert "enforce_claim_security_rules" in s1

    # RLS policies & private bucket
    assert "public.is_officer()" in s2
    assert "claims_update_officer_only" in s2
    assert "'crop-evidence'" in s3 and "false" in s3.lower()


def test_existing_assessment_endpoints_work_without_supabase_keys(monkeypatch) -> None:
    monkeypatch.setattr(supa_mod, "_SUPABASE_SVC", supa_mod.SupabaseService())
    with TestClient(app) as client:
        assert client.get("/api/assessment/health").status_code == 200
        # Unconfigured Supabase fails safe (503) on protected endpoints while public /predict keeps running
        r_me = client.get("/api/auth/me", headers={"Authorization": "Bearer anytoken"})
        assert r_me.status_code in (401, 503)


def test_backend_token_verification_and_role_provisioning(fake_supabase) -> None:
    with TestClient(app) as client:
        # 1. Missing or invalid tokens rejected with 401
        assert client.get("/api/auth/me").status_code == 401
        assert client.get("/api/auth/me", headers={"Authorization": "Token bad"}).status_code == 401
        assert client.get("/api/auth/me", headers={"Authorization": "Bearer forged_jwt"}).status_code == 401

        # 2. Valid Farmer A token auto-provisions profile as `farmer` IGNORING client `role='officer'` metadata
        r_a = client.get("/api/auth/me", headers={"Authorization": "Bearer tok_farmer_a"})
        assert r_a.status_code == 200
        prof_a = r_a.json()
        assert prof_a["role"] == "farmer"
        assert prof_a["full_name"] == "Farmer Alpha"

        # 3. Attempting to update `role` via PATCH /api/auth/profile is rejected (422 extra='forbid')
        r_esc = client.patch(
            "/api/auth/profile",
            headers={"Authorization": "Bearer tok_farmer_a"},
            json={"full_name": "Farmer Alpha", "phone": "+254700111222", "role": "officer"},
        )
        assert r_esc.status_code == 422

        # 4. Permitted profile update (`full_name`, `phone`) succeeds cleanly
        r_ok = client.patch(
            "/api/auth/profile",
            headers={"Authorization": "Bearer tok_farmer_a"},
            json={"full_name": "Farmer Alpha Updated", "phone": "+254711000999"},
        )
        assert r_ok.status_code == 200
        assert r_ok.json()["full_name"] == "Farmer Alpha Updated"
        assert r_ok.json()["role"] == "farmer"


def test_unauthorized_officer_access_blocked(fake_supabase) -> None:
    with TestClient(app) as client:
        r_farmer = client.get("/api/claims/officer/access-check", headers={"Authorization": "Bearer tok_farmer_a"})
        assert r_farmer.status_code == 403

        r_officer = client.get("/api/claims/officer/access-check", headers={"Authorization": "Bearer tok_officer"})
        assert r_officer.status_code == 200
        assert r_officer.json()["role"] == "officer"


def test_private_storage_persisted_assessment_and_claim_isolation(fake_supabase) -> None:
    with TestClient(app) as client:
        # Unauthenticated /submit rejected
        with open(SAMPLE_IMG, "rb") as f:
            r_unauth = client.post("/api/assessment/submit", files={"file": ("crop.jpg", f, "image/jpeg")})
        assert r_unauth.status_code == 401

        # Farmer A runs persisted assessment (uploads to private bucket crop-evidence + saves assessment row)
        with open(SAMPLE_IMG, "rb") as f:
            r_sub = client.post(
                "/api/assessment/submit",
                headers={"Authorization": "Bearer tok_farmer_a"},
                files={"file": ("crop.jpg", f, "image/jpeg")},
                data={"crop_name": "maize"},
            )
        assert r_sub.status_code == 201, r_sub.text
        sub = r_sub.json()
        farmer_a_id = "11111111-1111-4111-8111-111111111111"
        assert sub["farmer_id"] == farmer_a_id
        assert sub["image_path"].startswith(f"{farmer_a_id}/assessments/")
        assert "/object/sign/crop-evidence/" in sub["signed_image_url"]
        assert "/object/public/" not in sub["signed_image_url"]
        assert sub["image_path"] in fake_supabase.buckets["crop-evidence"]

        # Farmer B cannot request signed URL for Farmer A's private image path
        r_ev_b = client.get(
            "/api/assessment/evidence-url",
            params={"path": sub["image_path"]},
            headers={"Authorization": "Bearer tok_farmer_b"},
        )
        assert r_ev_b.status_code == 403

        # Farmer A & Officer can obtain signed URL for private image path
        assert (
            client.get(
                "/api/assessment/evidence-url",
                params={"path": sub["image_path"]},
                headers={"Authorization": "Bearer tok_farmer_a"},
            ).status_code
            == 200
        )
        assert (
            client.get(
                "/api/assessment/evidence-url",
                params={"path": sub["image_path"]},
                headers={"Authorization": "Bearer tok_officer"},
            ).status_code
            == 200
        )

        # Farmer B cannot submit a claim linked to Farmer A's assessment
        claim_payload = {
            "assessment_id": sub["assessment_id"],
            "policy_number": "POL-2026-001",
            "farm_location": "Mwea Plot 9",
            "crop_type": "maize",
            "incident_date": "2026-12-15",
            "description": "Severe drought stress observed on maize cobs.",
        }
        r_claim_b = client.post(
            "/api/claims",
            headers={"Authorization": "Bearer tok_farmer_b"},
            json=claim_payload,
        )
        assert r_claim_b.status_code == 403

        # Farmer A submits claim linked to own assessment -> status='submitted', officer_notes=None, evidence attached
        r_claim_a = client.post(
            "/api/claims",
            headers={"Authorization": "Bearer tok_farmer_a"},
            json=claim_payload,
        )
        assert r_claim_a.status_code == 201, r_claim_a.text
        claim_a = r_claim_a.json()
        assert claim_a["claim_status"] == "submitted"
        assert claim_a["officer_notes"] is None
        assert len(claim_a["evidence"]) == 1
        assert claim_a["evidence"][0]["file_path"] == sub["image_path"]

        # Database isolation: Farmer B sees 0 assessments and 0 claims; Farmer A sees 1 & 1
        assert client.get("/api/assessment/history", headers={"Authorization": "Bearer tok_farmer_b"}).json() == []
        assert client.get("/api/claims", headers={"Authorization": "Bearer tok_farmer_b"}).json() == []
        assert len(client.get("/api/assessment/history", headers={"Authorization": "Bearer tok_farmer_a"}).json()) == 1
        assert len(client.get("/api/claims", headers={"Authorization": "Bearer tok_farmer_a"}).json()) == 1

        # Phase 4B: Single assessment report endpoint & cross-farmer protection
        r_det_b = client.get(
            f"/api/assessment/history/{sub['assessment_id']}",
            headers={"Authorization": "Bearer tok_farmer_b"},
        )
        assert r_det_b.status_code == 403
        assert (
            client.get(
                f"/api/assessment/history/{uuid.uuid4()}",
                headers={"Authorization": "Bearer tok_farmer_a"},
            ).status_code
            == 404
        )
        r_det_a = client.get(
            f"/api/assessment/history/{sub['assessment_id']}",
            headers={"Authorization": "Bearer tok_farmer_a"},
        )
        assert r_det_a.status_code == 200
        det = r_det_a.json()
        assert det["id"] == sub["assessment_id"]
        assert det["model_a_result"]["predicted_condition"] is not None
        assert det["model_b_result"]["estimated_extent_pct"] is not None
        assert det["model_c_result"]["growth_stage"]["predicted_code"] is not None

        # Phase 4B: PDF report download & cross-farmer protection
        r_pdf_b = client.get(
            f"/api/assessment/history/{sub['assessment_id']}/report.pdf",
            headers={"Authorization": "Bearer tok_farmer_b"},
        )
        assert r_pdf_b.status_code == 403

        r_pdf_a = client.get(
            f"/api/assessment/history/{sub['assessment_id']}/report.pdf",
            headers={"Authorization": "Bearer tok_farmer_a"},
        )
        assert r_pdf_a.status_code == 200
        assert r_pdf_a.headers["content-type"].startswith("application/pdf")
        assert r_pdf_a.content.startswith(b"%PDF-")

        reader = PdfReader(io.BytesIO(r_pdf_a.content))
        pdf_text = "\n".join(page.extract_text() or "" for page in reader.pages)
        pdf_norm = " ".join(pdf_text.split())
        assert "AgriClaim AI" in pdf_norm
        assert "Farmer Alpha" in pdf_norm
        assert sub["assessment_id"] in pdf_norm
        assert "Model A" in pdf_norm and "Model B" in pdf_norm and "Model C" in pdf_norm
        assert (
            "This report contains preliminary AI-generated crop-condition assessments based on uploaded photographs. "
            "It is not a verified agricultural diagnosis, physical farm inspection, insurance eligibility determination, "
            "or guarantee of crop loss or compensation. Consult a qualified agricultural expert for further evaluation."
        ) in pdf_norm
        assert len(reader.pages[0].images) >= 1
