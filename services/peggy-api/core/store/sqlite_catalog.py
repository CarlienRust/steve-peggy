"""SQLite catalog backend (local dev + tests when DATABASE_URL unset)."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone

import aiosqlite

import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS papers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL DEFAULT 'dev-user',
    pmid TEXT,
    doi TEXT,
    title TEXT,
    authors TEXT,
    year TEXT,
    journal TEXT,
    screening_status TEXT NOT NULL DEFAULT 'to_read',
    notes TEXT NOT NULL DEFAULT '',
    read_at TEXT,
    source_type TEXT DEFAULT 'literature',
    ingested_at TEXT
);

CREATE TABLE IF NOT EXISTS ingest_jobs (
    job_id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL DEFAULT 'dev-user',
    status TEXT,
    payload TEXT,
    result TEXT,
    error TEXT,
    created_at TEXT,
    updated_at TEXT
);

CREATE TABLE IF NOT EXISTS feedback_queue (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL DEFAULT 'dev-user',
    query TEXT,
    response TEXT,
    correction TEXT,
    status TEXT DEFAULT 'pending',
    created_at TEXT
);

CREATE TABLE IF NOT EXISTS agent_sessions (
    session_id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL DEFAULT 'dev-user',
    created_at TEXT,
    updated_at TEXT
);

CREATE TABLE IF NOT EXISTS agent_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    created_at TEXT,
    FOREIGN KEY (session_id) REFERENCES agent_sessions(session_id)
);

CREATE TABLE IF NOT EXISTS researcher_profiles (
    user_id TEXT PRIMARY KEY,
    researcher_id TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL DEFAULT '',
    name TEXT NOT NULL,
    surname TEXT NOT NULL,
    email TEXT NOT NULL,
    research_focus TEXT NOT NULL DEFAULT '',
    research_type TEXT NOT NULL DEFAULT 'Researcher',
    display_name TEXT NOT NULL,
    orcid TEXT NOT NULL DEFAULT '',
    created_at TEXT,
    updated_at TEXT
);

CREATE TABLE IF NOT EXISTS workspaces (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    title TEXT NOT NULL,
    aim TEXT NOT NULL DEFAULT '',
    objectives TEXT NOT NULL DEFAULT '[]',
    created_at TEXT,
    updated_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_workspaces_user ON workspaces (user_id);

CREATE TABLE IF NOT EXISTS objective_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    workspace_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    objective_id TEXT NOT NULL,
    old_text TEXT NOT NULL DEFAULT '',
    new_text TEXT NOT NULL DEFAULT '',
    old_status TEXT,
    new_status TEXT,
    reason TEXT NOT NULL DEFAULT '',
    actor TEXT NOT NULL DEFAULT 'user',
    created_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_objective_history_ws_created ON objective_history (workspace_id, created_at);
CREATE INDEX IF NOT EXISTS idx_objective_history_ws_obj ON objective_history (workspace_id, objective_id, created_at);

CREATE TABLE IF NOT EXISTS study_design (
    workspace_id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    samples TEXT NOT NULL DEFAULT '{}',
    ethics TEXT NOT NULL DEFAULT '{}',
    budget TEXT NOT NULL DEFAULT '{}',
    methods_plan TEXT NOT NULL DEFAULT '{}',
    analysis_plan TEXT NOT NULL DEFAULT '{}',
    proposal TEXT NOT NULL DEFAULT '{}',
    objective_links TEXT NOT NULL DEFAULT '{"findingLinks":[]}',
    updated_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_study_design_user ON study_design (user_id);

CREATE TABLE IF NOT EXISTS findings_summaries (
    user_id TEXT PRIMARY KEY,
    summary TEXT NOT NULL DEFAULT '',
    points TEXT NOT NULL DEFAULT '[]',
    source_count INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT
);

CREATE TABLE IF NOT EXISTS workflow_runs (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    workspace_id TEXT NOT NULL,
    workflow_type TEXT NOT NULL DEFAULT 'gap_analysis',
    query TEXT NOT NULL,
    source_types TEXT NOT NULL DEFAULT '[]',
    body TEXT NOT NULL DEFAULT '{}',
    sources TEXT NOT NULL DEFAULT '[]',
    confidence TEXT NOT NULL DEFAULT 'low',
    limitations TEXT NOT NULL DEFAULT '[]',
    created_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_workflow_runs_user_ws ON workflow_runs (user_id, workspace_id, created_at);

CREATE TABLE IF NOT EXISTS github_connections (
    user_id TEXT PRIMARY KEY,
    access_token TEXT NOT NULL,
    token_scope TEXT NOT NULL DEFAULT '',
    github_username TEXT NOT NULL DEFAULT '',
    connected_at TEXT
);
"""


async def init_catalog(db_path: str | None = None) -> None:
    path = db_path or config.SQLITE_DB
    import os
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    async with aiosqlite.connect(path) as db:
        await db.executescript(SCHEMA)
        await _migrate_user_id_columns(db)
        await _migrate_workspace_github(db)
        await _migrate_workspace_study_design(db)
        await _migrate_workspace_project_fields(db)
        await _migrate_objective_history(db)
        await _migrate_study_design_table(db)
        await _migrate_findings_summaries(db)
        await _migrate_papers_workspace(db)
        await _migrate_papers_journal(db)
        await _migrate_papers_screening_status(db)
        await _migrate_findings_summaries_by_workspace(db)
        await _migrate_extractions(db)
        await _migrate_profile_orcid(db)
        await _migrate_workspace_aims(db)
        await _migrate_papers_journal_notes(db)
        await _migrate_user_calendar_events(db)
        await _migrate_lab_book_entries(db)
        await _migrate_papers_storage(db)
        await _migrate_privacy_024(db)
        await _migrate_evidence_025(db)
        await _migrate_agent_026(db)
        await _migrate_llm_027(db)
        await _migrate_project_admin(db)
        await _migrate_papers_guidance_role(db)
        await _migrate_compute_profiles(db)
        await _migrate_analysis_routes(db)
        await _migrate_ai_event_log(db)
        await _migrate_schema_align_038(db)
        await db.commit()


async def _migrate_user_id_columns(db: aiosqlite.Connection) -> None:
    for table in ("papers", "ingest_jobs", "feedback_queue", "agent_sessions"):
        try:
            await db.execute(f"ALTER TABLE {table} ADD COLUMN user_id TEXT NOT NULL DEFAULT 'dev-user'")
        except Exception:
            pass


async def _migrate_workspace_github(db: aiosqlite.Connection) -> None:
    for col, default in (
        ("github_repo_owner", "NULL"),
        ("github_repo_name", "NULL"),
        ("github_repo_url", "NULL"),
        ("github_default_branch", "'main'"),
        ("github_last_synced_at", "NULL"),
    ):
        try:
            await db.execute(f"ALTER TABLE workspaces ADD COLUMN {col} TEXT DEFAULT {default}")
        except Exception:
            pass


async def _migrate_workspace_study_design(db: aiosqlite.Connection) -> None:
    try:
        await db.execute("ALTER TABLE workspaces ADD COLUMN study_design TEXT NOT NULL DEFAULT '{}'")
    except Exception:
        pass


async def _migrate_workspace_project_fields(db: aiosqlite.Connection) -> None:
    for col, default in (
        ("resources", "'{}'"),
        ("settings", "'{}'"),
        ("enabled_modules", "'[]'"),
        ("privacy_mode", "'standard'"),
        ("last_opened_at", "NULL"),
    ):
        try:
            await db.execute(f"ALTER TABLE workspaces ADD COLUMN {col} TEXT DEFAULT {default}")
        except Exception:
            pass


async def _migrate_objective_history(db: aiosqlite.Connection) -> None:
    await db.execute(
        """CREATE TABLE IF NOT EXISTS objective_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            workspace_id TEXT NOT NULL,
            user_id TEXT NOT NULL,
            objective_id TEXT NOT NULL,
            old_text TEXT NOT NULL DEFAULT '',
            new_text TEXT NOT NULL DEFAULT '',
            old_status TEXT,
            new_status TEXT,
            reason TEXT NOT NULL DEFAULT '',
            actor TEXT NOT NULL DEFAULT 'user',
            created_at TEXT
        )"""
    )
    await db.execute(
        "CREATE INDEX IF NOT EXISTS idx_objective_history_ws_created ON objective_history (workspace_id, created_at)"
    )
    await db.execute(
        "CREATE INDEX IF NOT EXISTS idx_objective_history_ws_obj ON objective_history (workspace_id, objective_id, created_at)"
    )

async def _migrate_study_design_table(db: aiosqlite.Connection) -> None:
    await db.execute(
        """CREATE TABLE IF NOT EXISTS study_design (
            workspace_id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            samples TEXT NOT NULL DEFAULT '{}',
            ethics TEXT NOT NULL DEFAULT '{}',
            budget TEXT NOT NULL DEFAULT '{}',
            methods_plan TEXT NOT NULL DEFAULT '{}',
            analysis_plan TEXT NOT NULL DEFAULT '{}',
            proposal TEXT NOT NULL DEFAULT '{}',
            objective_links TEXT NOT NULL DEFAULT '{"findingLinks":[]}',
            updated_at TEXT
        )"""
    )
    try:
        await db.execute(
            "ALTER TABLE study_design ADD COLUMN objective_links TEXT NOT NULL DEFAULT '{\"findingLinks\":[]}'"
        )
    except Exception:
        pass


async def _migrate_findings_summaries(db: aiosqlite.Connection) -> None:
    await db.execute(
        """CREATE TABLE IF NOT EXISTS findings_summaries (
            user_id TEXT PRIMARY KEY,
            summary TEXT NOT NULL DEFAULT '',
            points TEXT NOT NULL DEFAULT '[]',
            source_count INTEGER NOT NULL DEFAULT 0,
            updated_at TEXT
        )"""
    )


async def _migrate_papers_workspace(db: aiosqlite.Connection) -> None:
    try:
        await db.execute("ALTER TABLE papers ADD COLUMN workspace_id TEXT")
    except Exception:
        pass
    await db.execute(
        "CREATE INDEX IF NOT EXISTS idx_papers_workspace_source ON papers (workspace_id, source_type)"
    )


async def _migrate_papers_journal(db: aiosqlite.Connection) -> None:
    try:
        await db.execute("ALTER TABLE papers ADD COLUMN journal TEXT")
    except Exception:
        pass


async def _migrate_papers_screening_status(db: aiosqlite.Connection) -> None:
    try:
        await db.execute("ALTER TABLE papers ADD COLUMN screening_status TEXT NOT NULL DEFAULT 'to_read'")
    except Exception:
        pass


async def _migrate_findings_summaries_by_workspace(db: aiosqlite.Connection) -> None:
    await db.execute(
        """CREATE TABLE IF NOT EXISTS findings_summaries_by_workspace (
            workspace_id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            summary TEXT NOT NULL DEFAULT '',
            points TEXT NOT NULL DEFAULT '[]',
            source_count INTEGER NOT NULL DEFAULT 0,
            updated_at TEXT
        )"""
    )


