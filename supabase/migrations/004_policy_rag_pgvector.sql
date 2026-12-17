-- AgriClaim AI Phase 5: pgvector Policy Knowledge Base, Conversations, Messages & Feedback
-- Run after 001_initial_schema.sql, 002_row_level_security.sql, and 003_storage_crop_evidence.sql.

CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE EXTENSION IF NOT EXISTS vector;

-- 1. Policy document catalog (metadata for ingested PDF / DOCX / TXT files)
CREATE TABLE IF NOT EXISTS public.policy_documents (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    document_name TEXT NOT NULL UNIQUE CHECK (char_length(trim(document_name)) > 0),
    source_type TEXT NOT NULL CHECK (source_type IN ('pdf', 'docx', 'txt')),
    file_hash TEXT NOT NULL CHECK (char_length(trim(file_hash)) >= 16),
    total_pages INTEGER NOT NULL DEFAULT 1 CHECK (total_pages >= 1),
    chunk_count INTEGER NOT NULL DEFAULT 0 CHECK (chunk_count >= 0),
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now()),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now())
);

-- 2. Chunked policy text + pgvector embeddings (Gemini gemini-embedding-001 @ 768 dims)
CREATE TABLE IF NOT EXISTS public.policy_chunks (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id UUID NOT NULL REFERENCES public.policy_documents(id) ON DELETE CASCADE,
    document_name TEXT NOT NULL CHECK (char_length(trim(document_name)) > 0),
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

CREATE INDEX IF NOT EXISTS idx_policy_chunks_document_id ON public.policy_chunks(document_id);
CREATE INDEX IF NOT EXISTS idx_policy_chunks_doc_page ON public.policy_chunks(document_name, page_number);
CREATE INDEX IF NOT EXISTS idx_policy_chunks_embedding_hnsw
    ON public.policy_chunks USING hnsw (embedding vector_cosine_ops);

-- Vector similarity search RPC used by FastAPI backend RAG retriever
CREATE OR REPLACE FUNCTION public.match_policy_chunks(
    query_embedding VECTOR(768),
    match_count INTEGER DEFAULT 5,
    similarity_threshold DOUBLE PRECISION DEFAULT 0.45,
    filter_document_name TEXT DEFAULT NULL
)
RETURNS TABLE (
    id UUID,
    document_id UUID,
    document_name TEXT,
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
        pc.id,
        pc.document_id,
        pc.document_name,
        pc.page_number,
        pc.section_heading,
        pc.chunk_index,
        pc.content,
        1.0 - (pc.embedding <=> query_embedding) AS similarity,
        pc.metadata
    FROM public.policy_chunks pc
    WHERE (filter_document_name IS NULL OR pc.document_name = filter_document_name)
      AND (1.0 - (pc.embedding <=> query_embedding)) >= similarity_threshold
    ORDER BY pc.embedding <=> query_embedding ASC
    LIMIT GREATEST(1, LEAST(match_count, 20));
$$;

REVOKE ALL ON FUNCTION public.match_policy_chunks(VECTOR(768), INTEGER, DOUBLE PRECISION, TEXT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.match_policy_chunks(VECTOR(768), INTEGER, DOUBLE PRECISION, TEXT) TO authenticated, service_role;

-- 3. Farmer policy assistant conversations (strictly owner-isolated)
CREATE TABLE IF NOT EXISTS public.policy_conversations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    farmer_id UUID NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,
    title TEXT NOT NULL CHECK (char_length(trim(title)) > 0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now()),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now())
);

CREATE INDEX IF NOT EXISTS idx_policy_conversations_farmer_updated
    ON public.policy_conversations(farmer_id, updated_at DESC);

-- 4. Policy chat messages (with structured citations and grounding metadata)
CREATE TABLE IF NOT EXISTS public.policy_messages (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    conversation_id UUID NOT NULL REFERENCES public.policy_conversations(id) ON DELETE CASCADE,
    farmer_id UUID NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,
    role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
    content TEXT NOT NULL CHECK (char_length(trim(content)) > 0),
    citations JSONB NOT NULL DEFAULT '[]'::jsonb,
    grounded BOOLEAN NOT NULL DEFAULT false,
    retrieved_count INTEGER NOT NULL DEFAULT 0 CHECK (retrieved_count >= 0),
    model_name TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now())
);

CREATE INDEX IF NOT EXISTS idx_policy_messages_conv_created
    ON public.policy_messages(conversation_id, created_at ASC);
CREATE INDEX IF NOT EXISTS idx_policy_messages_farmer_created
    ON public.policy_messages(farmer_id, created_at DESC);

