-- Storage paths: {user_id}/{workspace_id}/admin|corpus|study_docs/{file}; platform/ read-only for users.

DROP POLICY IF EXISTS peggy_uploads_select ON storage.objects;
DROP POLICY IF EXISTS peggy_uploads_insert ON storage.objects;
DROP POLICY IF EXISTS peggy_uploads_update ON storage.objects;
DROP POLICY IF EXISTS peggy_uploads_delete ON storage.objects;

CREATE POLICY peggy_uploads_select ON storage.objects
    FOR SELECT TO authenticated
    USING (
        bucket_id = 'peggy-uploads'
        AND (
            (split_part(name, '/', 1) = 'platform')
            OR (
                split_part(name, '/', 1) = auth.uid()::text
                AND EXISTS (
                    SELECT 1 FROM public.workspaces w
                    WHERE w.user_id = auth.uid()
                      AND w.id::text = split_part(name, '/', 2)
                )
            )
            OR (
                EXISTS (
                    SELECT 1 FROM public.workspaces w
                    WHERE w.user_id = auth.uid()
                      AND w.id::text = split_part(name, '/', 1)
                )
            )
        )
    );

CREATE POLICY peggy_uploads_insert ON storage.objects
    FOR INSERT TO authenticated
    WITH CHECK (
        bucket_id = 'peggy-uploads'
        AND split_part(name, '/', 1) = auth.uid()::text
        AND split_part(name, '/', 1) <> 'platform'
        AND EXISTS (
            SELECT 1 FROM public.workspaces w
            WHERE w.user_id = auth.uid()
              AND w.id::text = split_part(name, '/', 2)
        )
    );

CREATE POLICY peggy_uploads_update ON storage.objects
    FOR UPDATE TO authenticated
    USING (
        bucket_id = 'peggy-uploads'
        AND split_part(name, '/', 1) = auth.uid()::text
        AND EXISTS (
            SELECT 1 FROM public.workspaces w
            WHERE w.user_id = auth.uid()
              AND w.id::text = split_part(name, '/', 2)
        )
    )
    WITH CHECK (
        bucket_id = 'peggy-uploads'
        AND split_part(name, '/', 1) = auth.uid()::text
        AND EXISTS (
            SELECT 1 FROM public.workspaces w
            WHERE w.user_id = auth.uid()
              AND w.id::text = split_part(name, '/', 2)
        )
    );

CREATE POLICY peggy_uploads_delete ON storage.objects
    FOR DELETE TO authenticated
    USING (
        bucket_id = 'peggy-uploads'
        AND split_part(name, '/', 1) = auth.uid()::text
        AND EXISTS (
            SELECT 1 FROM public.workspaces w
            WHERE w.user_id = auth.uid()
              AND w.id::text = split_part(name, '/', 2)
        )
    );