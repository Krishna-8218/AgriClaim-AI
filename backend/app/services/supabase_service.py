"""Server-side Supabase Auth verification, profile resolution, RLS-safe queries, and private storage."""

from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import Any

from supabase import Client, create_client

from app.core.config import BackendSettings, get_settings


class SupabaseNotConfiguredError(RuntimeError):
    """Raised when SUPABASE_URL or SUPABASE_SERVICE_ROLE_KEY is missing."""


class InvalidTokenError(PermissionError):
    """Raised when a bearer token is missing, malformed, expired, or invalid."""


@dataclass(frozen=True)
class AuthenticatedUser:
    id: str
    email: str | None
    full_name: str
    phone: str | None
    role: str
    created_at: str | None = None


class SupabaseService:
    """Backend Supabase helper using service-role credentials strictly on the server."""

    def __init__(self, settings: BackendSettings | None = None) -> None:
        self.settings = settings or get_settings()
        self._lock = threading.Lock()
        self._admin_client: Client | None = None

    def _get_client(self) -> Client:
        if not self.settings.is_supabase_configured:
            raise SupabaseNotConfiguredError(
                "Supabase backend integration is not configured. Set SUPABASE_URL and "
                "SUPABASE_SERVICE_ROLE_KEY in backend/.env."
            )
        with self._lock:
            if self._admin_client is None:
                self._admin_client = create_client(
                    self.settings.supabase_url,
                    self.settings.supabase_service_role_key,
                )
            return self._admin_client

    def verify_access_token(self, token: str) -> AuthenticatedUser:
        """Verify Supabase JWT access token server-side and load authoritative profile role."""
        clean_tok = (token or "").strip()
        if not clean_tok:
            raise InvalidTokenError("Missing authentication token.")

        client = self._get_client()
        try:
            user_resp = client.auth.get_user(clean_tok)
        except Exception as exc:
            raise InvalidTokenError(f"Invalid or expired Supabase access token: {type(exc).__name__}") from exc

        auth_user = getattr(user_resp, "user", None)
        if auth_user is None or not getattr(auth_user, "id", None):
            raise InvalidTokenError("Supabase access token did not resolve to a valid user.")

        user_id = str(auth_user.id)
        email = getattr(auth_user, "email", None)
        meta = getattr(auth_user, "user_metadata", None) or {}

        prof_resp = (
            client.table("profiles")
            .select("id, full_name, phone, role, created_at")
            .eq("id", user_id)
            .maybe_single()
            .execute()
        )
        prof = getattr(prof_resp, "data", None)

        if not prof:
            # Auto-provision farmer profile if missing; NEVER trust client-supplied role metadata
            fallback_name = str(meta.get("full_name") or "").strip()
            if len(fallback_name) < 2:
                fallback_name = (email or "Farmer").split("@")[0] or "Farmer User"
                if len(fallback_name) < 2:
                    fallback_name = "Farmer User"
            fallback_phone = str(meta.get("phone") or "").strip() or None
            created = (
                client.table("profiles")
                .upsert(
                    {
                        "id": user_id,
                        "full_name": fallback_name,
                        "phone": fallback_phone,
                        "role": "farmer",
                    },
                    on_conflict="id",
                )
                .execute()
            )
            rows = getattr(created, "data", None) or []
            prof = rows[0] if rows else {
                "id": user_id,
                "full_name": fallback_name,
                "phone": fallback_phone,
                "role": "farmer",
                "created_at": None,
            }

        role = str(prof.get("role") or "farmer")
        if role not in {"farmer", "officer"}:
            role = "farmer"

        return AuthenticatedUser(
            id=user_id,
            email=email,
            full_name=str(prof.get("full_name") or "Farmer"),
            phone=prof.get("phone"),
            role=role,
            created_at=prof.get("created_at"),
        )

    def update_own_profile(self, user_id: str, full_name: str, phone: str | None) -> dict[str, Any]:
        client = self._get_client()
        resp = (
            client.table("profiles")
            .update({"full_name": full_name.strip(), "phone": (phone or "").strip() or None})
            .eq("id", user_id)
            .execute()
        )
        rows = getattr(resp, "data", None) or []
        if not rows:
            raise LookupError("Profile record not found.")
        return rows[0]

    def upload_private_image(
        self,
        farmer_id: str,
        assessment_id: str,
        ext: str,
        payload: bytes,
        content_type: str,
    ) -> dict[str, str | None]:
        client = self._get_client()
        safe_ext = ext if ext.startswith(".") else f".{ext}"
        object_path = f"{farmer_id}/assessments/{assessment_id}{safe_ext.lower()}"

        client.storage.from_(self.settings.supabase_storage_bucket).upload(
            path=object_path,
            file=payload,
            file_options={"content-type": content_type, "upsert": "false"},
        )
        signed_url = self.create_signed_url(object_path)
        return {"image_path": object_path, "signed_image_url": signed_url}

    def create_signed_url(self, object_path: str, expires_in: int | None = None) -> str | None:
        if not object_path:
            return None
        client = self._get_client()
        ttl = expires_in or self.settings.signed_url_ttl_seconds
        res = client.storage.from_(self.settings.supabase_storage_bucket).create_signed_url(object_path, ttl)
        if isinstance(res, dict):
            return res.get("signedURL") or res.get("signedUrl")
        return None

    def save_assessment(
        self,
        assessment_id: str,
        farmer_id: str,
        image_path: str,
        crop_name: str | None,
        model_a_result: dict[str, Any] | None,
        model_b_result: dict[str, Any] | None,
        model_c_result: dict[str, Any] | None,
        assessment_status: str,
        previous_assessment_id: str | None = None,
        farmer_location: str | None = None,
        farmer_symptoms: str | None = None,
    ) -> dict[str, Any]:
        client = self._get_client()
        base_payload = {
            "id": assessment_id,
            "farmer_id": farmer_id,
            "image_path": image_path,
            "crop_name": crop_name,
            "model_a_result": model_a_result,
            "model_b_result": model_b_result,
            "model_c_result": model_c_result,
            "assessment_status": assessment_status,
        }
        extended_payload = dict(base_payload)
        if previous_assessment_id:
            extended_payload["previous_assessment_id"] = previous_assessment_id
        if farmer_location:
            extended_payload["farmer_location"] = farmer_location
        if farmer_symptoms:
            extended_payload["farmer_symptoms"] = farmer_symptoms

        try:
            resp = client.table("assessments").insert(extended_payload).execute()
        except Exception:
            # Backward-compatible fallback if migration 005 columns have not yet been applied
            if extended_payload == base_payload:
                raise
            resp = client.table("assessments").insert(base_payload).execute()

        rows = getattr(resp, "data", None) or []
        return rows[0] if rows else {"id": assessment_id, "created_at": None}

    def list_assessments_for_farmer(self, farmer_id: str, limit: int = 100) -> list[dict[str, Any]]:
        client = self._get_client()
        resp = (
            client.table("assessments")
            .select("*")
            .eq("farmer_id", farmer_id)
            .order("created_at", desc=True)
            .limit(limit)
            .execute()
        )
        rows = getattr(resp, "data", None) or []
        for row in rows:
            row["signed_image_url"] = self.create_signed_url(row.get("image_path", ""))
        return rows

    def get_assessment_for_owner(self, assessment_id: str, requester_id: str) -> dict[str, Any]:
        """Fetch a single saved assessment only if owned strictly by requester_id."""
        client = self._get_client()
        resp = (
            client.table("assessments")
            .select("*")
            .eq("id", assessment_id)
            .maybe_single()
            .execute()
        )
        row = getattr(resp, "data", None)
        if not row:
            raise LookupError("Assessment report not found.")
        if str(row.get("farmer_id")) != str(requester_id):
            raise PermissionError("Forbidden: you cannot access another farmer's assessment report.")
        row["signed_image_url"] = self.create_signed_url(row.get("image_path", ""))
        return row

    def download_private_image(self, object_path: str) -> bytes:
        """Download raw bytes for a private crop-evidence object via service role."""
        if not object_path:
            raise FileNotFoundError("Missing storage object path.")
        client = self._get_client()
        data = client.storage.from_(self.settings.supabase_storage_bucket).download(object_path)
        if not isinstance(data, (bytes, bytearray)):
            raise RuntimeError("Unexpected storage download response type.")
        return bytes(data)

    def create_claim(
        self,
        farmer_id: str,
        assessment_id: str,
        policy_number: str,
        farm_location: str,
        crop_type: str,
        incident_date: str,
        description: str,
    ) -> dict[str, Any]:
        client = self._get_client()
        # Verify linked assessment exists and belongs strictly to the authenticated farmer
        assess_resp = (
            client.table("assessments")
            .select("id, farmer_id, image_path")
            .eq("id", assessment_id)
            .maybe_single()
            .execute()
        )
        assess = getattr(assess_resp, "data", None)
        if not assess:
            raise LookupError("Referenced assessment not found.")
        if str(assess["farmer_id"]) != farmer_id:
            raise PermissionError("Cannot submit a claim linked to another farmer's assessment.")

        # Always force initial claim_status='submitted' and officer_notes=None
        claim_resp = (
            client.table("claims")
            .insert(
                {
                    "farmer_id": farmer_id,
                    "assessment_id": assessment_id,
                    "policy_number": policy_number.strip(),
                    "farm_location": farm_location.strip(),
                    "crop_type": crop_type.strip(),
                    "incident_date": incident_date,
                    "description": description.strip(),
                    "claim_status": "submitted",
                    "officer_notes": None,
                }
            )
            .execute()
        )
        claims = getattr(claim_resp, "data", None) or []
        if not claims:
            raise RuntimeError("Failed to insert claim record.")
        claim = claims[0]

        img_path = str(assess["image_path"])
        ext = img_path.rsplit(".", 1)[-1].lower() if "." in img_path else "jpg"
        mime_map = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "webp": "image/webp", "bmp": "image/bmp"}
        ev_resp = (
            client.table("claim_evidence")
            .insert(
                {
                    "claim_id": claim["id"],
                    "file_path": img_path,
                    "file_type": mime_map.get(ext, "image/jpeg"),
                }
            )
            .execute()
        )
        ev_rows = getattr(ev_resp, "data", None) or []
        for ev in ev_rows:
            ev["signed_url"] = self.create_signed_url(ev["file_path"])
        claim["evidence"] = ev_rows
        return claim

    def list_claims_for_farmer(self, farmer_id: str, limit: int = 25) -> list[dict[str, Any]]:
        client = self._get_client()
        resp = (
            client.table("claims")
            .select("*")
            .eq("farmer_id", farmer_id)
            .order("created_at", desc=True)
            .limit(limit)
            .execute()
        )
        claims = getattr(resp, "data", None) or []
        for claim in claims:
            ev_resp = (
                client.table("claim_evidence")
                .select("*")
                .eq("claim_id", claim["id"])
                .order("uploaded_at", desc=True)
                .execute()
            )
            ev_rows = getattr(ev_resp, "data", None) or []
            for ev in ev_rows:
                ev["signed_url"] = self.create_signed_url(ev["file_path"])
            claim["evidence"] = ev_rows
        return claims


_SUPABASE_SVC: SupabaseService | None = None
_SVC_LOCK = threading.Lock()


def get_supabase_service() -> SupabaseService:
    global _SUPABASE_SVC
    with _SVC_LOCK:
        if _SUPABASE_SVC is None:
            _SUPABASE_SVC = SupabaseService()
        return _SUPABASE_SVC