async def _migrate_extractions(db: aiosqlite.Connection) -> None:
    await db.execute(
        """CREATE TABLE IF NOT EXISTS extractions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            paper_id INTEGER NOT NULL,
            workspace_id TEXT NOT NULL,
            user_id TEXT NOT NULL,
            module TEXT NOT NULL,
            field TEXT NOT NULL,
            value TEXT,
            source_quote TEXT,
            source_page INTEGER,
            status TEXT NOT NULL DEFAULT 'auto',
            model_version TEXT,
            created_at TEXT,
            updated_at TEXT,
            UNIQUE (paper_id, module, field),
            FOREIGN KEY (paper_id) REFERENCES papers(id) ON DELETE CASCADE
        )"""
    )
    await db.execute(
        "CREATE INDEX IF NOT EXISTS idx_extractions_workspace_status ON extractions (workspace_id, status)"
    )
    await db.execute(
        "CREATE INDEX IF NOT EXISTS idx_extractions_workspace_paper ON extractions (workspace_id, paper_id)"
    )


async def _migrate_workspace_aims(db: aiosqlite.Connection) -> None:
    try:
        await db.execute("ALTER TABLE workspaces ADD COLUMN aims TEXT NOT NULL DEFAULT '[]'")
    except Exception:
        pass


async def _migrate_profile_orcid(db: aiosqlite.Connection) -> None:
    try:
        await db.execute("ALTER TABLE researcher_profiles ADD COLUMN orcid TEXT NOT NULL DEFAULT ''")
        await db.commit()
    except Exception:
        pass


async def _migrate_papers_journal_notes(db: aiosqlite.Connection) -> None:
    try:
        await db.execute("ALTER TABLE papers ADD COLUMN notes TEXT NOT NULL DEFAULT ''")
    except Exception:
        pass
    try:
        await db.execute("ALTER TABLE papers ADD COLUMN read_at TEXT")
    except Exception:
        pass


async def _migrate_user_calendar_events(db: aiosqlite.Connection) -> None:
    await db.execute(
        """CREATE TABLE IF NOT EXISTS user_calendar_events (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            workspace_id TEXT,
            title TEXT NOT NULL,
            kind TEXT NOT NULL DEFAULT 'other',
            starts_at TEXT NOT NULL,
            ends_at TEXT,
            notes TEXT NOT NULL DEFAULT '',
            source_type TEXT,
            source_id TEXT,
            created_at TEXT,
            updated_at TEXT
        )"""
    )
    await db.execute(
        "CREATE INDEX IF NOT EXISTS idx_user_calendar_events_user_starts ON user_calendar_events (user_id, starts_at)"
    )
    try:
        await db.execute("ALTER TABLE user_calendar_events ADD COLUMN recurrence TEXT NOT NULL DEFAULT 'none'")
    except Exception:
        pass
    try:
        await db.execute("ALTER TABLE user_calendar_events ADD COLUMN recurrence_until TEXT")
    except Exception:
        pass
    try:
        await db.execute("ALTER TABLE user_calendar_events ADD COLUMN recurrence_exceptions TEXT NOT NULL DEFAULT '[]'")
    except Exception:
        pass


async def _migrate_lab_book_entries(db: aiosqlite.Connection) -> None:
    await db.execute(
        """CREATE TABLE IF NOT EXISTS lab_book_entries (
            id TEXT PRIMARY KEY,
            workspace_id TEXT NOT NULL,
            user_id TEXT NOT NULL,
            category TEXT NOT NULL DEFAULT 'progress',
            body TEXT NOT NULL,
            created_at TEXT,
            updated_at TEXT
        )"""
    )
    await db.execute(
        "CREATE INDEX IF NOT EXISTS idx_lab_book_workspace_created ON lab_book_entries (workspace_id, created_at)"
    )
    for col in ("image_storage_key", "image_filename", "image_content_type"):
        try:
            await db.execute(f"ALTER TABLE lab_book_entries ADD COLUMN {col} TEXT")
        except Exception:
            pass


async def _migrate_project_admin(db: aiosqlite.Connection) -> None:
    await db.execute(
        """CREATE TABLE IF NOT EXISTS project_admin (
            workspace_id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            student_registration TEXT NOT NULL DEFAULT '',
            start_date TEXT,
            end_date TEXT,
            mou_paper_id INTEGER,
            grants TEXT NOT NULL DEFAULT '[]',
            outputs TEXT NOT NULL DEFAULT '[]',
            updated_at TEXT
        )"""
    )
    await db.execute("CREATE INDEX IF NOT EXISTS idx_project_admin_user ON project_admin (user_id)")
    for col in (
        "student_registration_paper_ids",
        "data_transfer_paper_ids",
        "co_investigator_paper_ids",
        "funding_paper_ids",
    ):
        try:
            await db.execute(f"ALTER TABLE project_admin ADD COLUMN {col} TEXT NOT NULL DEFAULT '[]'")
        except Exception:
            pass


async def _migrate_papers_storage(db: aiosqlite.Connection) -> None:
    for col in ("storage_key", "original_filename", "content_type"):
        try:
            await db.execute(f"ALTER TABLE papers ADD COLUMN {col} TEXT")
        except Exception:
            pass


async def _migrate_privacy_024(db: aiosqlite.Connection) -> None:
    try:
        await db.execute("ALTER TABLE workspaces ADD COLUMN deleting INTEGER NOT NULL DEFAULT 0")
    except Exception:
        pass
    await db.execute(
        """UPDATE workspaces SET privacy_mode = 'strict'
           WHERE privacy_mode IN ('local_only', 'strict')"""
    )
    await db.execute(
        """UPDATE workspaces SET privacy_mode = 'standard'
           WHERE privacy_mode IN ('hosted_allowed', 'standard') OR privacy_mode IS NULL OR privacy_mode = ''"""
    )
    await db.execute(
        """CREATE TABLE IF NOT EXISTS export_audit (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            workspace_id TEXT,
            kind TEXT NOT NULL,
            bytes INTEGER,
            created_at TEXT
        )"""
    )
    await db.execute(
        """CREATE TABLE IF NOT EXISTS ai_consent (
            user_id TEXT PRIMARY KEY,
            accepted_at TEXT NOT NULL,
            training_opt_out_acknowledged INTEGER NOT NULL DEFAULT 0
        )"""
    )


async def _migrate_evidence_025(db: aiosqlite.Connection) -> None:
    for col, default in (
        ("publication_types", "'[]'"),
        ("peer_review_status", "'unknown'"),
        ("is_preprint", "0"),
        ("is_retracted", "0"),
        ("retraction_checked_at", "NULL"),
        ("study_design", "''"),
        ("full_text", "0"),
        ("abstract", "''"),
        ("url", "''"),
    ):
        try:
            await db.execute(f"ALTER TABLE papers ADD COLUMN {col} TEXT DEFAULT {default}")
        except Exception:
            pass
    await db.execute(
        """CREATE TABLE IF NOT EXISTS project_notices (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            workspace_id TEXT,
            paper_id INTEGER,
            kind TEXT NOT NULL,
            created_at TEXT
        )"""
    )


async def _migrate_agent_026(db: aiosqlite.Connection) -> None:
    for col in ("workspace_id", "expires_at"):
        try:
            await db.execute(f"ALTER TABLE agent_sessions ADD COLUMN {col} TEXT")
        except Exception:
            pass
    await db.execute(
        """CREATE TABLE IF NOT EXISTS agent_proposals (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            workspace_id TEXT NOT NULL,
            kind TEXT NOT NULL,
            payload TEXT NOT NULL DEFAULT '{}',
            status TEXT NOT NULL DEFAULT 'pending',
            created_at TEXT
        )"""
    )


async def _migrate_compute_profiles(db: aiosqlite.Connection) -> None:
    await db.execute(
        """CREATE TABLE IF NOT EXISTS compute_profiles (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            workspace_id TEXT,
            label TEXT NOT NULL DEFAULT 'Default',
            profile_json TEXT NOT NULL DEFAULT '{}',
            updated_at TEXT
        )"""
    )
    await db.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_compute_profiles_user_ws ON compute_profiles (user_id, ifnull(workspace_id, ''))"
    )


async def _migrate_analysis_routes(db: aiosqlite.Connection) -> None:
    await db.execute(
        """CREATE TABLE IF NOT EXISTS tool_mentions (
            id TEXT PRIMARY KEY,
            workspace_id TEXT NOT NULL,
            user_id TEXT NOT NULL,
            paper_id INTEGER NOT NULL,
            tool_id TEXT NOT NULL,
            version TEXT,
            quote TEXT,
            page INTEGER,
            confirmed INTEGER NOT NULL DEFAULT 0,
            created_at TEXT
        )"""
    )
    await db.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_tool_mentions_unique ON tool_mentions (workspace_id, paper_id, tool_id)"
    )
    await db.execute(
        """CREATE TABLE IF NOT EXISTS analysis_routes (
            id TEXT PRIMARY KEY,
            workspace_id TEXT NOT NULL,
            user_id TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'draft',
            plan_reviewed_at TEXT,
            plan_fingerprint TEXT NOT NULL DEFAULT '',
            function_id TEXT NOT NULL DEFAULT 'dataset-description',
            updated_at TEXT
        )"""
    )
    await db.execute(
        """CREATE TABLE IF NOT EXISTS analysis_route_steps (
            id TEXT PRIMARY KEY,
            route_id TEXT NOT NULL,
            workspace_id TEXT NOT NULL,
            user_id TEXT NOT NULL,
            plan_step_id TEXT,
            objective_ids TEXT NOT NULL DEFAULT '[]',
            function_step_id TEXT,
            run_path TEXT,
            chosen_tool_id TEXT,
            alternative_tool_ids TEXT NOT NULL DEFAULT '[]',
            evidence_peer_count INTEGER NOT NULL DEFAULT 0,
            evidence_preprint_count INTEGER NOT NULL DEFAULT 0,
            evidence_year_min INTEGER,
            evidence_year_max INTEGER,
            evidence_full_text_count INTEGER NOT NULL DEFAULT 0,
            feasibility_json TEXT NOT NULL DEFAULT '{}'
        )"""
    )
    await db.execute(
        """CREATE TABLE IF NOT EXISTS analysis_runs (
            id TEXT PRIMARY KEY,
            workspace_id TEXT NOT NULL,
            user_id TEXT NOT NULL,
            function_id TEXT NOT NULL,
            route_step_id TEXT,
            tool_name TEXT NOT NULL DEFAULT '',
            tool_version TEXT NOT NULL DEFAULT '',
            database_release TEXT NOT NULL DEFAULT '',
            container_image TEXT NOT NULL DEFAULT '',
            seed TEXT NOT NULL DEFAULT '',
            parameters_json TEXT NOT NULL DEFAULT '{}',
            run_location TEXT NOT NULL DEFAULT '',
            run_by TEXT NOT NULL DEFAULT '',
            run_at TEXT,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT
        )"""
    )


