-- AgriClaim AI: AI Crop Doctor, Follow-Up Comparisons & Verified Agricultural Knowledge RAG
-- Run after 001_initial_schema.sql through 004_policy_rag_pgvector.sql.

CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE EXTENSION IF NOT EXISTS vector;

-- 1. Optional farmer context & follow-up link columns on assessments
ALTER TABLE public.assessments
    ADD COLUMN IF NOT EXISTS previous_assessment_id UUID REFERENCES public.assessments(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS farmer_location TEXT,
    ADD COLUMN IF NOT EXISTS farmer_symptoms TEXT;

CREATE INDEX IF NOT EXISTS idx_assessments_previous_id
    ON public.assessments(previous_assessment_id);

-- 2. Saved AI Crop Doctor & 7-Day Action Plan reports (strictly farmer-owned)
CREATE TABLE IF NOT EXISTS public.crop_doctor_reports (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    assessment_id UUID NOT NULL REFERENCES public.assessments(id) ON DELETE CASCADE,
    farmer_id UUID NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,
    previous_assessment_id UUID REFERENCES public.assessments(id) ON DELETE SET NULL,
    language TEXT NOT NULL DEFAULT 'en' CHECK (language IN ('en', 'hi', 'mr', 'kn')),
    farmer_location TEXT,
    farmer_symptoms TEXT,
    report_payload JSONB NOT NULL,
    followup_comparison JSONB,
    retrieved_references JSONB NOT NULL DEFAULT '[]'::jsonb,
    verified_guidance_available BOOLEAN NOT NULL DEFAULT false,
    generation_mode TEXT NOT NULL DEFAULT 'gemini_grounded' CHECK (
        generation_mode IN ('gemini_grounded', 'structured_fallback')
    ),
    model_used TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now()),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now()),
    UNIQUE (assessment_id, language)
);

CREATE INDEX IF NOT EXISTS idx_crop_doctor_farmer_created
    ON public.crop_doctor_reports(farmer_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_crop_doctor_assessment
    ON public.crop_doctor_reports(assessment_id);

ALTER TABLE public.crop_doctor_reports ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS crop_doctor_reports_select_own ON public.crop_doctor_reports;
CREATE POLICY crop_doctor_reports_select_own
    ON public.crop_doctor_reports
    FOR SELECT
    TO authenticated
    USING (farmer_id = auth.uid());

DROP POLICY IF EXISTS crop_doctor_reports_insert_own ON public.crop_doctor_reports;
CREATE POLICY crop_doctor_reports_insert_own
    ON public.crop_doctor_reports
    FOR INSERT
    TO authenticated
    WITH CHECK (
        farmer_id = auth.uid()
        AND EXISTS (
            SELECT 1 FROM public.assessments a
            WHERE a.id = assessment_id AND a.farmer_id = auth.uid()
        )
    );

DROP POLICY IF EXISTS crop_doctor_reports_update_own ON public.crop_doctor_reports;
CREATE POLICY crop_doctor_reports_update_own
    ON public.crop_doctor_reports
    FOR UPDATE
    TO authenticated
    USING (farmer_id = auth.uid())
    WITH CHECK (farmer_id = auth.uid());

DROP POLICY IF EXISTS crop_doctor_reports_delete_own ON public.crop_doctor_reports;
CREATE POLICY crop_doctor_reports_delete_own
    ON public.crop_doctor_reports
    FOR DELETE
    TO authenticated
    USING (farmer_id = auth.uid());

-- 3. Dedicated Agricultural Knowledge Namespace (logically separate from insurance policies)
CREATE TABLE IF NOT EXISTS public.agri_knowledge_documents (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    document_name TEXT NOT NULL UNIQUE CHECK (char_length(trim(document_name)) > 0),
    source_name TEXT NOT NULL CHECK (char_length(trim(source_name)) > 0),
    source_reference TEXT NOT NULL CHECK (char_length(trim(source_reference)) > 0),
    applicable_crop TEXT,
    relevant_condition TEXT,
    region TEXT,
    last_verified_date DATE,
    source_type TEXT NOT NULL CHECK (source_type IN ('pdf', 'docx', 'txt')),
    file_hash TEXT NOT NULL CHECK (char_length(trim(file_hash)) >= 16),
    total_pages INTEGER NOT NULL DEFAULT 1 CHECK (total_pages >= 1),
    chunk_count INTEGER NOT NULL DEFAULT 0 CHECK (chunk_count >= 0),
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now()),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now())
);

CREATE INDEX IF NOT EXISTS idx_agri_docs_crop_condition
    ON public.agri_knowledge_documents(applicable_crop, relevant_condition);

