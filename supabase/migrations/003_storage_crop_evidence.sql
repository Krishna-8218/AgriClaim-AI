-- AgriClaim AI Phase 4A: Private Storage Bucket & Storage Object RLS
-- Run after 001_initial_schema.sql and 002_row_level_security.sql.

INSERT INTO storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
VALUES (
    'crop-evidence',
    'crop-evidence',
    false,
    10485760,
    ARRAY['image/jpeg', 'image/jpg', 'image/png', 'image/webp', 'image/bmp']
)
ON CONFLICT (id) DO UPDATE
SET
    public = EXCLUDED.public,
    file_size_limit = EXCLUDED.file_size_limit,
    allowed_mime_types = EXCLUDED.allowed_mime_types;

-- Farmers may upload only into their own `<farmer_id>/...` path prefix
DROP POLICY IF EXISTS crop_evidence_insert_own_folder ON storage.objects;
CREATE POLICY crop_evidence_insert_own_folder
    ON storage.objects
    FOR INSERT
    TO authenticated
    WITH CHECK (
        bucket_id = 'crop-evidence'
        AND (storage.foldername(name))[1] = auth.uid()::text
    );

-- Farmers may read only their own folder; verified officers may read all claim evidence via signed URLs
DROP POLICY IF EXISTS crop_evidence_select_own_or_officer ON storage.objects;
CREATE POLICY crop_evidence_select_own_or_officer
    ON storage.objects
    FOR SELECT
    TO authenticated
    USING (
        bucket_id = 'crop-evidence'
        AND (
            (storage.foldername(name))[1] = auth.uid()::text
            OR public.is_officer()
        )
    );

-- Farmers may delete only their own uploaded files; no public/anonymous access is granted
DROP POLICY IF EXISTS crop_evidence_delete_own_folder ON storage.objects;
CREATE POLICY crop_evidence_delete_own_folder
    ON storage.objects
    FOR DELETE
    TO authenticated
    USING (
        bucket_id = 'crop-evidence'
        AND (storage.foldername(name))[1] = auth.uid()::text
    );
