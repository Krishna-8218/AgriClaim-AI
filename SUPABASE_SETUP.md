# AgriClaim AI – Supabase Setup Guide (Phase 4A)

This guide explains how to configure Supabase Auth, PostgreSQL schema, Row Level Security (RLS), and the private `crop-evidence` Storage bucket for **AgriClaim AI**.

---

## 1. Create a Supabase Project

1. Sign in to the [Supabase Dashboard](https://supabase.com/dashboard) and click **New project**.
2. Choose an organization, enter a project name (e.g. `agriclaim-ai`), set a strong database password, and select a region.
3. Wait until project provisioning finishes.

---

## 2. Collect Required Credentials from Supabase Dashboard

Open **Project Settings → API** (or **Data API / API Keys**):

| Dashboard Field | Backend Env Variable (`backend/.env`) | Frontend Env Variable (`frontend/.env`) | Exposure Rule |
|---|---|---|---|
| **Project URL** (`https://<ref>.supabase.co`) | `SUPABASE_URL` | `VITE_SUPABASE_URL` | Safe to share |
| **anon / publishable key** | `SUPABASE_ANON_KEY` | `VITE_SUPABASE_ANON_KEY` | Public client key (RLS enforced) |
| **service_role / secret key** | `SUPABASE_SERVICE_ROLE_KEY` | **NEVER PUT HERE** | **Server-only secret** |

Also verify `SUPABASE_STORAGE_BUCKET=crop-evidence` in `backend/.env`.

### Create Local Environment Files

1. **Backend (`AgriClaim-AI/backend/.env`)**:
   Copy `backend/.env.example` to `backend/.env` and replace the placeholder Supabase URL, anon key, and `service_role` key.
2. **Frontend (`AgriClaim-AI/frontend/.env`)**:
   Copy `frontend/.env.example` to `frontend/.env` (or update existing `frontend/.env`) with:
   ```env
   VITE_API_BASE_URL=http://127.0.0.1:8010
   VITE_SUPABASE_URL=https://your-project-ref.supabase.co
   VITE_SUPABASE_ANON_KEY=your-supabase-publishable-or-anon-key
   ```

> **Security Warning:** Never place `SUPABASE_SERVICE_ROLE_KEY` inside `frontend/.env`, any `VITE_*` variable, React code, API responses, or git commits.

---

## 3. Run SQL Migrations (Schema, RLS, Storage)

Open **SQL Editor → New query** in the Supabase Dashboard and execute the three files under `AgriClaim-AI/supabase/migrations/` **in exact numerical order**:

1. `supabase/migrations/001_initial_schema.sql`
   - Creates `profiles`, `assessments`, `claims`, and `claim_evidence` with foreign keys, constraints, and indexes.
   - Adds `handle_new_user()` trigger so every public signup automatically creates a `profiles` row with `role = 'farmer'` (ignoring any client-supplied role metadata).
   - Adds `prevent_role_self_escalation()` and `enforce_claim_security_rules()` triggers.
2. `supabase/migrations/002_row_level_security.sql`
   - Enables RLS on `profiles`, `assessments`, `claims`, and `claim_evidence`.
   - Enforces farmer ownership (`auth.uid()`) and officer-only claim updates (`public.is_officer()`).
3. `supabase/migrations/003_storage_crop_evidence.sql`
   - Creates the **private** bucket `crop-evidence` (`public = false`, 10 MiB size limit, JPG/PNG/WEBP/BMP MIME whitelist).
   - Adds storage RLS policies restricting farmer uploads/reads to `{farmer_id}/...` paths and officer reads via signed URLs.
4. `supabase/migrations/004_policy_rag_pgvector.sql`
   - Enables the `vector` (`pgvector`) extension and creates `policy_documents`, `policy_chunks` (`VECTOR(768)` + HNSW cosine index), `match_policy_chunks(...)` RPC, `policy_conversations`, `policy_messages`, and `policy_feedback`.
   - Enforces farmer-only RLS on conversations, messages, and feedback, and read-only policy access for authenticated users.

---

## 4. Configure Authentication Settings

1. In Supabase Dashboard → **Authentication → Providers → Email**, ensure Email provider is enabled.
2. Optionally toggle **Confirm email**:
   - Enabled: farmers receive a confirmation email before getting a session token.
   - Disabled (convenient for local testing): farmers sign in immediately after signup.
3. Under **Authentication → URL Configuration**, add `http://127.0.0.1:5174` and `http://localhost:5174` to **Redirect URLs**.

---

## 5. Provision an Officer Account (Admin-Only)

Public registration **cannot** create officer accounts. To promote a trusted user to `'officer'`:

1. Have the user register normally (or create the user via Supabase Dashboard → **Authentication → Users**).
2. Run this administrative query in the Supabase **SQL Editor**:
   ```sql
   UPDATE public.profiles
   SET role = 'officer'
   WHERE id = '<target-auth-user-uuid>';
   ```

---

## 6. Start Backend & Frontend Together

From `AgriClaim-AI`:
- **Backend**:
  ```powershell
  cd backend
  ..\.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8010
  ```
- **Frontend**:
  ```powershell
  cd frontend
  npm run dev
  ```
