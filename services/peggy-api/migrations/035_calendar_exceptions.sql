-- Skipped dates for one occurrence in a recurring series.
ALTER TABLE user_calendar_events
    ADD COLUMN IF NOT EXISTS recurrence_exceptions JSONB NOT NULL DEFAULT '[]'::jsonb;
