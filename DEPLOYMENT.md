# AgriClaim AI — Production Deployment Guide

This guide explains how to deploy **AgriClaim AI** publicly with:
- **Frontend**: Vercel (`frontend/`)
- **Backend**: Render (`backend/` + `ml/` + `Datasets/reports/final_disease_class_mapping.csv`)
- **Database, Auth, Vector Store & Private Storage**: Existing Supabase Project

---

## 1. Repository & Model Weights Preparation

1. Initialize Git inside `D:\main\all_projects\Resume_Project1\AgriClaim-AI` (so `AgriClaim-AI/` is the repository root) and verify `.gitignore` excludes:
   - `.env`, `backend/.env`, `frontend/.env`, `.venv/`, `node_modules/`, `frontend/dist/`, `backend/tmp_uploads/`
   - Large raw/processed datasets (`Datasets/*`, keeping **only** the `19 KB` runtime file `Datasets/reports/final_disease_class_mapping.csv`)
   - Intermediate training checkpoints (`ml/*/artifacts/checkpoints/*.pt`, keeping **only** the 3 `best_model.pt` files: `57.96 MB`, `53.91 MB`, and `61.44 MB` = `173.31 MB` total, each under GitHub's `100 MB` file limit).
2. Double-check `git status` before pushing so zero `.env` secrets or gigabyte dataset folders are staged.
   > Optional: If you prefer Git LFS for `.pt` weights, track `ml/*/artifacts/checkpoints/best_model.pt` with Git LFS before `git push`. Note that Render enables Git LFS automatically on connected repos if LFS files are small (`~173 MB` fits comfortably).

---

## 2. Backend Deployment on Render

### Recommended Instance Sizing
- **Required Minimum Plan**: **Render Standard (`2 GB RAM`, `1 CPU`)** (~$25/month).
- **Why Free / Starter (`512 MB RAM`) Will Fail**: Measured CPU memory with all three EfficientNet-B0 models loaded at startup is **`865.0 MB` RSS (`878.0 MB` peak RSS)**, which exceeds `512 MB` and triggers an Out-of-Memory crash on boot.
- Always run `--workers 1` so only one copy of the three models resides in RAM.

### Setup Steps
1. Log in to [Render Dashboard](https://dashboard.render.com/) and click **New + -> Web Service** (or **Blueprint** using `render.yaml`).
2. Connect your GitHub repository (`AgriClaim-AI`).
3. Configure:
   - **Root Directory**: *(leave blank — repo root `AgriClaim-AI`)*
     > **Important:** Do **not** set Root Directory to `backend`, because `backend` loads `ml/` and `Datasets/reports/final_disease_class_mapping.csv` at runtime.
   - **Environment**: `Python 3`
   - **Instance Type**: `Standard (2 GB RAM / 1 CPU)`
   - **Build Command**: `pip install -r backend/requirements.txt`
   - **Start Command**: `cd backend && uvicorn app.main:app --host 0.0.0.0 --port $PORT --workers 1`
   - **Health Check Path**: `/api/assessment/health`
4. Add **Environment Variables** in Render:
   - `PYTHON_VERSION=3.12.8`
   - `AGRICLAIM_DEVICE=cpu`
   - `CORS_ORIGINS=https://your-app.vercel.app` *(update with exact Vercel domain after step 3; comma-separated, no trailing slashes)*
   - `SUPABASE_URL=https://<your-ref>.supabase.co`
   - `SUPABASE_ANON_KEY=<your-supabase-anon-key>`
   - `SUPABASE_SERVICE_ROLE_KEY=<your-supabase-service-role-key>` *(Render backend only!)*
   - `SUPABASE_STORAGE_BUCKET=crop-evidence`
   - `GEMINI_API_KEY=<your-gemini-api-key>` *(Render backend only!)*
   - `GEMINI_MODEL=gemini-3.5-flash-lite`
   - `GEMINI_EMBEDDING_MODEL=gemini-embedding-001`
   - `GEMINI_EMBEDDING_DIM=768`
   - `RAG_TOP_K=5`
   - `RAG_MIN_SIMILARITY=0.45`
5. Deploy and confirm `https://<your-render-service>.onrender.com/api/assessment/health` returns `"status": "healthy"` and `"active_device": "cpu"`.

---

## 2B. Free Backend Deployment ($0/month): Hugging Face Spaces (16 GB RAM)

If you do not want to pay for Render Standard (`2 GB RAM`), **Hugging Face Spaces** offers a **free `CPU basic` Docker tier with `16 GB RAM` and `2 vCPU` (`$0/month`)**, which comfortably holds all three EfficientNet-B0 models (`~865 MB` RSS).

1. Go to [Hugging Face Spaces](https://huggingface.co/new-space), create a new Space:
   - **Space name**: e.g. `agriclaim-api`
   - **SDK**: **Docker -> Blank**
   - **Space hardware**: **CPU basic · 2 vCPU · 16 GB (`FREE`)**
   - **Visibility**: Public (so Vercel can call the API over HTTPS)
2. Inside the Space **Files** tab, edit `README.md` (keep the auto-generated YAML header and ensure `app_port: 7860` is set) and create `Dockerfile`:
   ```dockerfile
   FROM python:3.12-slim

   RUN apt-get update && apt-get install -y --no-install-recommends git && rm -rf /var/lib/apt/lists/*
   RUN useradd -m -u 1000 user

   USER user
   WORKDIR /home/user
   RUN git clone --depth 1 https://github.com/Krishna-8218/AgriClaim-AI.git app

   WORKDIR /home/user/app/backend
   RUN pip install --no-cache-dir --user -r requirements.txt

   ENV PATH="/home/user/.local/bin:$PATH" \
       AGRICLAIM_DEVICE=cpu \
       PORT=7860

   EXPOSE 7860
   CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "7860", "--workers", "1"]
   ```
   *(Pulling from your public GitHub repo avoids Hugging Face's 10 MB non-LFS Git file limit for `.pt` weights! Whenever you push updates to GitHub later, click **Settings -> Factory rebuild** in your Space to pull the latest code.)*
3. In your Space **Settings -> Variables and secrets**, add:
   - **Variables**:
     - `AGRICLAIM_DEVICE=cpu`
     - `CORS_ORIGINS=https://your-app.vercel.app`
     - `SUPABASE_URL=https://<your-ref>.supabase.co`
     - `SUPABASE_ANON_KEY=<your-supabase-anon-key>`
     - `SUPABASE_STORAGE_BUCKET=crop-evidence`
     - `GEMINI_MODEL=gemini-3.5-flash-lite`
     - `GEMINI_EMBEDDING_MODEL=gemini-embedding-001`
     - `GEMINI_EMBEDDING_DIM=768`
   - **Secrets** (never share in frontend):
     - `SUPABASE_SERVICE_ROLE_KEY=<your-supabase-service-role-key>`
     - `GEMINI_API_KEY=<your-gemini-api-key>`
4. Once the Space shows **Running**, test its direct Space URL:
   `https://<your-hf-username>-agriclaim-api.hf.space/api/assessment/health`
5. Set Vercel's **`VITE_API_BASE_URL`** to `https://<your-hf-username>-agriclaim-api.hf.space` and redeploy Vercel.

---

## 2C. Recommended Free Backend ($0/month, No Credit Card): Modal (`modal.com`)

Hugging Face now gates Docker/Gradio Spaces behind a paid PRO plan, and Render Free (`512 MiB`) runs out of memory loading 3 PyTorch models. **Modal's Starter Plan (`$0/month`, `$30/month` recurring free credits, no credit card required)** hosts FastAPI (`@modal.asgi_app()`) with **`4 GB RAM` / `2 vCPU`** and scales to zero when idle.

1. Install Modal (already installed in `.venv` or via `pip install modal`) and sign in once:
   ```powershell
   cd D:\main\all_projects\Resume_Project1\AgriClaim-AI
   .\.venv\Scripts\python.exe -m modal setup
   ```
2. Create the Modal secret `agriclaim-secrets` containing your backend environment variables:
   `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY`, `SUPABASE_STORAGE_BUCKET`, `GEMINI_API_KEY`, `GEMINI_MODEL`, `GEMINI_EMBEDDING_MODEL`, `GEMINI_EMBEDDING_DIM`, `CORS_ORIGINS`.
3. Deploy from `AgriClaim-AI/`:
   ```powershell
   .\.venv\Scripts\python.exe -m modal deploy backend/modal_app.py
   ```
4. Modal prints your permanent HTTPS URL (e.g. `https://<username>--agriclaim-api-fastapi-app.modal.run`). Verify `<url>/api/assessment/health`, set `VITE_API_BASE_URL` in Vercel to that URL, and redeploy Vercel.

---

## 3. Frontend Deployment on Vercel

1. Log in to [Vercel](https://vercel.com/) and click **Add New... -> Project**.
2. Import your `AgriClaim-AI` GitHub repository.
3. Configure Build Settings:
   - **Root Directory**: `frontend`
   - **Framework Preset**: `Vite`
   - **Build Command**: `npm run build`
   - **Output Directory**: `dist`
4. Add **Environment Variables** in Vercel (Production + Preview):
   - `VITE_API_BASE_URL=https://<your-render-service>.onrender.com` *(no trailing slash)*
   - `VITE_SUPABASE_URL=https://<your-ref>.supabase.co`
   - `VITE_SUPABASE_ANON_KEY=<your-supabase-anon-key>`
   - **NEVER add `SUPABASE_SERVICE_ROLE_KEY` or `GEMINI_API_KEY` to Vercel.**
5. Deploy (`frontend/vercel.json` automatically enables SPA fallback rewrites for React Router routes).

---

## 4. Final URLs & Supabase Configuration

Once both Vercel and Render finish deploying:
1. **Render `CORS_ORIGINS`**: Set to your exact Vercel production domain (and optional preview URL), e.g.:
   `https://agriclaim-ai.vercel.app`
   Save and redeploy Render if changed.
2. **Supabase Auth URLs**:
   - Open Supabase Dashboard -> **Authentication -> URL Configuration**.
   - Set **Site URL** to `https://agriclaim-ai.vercel.app`.
   - Add `https://agriclaim-ai.vercel.app/**` (and `http://127.0.0.1:5174/**` if still testing locally) to **Redirect URLs**.
3. **Database & Policy Knowledge Base**:
   - Ensure SQL migrations `001` through `004` (`supabase/migrations/004_policy_rag_pgvector.sql`) are applied in Supabase SQL Editor.
   - Ingest your real policy documents into Supabase `pgvector` using `python backend/scripts/ingest_policies.py --dir policy_documents`.