async def _migrate_papers_guidance_role(db: aiosqlite.Connection) -> None:
    try:
        await db.execute("ALTER TABLE papers ADD COLUMN guidance_role TEXT NOT NULL DEFAULT ''")
    except Exception:
        pass


async def _migrate_llm_027(db: aiosqlite.Connection) -> None:
    await db.execute(
        """CREATE TABLE IF NOT EXISTS user_llm_settings (
            user_id TEXT PRIMARY KEY,
            provider TEXT NOT NULL DEFAULT 'gemini',
            api_key_ciphertext TEXT,
            key_last4 TEXT,
            daily_token_cap INTEGER,
            updated_at TEXT
        )"""
    )


def _parse_study_design(d: dict) -> dict:
    from core.study_design_merge import normalize_study_design

    raw = d.get("study_design")
    if isinstance(raw, str):
        try:
            return normalize_study_design(json.loads(raw or "{}"))
        except (json.JSONDecodeError, TypeError):
            return normalize_study_design({})
    if isinstance(raw, dict):
        return normalize_study_design(raw)
    return normalize_study_design({})


def _workspace_dict(row: aiosqlite.Row | dict) -> dict:
    from core.objectives import normalize_objectives

    d = dict(row)
    try:
        raw_objectives = json.loads(d.get("objectives") or "[]")
    except (json.JSONDecodeError, TypeError):
        raw_objectives = []
    d["objectives"] = normalize_objectives(raw_objectives)
    for key, default in (
        ("resources", {}),
        ("settings", {}),
        ("enabled_modules", []),
    ):
        try:
            if isinstance(d.get(key), str):
                d[key] = json.loads(d.get(key) or json.dumps(default))
            elif d.get(key) is None:
                d[key] = default
        except Exception:
            d[key] = default
    from core.safety.policy import normalize_privacy_mode

    d["privacy_mode"] = normalize_privacy_mode(d.get("privacy_mode"))
    d.pop("study_design", None)
    from core.aims import hydrate_workspace_aims

    return hydrate_workspace_aims(d)


def _norm_title(title: str) -> str:
    return " ".join((title or "").lower().split())


def _workspace_clause(workspace_id: str | None) -> tuple[str, list]:
    if workspace_id:
        return " AND workspace_id = ?", [workspace_id]
    return "", []


async def _attach_paper_workspace(user_id: str, paper_id: int, workspace_id: str) -> None:
    async with aiosqlite.connect(config.SQLITE_DB) as db:
        await db.execute(
            "UPDATE papers SET workspace_id = ? WHERE id = ? AND user_id = ? AND workspace_id IS NULL",
            (workspace_id, paper_id, user_id),
        )
        await db.commit()


async def find_existing_paper(
    *,
    user_id: str,
    pmid: str = "",
    doi: str = "",
    title: str = "",
    source_type: str = "literature",
    workspace_id: str | None = None,
) -> dict | None:
    pmid = (pmid or "").strip()
    doi = (doi or "").strip()
    norm = _norm_title(title)
    if workspace_id:
        ws_sql, ws_args = " AND workspace_id = ?", (workspace_id,)
    else:
        ws_sql, ws_args = " AND workspace_id IS NULL", ()
    async with aiosqlite.connect(config.SQLITE_DB) as db:
        db.row_factory = aiosqlite.Row
        if pmid:
            cur = await db.execute(
                "SELECT * FROM papers WHERE user_id = ? AND source_type = ? AND pmid = ?" + ws_sql + " LIMIT 1",
                (user_id, source_type, pmid, *ws_args),
            )
            row = await cur.fetchone()
            if row:
                return dict(row)
        if doi:
            cur = await db.execute(
                "SELECT * FROM papers WHERE user_id = ? AND source_type = ? AND doi = ?" + ws_sql + " LIMIT 1",
                (user_id, source_type, doi, *ws_args),
            )
            row = await cur.fetchone()
            if row:
                return dict(row)
        if norm:
            cur = await db.execute(
                "SELECT * FROM papers WHERE user_id = ? AND source_type = ? AND LOWER(TRIM(title)) = ?" + ws_sql + " LIMIT 1",
                (user_id, source_type, norm, *ws_args),
            )
            row = await cur.fetchone()
            if row:
                return dict(row)
    return None


async def insert_paper(
    user_id: str,
    pmid: str,
    doi: str,
    title: str,
    authors: str,
    year: str,
    source_type: str,
    workspace_id: str | None = None,
    *,
    journal: str = "",
) -> int:
    async with aiosqlite.connect(config.SQLITE_DB) as db:
        cur = await db.execute(
            """INSERT INTO papers (user_id, pmid, doi, title, authors, year, journal, source_type, ingested_at, workspace_id)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                user_id,
                pmid,
                doi,
                title,
                authors,
                year,
                journal,
                source_type,
                datetime.now(timezone.utc).isoformat(),
                workspace_id,
            ),
        )
        await db.commit()
        return cur.lastrowid


async def record_paper(
    user_id: str,
    pmid: str,
    doi: str,
    title: str,
    authors: str,
    year: str,
    source_type: str,
    workspace_id: str | None = None,
    *,
    journal: str = "",
) -> dict:
    existing = await find_existing_paper(
        user_id=user_id,
        pmid=pmid,
        doi=doi,
        title=title,
        source_type=source_type,
        workspace_id=workspace_id,
    )
    if not existing and workspace_id:
        existing = await find_existing_paper(
            user_id=user_id,
            pmid=pmid,
            doi=doi,
            title=title,
            source_type=source_type,
            workspace_id=None,
        )
    if existing:
        if workspace_id and not existing.get("workspace_id"):
            await _attach_paper_workspace(user_id, int(existing["id"]), workspace_id)
            existing = await get_paper(user_id, int(existing["id"])) or existing
        return {"status": "duplicate", "paper_id": existing["id"], "paper": existing}
    paper_id = await insert_paper(
        user_id,
        pmid,
        doi,
        title,
        authors,
        year,
        source_type,
        workspace_id=workspace_id,
        journal=journal,
    )
    return {"status": "created", "paper_id": paper_id, "paper": await get_paper(user_id, paper_id)}


async def get_paper(user_id: str, paper_id: int) -> dict | None:
    async with aiosqlite.connect(config.SQLITE_DB) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT * FROM papers WHERE id = ? AND user_id = ?",
            (paper_id, user_id),
        )
        row = await cur.fetchone()
        return dict(row) if row else None


async def update_paper(user_id: str, paper_id: int, fields: dict) -> dict | None:
    if not await get_paper(user_id, paper_id):
        return None
    allowed = {
        "pmid",
        "doi",
        "title",
        "authors",
        "year",
        "journal",
        "source_type",
        "screening_status",
        "notes",
        "read_at",
        "storage_key",
        "original_filename",
        "content_type",
        "publication_types",
        "peer_review_status",
        "is_preprint",
        "is_retracted",
        "retraction_checked_at",
        "study_design",
        "full_text",
        "abstract",
        "url",
        "guidance_role",
    }
    updates = {k: v for k, v in fields.items() if k in allowed}
    if not updates:
        return await get_paper(user_id, paper_id)
    cols = ", ".join(f"{k} = ?" for k in updates)
    values = list(updates.values()) + [paper_id, user_id]
    async with aiosqlite.connect(config.SQLITE_DB) as db:
        await db.execute(f"UPDATE papers SET {cols} WHERE id = ? AND user_id = ?", values)
        await db.commit()
    return await get_paper(user_id, paper_id)


async def delete_paper(user_id: str, paper_id: int) -> bool:
    async with aiosqlite.connect(config.SQLITE_DB) as db:
        cur = await db.execute("DELETE FROM papers WHERE id = ? AND user_id = ?", (paper_id, user_id))
        await db.commit()
        return cur.rowcount > 0


async def list_papers(
    user_id: str,
    source_type: str | None = None,
    workspace_id: str | None = None,
) -> list[dict]:
    async with aiosqlite.connect(config.SQLITE_DB) as db:
        db.row_factory = aiosqlite.Row
        ws_sql, ws_args = _workspace_clause(workspace_id)
        if source_type:
            cur = await db.execute(
                f"SELECT * FROM papers WHERE user_id = ? AND source_type = ?{ws_sql} ORDER BY ingested_at DESC",
                (user_id, source_type, *ws_args),
            )
        else:
            cur = await db.execute(
                f"SELECT * FROM papers WHERE user_id = ?{ws_sql} ORDER BY ingested_at DESC",
                (user_id, *ws_args),
            )
        rows = await cur.fetchall()
        return [dict(r) for r in rows]


async def list_workspace_papers_summary(user_id: str, workspace_id: str) -> list[dict]:
    async with aiosqlite.connect(config.SQLITE_DB) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            """
            SELECT
              p.*,
              COUNT(e.id) AS extraction_count,
              SUM(CASE WHEN e.status = 'auto' THEN 1 ELSE 0 END) AS auto_extraction_count
            FROM papers p
            LEFT JOIN extractions e
              ON e.paper_id = p.id AND e.workspace_id = p.workspace_id AND e.user_id = p.user_id
            WHERE p.user_id = ? AND p.workspace_id = ?
            GROUP BY p.id
            ORDER BY p.ingested_at DESC
            """,
            (user_id, workspace_id),
        )
        rows = await cur.fetchall()
    out: list[dict] = []
    for r in rows:
        d = dict(r)
        extraction_count = int(d.get("extraction_count") or 0)
        auto_count = int(d.get("auto_extraction_count") or 0)
        if extraction_count == 0:
            status = "not_extracted"
        elif auto_count > 0:
            status = "needs_review"
        else:
            status = "reviewed"
        # Back-compat: previously "status" meant extraction review status.
        d["status"] = status
        d["extraction_review_status"] = status
        d["extraction_count"] = extraction_count
        d["auto_extraction_count"] = auto_count
        out.append(d)
    return out


async def get_workspace_coverage(
    user_id: str,
    workspace_id: str,
    *,
    dimension: tuple[str, str],
    dimension2: tuple[str, str] | None = None,
) -> dict:
    (m1, f1) = dimension
    async with aiosqlite.connect(config.SQLITE_DB) as db:
        db.row_factory = aiosqlite.Row
        if not dimension2:
            cur = await db.execute(
                """
                SELECT
                  COALESCE(NULLIF(trim(e1.value), ''), '(missing)') AS v1,
                  COUNT(DISTINCT p.id) AS paper_count
                FROM papers p
                LEFT JOIN extractions e1
                  ON e1.paper_id = p.id AND e1.workspace_id = p.workspace_id AND e1.user_id = p.user_id
                 AND e1.module = ? AND e1.field = ?
                WHERE p.user_id = ? AND p.workspace_id = ?
                GROUP BY v1
                ORDER BY paper_count DESC, v1 ASC
                """,
                (m1, f1, user_id, workspace_id),
            )
            rows = await cur.fetchall()
            cells = [{"value": r["v1"], "paper_count": int(r["paper_count"])} for r in rows]
            return {"dimension": {"module": m1, "field": f1}, "dimension2": None, "cells": cells}

        (m2, f2) = dimension2
        cur = await db.execute(
            """
            SELECT
              COALESCE(NULLIF(trim(e1.value), ''), '(missing)') AS v1,
              COALESCE(NULLIF(trim(e2.value), ''), '(missing)') AS v2,
              COUNT(DISTINCT p.id) AS paper_count
            FROM papers p
            LEFT JOIN extractions e1
              ON e1.paper_id = p.id AND e1.workspace_id = p.workspace_id AND e1.user_id = p.user_id
             AND e1.module = ? AND e1.field = ?
            LEFT JOIN extractions e2
              ON e2.paper_id = p.id AND e2.workspace_id = p.workspace_id AND e2.user_id = p.user_id
             AND e2.module = ? AND e2.field = ?
            WHERE p.user_id = ? AND p.workspace_id = ?
            GROUP BY v1, v2
            ORDER BY paper_count DESC, v1 ASC, v2 ASC
            """,
            (m1, f1, m2, f2, user_id, workspace_id),
        )
        rows = await cur.fetchall()
        cells = [{"value": r["v1"], "value2": r["v2"], "paper_count": int(r["paper_count"])} for r in rows]
        return {
            "dimension": {"module": m1, "field": f1},
            "dimension2": {"module": m2, "field": f2},
            "cells": cells,
        }


async def count_papers(user_id: str) -> int:
    async with aiosqlite.connect(config.SQLITE_DB) as db:
        cur = await db.execute("SELECT COUNT(*) FROM papers WHERE user_id = ?", (user_id,))
        row = await cur.fetchone()
        return int(row[0]) if row else 0


async def create_job(user_id: str, payload: dict) -> str:
    job_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc).isoformat()
    async with aiosqlite.connect(config.SQLITE_DB) as db:
        await db.execute(
            "INSERT INTO ingest_jobs (job_id, user_id, status, payload, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
            (job_id, user_id, "queued", json.dumps(payload), now, now),
        )
        await db.commit()
    return job_id


async def update_job(job_id: str, status: str, result: dict | None = None, error: str | None = None) -> None:
    now = datetime.now(timezone.utc).isoformat()
    async with aiosqlite.connect(config.SQLITE_DB) as db:
        await db.execute(
            "UPDATE ingest_jobs SET status = ?, result = ?, error = ?, updated_at = ? WHERE job_id = ?",
            (status, json.dumps(result) if result else None, error, now, job_id),
        )
        await db.commit()


async def get_job(user_id: str, job_id: str) -> dict | None:
    async with aiosqlite.connect(config.SQLITE_DB) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT * FROM ingest_jobs WHERE job_id = ? AND user_id = ?",
            (job_id, user_id),
        )
        row = await cur.fetchone()
        if not row:
            return None
        d = dict(row)
        if d.get("payload"):
            d["payload"] = json.loads(d["payload"])
        if d.get("result"):
            d["result"] = json.loads(d["result"])
        return d


async def enqueue_feedback(user_id: str, query: str, response: str, correction: str) -> None:
    async with aiosqlite.connect(config.SQLITE_DB) as db:
        await db.execute(
            "INSERT INTO feedback_queue (user_id, query, response, correction, created_at) VALUES (?, ?, ?, ?, ?)",
            (user_id, query, response, correction, datetime.now(timezone.utc).isoformat()),
        )
        await db.commit()


async def ensure_agent_session(user_id: str, session_id: str, workspace_id: str | None = None) -> None:
    now = datetime.now(timezone.utc)
    exp = (now + timedelta(days=config.AGENT_SESSION_DAYS)).isoformat()
    async with aiosqlite.connect(config.SQLITE_DB) as db:
        cur = await db.execute(
            "SELECT session_id FROM agent_sessions WHERE session_id = ? AND user_id = ?",
            (session_id, user_id),
        )
        if not await cur.fetchone():
            await db.execute(
                """INSERT INTO agent_sessions (session_id, user_id, created_at, updated_at, workspace_id, expires_at)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (session_id, user_id, now.isoformat(), now.isoformat(), workspace_id, exp),
            )
            await db.commit()
        elif workspace_id:
            await db.execute(
                "UPDATE agent_sessions SET workspace_id = COALESCE(workspace_id, ?), expires_at = COALESCE(expires_at, ?) WHERE session_id = ? AND user_id = ?",
                (workspace_id, exp, session_id, user_id),
            )
            await db.commit()


