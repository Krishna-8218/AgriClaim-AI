# Production container for AgriClaim AI FastAPI + Models A/B/C + Gemini RAG
# Compatible with Hugging Face Spaces (Docker, port 7860, non-root UID 1000) and any container host.

FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    AGRICLAIM_DEVICE=cpu \
    PORT=7860

# Create non-root user (UID 1000 required by Hugging Face Spaces)
RUN useradd -m -u 1000 user

WORKDIR /app

# Install Python dependencies first for clean Docker layer caching
COPY --chown=user:user backend/requirements.txt /app/backend/requirements.txt
RUN pip install --upgrade pip && pip install -r /app/backend/requirements.txt

# Copy backend application, runtime ML packages & best_model.pt checkpoints, mapping CSV, and policy folder
COPY --chown=user:user backend /app/backend
COPY --chown=user:user ml /app/ml
COPY --chown=user:user Datasets/reports/final_disease_class_mapping.csv /app/Datasets/reports/final_disease_class_mapping.csv
COPY --chown=user:user policy_documents /app/policy_documents

# Ensure writable runtime directories exist for UID 1000
RUN mkdir -p /app/backend/tmp_uploads /app/reports && chown -R user:user /app

USER user
WORKDIR /app/backend

EXPOSE 7860

CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-7860} --workers 1"]