CREATE TABLE IF NOT EXISTS public.agri_knowledge_chunks (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id UUID NOT NULL REFERENCES public.agri_knowledge_documents(id) ON DELETE CASCADE,
    document_name TEXT NOT NULL CHECK (char_length(trim(document_name)) > 0),
    source_name TEXT NOT NULL CHECK (char_length(trim(source_name)) > 0),
    source_reference TEXT NOT NULL CHECK (char_length(trim(source_reference)) > 0),
    applicable_crop TEXT,
    relevant_condition TEXT,
    region TEXT,
    last_verified_date DATE,
    page_number INTEGER CHECK (page_number IS NULL OR page_number >= 1),
    section_heading TEXT,
    chunk_index INTEGER NOT NULL CHECK (chunk_index >= 0),
    content TEXT NOT NULL CHECK (char_length(trim(content)) > 0),
    token_estimate INTEGER NOT NULL DEFAULT 0 CHECK (token_estimate >= 0),
    embedding VECTOR(768) NOT NULL,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now()),
    UNIQUE (document_id, chunk_index)
);

CREATE INDEX IF NOT EXISTS idx_agri_chunks_document_id
    ON public.agri_knowledge_chunks(document_id);
CREATE INDEX IF NOT EXISTS idx_agri_chunks_crop_condition
    ON public.agri_knowledge_chunks(applicable_crop, relevant_condition);
CREATE INDEX IF NOT EXISTS idx_agri_chunks_embedding_hnsw
    ON public.agri_knowledge_chunks USING hnsw (embedding vector_cosine_ops);

CREATE OR REPLACE FUNCTION public.match_agri_knowledge_chunks(
    query_embedding VECTOR(768),
    match_count INTEGER DEFAULT 5,
    similarity_threshold DOUBLE PRECISION DEFAULT 0.45,
    filter_crop TEXT DEFAULT NULL,
    filter_condition TEXT DEFAULT NULL
)
RETURNS TABLE (
    id UUID,
    document_id UUID,
    document_name TEXT,
    source_name TEXT,
    source_reference TEXT,
    applicable_crop TEXT,
    relevant_condition TEXT,
    region TEXT,
    last_verified_date DATE,
    page_number INTEGER,
    section_heading TEXT,
    chunk_index INTEGER,
    content TEXT,
    similarity DOUBLE PRECISION,
    metadata JSONB
)
LANGUAGE sql
STABLE
SECURITY INVOKER
SET search_path = public
AS $$
    SELECT
        akc.id,
        akc.document_id,
        akc.document_name,
        akc.source_name,
        akc.source_reference,
        akc.applicable_crop,
        akc.relevant_condition,
        akc.region,
        akc.last_verified_date,
        akc.page_number,
        akc.section_heading,
        akc.chunk_index,
        akc.content,
        1.0 - (akc.embedding <=> query_embedding) AS similarity,
        akc.metadata
    FROM public.agri_knowledge_chunks akc
    WHERE (
            filter_crop IS NULL
            OR akc.applicable_crop IS NULL
            OR lower(akc.applicable_crop) = lower(filter_crop)
            OR lower(akc.applicable_crop) = 'general'
          )
      AND (
            filter_condition IS NULL
            OR akc.relevant_condition IS NULL
            OR lower(akc.relevant_condition) LIKE '%' || lower(filter_condition) || '%'
          )
      AND (1.0 - (akc.embedding <=> query_embedding)) >= similarity_threshold
    ORDER BY akc.embedding <=> query_embedding ASC
    LIMIT GREATEST(1, LEAST(match_count, 20));
$$;

REVOKE ALL ON FUNCTION public.match_agri_knowledge_chunks(VECTOR(768), INTEGER, DOUBLE PRECISION, TEXT, TEXT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.match_agri_knowledge_chunks(VECTOR(768), INTEGER, DOUBLE PRECISION, TEXT, TEXT) TO authenticated, service_role;

ALTER TABLE public.agri_knowledge_documents ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.agri_knowledge_chunks ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS agri_docs_select_authenticated ON public.agri_knowledge_documents;
CREATE POLICY agri_docs_select_authenticated
    ON public.agri_knowledge_documents
    FOR SELECT
    TO authenticated
    USING (true);

DROP POLICY IF EXISTS agri_chunks_select_authenticated ON public.agri_knowledge_chunks;
CREATE POLICY agri_chunks_select_authenticated
    ON public.agri_knowledge_chunks
    FOR SELECT
    TO authenticated
    USING (true);