async def load_agent_messages(user_id: str, session_id: str) -> list[dict]:
    async with aiosqlite.connect(config.SQLITE_DB) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT expires_at FROM agent_sessions WHERE session_id = ? AND user_id = ?",
            (session_id, user_id),
        )
        sess = await cur.fetchone()
        if sess and sess["expires_at"]:
            try:
                if datetime.fromisoformat(str(sess["expires_at"]).replace("Z", "+00:00")) < datetime.now(timezone.utc):
                    return []
            except ValueError:
                pass
        cur = await db.execute(
            """SELECT m.role, m.content FROM agent_messages m
               JOIN agent_sessions s ON s.session_id = m.session_id
               WHERE m.session_id = ? AND s.user_id = ?
               ORDER BY m.id ASC""",
            (session_id, user_id),
        )
        rows = await cur.fetchall()
    messages = []
    for row in rows:
        try:
            content = json.loads(row["content"])
        except (json.JSONDecodeError, TypeError):
            content = row["content"]
        messages.append({"role": row["role"], "content": content})
    return messages


async def append_agent_message(user_id: str, session_id: str, role: str, content: str | dict) -> None:
    await ensure_agent_session(user_id, session_id)
    now = datetime.now(timezone.utc).isoformat()
    payload = content if isinstance(content, str) else json.dumps(content, default=str)
    async with aiosqlite.connect(config.SQLITE_DB) as db:
        await db.execute(
            "INSERT INTO agent_messages (session_id, role, content, created_at) VALUES (?, ?, ?, ?)",
            (session_id, role, payload, now),
        )
        await db.execute(
            "UPDATE agent_sessions SET updated_at = ? WHERE session_id = ? AND user_id = ?",
            (now, session_id, user_id),
        )
        await db.commit()


async def get_profile(user_id: str) -> dict | None:
    async with aiosqlite.connect(config.SQLITE_DB) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT * FROM researcher_profiles WHERE user_id = ?", (user_id,))
        row = await cur.fetchone()
        return dict(row) if row else None


async def upsert_profile(user_id: str, fields: dict) -> dict:
    now = datetime.now(timezone.utc).isoformat()
    async with aiosqlite.connect(config.SQLITE_DB) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT researcher_id FROM researcher_profiles WHERE user_id = ?", (user_id,))
        existing = await cur.fetchone()
        researcher_id = fields["researcher_id"]
        if existing:
            researcher_id = existing["researcher_id"]
        await db.execute(
            """INSERT INTO researcher_profiles
               (user_id, researcher_id, title, name, surname, email, research_focus, research_type, display_name, orcid, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(user_id) DO UPDATE SET
                 title=excluded.title, name=excluded.name, surname=excluded.surname, email=excluded.email,
                 research_focus=excluded.research_focus, research_type=excluded.research_type,
                 display_name=excluded.display_name, orcid=excluded.orcid, updated_at=excluded.updated_at""",
            (
                user_id,
                researcher_id,
                fields["title"],
                fields["name"],
                fields["surname"],
                fields["email"],
                fields["research_focus"],
                fields["research_type"],
                fields["display_name"],
                fields.get("orcid", ""),
                now,
                now,
            ),
        )
        await db.commit()
        cur = await db.execute("SELECT * FROM researcher_profiles WHERE user_id = ?", (user_id,))
        row = await cur.fetchone()
        return dict(row)


async def list_workspaces(user_id: str) -> list[dict]:
    async with aiosqlite.connect(config.SQLITE_DB) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT * FROM workspaces WHERE user_id = ? ORDER BY created_at ASC",
            (user_id,),
        )
        rows = await cur.fetchall()
    return [_workspace_dict(row) for row in rows]


async def count_workspaces(user_id: str) -> int:
    async with aiosqlite.connect(config.SQLITE_DB) as db:
        cur = await db.execute("SELECT COUNT(*) FROM workspaces WHERE user_id = ?", (user_id,))
        row = await cur.fetchone()
        return int(row[0]) if row else 0


async def get_workspace(user_id: str, workspace_id: str) -> dict | None:
    async with aiosqlite.connect(config.SQLITE_DB) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT * FROM workspaces WHERE id = ? AND user_id = ?",
            (workspace_id, user_id),
        )
        row = await cur.fetchone()
        if not row:
            return None
        return _workspace_dict(row)


