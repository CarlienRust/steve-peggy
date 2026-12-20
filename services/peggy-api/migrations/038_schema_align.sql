-- Align catalog with current app (after 001–035). Run after 036 and 037.

-- Legacy per-user findings summary (API uses findings_summaries_by_workspace).
DROP POLICY IF EXISTS findings_summaries_owner ON findings_summaries;
DROP TABLE IF EXISTS findings_summaries;

-- Study design authority is the study_design table (007), not workspaces JSON (006).
ALTER TABLE workspaces DROP COLUMN IF EXISTS study_design;

-- Retraction / evidence notices: match papers.id and lock to owner.
ALTER TABLE project_notices ALTER COLUMN paper_id TYPE BIGINT USING paper_id::bigint;

ALTER TABLE project_notices DROP CONSTRAINT IF EXISTS project_notices_paper_id_fkey;
ALTER TABLE project_notices
    ADD CONSTRAINT project_notices_paper_id_fkey
    FOREIGN KEY (paper_id) REFERENCES papers(id) ON DELETE SET NULL;

ALTER TABLE project_notices ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS project_notices_owner ON project_notices;
CREATE POLICY project_notices_owner ON project_notices
    FOR ALL TO authenticated
    USING (auth.uid() = user_id)
    WITH CHECK (auth.uid() = user_id);

REVOKE ALL ON TABLE project_notices FROM anon;