-- 5. Farmer feedback on assistant answers
CREATE TABLE IF NOT EXISTS public.policy_feedback (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    message_id UUID NOT NULL REFERENCES public.policy_messages(id) ON DELETE CASCADE,
    conversation_id UUID NOT NULL REFERENCES public.policy_conversations(id) ON DELETE CASCADE,
    farmer_id UUID NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,
    rating TEXT NOT NULL CHECK (rating IN ('helpful', 'not_helpful')),
    comment TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now()),
    UNIQUE (message_id, farmer_id)
);

CREATE INDEX IF NOT EXISTS idx_policy_feedback_farmer
    ON public.policy_feedback(farmer_id, created_at DESC);

-- 6. Row Level Security (RLS)
ALTER TABLE public.policy_documents ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.policy_chunks ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.policy_conversations ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.policy_messages ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.policy_feedback ENABLE ROW LEVEL SECURITY;

-- Policy documents & chunks: read-only for authenticated users; writes strictly service_role
DROP POLICY IF EXISTS policy_documents_select_authenticated ON public.policy_documents;
CREATE POLICY policy_documents_select_authenticated
    ON public.policy_documents
    FOR SELECT
    TO authenticated
    USING (true);

DROP POLICY IF EXISTS policy_chunks_select_authenticated ON public.policy_chunks;
CREATE POLICY policy_chunks_select_authenticated
    ON public.policy_chunks
    FOR SELECT
    TO authenticated
    USING (true);

-- Conversations: strict farmer_id = auth.uid() ownership
DROP POLICY IF EXISTS policy_conversations_select_own ON public.policy_conversations;
CREATE POLICY policy_conversations_select_own
    ON public.policy_conversations
    FOR SELECT
    TO authenticated
    USING (farmer_id = auth.uid());

DROP POLICY IF EXISTS policy_conversations_insert_own ON public.policy_conversations;
CREATE POLICY policy_conversations_insert_own
    ON public.policy_conversations
    FOR INSERT
    TO authenticated
    WITH CHECK (farmer_id = auth.uid());

DROP POLICY IF EXISTS policy_conversations_update_own ON public.policy_conversations;
CREATE POLICY policy_conversations_update_own
    ON public.policy_conversations
    FOR UPDATE
    TO authenticated
    USING (farmer_id = auth.uid())
    WITH CHECK (farmer_id = auth.uid());

DROP POLICY IF EXISTS policy_conversations_delete_own ON public.policy_conversations;
CREATE POLICY policy_conversations_delete_own
    ON public.policy_conversations
    FOR DELETE
    TO authenticated
    USING (farmer_id = auth.uid());

-- Messages: strict farmer ownership and parent conversation ownership
DROP POLICY IF EXISTS policy_messages_select_own ON public.policy_messages;
CREATE POLICY policy_messages_select_own
    ON public.policy_messages
    FOR SELECT
    TO authenticated
    USING (
        farmer_id = auth.uid()
        AND EXISTS (
            SELECT 1
            FROM public.policy_conversations c
            WHERE c.id = conversation_id AND c.farmer_id = auth.uid()
        )
    );

DROP POLICY IF EXISTS policy_messages_insert_own ON public.policy_messages;
CREATE POLICY policy_messages_insert_own
    ON public.policy_messages
    FOR INSERT
    TO authenticated
    WITH CHECK (
        farmer_id = auth.uid()
        AND EXISTS (
            SELECT 1
            FROM public.policy_conversations c
            WHERE c.id = conversation_id AND c.farmer_id = auth.uid()
        )
    );

-- Feedback: strict farmer ownership on assistant messages belonging to the farmer
DROP POLICY IF EXISTS policy_feedback_select_own ON public.policy_feedback;
CREATE POLICY policy_feedback_select_own
    ON public.policy_feedback
    FOR SELECT
    TO authenticated
    USING (farmer_id = auth.uid());

DROP POLICY IF EXISTS policy_feedback_insert_own ON public.policy_feedback;
CREATE POLICY policy_feedback_insert_own
    ON public.policy_feedback
    FOR INSERT
    TO authenticated
    WITH CHECK (
        farmer_id = auth.uid()
        AND EXISTS (
            SELECT 1
            FROM public.policy_messages m
            WHERE m.id = message_id
              AND m.conversation_id = conversation_id
              AND m.farmer_id = auth.uid()
              AND m.role = 'assistant'
        )
    );

DROP POLICY IF EXISTS policy_feedback_update_own ON public.policy_feedback;
CREATE POLICY policy_feedback_update_own
    ON public.policy_feedback
    FOR UPDATE
    TO authenticated
    USING (farmer_id = auth.uid())
    WITH CHECK (farmer_id = auth.uid());