async def create_workspace(
    user_id: str,
    title: str,
    aim: str,
    objectives: list[str],
    *,
    resources: dict | None = None,
    settings: dict | None = None,
    enabled_modules: list[str] | None = None,
    privacy_mode: str | None = None,
    last_opened_at: str | None = None,
) -> dict:
    now = datetime.now(timezone.utc).isoformat()
    ws_id = str(uuid.uuid4())
    objectives_json = json.dumps(objectives or [])
    resources_json = json.dumps(resources or {})
    settings_json = json.dumps(settings or {})
    aims_json = json.dumps((settings or {}).get("aims") or [])
    modules_json = json.dumps(enabled_modules or [])
    from core.safety.policy import normalize_privacy_mode

    pmode = normalize_privacy_mode(privacy_mode)
    async with aiosqlite.connect(config.SQLITE_DB) as db:
        await db.execute(
            """INSERT INTO workspaces (
                 id, user_id, title, aim, objectives, aims,
                 resources, settings, enabled_modules, privacy_mode, last_opened_at,
                 created_at, updated_at
               ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (ws_id, user_id, title, aim, objectives_json, aims_json, resources_json, settings_json, modules_json, pmode, last_opened_at, now, now),
        )
        await db.commit()
    return await get_workspace(user_id, ws_id)  # type: ignore[return-value]


async def update_workspace(user_id: str, workspace_id: str, fields: dict) -> dict | None:
    existing = await get_workspace(user_id, workspace_id)
    if not existing:
        return None
    now = datetime.now(timezone.utc).isoformat()
    title = fields.get("title", existing["title"])
    aim = fields.get("aim", existing["aim"])
    objectives = fields.get("objectives", existing.get("objectives", []))
    objectives_json = json.dumps(objectives)
    settings_payload = fields.get("settings", existing.get("settings", {}))
    aims = fields.get("aims", settings_payload.get("aims") if isinstance(settings_payload, dict) else None)
    if aims is None:
        aims = existing.get("aims") or []
    aims_json = json.dumps(aims)
    resources_json = json.dumps(fields.get("resources", existing.get("resources", {})))
    settings_json = json.dumps(settings_payload)
    modules_json = json.dumps(fields.get("enabled_modules", existing.get("enabled_modules", [])))
    from core.safety.policy import normalize_privacy_mode

    privacy_mode = normalize_privacy_mode(
        fields.get("privacy_mode", existing.get("privacy_mode"))
    )
    last_opened_at = fields.get("last_opened_at", existing.get("last_opened_at"))
    async with aiosqlite.connect(config.SQLITE_DB) as db:
        await db.execute(
            """UPDATE workspaces SET title = ?, aim = ?, objectives = ?, aims = ?,
               resources = ?, settings = ?, enabled_modules = ?, privacy_mode = ?, last_opened_at = ?,
               updated_at = ?
               WHERE id = ? AND user_id = ?""",
            (title, aim, objectives_json, aims_json, resources_json, settings_json, modules_json, privacy_mode, last_opened_at, now, workspace_id, user_id),
        )
        await db.commit()
    return await get_workspace(user_id, workspace_id)


async def append_objective_history(user_id: str, workspace_id: str, entries: list[dict]) -> None:
    if not entries:
        return
    now = datetime.now(timezone.utc).isoformat()
    rows = [
        (
            workspace_id,
            user_id,
            str(e.get("objective_id") or ""),
            str(e.get("old_text") or ""),
            str(e.get("new_text") or ""),
            e.get("old_status"),
            e.get("new_status"),
            str(e.get("reason") or ""),
            str(e.get("actor") or "user"),
            now,
        )
        for e in entries
        if str(e.get("objective_id") or "").strip()
    ]
    if not rows:
        return
    async with aiosqlite.connect(config.SQLITE_DB) as db:
        await db.executemany(
            """INSERT INTO objective_history (
                 workspace_id, user_id, objective_id, old_text, new_text, old_status, new_status, reason, actor, created_at
               ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            rows,
        )
        await db.commit()


async def _upsert_study_design_row(db: aiosqlite.Connection, user_id: str, workspace_id: str, design: dict) -> None:
    from core.study_design_row import design_to_column_json

    cols = design_to_column_json(design)
    now = datetime.now(timezone.utc).isoformat()
    await db.execute(
        """INSERT INTO study_design (
               workspace_id, user_id, samples, ethics, budget, methods_plan, analysis_plan, proposal, objective_links, updated_at
           ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT(workspace_id) DO UPDATE SET
               samples = excluded.samples,
               ethics = excluded.ethics,
               budget = excluded.budget,
               methods_plan = excluded.methods_plan,
               analysis_plan = excluded.analysis_plan,
               proposal = excluded.proposal,
               objective_links = excluded.objective_links,
               updated_at = excluded.updated_at
           WHERE study_design.user_id = excluded.user_id""",
        (
            workspace_id,
            user_id,
            cols["samples"],
            cols["ethics"],
            cols["budget"],
            cols["methods_plan"],
            cols["analysis_plan"],
            cols["proposal"],
            cols["objective_links"],
            now,
        ),
    )


async def get_study_design(user_id: str, workspace_id: str) -> dict | None:
    from core.study_design_merge import normalize_study_design
    from core.study_design_row import design_has_content, row_to_design

    ws = await get_workspace(user_id, workspace_id)
    if not ws:
        return None
    async with aiosqlite.connect(config.SQLITE_DB) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT * FROM study_design WHERE workspace_id = ? AND user_id = ?",
            (workspace_id, user_id),
        )
        row = await cur.fetchone()
        if row:
            return row_to_design(dict(row))
        legacy = normalize_study_design(ws.get("study_design") or {})
        if design_has_content(legacy):
            await _upsert_study_design_row(db, user_id, workspace_id, legacy)
            await db.commit()
        return legacy


async def patch_study_design(user_id: str, workspace_id: str, patch: dict) -> dict | None:
    from core.study_design_merge import merge_study_design

    existing = await get_study_design(user_id, workspace_id)
    if existing is None:
        return None
    merged = merge_study_design(existing, patch)
    async with aiosqlite.connect(config.SQLITE_DB) as db:
        await _upsert_study_design_row(db, user_id, workspace_id, merged)
        await db.commit()
    return merged


async def get_project_admin(user_id: str, workspace_id: str) -> dict | None:
    from core.project_admin import row_to_admin

    ws = await get_workspace(user_id, workspace_id)
    if not ws:
        return None
    async with aiosqlite.connect(config.SQLITE_DB) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT * FROM project_admin WHERE workspace_id = ? AND user_id = ?",
            (workspace_id, user_id),
        )
        row = await cur.fetchone()
    return row_to_admin(dict(row) if row else None)


async def upsert_project_admin(user_id: str, workspace_id: str, patch: dict) -> dict | None:
    from core.project_admin import merge_admin, row_to_admin

    existing = await get_project_admin(user_id, workspace_id)
    if existing is None:
        return None
    merged = merge_admin(existing, patch)
    now = datetime.now(timezone.utc).isoformat()
    async with aiosqlite.connect(config.SQLITE_DB) as db:
        db.row_factory = aiosqlite.Row
        await db.execute(
            """INSERT INTO project_admin (
                   workspace_id, user_id, student_registration, start_date, end_date,
                   mou_paper_id, grants, outputs,
                   student_registration_paper_ids, data_transfer_paper_ids,
                   co_investigator_paper_ids, funding_paper_ids, updated_at
               ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(workspace_id) DO UPDATE SET
                   student_registration = excluded.student_registration,
                   start_date = excluded.start_date,
                   end_date = excluded.end_date,
                   mou_paper_id = excluded.mou_paper_id,
                   grants = excluded.grants,
                   outputs = excluded.outputs,
                   student_registration_paper_ids = excluded.student_registration_paper_ids,
                   data_transfer_paper_ids = excluded.data_transfer_paper_ids,
                   co_investigator_paper_ids = excluded.co_investigator_paper_ids,
                   funding_paper_ids = excluded.funding_paper_ids,
                   updated_at = excluded.updated_at
               WHERE project_admin.user_id = excluded.user_id""",
            (
                workspace_id,
                user_id,
                merged["studentRegistration"],
                merged["startDate"] or None,
                merged["endDate"] or None,
                merged["mouPaperId"],
                json.dumps(merged["grants"]),
                json.dumps(merged["outputs"]),
                json.dumps(merged["studentRegistrationPaperIds"]),
                json.dumps(merged["dataTransferPaperIds"]),
                json.dumps(merged["coInvestigatorPaperIds"]),
                json.dumps(merged["fundingPaperIds"]),
                now,
            ),
        )
        await db.commit()
        cur = await db.execute(
            "SELECT * FROM project_admin WHERE workspace_id = ? AND user_id = ?",
            (workspace_id, user_id),
        )
        row = await cur.fetchone()
    return row_to_admin(dict(row) if row else merged)


async def delete_workspace(user_id: str, workspace_id: str) -> bool:
    async with aiosqlite.connect(config.SQLITE_DB) as db:
        await db.execute(
            "DELETE FROM agent_messages WHERE session_id IN (SELECT session_id FROM agent_sessions WHERE user_id = ? AND workspace_id = ?)",
            (user_id, workspace_id),
        )
        await db.execute(
            "DELETE FROM agent_sessions WHERE user_id = ? AND workspace_id = ?",
            (user_id, workspace_id),
        )
        await db.execute(
            "DELETE FROM agent_proposals WHERE user_id = ? AND workspace_id = ?",
            (user_id, workspace_id),
        )
        cur = await db.execute(
            "DELETE FROM workspaces WHERE id = ? AND user_id = ?",
            (workspace_id, user_id),
        )
        await db.commit()
        return cur.rowcount > 0


