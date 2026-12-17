-- AgriClaim AI Phase 4A: Row Level Security (RLS) Policies
-- Run after 001_initial_schema.sql.

-- Helper function checking verified officer role in public.profiles
CREATE OR REPLACE FUNCTION public.is_officer()
RETURNS BOOLEAN
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = public
AS $$
    SELECT EXISTS (
        SELECT 1
        FROM public.profiles p
        WHERE p.id = auth.uid() AND p.role = 'officer'
    );
$$;

REVOKE ALL ON FUNCTION public.is_officer() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.is_officer() TO authenticated;

-- Enable RLS on every application table
ALTER TABLE public.profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.assessments ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.claims ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.claim_evidence ENABLE ROW LEVEL SECURITY;

-- 1. PROFILES
DROP POLICY IF EXISTS profiles_select_own_or_officer ON public.profiles;
CREATE POLICY profiles_select_own_or_officer
    ON public.profiles
    FOR SELECT
    TO authenticated
    USING (auth.uid() = id OR public.is_officer());

DROP POLICY IF EXISTS profiles_insert_own_farmer ON public.profiles;
CREATE POLICY profiles_insert_own_farmer
    ON public.profiles
    FOR INSERT
    TO authenticated
    WITH CHECK (auth.uid() = id AND role = 'farmer');

DROP POLICY IF EXISTS profiles_update_own_farmer_fields ON public.profiles;
CREATE POLICY profiles_update_own_farmer_fields
    ON public.profiles
    FOR UPDATE
    TO authenticated
    USING (auth.uid() = id)
    WITH CHECK (
        auth.uid() = id
        AND role = (SELECT p.role FROM public.profiles p WHERE p.id = auth.uid())
    );

-- 2. ASSESSMENTS
DROP POLICY IF EXISTS assessments_select_own_or_officer ON public.assessments;
CREATE POLICY assessments_select_own_or_officer
    ON public.assessments
    FOR SELECT
    TO authenticated
    USING (farmer_id = auth.uid() OR public.is_officer());

DROP POLICY IF EXISTS assessments_insert_own ON public.assessments;
CREATE POLICY assessments_insert_own
    ON public.assessments
    FOR INSERT
    TO authenticated
    WITH CHECK (farmer_id = auth.uid());

-- 3. CLAIMS
DROP POLICY IF EXISTS claims_select_own_or_officer ON public.claims;
CREATE POLICY claims_select_own_or_officer
    ON public.claims
    FOR SELECT
    TO authenticated
    USING (farmer_id = auth.uid() OR public.is_officer());

DROP POLICY IF EXISTS claims_insert_own_assessment ON public.claims;
CREATE POLICY claims_insert_own_assessment
    ON public.claims
    FOR INSERT
    TO authenticated
    WITH CHECK (
        farmer_id = auth.uid()
        AND claim_status = 'submitted'
        AND officer_notes IS NULL
        AND EXISTS (
            SELECT 1
            FROM public.assessments a
            WHERE a.id = assessment_id AND a.farmer_id = auth.uid()
        )
    );

DROP POLICY IF EXISTS claims_update_officer_only ON public.claims;
CREATE POLICY claims_update_officer_only
    ON public.claims
    FOR UPDATE
    TO authenticated
    USING (public.is_officer())
    WITH CHECK (public.is_officer());

-- 4. CLAIM EVIDENCE
DROP POLICY IF EXISTS claim_evidence_select_own_or_officer ON public.claim_evidence;
CREATE POLICY claim_evidence_select_own_or_officer
    ON public.claim_evidence
    FOR SELECT
    TO authenticated
    USING (
        EXISTS (
            SELECT 1
            FROM public.claims c
            WHERE c.id = claim_id
              AND (c.farmer_id = auth.uid() OR public.is_officer())
        )
    );

DROP POLICY IF EXISTS claim_evidence_insert_own_claim ON public.claim_evidence;
CREATE POLICY claim_evidence_insert_own_claim
    ON public.claim_evidence
    FOR INSERT
    TO authenticated
    WITH CHECK (
        EXISTS (
            SELECT 1
            FROM public.claims c
            WHERE c.id = claim_id AND c.farmer_id = auth.uid()
        )
    );
