-- Metadata-only AI and save audit (no prompt or response bodies).

CREATE TABLE IF NOT EXISTS ai_event_log (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    workspace_id UUID REFERENCES workspaces(id) ON DELETE SET NULL,
    kind TEXT NOT NULL CHECK (kind IN ('llm', 'save', 'export', 'blocked')),
    action TEXT NOT NULL DEFAULT '',
    data_class TEXT,
    privacy_mode TEXT,
    model TEXT,
    char_count INTEGER NOT NULL DEFAULT 0,
    saved BOOLEAN NOT NULL DEFAULT false,
    saved_to TEXT
);

CREATE INDEX IF NOT EXISTS ai_event_log_user_created_idx ON ai_event_log (user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS ai_event_log_workspace_created_idx ON ai_event_log (workspace_id, created_at DESC);

ALTER TABLE ai_event_log ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS ai_event_log_owner ON ai_event_log;
CREATE POLICY ai_event_log_owner ON ai_event_log
    FOR ALL TO authenticated
    USING (auth.uid() = user_id)
    WITH CHECK (auth.uid() = user_id);

REVOKE ALL ON TABLE ai_event_log FROM anon;