async def save_workflow_run(
    user_id: str,
    workspace_id: str,
    workflow_type: str,
    query: str,
    source_types: list[str],
    body: dict,
    sources: list,
    confidence: str,
    limitations: list[str],
) -> dict:
    run_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc).isoformat()
    async with aiosqlite.connect(config.SQLITE_DB) as db:
        await db.execute(
            """INSERT INTO workflow_runs
               (id, user_id, workspace_id, workflow_type, query, source_types, body, sources, confidence, limitations, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                run_id,
                user_id,
                workspace_id,
                workflow_type,
                query,
                json.dumps(source_types),
                json.dumps(body),
                json.dumps(sources),
                confidence,
                json.dumps(limitations),
                now,
            ),
        )
        await db.commit()
    return {
        "id": run_id,
        "user_id": user_id,
        "workspace_id": workspace_id,
        "workflow_type": workflow_type,
        "query": query,
        "source_types": source_types,
        "body": body,
        "sources": sources,
        "confidence": confidence,
        "limitations": limitations,
        "created_at": now,
    }


def _workflow_row(row: aiosqlite.Row) -> dict:
    d = dict(row)
    for key in ("source_types", "body", "sources", "limitations"):
        try:
            d[key] = json.loads(d.get(key) or "[]" if key != "body" else "{}")
        except (json.JSONDecodeError, TypeError):
            d[key] = [] if key != "body" else {}
    return d


async def list_workflow_runs(user_id: str, workspace_id: str, workflow_type: str = "gap_analysis") -> list[dict]:
    async with aiosqlite.connect(config.SQLITE_DB) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            """SELECT id, workspace_id, query, confidence, created_at
               FROM workflow_runs
               WHERE user_id = ? AND workspace_id = ? AND workflow_type = ?
               ORDER BY created_at DESC
               LIMIT 50""",
            (user_id, workspace_id, workflow_type),
        )
        rows = await cur.fetchall()
    return [dict(r) for r in rows]


async def get_workflow_run(user_id: str, run_id: str) -> dict | None:
    async with aiosqlite.connect(config.SQLITE_DB) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT * FROM workflow_runs WHERE id = ? AND user_id = ?",
            (run_id, user_id),
        )
        row = await cur.fetchone()
    return _workflow_row(row) if row else None


async def delete_workflow_run(user_id: str, run_id: str) -> bool:
    async with aiosqlite.connect(config.SQLITE_DB) as db:
        cur = await db.execute(
            "DELETE FROM workflow_runs WHERE id = ? AND user_id = ?",
            (run_id, user_id),
        )
        await db.commit()
        return cur.rowcount > 0


async def delete_workflow_runs(user_id: str, workspace_id: str, workflow_type: str) -> int:
    async with aiosqlite.connect(config.SQLITE_DB) as db:
        cur = await db.execute(
            """DELETE FROM workflow_runs
               WHERE user_id = ? AND workspace_id = ? AND workflow_type = ?""",
            (user_id, workspace_id, workflow_type),
        )
        await db.commit()
        return cur.rowcount


async def upsert_github_connection(
    user_id: str,
    access_token: str,
    token_scope: str,
    github_username: str,
) -> dict:
    now = datetime.now(timezone.utc).isoformat()
    async with aiosqlite.connect(config.SQLITE_DB) as db:
        await db.execute(
            """INSERT INTO github_connections (user_id, access_token, token_scope, github_username, connected_at)
               VALUES (?, ?, ?, ?, ?)
               ON CONFLICT(user_id) DO UPDATE SET
                 access_token=excluded.access_token,
                 token_scope=excluded.token_scope,
                 github_username=excluded.github_username,
                 connected_at=excluded.connected_at""",
            (user_id, access_token, token_scope, github_username, now),
        )
        await db.commit()
    return {"user_id": user_id, "github_username": github_username, "connected_at": now}


async def get_github_connection(user_id: str) -> dict | None:
    async with aiosqlite.connect(config.SQLITE_DB) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT user_id, access_token, token_scope, github_username, connected_at FROM github_connections WHERE user_id = ?",
            (user_id,),
        )
        row = await cur.fetchone()
    return dict(row) if row else None


async def delete_github_connection(user_id: str) -> bool:
    async with aiosqlite.connect(config.SQLITE_DB) as db:
        cur = await db.execute("DELETE FROM github_connections WHERE user_id = ?", (user_id,))
        await db.commit()
        return cur.rowcount > 0


async def update_workspace_github(user_id: str, workspace_id: str, fields: dict) -> dict | None:
    existing = await get_workspace(user_id, workspace_id)
    if not existing:
        return None
    now = datetime.now(timezone.utc).isoformat()
    owner = fields.get("github_repo_owner", existing.get("github_repo_owner"))
    name = fields.get("github_repo_name", existing.get("github_repo_name"))
    url = fields.get("github_repo_url", existing.get("github_repo_url"))
    branch = fields.get("github_default_branch", existing.get("github_default_branch") or "main")
    last_synced = fields.get("github_last_synced_at", existing.get("github_last_synced_at"))
    async with aiosqlite.connect(config.SQLITE_DB) as db:
        await db.execute(
            """UPDATE workspaces SET
                 github_repo_owner = ?, github_repo_name = ?, github_repo_url = ?,
                 github_default_branch = ?, github_last_synced_at = ?, updated_at = ?
               WHERE id = ? AND user_id = ?""",
            (owner, name, url, branch, last_synced, now, workspace_id, user_id),
        )
        await db.commit()
    return await get_workspace(user_id, workspace_id)


def _findings_summary_row(row: dict | None) -> dict | None:
    if not row:
        return None
    points = row.get("points") or "[]"
    if isinstance(points, str):
        try:
            points = json.loads(points)
        except (json.JSONDecodeError, TypeError):
            points = []
    return {
        "summary": row.get("summary") or "",
        "points": points if isinstance(points, list) else [],
        "source_count": int(row.get("source_count") or 0),
        "updated_at": row.get("updated_at"),
    }


async def get_findings_summary(user_id: str, workspace_id: str) -> dict | None:
    async with aiosqlite.connect(config.SQLITE_DB) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            """SELECT workspace_id, summary, points, source_count, updated_at
               FROM findings_summaries_by_workspace
               WHERE user_id = ? AND workspace_id = ?""",
            (user_id, workspace_id),
        )
        row = await cur.fetchone()
    return _findings_summary_row(dict(row) if row else None)


async def save_findings_summary(
    user_id: str,
    workspace_id: str,
    summary: str,
    points: list,
    source_count: int,
) -> dict:
    now = datetime.now(timezone.utc).isoformat()
    payload = json.dumps(points)
    async with aiosqlite.connect(config.SQLITE_DB) as db:
        await db.execute(
            """INSERT INTO findings_summaries_by_workspace
               (workspace_id, user_id, summary, points, source_count, updated_at)
               VALUES (?, ?, ?, ?, ?, ?)
               ON CONFLICT(workspace_id) DO UPDATE SET
                   summary = excluded.summary,
                   points = excluded.points,
                   source_count = excluded.source_count,
                   updated_at = excluded.updated_at""",
            (workspace_id, user_id, summary, payload, source_count, now),
        )
        await db.commit()
    return {
        "summary": summary,
        "points": points,
        "source_count": source_count,
        "updated_at": now,
    }


def _extraction_row(row: dict | None) -> dict | None:
    from core.extraction_row import row_to_extraction

    return row_to_extraction(row)


async def list_extractions(
    user_id: str,
    workspace_id: str,
    *,
    paper_id: int | None = None,
    module: str | None = None,
    status: str | None = None,
) -> list[dict]:
    clauses = ["user_id = ?", "workspace_id = ?"]
    args: list = [user_id, workspace_id]
    if paper_id is not None:
        clauses.append("paper_id = ?")
        args.append(paper_id)
    if module:
        clauses.append("module = ?")
        args.append(module)
    if status:
        clauses.append("status = ?")
        args.append(status)
    sql = f"""SELECT id, paper_id, workspace_id, module, field, value, source_quote,
                     source_page, status, model_version, created_at, updated_at
              FROM extractions WHERE {' AND '.join(clauses)} ORDER BY paper_id, module, field"""
    async with aiosqlite.connect(config.SQLITE_DB) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(sql, args)
        rows = await cur.fetchall()
    out: list[dict] = []
    for row in rows:
        parsed = _extraction_row(dict(row))
        if parsed:
            out.append(parsed)
    return out


async def get_extraction(user_id: str, workspace_id: str, extraction_id: int) -> dict | None:
    async with aiosqlite.connect(config.SQLITE_DB) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            """SELECT id, paper_id, workspace_id, module, field, value, source_quote,
                      source_page, status, model_version, created_at, updated_at
               FROM extractions WHERE user_id = ? AND workspace_id = ? AND id = ?""",
            (user_id, workspace_id, extraction_id),
        )
        row = await cur.fetchone()
    return _extraction_row(dict(row) if row else None)


async def upsert_extraction(row: dict) -> dict:
    now = datetime.now(timezone.utc).isoformat()
    async with aiosqlite.connect(config.SQLITE_DB) as db:
        db.row_factory = aiosqlite.Row
        await db.execute(
            """INSERT INTO extractions
               (paper_id, workspace_id, user_id, module, field, value, source_quote,
                source_page, status, model_version, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(paper_id, module, field) DO UPDATE SET
                   value = excluded.value,
                   source_quote = excluded.source_quote,
                   source_page = excluded.source_page,
                   status = excluded.status,
                   model_version = excluded.model_version,
                   updated_at = excluded.updated_at""",
            (
                row["paper_id"],
                row["workspace_id"],
                row["user_id"],
                row["module"],
                row["field"],
                row.get("value"),
                row.get("source_quote"),
                row.get("source_page"),
                row["status"],
                row.get("model_version"),
                now,
                now,
            ),
        )
        await db.commit()
        cur = await db.execute(
            """SELECT id, paper_id, workspace_id, module, field, value, source_quote,
                      source_page, status, model_version, created_at, updated_at
               FROM extractions
               WHERE paper_id = ? AND module = ? AND field = ?""",
            (row["paper_id"], row["module"], row["field"]),
        )
        saved = await cur.fetchone()
    parsed = _extraction_row(dict(saved) if saved else None)
    if not parsed:
        raise RuntimeError("Failed to upsert extraction")
    return parsed


async def patch_extraction(
    user_id: str,
    workspace_id: str,
    extraction_id: int,
    fields: dict,
) -> dict | None:
    existing = await get_extraction(user_id, workspace_id, extraction_id)
    if not existing:
        return None
    sets: list[str] = []
    args: list = []
    for key in ("value", "source_quote", "source_page", "status"):
        if key in fields:
            sets.append(f"{key} = ?")
            args.append(fields[key])
    if not sets:
        return existing
    sets.append("updated_at = ?")
    args.append(datetime.now(timezone.utc).isoformat())
    args.extend([user_id, workspace_id, extraction_id])
    async with aiosqlite.connect(config.SQLITE_DB) as db:
        await db.execute(
            f"UPDATE extractions SET {', '.join(sets)} WHERE user_id = ? AND workspace_id = ? AND id = ?",
            args,
        )
        await db.commit()
    return await get_extraction(user_id, workspace_id, extraction_id)


async def delete_extractions_for_paper(user_id: str, paper_id: int) -> int:
    async with aiosqlite.connect(config.SQLITE_DB) as db:
        cur = await db.execute(
            "DELETE FROM extractions WHERE user_id = ? AND paper_id = ?",
            (user_id, paper_id),
        )
        await db.commit()
        return cur.rowcount


async def list_calendar_events(user_id: str, workspace_id: str | None = None) -> list[dict]:
    async with aiosqlite.connect(config.SQLITE_DB) as db:
        db.row_factory = aiosqlite.Row
        if workspace_id:
            cur = await db.execute(
                """SELECT * FROM user_calendar_events
                   WHERE user_id = ? AND workspace_id = ? ORDER BY starts_at""",
                (user_id, workspace_id),
            )
        else:
            cur = await db.execute(
                "SELECT * FROM user_calendar_events WHERE user_id = ? ORDER BY starts_at",
                (user_id,),
            )
        rows = await cur.fetchall()
    return [dict(r) for r in rows]


async def create_calendar_event(user_id: str, fields: dict) -> dict:
    now = datetime.now(timezone.utc).isoformat()
    event_id = str(uuid.uuid4())
    async with aiosqlite.connect(config.SQLITE_DB) as db:
        db.row_factory = aiosqlite.Row
        await db.execute(
            """INSERT INTO user_calendar_events
               (id, user_id, workspace_id, title, kind, starts_at, ends_at, notes,
                source_type, source_id, recurrence, recurrence_until, recurrence_exceptions,
                created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                event_id,
                user_id,
                fields.get("workspace_id"),
                fields["title"],
                fields.get("kind") or "other",
                fields["starts_at"],
                fields.get("ends_at"),
                fields.get("notes") or "",
                fields.get("source_type"),
                fields.get("source_id"),
                fields.get("recurrence") or "none",
                fields.get("recurrence_until"),
                json.dumps(fields.get("recurrence_exceptions") or []),
                now,
                now,
            ),
        )
        await db.commit()
        cur = await db.execute(
            "SELECT * FROM user_calendar_events WHERE id = ? AND user_id = ?",
            (event_id, user_id),
        )
        row = await cur.fetchone()
    return dict(row)


async def update_calendar_event(user_id: str, event_id: str, fields: dict) -> dict | None:
    allowed = {
        "title",
        "kind",
        "starts_at",
        "ends_at",
        "notes",
        "workspace_id",
        "source_type",
        "source_id",
        "recurrence",
        "recurrence_until",
        "recurrence_exceptions",
    }
    updates = {k: v for k, v in fields.items() if k in allowed}
    if "recurrence_exceptions" in updates and not isinstance(updates["recurrence_exceptions"], str):
        updates["recurrence_exceptions"] = json.dumps(updates["recurrence_exceptions"] or [])
    if not updates:
        async with aiosqlite.connect(config.SQLITE_DB) as db:
            db.row_factory = aiosqlite.Row
            cur = await db.execute(
                "SELECT * FROM user_calendar_events WHERE id = ? AND user_id = ?",
                (event_id, user_id),
            )
            row = await cur.fetchone()
        return dict(row) if row else None
    updates["updated_at"] = datetime.now(timezone.utc).isoformat()
    cols = ", ".join(f"{k} = ?" for k in updates)
    values = list(updates.values()) + [event_id, user_id]
    async with aiosqlite.connect(config.SQLITE_DB) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            f"UPDATE user_calendar_events SET {cols} WHERE id = ? AND user_id = ?",
            values,
        )
        await db.commit()
        if cur.rowcount == 0:
            return None
        cur = await db.execute(
            "SELECT * FROM user_calendar_events WHERE id = ? AND user_id = ?",
            (event_id, user_id),
        )
        row = await cur.fetchone()
    return dict(row) if row else None


