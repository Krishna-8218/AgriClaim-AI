# AgriClaim AI — Intelligent Crop Condition & Insurance Policy Platform

AgriClaim AI is a full-stack agricultural decision-support platform that combines **three specialized PyTorch computer vision models (Models A, B, and C)** with a **Gemini + pgvector Retrieval-Augmented Generation (RAG) Insurance Policy Assistant**, backed by **FastAPI**, **React + Vite + Tailwind CSS**, and **Supabase** (PostgreSQL, Auth, Row Level Security, and Private Storage).

**Live Demo:** [https://agri-claim-ai.vercel.app](https://agri-claim-ai.vercel.app)

> **Important Notice:** AgriClaim AI provides preliminary AI-generated crop-condition insights and document-grounded policy explanations to help farmers prepare for consultations with agricultural experts or insurance officers. It does **not** produce verified diagnoses, automated claim approvals, or compensation guarantees.

---

## Core Capabilities

### 1. Three Specialist Computer Vision Models (`ml/`)
All three models share an **EfficientNet-B0** backbone family and run inside a unified FastAPI inference service (`CropAssessmentService`) with independent failure isolation, device management (`cuda` / `cpu` fallback), and per-model confidence reporting (scores are never merged into an invented overall score):

- **Model A — Crop Disease & Insect-Pest Classification (`ml/disease_detection/`)**:
  - Multi-head EfficientNet-B0 trained in two stages (PlantVillage pretraining followed by clean PlantDoc + Rice & Maize fine-tuning with controlled replay).
  - Covers **15 crops** and **53 audited classes** (diseases, insect pests, and healthy leaves) with crop-conditioned masking and declared-vs-predicted crop disagreement alerts.
- **Model B — Crop Damage Assessment (`ml/crop_damage/`)**:
  - Dual-head EfficientNet-B0 trained on farmer-grouped manual annotations from Eyes on the Ground (EotG).
  - Predicts **6 primary categories** (`G` Good, `WD` Weed, `DR` Drought, `ND` Nutrient Deficient, `PS` Pest, `DS` Disease) plus **ordinal decile damage extent (`0%–100%`)**, with explicit adjuster-review notices for rare Wind (`WN`) and Flood (`FD`) cases.
- **Model C — Crop Condition Assessment (`ml/crop_condition/`)**:
  - Multi-head EfficientNet-B0 trained on manual EotG annotations for **4-stage crop growth** (`S` Sowing, `V` Vegetative, `F` Flowering, `M` Maturity), **binary drought detection + conditional drought extent**, and **4 multi-label field disturbances** (None/Healthy, Weeds, Drought, Nutrient Deficit), accompanied by crop-domain limitation notices.

### 2. Farmer History, Same-Crop Comparison & PDF Reports (`backend/` + `frontend/`)
- Private farmer image storage in Supabase Storage (`crop-evidence` bucket) accessed exclusively via short-lived signed URLs (`3600s` TTL).
- Full **Assessment History (`/assessment/history`)** with crop search, crop filtering, date sorting, pagination, and side-by-side **Same-Crop Comparison** with explicit non-causal interpretation caveats.
- Dedicated stored report view (`/assessment/history/:assessmentId`) without re-running models and downloadable **PDF Assessment Reports** (`/api/assessment/history/{id}/report.pdf`) containing the farmer's name, assessment ID, date, embedded field photograph, all Model A/B/C outputs, warnings, and mandatory disclaimer.

### 3. Gemini-Powered Policy Assistant using RAG (`/policy-assistant`)
- **Ingestion Pipeline (`backend/app/services/policy_ingestion.py` & `backend/scripts/ingest_policies.py`)**: Extracts text from real `.pdf`, `.docx`, and `.txt` policy files while preserving `document_name`, 1-based `page_number`, and inferred `section_heading`; chunks with configurable size/overlap; deduplicates via SHA-256 hash; embeds via **`gemini-embedding-001` (`768` dims)**; and stores vectors in Supabase PostgreSQL (`pgvector` HNSW index).
- **Grounded Answering (`backend/app/services/policy_rag_service.py`)**: Queries `match_policy_chunks` RPC, checks configurable relevance threshold (`RAG_MIN_SIMILARITY`), short-circuits cleanly if no policy documents are indexed or no excerpts match, generates plain-language explanations with **`gemini-3.5-flash-lite`** via `google-genai`, attaches clickable source citations + farmer feedback (`helpful` / `not_helpful`), and strictly isolates conversations per farmer via RLS and backend ownership checks.

---

## Project Architecture

```
AgriClaim-AI/
├── backend/                  # FastAPI API server, auth/RLS deps, PDF & RAG services
│   ├── app/
│   │   ├── api/routes/       # /api/assessment/*, /api/auth/*, /api/claims/*, /api/policy/*
│   │   ├── core/config.py    # Cross-platform settings (Supabase, ML device, Gemini RAG)
│   │   ├── schemas/          # Pydantic v2 request/response contracts
│   │   └── services/         # Unified ML runner, Supabase client, PDF generator, RAG ingestion/chat
│   ├── scripts/              # ingest_policies.py CLI for PDF/DOCX/TXT policy ingestion
│   ├── tests/                # Pytest integration & unit suites
│   ├── Procfile              # Single-worker Render/Uvicorn start command
│   └── requirements.txt      # Production dependencies (with CPU PyTorch index)
├── frontend/                 # React 19 + Vite + Tailwind CSS v4 (Sage & Ivory UI)
│   ├── src/
│   │   ├── assets/           # Local agricultural hero & banner photography
│   │   ├── components/       # DashboardLayout, Navbar, ProtectedRoute, ComparisonPanel, etc.
│   │   ├── context/          # Supabase Auth session & profile state
│   │   ├── pages/            # Landing, Auth, Dashboard, New Assessment, Results, History, Policy Assistant, Profile
│   │   ├── services/         # assessmentApi.js & policyApi.js
│   │   └── tests/            # Vitest UI & route test suites
│   └── vercel.json           # SPA rewrite & security headers for Vercel
├── ml/                       # Model A (disease_detection), Model B (crop_damage), Model C (crop_condition)
│   └── */artifacts/checkpoints/best_model.pt
├── supabase/migrations/      # Ordered SQL migrations 001–004 (Schema, RLS, Storage, pgvector)
├── Datasets/
│   ├── reports/final_disease_class_mapping.csv  # 19 KB runtime taxonomy mapping for Model A
│   └── scripts/              # Dataset inspection & preprocessing pipeline
├── policy_documents/         # Place real .pdf / .docx / .txt policy files here before ingesting
├── DEPLOYMENT.md             # Vercel + Render + Supabase deployment guide
├── SUPABASE_SETUP.md         # Step-by-step Supabase setup instructions
└── render.yaml               # Render Web Service specification
```

---

## Local Development Setup

### Prerequisites
- Python **3.12+** (virtual environment recommended)
- Node.js **18+** and `npm`
- A configured [Supabase](https://supabase.com/) project and a Google Gemini API key

### 1. Supabase Database & Storage Setup
Run the four SQL migrations under `supabase/migrations/` in exact order inside the **Supabase Dashboard -> SQL Editor**:
1. `001_initial_schema.sql` — `profiles`, `assessments`, `claims`, `claim_evidence`, signup & security triggers
2. `002_row_level_security.sql` — Farmer/officer RLS policies across all tables
3. `003_storage_crop_evidence.sql` — Private `crop-evidence` storage bucket (`10 MiB` limit, image MIME types)
4. `004_policy_rag_pgvector.sql` — `pgvector` extension, `policy_documents`, `policy_chunks` (`VECTOR(768)` + HNSW), `match_policy_chunks` RPC, and farmer-isolated policy chat/feedback tables

See [SUPABASE_SETUP.md](SUPABASE_SETUP.md) for full details.

### 2. Backend Setup
```powershell
cd AgriClaim-AI
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r backend\requirements.txt
copy backend\.env.example backend\.env
```
Fill in `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY`, and `GEMINI_API_KEY` inside `backend/.env` (never commit `.env`), then start the backend:
```powershell
cd backend
uvicorn app.main:app --host 127.0.0.1 --port 8010
```

### 3. Policy Document Ingestion (Optional / Required for Policy Assistant Answers)
No fabricated policy documents are included in this repository. Place your real crop insurance `.pdf`, `.docx`, or `.txt` files inside `policy_documents/` and run:
```powershell
cd backend
python scripts/ingest_policies.py --dir ..\policy_documents
```

### 4. Frontend Setup
```powershell
cd AgriClaim-AI\frontend
npm install
copy .env.example .env
```
Set `VITE_API_BASE_URL=http://127.0.0.1:8010`, `VITE_SUPABASE_URL`, and `VITE_SUPABASE_ANON_KEY` in `frontend/.env`, then start Vite:
```powershell
npm run dev -- --host 127.0.0.1 --port 5174
```
Open `http://127.0.0.1:5174`.

---

## Key Backend API Endpoints

| Method | Endpoint | Auth | Purpose |
|---|---|---|---|
| `GET` | `/api/assessment/health` | Public | Model load status & active device (`cuda` / `cpu`) |
| `POST` | `/api/assessment/predict` | Public | Validate upload & run Models A, B, C without DB persistence |
| `POST` | `/api/assessment/submit` | Bearer JWT | Upload private image, run A/B/C, save to Supabase |
| `GET` | `/api/assessment/history` | Bearer JWT | List authenticated farmer's stored assessments + signed URLs |
| `GET` | `/api/assessment/history/{id}` | Bearer JWT | Owner-verified single stored report |
| `GET` | `/api/assessment/history/{id}/report.pdf` | Bearer JWT | Owner-verified PDF report download with embedded crop image |
| `GET` / `PATCH` | `/api/auth/me`, `/api/auth/profile` | Bearer JWT | Load or update permitted farmer profile fields |
| `POST` | `/api/policy/chat` | Bearer JWT | Grounded Gemini RAG policy Q&A with page citations |
| `GET` | `/api/policy/history` | Bearer JWT | List own policy conversations, docs status, & messages |
| `POST` | `/api/policy/feedback` | Bearer JWT | Save `helpful` / `not_helpful` rating on assistant answers |

---

## Running Tests

### Backend (`pytest`)
```powershell
cd AgriClaim-AI\backend
..\.venv\Scripts\python.exe -m pytest tests -v
```
Runs API validation, multi-model inference isolation, CPU fallback, Supabase RLS/ownership isolation, PDF/DOCX/TXT extraction, pgvector similarity matching, Gemini failure handling, and farmer chat isolation tests (**18 tests**).

### Frontend (`Vitest` & Production Build)
```powershell
cd AgriClaim-AI\frontend
npm test
npm run build
```
Runs auth/route guard, dashboard/history/comparison/PDF report, and Policy Assistant UI tests (**8 tests**) alongside `vite build`.

---

## Production Deployment

- **Frontend**: Vercel (`frontend/` root directory, SPA rules via `frontend/vercel.json`)
- **Backend**: Render Standard (`2 GB RAM / 1 CPU`, `--workers 1`; `512 MB` Free/Starter tiers cannot fit all three PyTorch models in memory simultaneously — measured CPU footprint is ~`865–878 MB` RSS)
- **Database / Auth / Storage**: Existing Supabase project

Follow [DEPLOYMENT.md](DEPLOYMENT.md) for full step-by-step Vercel, Render, CORS, and Supabase URL configuration instructions.

---

## Safety & Governance Disclaimers

- Crop vision predictions reflect model probabilities on uploaded images only—they are **not** verified agronomic diagnoses or proof of insurance loss.
- Policy Assistant responses explain only retrieved clauses from uploaded policy documents, never guarantee claim approval or compensation payouts, and do not replace official insurer guidance.
