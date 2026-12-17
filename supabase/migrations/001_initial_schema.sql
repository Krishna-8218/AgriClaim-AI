-- AgriClaim AI Phase 4A: Initial Schema, Indexes, Constraints & Security Triggers
-- Run this migration first in Supabase SQL Editor or via Supabase CLI.

CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- 1. User profiles linked strictly to Supabase Auth user IDs
CREATE TABLE IF NOT EXISTS public.profiles (
    id UUID PRIMARY KEY REFERENCES auth.users(id) ON DELETE CASCADE,
    full_name TEXT NOT NULL CHECK (char_length(trim(full_name)) >= 2),
    phone TEXT,
    role TEXT NOT NULL DEFAULT 'farmer' CHECK (role IN ('farmer', 'officer')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now())
);

CREATE INDEX IF NOT EXISTS idx_profiles_role ON public.profiles(role);

-- Auto-create farmer profile on signup; NEVER trusts client-supplied role metadata
CREATE OR REPLACE FUNCTION public.handle_new_user()
RETURNS TRIGGER
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
    raw_name TEXT;
    safe_name TEXT;
    raw_phone TEXT;
BEGIN
    raw_name := trim(coalesce(NEW.raw_user_meta_data ->> 'full_name', ''));
    IF char_length(raw_name) >= 2 THEN
        safe_name := raw_name;
    ELSE
        safe_name := coalesce(nullif(trim(split_part(coalesce(NEW.email, ''), '@', 1)), ''), 'Farmer');
        IF char_length(safe_name) < 2 THEN
            safe_name := 'Farmer User';
        END IF;
    END IF;

    raw_phone := nullif(trim(coalesce(NEW.raw_user_meta_data ->> 'phone', '')), '');

    INSERT INTO public.profiles (id, full_name, phone, role)
    VALUES (NEW.id, safe_name, raw_phone, 'farmer')
    ON CONFLICT (id) DO NOTHING;

    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS on_auth_user_created ON auth.users;
CREATE TRIGGER on_auth_user_created
    AFTER INSERT ON auth.users
    FOR EACH ROW
    EXECUTE FUNCTION public.handle_new_user();

-- Block non-admin self-promotion (only SQL admin or service_role may change role)
CREATE OR REPLACE FUNCTION public.prevent_role_self_escalation()
RETURNS TRIGGER
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
    jwt_role TEXT := current_setting('request.jwt.claim.role', true);
BEGIN
    IF NEW.role IS DISTINCT FROM OLD.role THEN
        IF coalesce(jwt_role, '') <> 'service_role' AND auth.uid() IS NOT NULL THEN
            RAISE EXCEPTION 'Unauthorized: role cannot be changed without administrator privileges.';
        END IF;
    END IF;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_profiles_prevent_role_change ON public.profiles;
CREATE TRIGGER trg_profiles_prevent_role_change
    BEFORE UPDATE ON public.profiles
    FOR EACH ROW
    EXECUTE FUNCTION public.prevent_role_self_escalation();

-- 2. AI crop assessments linked to farmer profiles and private storage paths
CREATE TABLE IF NOT EXISTS public.assessments (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    farmer_id UUID NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,
    image_path TEXT NOT NULL CHECK (char_length(trim(image_path)) > 0),
    crop_name TEXT,
    model_a_result JSONB,
    model_b_result JSONB,
    model_c_result JSONB,
    assessment_status TEXT NOT NULL CHECK (assessment_status IN ('success', 'partial_success', 'failed')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now())
);

CREATE INDEX IF NOT EXISTS idx_assessments_farmer_created ON public.assessments(farmer_id, created_at DESC);

-- 3. Crop insurance claims linked to assessments and farmers
CREATE TABLE IF NOT EXISTS public.claims (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    farmer_id UUID NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,
    assessment_id UUID NOT NULL REFERENCES public.assessments(id) ON DELETE RESTRICT,
    policy_number TEXT NOT NULL CHECK (char_length(trim(policy_number)) >= 3),
    farm_location TEXT NOT NULL CHECK (char_length(trim(farm_location)) >= 2),
    crop_type TEXT NOT NULL CHECK (char_length(trim(crop_type)) >= 2),
    incident_date DATE NOT NULL,
    description TEXT NOT NULL CHECK (char_length(trim(description)) >= 5),
    claim_status TEXT NOT NULL DEFAULT 'submitted' CHECK (
        claim_status IN ('submitted', 'under_review', 'approved', 'rejected', 'more_info_requested')
    ),
    officer_notes TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now()),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now())
);

CREATE INDEX IF NOT EXISTS idx_claims_farmer_created ON public.claims(farmer_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_claims_status ON public.claims(claim_status);
CREATE INDEX IF NOT EXISTS idx_claims_assessment_id ON public.claims(assessment_id);

-- Enforce farmer assessment ownership & immutability of officer fields
CREATE OR REPLACE FUNCTION public.enforce_claim_security_rules()
RETURNS TRIGGER
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
    jwt_role TEXT := current_setting('request.jwt.claim.role', true);
    caller_is_officer BOOLEAN := false;
BEGIN
    IF auth.uid() IS NOT NULL THEN
        SELECT EXISTS (
            SELECT 1 FROM public.profiles WHERE id = auth.uid() AND role = 'officer'
        ) INTO caller_is_officer;
    END IF;

    IF TG_OP = 'INSERT' THEN
        IF NOT EXISTS (
            SELECT 1 FROM public.assessments a
            WHERE a.id = NEW.assessment_id AND a.farmer_id = NEW.farmer_id
        ) THEN
            RAISE EXCEPTION 'Assessment % does not belong to farmer %.', NEW.assessment_id, NEW.farmer_id;
        END IF;

        IF coalesce(jwt_role, '') <> 'service_role' AND NOT caller_is_officer THEN
            NEW.claim_status := 'submitted';
            NEW.officer_notes := NULL;
        END IF;
        RETURN NEW;
    END IF;

    IF TG_OP = 'UPDATE' THEN
        NEW.updated_at := timezone('utc', now());
        IF coalesce(jwt_role, '') <> 'service_role' AND auth.uid() IS NOT NULL AND NOT caller_is_officer THEN
            IF NEW.claim_status IS DISTINCT FROM OLD.claim_status
               OR NEW.officer_notes IS DISTINCT FROM OLD.officer_notes
               OR NEW.farmer_id IS DISTINCT FROM OLD.farmer_id
               OR NEW.assessment_id IS DISTINCT FROM OLD.assessment_id THEN
                RAISE EXCEPTION 'Farmers cannot modify claim status, officer notes, ownership, or linked assessment.';
            END IF;
        END IF;
        RETURN NEW;
    END IF;

    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_claims_security_rules ON public.claims;
CREATE TRIGGER trg_claims_security_rules
    BEFORE INSERT OR UPDATE ON public.claims
    FOR EACH ROW
    EXECUTE FUNCTION public.enforce_claim_security_rules();

-- 4. Private claim evidence files referencing storage paths
CREATE TABLE IF NOT EXISTS public.claim_evidence (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    claim_id UUID NOT NULL REFERENCES public.claims(id) ON DELETE CASCADE,
    file_path TEXT NOT NULL CHECK (char_length(trim(file_path)) > 0),
    file_type TEXT NOT NULL,
    uploaded_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now())
);

CREATE INDEX IF NOT EXISTS idx_claim_evidence_claim_uploaded ON public.claim_evidence(claim_id, uploaded_at DESC);