async def delete_calendar_event(user_id: str, event_id: str) -> bool:
    async with aiosqlite.connect(config.SQLITE_DB) as db:
        cur = await db.execute(
            "DELETE FROM user_calendar_events WHERE id = ? AND user_id = ?",
            (event_id, user_id),
        )
        await db.commit()
        return cur.rowcount > 0


async def list_lab_book_entries(user_id: str, workspace_id: str) -> list[dict]:
    async with aiosqlite.connect(config.SQLITE_DB) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            """SELECT * FROM lab_book_entries
               WHERE user_id = ? AND workspace_id = ? ORDER BY created_at DESC""",
            (user_id, workspace_id),
        )
        rows = await cur.fetchall()
    return [dict(r) for r in rows]


async def create_lab_book_entry(user_id: str, workspace_id: str, fields: dict) -> dict:
    now = datetime.now(timezone.utc).isoformat()
    entry_id = str(uuid.uuid4())
    async with aiosqlite.connect(config.SQLITE_DB) as db:
        db.row_factory = aiosqlite.Row
        await db.execute(
            """INSERT INTO lab_book_entries
               (id, workspace_id, user_id, category, body, image_storage_key, image_filename, image_content_type, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                entry_id,
                workspace_id,
                user_id,
                fields.get("category") or "progress",
                fields.get("body") or "",
                fields.get("image_storage_key"),
                fields.get("image_filename"),
                fields.get("image_content_type"),
                now,
                now,
            ),
        )
        await db.commit()
        cur = await db.execute(
            "SELECT * FROM lab_book_entries WHERE id = ? AND user_id = ? AND workspace_id = ?",
            (entry_id, user_id, workspace_id),
        )
        row = await cur.fetchone()
    return dict(row)


async def update_lab_book_entry(
    user_id: str, workspace_id: str, entry_id: str, fields: dict
) -> dict | None:
    allowed = {"category", "body", "image_storage_key", "image_filename", "image_content_type"}
    updates = {k: v for k, v in fields.items() if k in allowed}
    if not updates:
        async with aiosqlite.connect(config.SQLITE_DB) as db:
            db.row_factory = aiosqlite.Row
            cur = await db.execute(
                """SELECT * FROM lab_book_entries
                   WHERE id = ? AND user_id = ? AND workspace_id = ?""",
                (entry_id, user_id, workspace_id),
            )
            row = await cur.fetchone()
        return dict(row) if row else None
    updates["updated_at"] = datetime.now(timezone.utc).isoformat()
    cols = ", ".join(f"{k} = ?" for k in updates)
    values = list(updates.values()) + [entry_id, user_id, workspace_id]
    async with aiosqlite.connect(config.SQLITE_DB) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            f"""UPDATE lab_book_entries SET {cols}
                WHERE id = ? AND user_id = ? AND workspace_id = ?""",
            values,
        )
        await db.commit()
        if cur.rowcount == 0:
            return None
        cur = await db.execute(
            """SELECT * FROM lab_book_entries
               WHERE id = ? AND user_id = ? AND workspace_id = ?""",
            (entry_id, user_id, workspace_id),
        )
        row = await cur.fetchone()
    return dict(row) if row else None


async def record_export_audit(
    user_id: str, workspace_id: str | None, kind: str, nbytes: int
) -> None:
    async with aiosqlite.connect(config.SQLITE_DB) as db:
        await db.execute(
            """INSERT INTO export_audit (id, user_id, workspace_id, kind, bytes, created_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (
                str(uuid.uuid4()),
                user_id,
                workspace_id,
                kind,
                nbytes,
                datetime.now(timezone.utc).isoformat(),
            ),
        )
        await db.commit()


async def _migrate_schema_align_038(db: aiosqlite.Connection) -> None:
    await db.execute("DROP TABLE IF EXISTS findings_summaries")
    try:
        await db.execute("ALTER TABLE workspaces DROP COLUMN study_design")
    except Exception:
        pass


async def _migrate_ai_event_log(db: aiosqlite.Connection) -> None:
    await db.execute(
        """CREATE TABLE IF NOT EXISTS ai_event_log (
            id TEXT PRIMARY KEY,
            created_at TEXT NOT NULL,
            user_id TEXT NOT NULL,
            workspace_id TEXT,
            kind TEXT NOT NULL,
            action TEXT NOT NULL,
            data_class TEXT,
            privacy_mode TEXT,
            model TEXT,
            char_count INTEGER NOT NULL DEFAULT 0,
            saved INTEGER NOT NULL DEFAULT 0,
            saved_to TEXT
        )"""
    )


async def record_ai_event(
    *,
    user_id: str,
    workspace_id: str | None,
    kind: str,
    action: str,
    data_class: str | None,
    privacy_mode: str | None,
    model: str | None,
    char_count: int,
    saved: bool,
    saved_to: str | None,
) -> None:
    async with aiosqlite.connect(config.SQLITE_DB) as db:
        await _migrate_ai_event_log(db)
        await db.execute(
            """INSERT INTO ai_event_log (
                id, created_at, user_id, workspace_id, kind, action, data_class, privacy_mode,
                model, char_count, saved, saved_to
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                str(uuid.uuid4()),
                datetime.now(timezone.utc).isoformat(),
                user_id,
                workspace_id,
                kind,
                action,
                data_class,
                privacy_mode,
                model,
                char_count,
                1 if saved else 0,
                saved_to,
            ),
        )
        await db.commit()


async def list_ai_events(user_id: str, *, limit: int = 100) -> list[dict]:
    async with aiosqlite.connect(config.SQLITE_DB) as db:
        await _migrate_ai_event_log(db)
        cur = await db.execute(
            """SELECT * FROM ai_event_log WHERE user_id = ?
               ORDER BY created_at DESC LIMIT ?""",
            (user_id, limit),
        )
        rows = await cur.fetchall()
    return [dict(r) for r in rows]


async def delete_lab_book_entry(user_id: str, workspace_id: str, entry_id: str) -> bool:
    async with aiosqlite.connect(config.SQLITE_DB) as db:
        cur = await db.execute(
            """DELETE FROM lab_book_entries
               WHERE id = ? AND user_id = ? AND workspace_id = ?""",
            (entry_id, user_id, workspace_id),
        )
        await db.commit()
        return cur.rowcount > 0


async def insert_notice(user_id: str, workspace_id: str | None, paper_id: int | None, kind: str) -> None:
    async with aiosqlite.connect(config.SQLITE_DB) as db:
        await db.execute(
            """INSERT INTO project_notices (id, user_id, workspace_id, paper_id, kind, created_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (str(uuid.uuid4()), user_id, workspace_id, paper_id, kind, datetime.now(timezone.utc).isoformat()),
        )
        await db.commit()


async def list_notices(user_id: str, workspace_id: str) -> list[dict]:
    async with aiosqlite.connect(config.SQLITE_DB) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            """SELECT * FROM project_notices WHERE user_id = ? AND workspace_id = ?
               ORDER BY created_at DESC""",
            (user_id, workspace_id),
        )
        rows = await cur.fetchall()
    return [dict(r) for r in rows]


async def insert_agent_proposal(user_id: str, workspace_id: str, kind: str, payload: dict) -> dict:
    pid = str(uuid.uuid4())
    now = datetime.now(timezone.utc).isoformat()
    async with aiosqlite.connect(config.SQLITE_DB) as db:
        await db.execute(
            """INSERT INTO agent_proposals (id, user_id, workspace_id, kind, payload, status, created_at)
               VALUES (?, ?, ?, ?, ?, 'pending', ?)""",
            (pid, user_id, workspace_id, kind, json.dumps(payload), now),
        )
        await db.commit()
    return {"id": pid, "kind": kind, "payload": payload, "status": "pending", "workspace_id": workspace_id}


async def list_agent_proposals(user_id: str, workspace_id: str) -> list[dict]:
    async with aiosqlite.connect(config.SQLITE_DB) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            """SELECT * FROM agent_proposals WHERE user_id = ? AND workspace_id = ? ORDER BY created_at DESC""",
            (user_id, workspace_id),
        )
        rows = await cur.fetchall()
    out = []
    for r in rows:
        d = dict(r)
        try:
            d["payload"] = json.loads(d.get("payload") or "{}")
        except json.JSONDecodeError:
            d["payload"] = {}
        out.append(d)
    return out


async def update_agent_proposal(user_id: str, proposal_id: str, status: str) -> dict | None:
    async with aiosqlite.connect(config.SQLITE_DB) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT * FROM agent_proposals WHERE id = ? AND user_id = ?",
            (proposal_id, user_id),
        )
        row = await cur.fetchone()
        if not row:
            return None
        await db.execute(
            "UPDATE agent_proposals SET status = ? WHERE id = ? AND user_id = ?",
            (status, proposal_id, user_id),
        )
        await db.commit()
    d = dict(row)
    try:
        d["payload"] = json.loads(d.get("payload") or "{}")
    except json.JSONDecodeError:
        d["payload"] = {}
    d["status"] = status
    return d


def _llm_settings_public_row(d: dict | None) -> dict | None:
    if not d:
        return None
    return {
        "user_id": d.get("user_id"),
        "provider": d.get("provider") or "gemini",
        "api_key_ciphertext": d.get("api_key_ciphertext"),
        "key_last4": d.get("key_last4"),
        "daily_token_cap": d.get("daily_token_cap"),
    }


async def get_llm_settings(user_id: str) -> dict | None:
    async with aiosqlite.connect(config.SQLITE_DB) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT * FROM user_llm_settings WHERE user_id = ?", (user_id,))
        row = await cur.fetchone()
    return _llm_settings_public_row(dict(row)) if row else None


async def upsert_llm_settings(user_id: str, fields: dict) -> dict:
    existing = await get_llm_settings(user_id)
    provider = fields.get("provider") or (existing or {}).get("provider") or "gemini"
    ciphertext = fields.get("api_key_ciphertext")
    last4 = fields.get("key_last4")
    if "api_key_ciphertext" not in fields and existing:
        ciphertext = existing.get("api_key_ciphertext")
        last4 = existing.get("key_last4")
    cap = fields["daily_token_cap"] if "daily_token_cap" in fields else (existing or {}).get("daily_token_cap")
    now = datetime.now(timezone.utc).isoformat()
    async with aiosqlite.connect(config.SQLITE_DB) as db:
        await db.execute(
            """INSERT INTO user_llm_settings (user_id, provider, api_key_ciphertext, key_last4, daily_token_cap, updated_at)
               VALUES (?, ?, ?, ?, ?, ?)
               ON CONFLICT(user_id) DO UPDATE SET
                 provider = excluded.provider,
                 api_key_ciphertext = excluded.api_key_ciphertext,
                 key_last4 = excluded.key_last4,
                 daily_token_cap = excluded.daily_token_cap,
                 updated_at = excluded.updated_at""",
            (user_id, provider, ciphertext, last4, cap, now),
        )
        await db.commit()
    row = await get_llm_settings(user_id)
    return row or {"user_id": user_id, "provider": provider, "api_key_ciphertext": ciphertext, "key_last4": last4, "daily_token_cap": cap}


async def get_ai_consent(user_id: str) -> dict | None:
    async with aiosqlite.connect(config.SQLITE_DB) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT * FROM ai_consent WHERE user_id = ?", (user_id,))
        row = await cur.fetchone()
    if not row:
        return None
    d = dict(row)
    d["training_opt_out_acknowledged"] = bool(d.get("training_opt_out_acknowledged"))
    return d


async def upsert_ai_consent(user_id: str, acknowledged: bool) -> dict:
    now = datetime.now(timezone.utc).isoformat()
    async with aiosqlite.connect(config.SQLITE_DB) as db:
        await db.execute(
            """INSERT INTO ai_consent (user_id, accepted_at, training_opt_out_acknowledged)
               VALUES (?, ?, ?)
               ON CONFLICT(user_id) DO UPDATE SET training_opt_out_acknowledged = excluded.training_opt_out_acknowledged""",
            (user_id, now, 1 if acknowledged else 0),
        )
        await db.commit()
    return (await get_ai_consent(user_id)) or {
        "user_id": user_id,
        "training_opt_out_acknowledged": acknowledged,
    }


def _compute_profile_dict(row: dict) -> dict:
    d = dict(row)
    raw = d.get("profile_json") or "{}"
    if isinstance(raw, str):
        try:
            d["profile"] = json.loads(raw)
        except json.JSONDecodeError:
            d["profile"] = {}
    else:
        d["profile"] = raw if isinstance(raw, dict) else {}
    d.pop("profile_json", None)
    return d


async def get_compute_profile(user_id: str, workspace_id: str | None) -> dict | None:
    async with aiosqlite.connect(config.SQLITE_DB) as db:
        db.row_factory = aiosqlite.Row
        if workspace_id:
            cur = await db.execute(
                "SELECT * FROM compute_profiles WHERE user_id = ? AND workspace_id = ?",
                (user_id, workspace_id),
            )
            row = await cur.fetchone()
            if row:
                return _compute_profile_dict(dict(row))
        cur = await db.execute(
            "SELECT * FROM compute_profiles WHERE user_id = ? AND (workspace_id IS NULL OR workspace_id = '')",
            (user_id,),
        )
        row = await cur.fetchone()
    return _compute_profile_dict(dict(row)) if row else None


async def upsert_compute_profile(
    user_id: str, workspace_id: str | None, label: str, profile: dict
) -> dict:
    now = datetime.now(timezone.utc).isoformat()
    payload = json.dumps(profile)
    async with aiosqlite.connect(config.SQLITE_DB) as db:
        db.row_factory = aiosqlite.Row
        if workspace_id:
            cur = await db.execute(
                "SELECT id FROM compute_profiles WHERE user_id = ? AND workspace_id = ?",
                (user_id, workspace_id),
            )
        else:
            cur = await db.execute(
                "SELECT id FROM compute_profiles WHERE user_id = ? AND (workspace_id IS NULL OR workspace_id = '')",
                (user_id,),
            )
        existing = await cur.fetchone()
        if existing:
            await db.execute(
                "UPDATE compute_profiles SET label = ?, profile_json = ?, updated_at = ? WHERE id = ?",
                (label, payload, now, existing["id"]),
            )
            pid = existing["id"]
        else:
            pid = str(uuid.uuid4())
            await db.execute(
                """INSERT INTO compute_profiles (id, user_id, workspace_id, label, profile_json, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (pid, user_id, workspace_id, label, payload, now),
            )
        await db.commit()
    row = await get_compute_profile(user_id, workspace_id)
    return row or {
        "id": pid,
        "user_id": user_id,
        "workspace_id": workspace_id,
        "label": label,
        "profile": profile,
        "updated_at": now,
    }


def _json_field(raw: Any, default: Any):
    if raw is None or raw == "":
        return default
    if isinstance(raw, (dict, list)):
        return raw
    try:
        return json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return default


async def list_tool_mentions(user_id: str, workspace_id: str) -> list[dict]:
    async with aiosqlite.connect(config.SQLITE_DB) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT * FROM tool_mentions WHERE user_id = ? AND workspace_id = ? ORDER BY created_at DESC",
            (user_id, workspace_id),
        )
        rows = await cur.fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["confirmed"] = bool(d.get("confirmed"))
        out.append(d)
    return out


async def upsert_tool_mention(
    user_id: str,
    workspace_id: str,
    paper_id: int,
    tool_id: str,
    *,
    version: str | None = None,
    quote: str | None = None,
    page: int | None = None,
    confirmed: bool = False,
) -> dict:
    now = datetime.now(timezone.utc).isoformat()
    async with aiosqlite.connect(config.SQLITE_DB) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT id FROM tool_mentions WHERE workspace_id = ? AND paper_id = ? AND tool_id = ?",
            (workspace_id, paper_id, tool_id),
        )
        existing = await cur.fetchone()
        if existing:
            await db.execute(
                """UPDATE tool_mentions SET version = ?, quote = ?, page = ?, confirmed = ?
                   WHERE id = ?""",
                (version, quote, page, 1 if confirmed else 0, existing["id"]),
            )
            pid = existing["id"]
        else:
            pid = str(uuid.uuid4())
            await db.execute(
                """INSERT INTO tool_mentions
                   (id, workspace_id, user_id, paper_id, tool_id, version, quote, page, confirmed, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (pid, workspace_id, user_id, paper_id, tool_id, version, quote, page, 1 if confirmed else 0, now),
            )
        await db.commit()
    return {"id": pid, "workspace_id": workspace_id, "paper_id": paper_id, "tool_id": tool_id, "confirmed": confirmed}


async def get_analysis_route(user_id: str, workspace_id: str) -> dict | None:
    async with aiosqlite.connect(config.SQLITE_DB) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT * FROM analysis_routes WHERE user_id = ? AND workspace_id = ? ORDER BY updated_at DESC LIMIT 1",
            (user_id, workspace_id),
        )
        row = await cur.fetchone()
        if not row:
            return None
        route = dict(row)
        cur = await db.execute(
            "SELECT * FROM analysis_route_steps WHERE route_id = ? ORDER BY id",
            (route["id"],),
        )
        steps = []
        for s in await cur.fetchall():
            d = dict(s)
            d["objective_ids"] = _json_field(d.get("objective_ids"), [])
            d["alternative_tool_ids"] = _json_field(d.get("alternative_tool_ids"), [])
            d["feasibility_json"] = _json_field(d.get("feasibility_json"), {})
            steps.append(d)
    route["steps"] = steps
    return route


async def replace_analysis_route(user_id: str, workspace_id: str, route: dict, steps: list[dict]) -> dict:
    now = datetime.now(timezone.utc).isoformat()
    rid = str(uuid.uuid4())
    async with aiosqlite.connect(config.SQLITE_DB) as db:
        await db.execute("DELETE FROM analysis_routes WHERE user_id = ? AND workspace_id = ?", (user_id, workspace_id))
        await db.execute(
            """INSERT INTO analysis_routes
               (id, workspace_id, user_id, status, plan_reviewed_at, plan_fingerprint, function_id, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                rid,
                workspace_id,
                user_id,
                route.get("status") or "draft",
                route.get("plan_reviewed_at"),
                route.get("plan_fingerprint") or "",
                route.get("function_id") or "dataset-description",
                now,
            ),
        )
        for step in steps:
            await db.execute(
                """INSERT INTO analysis_route_steps (
                    id, route_id, workspace_id, user_id, plan_step_id, objective_ids, function_step_id,
                    run_path, chosen_tool_id, alternative_tool_ids, evidence_peer_count, evidence_preprint_count,
                    evidence_year_min, evidence_year_max, evidence_full_text_count, feasibility_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    str(uuid.uuid4()),
                    rid,
                    workspace_id,
                    user_id,
                    step.get("plan_step_id"),
                    json.dumps(step.get("objective_ids") or []),
                    step.get("function_step_id"),
                    step.get("run_path"),
                    step.get("chosen_tool_id"),
                    json.dumps(step.get("alternative_tool_ids") or []),
                    int(step.get("evidence_peer_count") or 0),
                    int(step.get("evidence_preprint_count") or 0),
                    step.get("evidence_year_min"),
                    step.get("evidence_year_max"),
                    int(step.get("evidence_full_text_count") or 0),
                    json.dumps(step.get("feasibility_json") or {}),
                ),
            )
        await db.commit()
    return (await get_analysis_route(user_id, workspace_id)) or {}


async def mark_analysis_routes_stale(user_id: str, workspace_id: str) -> None:
    now = datetime.now(timezone.utc).isoformat()
    async with aiosqlite.connect(config.SQLITE_DB) as db:
        await db.execute(
            "UPDATE analysis_routes SET status = 'stale', updated_at = ? WHERE user_id = ? AND workspace_id = ? AND status != 'stale'",
            (now, user_id, workspace_id),
        )
        await db.commit()


async def list_analysis_runs(user_id: str, workspace_id: str) -> list[dict]:
    async with aiosqlite.connect(config.SQLITE_DB) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT * FROM analysis_runs WHERE user_id = ? AND workspace_id = ? ORDER BY created_at DESC",
            (user_id, workspace_id),
        )
        rows = await cur.fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["parameters_json"] = _json_field(d.get("parameters_json"), {})
        out.append(d)
    return out


async def insert_analysis_run(user_id: str, workspace_id: str, fields: dict) -> dict:
    now = datetime.now(timezone.utc).isoformat()
    rid = str(uuid.uuid4())
    params = fields.get("parameters_json") or fields.get("parameters") or {}
    async with aiosqlite.connect(config.SQLITE_DB) as db:
        await db.execute(
            """INSERT INTO analysis_runs (
                id, workspace_id, user_id, function_id, route_step_id, tool_name, tool_version,
                database_release, container_image, seed, parameters_json, run_location, run_by, run_at, notes, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                rid,
                workspace_id,
                user_id,
                fields.get("function_id") or "",
                fields.get("route_step_id"),
                fields.get("tool_name") or "",
                fields.get("tool_version") or "",
                fields.get("database_release") or "",
                fields.get("container_image") or "",
                str(fields.get("seed") or ""),
                json.dumps(params if isinstance(params, dict) else {}),
                fields.get("run_location") or "",
                fields.get("run_by") or "",
                fields.get("run_at") or now,
                fields.get("notes") or "",
                now,
            ),
        )
        await db.commit()
    rows = await list_analysis_runs(user_id, workspace_id)
    return next((r for r in rows if r["id"] == rid), {"id": rid})
