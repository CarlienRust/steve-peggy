"""Postgres catalog backend (Supabase when DATABASE_URL is set)."""

from __future__ import annotations

import json
import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

import asyncpg

logger = logging.getLogger(__name__)

import config


def _as_datetime(value: Any) -> datetime | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)

_pool: asyncpg.Pool | None = None


async def init_catalog(db_path: str | None = None) -> None:
    global _pool
    if not config.DATABASE_URL:
        return
    if _pool is None:
        _pool = await asyncpg.create_pool(
            config.DATABASE_URL,
            min_size=1,
            max_size=5,
            timeout=10,
            command_timeout=30,
            # Supabase pooler (PgBouncer transaction mode) rejects asyncpg prepared statements.
            statement_cache_size=0,
        )
        try:
            await _migrate_papers_storage()
        except Exception:
            logger.exception("Could not add papers storage columns (run 023_papers_storage.sql)")


async def _migrate_papers_storage() -> None:
    if _pool is None:
        return
    async with _pool.acquire() as conn:
        await conn.execute("ALTER TABLE papers ADD COLUMN IF NOT EXISTS storage_key TEXT")
        await conn.execute("ALTER TABLE papers ADD COLUMN IF NOT EXISTS original_filename TEXT")
        await conn.execute("ALTER TABLE papers ADD COLUMN IF NOT EXISTS content_type TEXT")


async def _pool_conn():
    if _pool is None:
        await init_catalog()
    if _pool is None:
        raise RuntimeError("Postgres pool not initialized")
    return _pool


def _norm_title(title: str) -> str:
    return " ".join((title or "").lower().split())


def _row_to_dict(row: asyncpg.Record) -> dict:
    d = dict(row)
    out: dict[str, Any] = {}
    for key, value in d.items():
        if isinstance(value, uuid.UUID):
            out[key] = str(value)
        elif isinstance(value, datetime):
            out[key] = value.isoformat()
        else:
            out[key] = value
    return out


async def _attach_paper_workspace(user_id: str, paper_id: int, workspace_id: str) -> None:
    """Link legacy papers (workspace_id NULL) to the active workspace on re-ingest."""
    pool = await _pool_conn()
    async with pool.acquire() as conn:
        await conn.execute(
            """UPDATE papers SET workspace_id = $1::uuid
               WHERE id = $2 AND user_id = $3::uuid AND workspace_id IS NULL""",
            workspace_id,
            paper_id,
            user_id,
        )


async def find_existing_paper(
    *,
    user_id: str,
    pmid: str = "",
    doi: str = "",
    title: str = "",
    source_type: str = "literature",
    workspace_id: str | None = None,
) -> dict | None:
    pool = await _pool_conn()
    pmid = (pmid or "").strip()
    doi = (doi or "").strip()
    norm = _norm_title(title)
    if workspace_id:
        ws_sql = " AND workspace_id = $4::uuid"
        ws_val = workspace_id
    else:
        ws_sql = " AND workspace_id IS NULL"
        ws_val = None
    async with pool.acquire() as conn:
        if pmid:
            args = [user_id, source_type, pmid]
            sql = "SELECT * FROM papers WHERE user_id = $1::uuid AND source_type = $2 AND pmid = $3" + (
                " AND workspace_id = $4::uuid" if workspace_id else " AND workspace_id IS NULL"
            ) + " LIMIT 1"
            if workspace_id:
                args.append(ws_val)
            row = await conn.fetchrow(sql, *args)
            if row:
                return _row_to_dict(row)
        if doi:
            args = [user_id, source_type, doi]
            sql = "SELECT * FROM papers WHERE user_id = $1::uuid AND source_type = $2 AND doi = $3" + (
                " AND workspace_id = $4::uuid" if workspace_id else " AND workspace_id IS NULL"
            ) + " LIMIT 1"
            if workspace_id:
                args.append(ws_val)
            row = await conn.fetchrow(sql, *args)
            if row:
                return _row_to_dict(row)
        if norm:
            args = [user_id, source_type, norm]
            sql = """SELECT * FROM papers WHERE user_id = $1::uuid AND source_type = $2
                   AND lower(trim(title)) = $3""" + (
                " AND workspace_id = $4::uuid" if workspace_id else " AND workspace_id IS NULL"
            ) + " LIMIT 1"
            if workspace_id:
                args.append(ws_val)
            row = await conn.fetchrow(sql, *args)
            if row:
                return _row_to_dict(row)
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
    pool = await _pool_conn()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """INSERT INTO papers (user_id, pmid, doi, title, authors, year, journal, source_type, workspace_id)
               VALUES ($1::uuid, $2, $3, $4, $5, $6, $7, $8, $9::uuid) RETURNING id""",
            user_id,
            pmid,
            doi,
            title,
            authors,
            year,
            journal,
            source_type,
            workspace_id,
        )
        return int(row["id"])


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
    try:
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
    except asyncpg.UniqueViolationError:
        existing = await find_existing_paper(
            user_id=user_id,
            pmid=pmid,
            doi=doi,
            title=title,
            source_type=source_type,
            workspace_id=workspace_id,
        )
        if not existing:
            raise
        if workspace_id and not existing.get("workspace_id"):
            await _attach_paper_workspace(user_id, int(existing["id"]), workspace_id)
            existing = await get_paper(user_id, int(existing["id"])) or existing
        return {"status": "duplicate", "paper_id": existing["id"], "paper": existing}
    return {"status": "created", "paper_id": paper_id, "paper": await get_paper(user_id, paper_id)}


async def get_paper(user_id: str, paper_id: int) -> dict | None:
    pool = await _pool_conn()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT * FROM papers WHERE id = $1 AND user_id = $2::uuid",
            paper_id,
            user_id,
        )
        return _row_to_dict(row) if row else None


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
    set_parts = []
    values: list[Any] = []
    for i, (key, val) in enumerate(updates.items(), start=1):
        set_parts.append(f"{key} = ${i}")
        values.append(val)
    n = len(updates)
    values.extend([paper_id, user_id])
    sql = f"UPDATE papers SET {', '.join(set_parts)} WHERE id = ${n + 1} AND user_id = ${n + 2}::uuid"
    pool = await _pool_conn()
    async with pool.acquire() as conn:
        try:
            await conn.execute(sql, *values)
        except asyncpg.UndefinedColumnError:
            await conn.execute("ALTER TABLE papers ADD COLUMN IF NOT EXISTS storage_key TEXT")
            await conn.execute("ALTER TABLE papers ADD COLUMN IF NOT EXISTS original_filename TEXT")
            await conn.execute("ALTER TABLE papers ADD COLUMN IF NOT EXISTS content_type TEXT")
            await conn.execute(sql, *values)
    return await get_paper(user_id, paper_id)


async def delete_paper(user_id: str, paper_id: int) -> bool:
    pool = await _pool_conn()
    async with pool.acquire() as conn:
        result = await conn.execute(
            "DELETE FROM papers WHERE id = $1 AND user_id = $2::uuid",
            paper_id,
            user_id,
        )
        return result.endswith("1")


async def list_papers(
    user_id: str,
    source_type: str | None = None,
    workspace_id: str | None = None,
) -> list[dict]:
    pool = await _pool_conn()
    async with pool.acquire() as conn:
        if source_type:
            if workspace_id:
                rows = await conn.fetch(
                    """SELECT * FROM papers WHERE user_id = $1::uuid AND source_type = $2
                       AND workspace_id = $3::uuid ORDER BY ingested_at DESC""",
                    user_id,
                    source_type,
                    workspace_id,
                )
            else:
                rows = await conn.fetch(
                    "SELECT * FROM papers WHERE user_id = $1::uuid AND source_type = $2 ORDER BY ingested_at DESC",
                    user_id,
                    source_type,
                )
        elif workspace_id:
            rows = await conn.fetch(
                """SELECT * FROM papers WHERE user_id = $1::uuid AND workspace_id = $2::uuid
                   ORDER BY ingested_at DESC""",
                user_id,
                workspace_id,
            )
        else:
            rows = await conn.fetch(
                "SELECT * FROM papers WHERE user_id = $1::uuid ORDER BY ingested_at DESC",
                user_id,
            )
        return [_row_to_dict(r) for r in rows]


async def list_workspace_papers_summary(user_id: str, workspace_id: str) -> list[dict]:
    """Paper rows + computed status based on extraction review completeness."""
    pool = await _pool_conn()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT
              p.*,
              COUNT(e.id) AS extraction_count,
              SUM(CASE WHEN e.status = 'auto' THEN 1 ELSE 0 END) AS auto_extraction_count
            FROM papers p
            LEFT JOIN extractions e
              ON e.paper_id = p.id AND e.workspace_id = p.workspace_id AND e.user_id = p.user_id
            WHERE p.user_id = $1::uuid AND p.workspace_id = $2::uuid
            GROUP BY p.id
            ORDER BY p.ingested_at DESC
            """,
            user_id,
            workspace_id,
        )
    out: list[dict] = []
    for r in rows:
        d = _row_to_dict(r)
        extraction_count = int(r.get("extraction_count") or 0)
        auto_count = int(r.get("auto_extraction_count") or 0)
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
    m2 = f2 = None
    if dimension2:
        (m2, f2) = dimension2
    pool = await _pool_conn()
    async with pool.acquire() as conn:
        if not dimension2:
            rows = await conn.fetch(
                """
                SELECT
                  COALESCE(NULLIF(trim(e1.value), ''), '(missing)') AS v1,
                  COUNT(DISTINCT p.id) AS paper_count
                FROM papers p
                LEFT JOIN extractions e1
                  ON e1.paper_id = p.id AND e1.workspace_id = p.workspace_id AND e1.user_id = p.user_id
                 AND e1.module = $3 AND e1.field = $4
                WHERE p.user_id = $1::uuid AND p.workspace_id = $2::uuid
                GROUP BY v1
                ORDER BY paper_count DESC, v1 ASC
                """,
                user_id,
                workspace_id,
                m1,
                f1,
            )
            cells = [{"value": r["v1"], "paper_count": int(r["paper_count"])} for r in rows]
            return {"dimension": {"module": m1, "field": f1}, "dimension2": None, "cells": cells}

        rows = await conn.fetch(
            """
            SELECT
              COALESCE(NULLIF(trim(e1.value), ''), '(missing)') AS v1,
              COALESCE(NULLIF(trim(e2.value), ''), '(missing)') AS v2,
              COUNT(DISTINCT p.id) AS paper_count
            FROM papers p
            LEFT JOIN extractions e1
              ON e1.paper_id = p.id AND e1.workspace_id = p.workspace_id AND e1.user_id = p.user_id
             AND e1.module = $3 AND e1.field = $4
            LEFT JOIN extractions e2
              ON e2.paper_id = p.id AND e2.workspace_id = p.workspace_id AND e2.user_id = p.user_id
             AND e2.module = $5 AND e2.field = $6
            WHERE p.user_id = $1::uuid AND p.workspace_id = $2::uuid
            GROUP BY v1, v2
            ORDER BY paper_count DESC, v1 ASC, v2 ASC
            """,
            user_id,
            workspace_id,
            m1,
            f1,
            m2,
            f2,
        )
        cells = [
            {"value": r["v1"], "value2": r["v2"], "paper_count": int(r["paper_count"])} for r in rows
        ]
        return {
            "dimension": {"module": m1, "field": f1},
            "dimension2": {"module": m2, "field": f2},
            "cells": cells,
        }


async def count_papers(user_id: str) -> int:
    pool = await _pool_conn()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT COUNT(*) AS n FROM papers WHERE user_id = $1::uuid",
            user_id,
        )
        return int(row["n"]) if row else 0


async def create_job(user_id: str, payload: dict) -> str:
    job_id = str(uuid.uuid4())
    pool = await _pool_conn()
    async with pool.acquire() as conn:
        await conn.execute(
            """INSERT INTO ingest_jobs (job_id, user_id, status, payload)
               VALUES ($1, $2::uuid, $3, $4::jsonb)""",
            job_id,
            user_id,
            "queued",
            json.dumps(payload),
        )
    return job_id


async def update_job(job_id: str, status: str, result: dict | None = None, error: str | None = None) -> None:
    pool = await _pool_conn()
    async with pool.acquire() as conn:
        await conn.execute(
            """UPDATE ingest_jobs SET status = $1, result = $2::jsonb, error = $3, updated_at = NOW()
               WHERE job_id = $4""",
            status,
            json.dumps(result) if result else None,
            error,
            job_id,
        )


async def get_job(user_id: str, job_id: str) -> dict | None:
    pool = await _pool_conn()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT * FROM ingest_jobs WHERE job_id = $1 AND user_id = $2::uuid",
            job_id,
            user_id,
        )
        if not row:
            return None
        d = _row_to_dict(row)
        if isinstance(d.get("payload"), str):
            d["payload"] = json.loads(d["payload"])
        if isinstance(d.get("result"), str):
            d["result"] = json.loads(d["result"])
        return d


async def enqueue_feedback(user_id: str, query: str, response: str, correction: str) -> None:
    pool = await _pool_conn()
    async with pool.acquire() as conn:
        await conn.execute(
            """INSERT INTO feedback_queue (user_id, query, response, correction)
               VALUES ($1::uuid, $2, $3, $4)""",
            user_id,
            query,
            response,
            correction,
        )


async def ensure_agent_session(user_id: str, session_id: str, workspace_id: str | None = None) -> None:
    pool = await _pool_conn()
    exp = datetime.now(timezone.utc) + timedelta(days=config.AGENT_SESSION_DAYS)
    async with pool.acquire() as conn:
        await conn.execute(
            """INSERT INTO agent_sessions (session_id, user_id, workspace_id, expires_at)
               VALUES ($1, $2::uuid, $3::uuid, $4)
               ON CONFLICT (session_id) DO UPDATE SET
                 workspace_id = COALESCE(agent_sessions.workspace_id, EXCLUDED.workspace_id),
                 expires_at = COALESCE(agent_sessions.expires_at, EXCLUDED.expires_at)""",
            session_id,
            user_id,
            workspace_id,
            exp,
        )


async def load_agent_messages(user_id: str, session_id: str) -> list[dict]:
    pool = await _pool_conn()
    async with pool.acquire() as conn:
        exp = await conn.fetchval(
            "SELECT expires_at FROM agent_sessions WHERE session_id = $1 AND user_id = $2::uuid",
            session_id,
            user_id,
        )
        if exp is not None and exp < datetime.now(timezone.utc):
            return []
        rows = await conn.fetch(
            """SELECT m.role, m.content FROM agent_messages m
               JOIN agent_sessions s ON s.session_id = m.session_id
               WHERE m.session_id = $1 AND s.user_id = $2::uuid
               ORDER BY m.id ASC""",
            session_id,
            user_id,
        )
    messages = []
    for row in rows:
        content = row["content"]
        try:
            content = json.loads(content)
        except (json.JSONDecodeError, TypeError):
            pass
        messages.append({"role": row["role"], "content": content})
    return messages


async def append_agent_message(user_id: str, session_id: str, role: str, content: str | dict) -> None:
    await ensure_agent_session(user_id, session_id)
    payload = content if isinstance(content, str) else json.dumps(content, default=str)
    pool = await _pool_conn()
    async with pool.acquire() as conn:
        await conn.execute(
            "INSERT INTO agent_messages (session_id, role, content) VALUES ($1, $2, $3)",
            session_id,
            role,
            payload,
        )
        await conn.execute(
            "UPDATE agent_sessions SET updated_at = NOW() WHERE session_id = $1 AND user_id = $2::uuid",
            session_id,
            user_id,
        )


async def get_profile(user_id: str) -> dict | None:
    pool = await _pool_conn()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT * FROM researcher_profiles WHERE user_id = $1::uuid",
            user_id,
        )
    return _row_to_dict(row) if row else None


async def upsert_profile(user_id: str, fields: dict) -> dict:
    pool = await _pool_conn()
    async with pool.acquire() as conn:
        existing = await conn.fetchrow(
            "SELECT researcher_id FROM researcher_profiles WHERE user_id = $1::uuid",
            user_id,
        )
        researcher_id = existing["researcher_id"] if existing else fields["researcher_id"]
        row = await conn.fetchrow(
            """INSERT INTO researcher_profiles
               (user_id, researcher_id, title, name, surname, email, research_focus, research_type, display_name, orcid)
               VALUES ($1::uuid, $2, $3, $4, $5, $6, $7, $8, $9, $10)
               ON CONFLICT (user_id) DO UPDATE SET
                 title = EXCLUDED.title,
                 name = EXCLUDED.name,
                 surname = EXCLUDED.surname,
                 email = EXCLUDED.email,
                 research_focus = EXCLUDED.research_focus,
                 research_type = EXCLUDED.research_type,
                 display_name = EXCLUDED.display_name,
                 orcid = EXCLUDED.orcid,
                 updated_at = NOW()
               RETURNING *""",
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
        )
    return _row_to_dict(row)


def _workspace_row(row: asyncpg.Record) -> dict:
    from core.objectives import normalize_objectives

    d = _row_to_dict(row)
    obj = d.get("objectives")
    if isinstance(obj, str):
        try:
            obj = json.loads(obj)
        except json.JSONDecodeError:
            obj = []
    elif obj is None:
        obj = []
    d["objectives"] = normalize_objectives(obj)
    for key, default in (
        ("resources", {}),
        ("settings", {}),
        ("enabled_modules", []),
    ):
        val = d.get(key)
        if isinstance(val, str):
            try:
                d[key] = json.loads(val or json.dumps(default))
            except Exception:
                d[key] = default
        elif val is None:
            d[key] = default
    from core.safety.policy import normalize_privacy_mode

    d["privacy_mode"] = normalize_privacy_mode(d.get("privacy_mode"))
    d.pop("study_design", None)
    from core.aims import hydrate_workspace_aims

    return hydrate_workspace_aims(d)


async def list_workspaces(user_id: str) -> list[dict]:
    pool = await _pool_conn()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT * FROM workspaces WHERE user_id = $1::uuid ORDER BY created_at ASC",
            user_id,
        )
    return [_workspace_row(r) for r in rows]


async def count_workspaces(user_id: str) -> int:
    pool = await _pool_conn()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT COUNT(*) AS n FROM workspaces WHERE user_id = $1::uuid",
            user_id,
        )
        return int(row["n"]) if row else 0


async def get_workspace(user_id: str, workspace_id: str) -> dict | None:
    pool = await _pool_conn()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT * FROM workspaces WHERE id = $1::uuid AND user_id = $2::uuid",
            workspace_id,
            user_id,
        )
    return _workspace_row(row) if row else None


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
    from core.safety.policy import normalize_privacy_mode

    ws_id = str(uuid.uuid4())
    pool = await _pool_conn()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """INSERT INTO workspaces (id, user_id, title, aim, objectives, aims, resources, settings, enabled_modules, privacy_mode, last_opened_at)
               VALUES ($1::uuid, $2::uuid, $3, $4, $5::jsonb, $6::jsonb, $7::jsonb, $8::jsonb, $9::jsonb, $10, $11::timestamptz)
               RETURNING *""",
            ws_id,
            user_id,
            title,
            aim,
            json.dumps(objectives or []),
            json.dumps((settings or {}).get("aims") or []),
            json.dumps(resources or {}),
            json.dumps(settings or {}),
            json.dumps(enabled_modules or []),
            normalize_privacy_mode(privacy_mode),
            _as_datetime(last_opened_at),
        )
    return _workspace_row(row)


async def update_workspace(user_id: str, workspace_id: str, fields: dict) -> dict | None:
    existing = await get_workspace(user_id, workspace_id)
    if not existing:
        return None
    title = fields.get("title", existing["title"])
    aim = fields.get("aim", existing["aim"])
    objectives = fields.get("objectives", existing.get("objectives", []))
    resources = fields.get("resources", existing.get("resources", {}))
    settings = fields.get("settings", existing.get("settings", {}))
    aims = fields.get("aims")
    if aims is None:
        aims = settings.get("aims") if isinstance(settings, dict) else None
    if aims is None:
        aims = existing.get("aims") or []
    enabled_modules = fields.get("enabled_modules", existing.get("enabled_modules", []))
    from core.safety.policy import normalize_privacy_mode

    privacy_mode = normalize_privacy_mode(fields.get("privacy_mode", existing.get("privacy_mode")))
    last_opened_at = _as_datetime(fields.get("last_opened_at", existing.get("last_opened_at")))
    pool = await _pool_conn()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """UPDATE workspaces SET title = $3, aim = $4, objectives = $5::jsonb, aims = $6::jsonb,
               resources = $7::jsonb, settings = $8::jsonb, enabled_modules = $9::jsonb,
               privacy_mode = $10, last_opened_at = $11::timestamptz, updated_at = NOW()
               WHERE id = $1::uuid AND user_id = $2::uuid
               RETURNING *""",
            workspace_id,
            user_id,
            title,
            aim,
            json.dumps(objectives),
            json.dumps(aims),
            json.dumps(resources),
            json.dumps(settings),
            json.dumps(enabled_modules),
            privacy_mode,
            last_opened_at,
        )
    return _workspace_row(row) if row else None


async def append_objective_history(user_id: str, workspace_id: str, entries: list[dict]) -> None:
    if not entries:
        return
    pool = await _pool_conn()
    async with pool.acquire() as conn:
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
            )
            for e in entries
            if str(e.get("objective_id") or "").strip()
        ]
        if not rows:
            return
        await conn.executemany(
            """INSERT INTO objective_history (
                 workspace_id, user_id, objective_id, old_text, new_text, old_status, new_status, reason, actor
               ) VALUES ($1::uuid, $2::uuid, $3, $4, $5, $6, $7, $8, $9)""",
            rows,
        )

async def delete_workspace(user_id: str, workspace_id: str) -> bool:
    pool = await _pool_conn()
    async with pool.acquire() as conn:
        await conn.execute(
            """DELETE FROM agent_messages WHERE session_id IN (
                 SELECT session_id FROM agent_sessions WHERE user_id = $1::uuid AND workspace_id = $2::uuid)""",
            user_id,
            workspace_id,
        )
        await conn.execute(
            "DELETE FROM agent_sessions WHERE user_id = $1::uuid AND workspace_id = $2::uuid",
            user_id,
            workspace_id,
        )
        await conn.execute(
            "DELETE FROM agent_proposals WHERE user_id = $1::uuid AND workspace_id = $2::uuid",
            user_id,
            workspace_id,
        )
        result = await conn.execute(
            "DELETE FROM workspaces WHERE id = $1::uuid AND user_id = $2::uuid",
            workspace_id,
            user_id,
        )
    return result.endswith("1")


async def _upsert_study_design_row(conn, user_id: str, workspace_id: str, design: dict) -> None:
    from core.study_design_row import design_to_column_json

    cols = design_to_column_json(design)
    await conn.execute(
        """INSERT INTO study_design (
               workspace_id, user_id, samples, ethics, budget, methods_plan, analysis_plan, proposal, objective_links, updated_at
           ) VALUES (
               $1::uuid, $2::uuid, $3::jsonb, $4::jsonb, $5::jsonb, $6::jsonb, $7::jsonb, $8::jsonb, $9::jsonb, NOW()
           )
           ON CONFLICT (workspace_id) DO UPDATE SET
               samples = EXCLUDED.samples,
               ethics = EXCLUDED.ethics,
               budget = EXCLUDED.budget,
               methods_plan = EXCLUDED.methods_plan,
               analysis_plan = EXCLUDED.analysis_plan,
               proposal = EXCLUDED.proposal,
               objective_links = EXCLUDED.objective_links,
               updated_at = NOW()
           WHERE study_design.user_id = EXCLUDED.user_id""",
        workspace_id,
        user_id,
        cols["samples"],
        cols["ethics"],
        cols["budget"],
        cols["methods_plan"],
        cols["analysis_plan"],
        cols["proposal"],
        cols["objective_links"],
    )


async def get_study_design(user_id: str, workspace_id: str) -> dict | None:
    from core.study_design_merge import normalize_study_design
    from core.study_design_row import design_has_content, row_to_design

    ws = await get_workspace(user_id, workspace_id)
    if not ws:
        return None
    pool = await _pool_conn()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT * FROM study_design WHERE workspace_id = $1::uuid AND user_id = $2::uuid",
            workspace_id,
            user_id,
        )
        if row:
            return row_to_design(dict(row))
        legacy = normalize_study_design(ws.get("study_design") or {})
        if design_has_content(legacy):
            await _upsert_study_design_row(conn, user_id, workspace_id, legacy)
        return legacy


async def patch_study_design(user_id: str, workspace_id: str, patch: dict) -> dict | None:
    from core.study_design_merge import merge_study_design

    existing = await get_study_design(user_id, workspace_id)
    if existing is None:
        return None
    merged = merge_study_design(existing, patch)
    pool = await _pool_conn()
    async with pool.acquire() as conn:
        await _upsert_study_design_row(conn, user_id, workspace_id, merged)
    return merged


async def get_project_admin(user_id: str, workspace_id: str) -> dict | None:
    from core.project_admin import row_to_admin

    ws = await get_workspace(user_id, workspace_id)
    if not ws:
        return None
    pool = await _pool_conn()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT * FROM project_admin WHERE workspace_id = $1::uuid AND user_id = $2::uuid",
            workspace_id,
            user_id,
        )
    return row_to_admin(_row_to_dict(row) if row else None)


async def upsert_project_admin(user_id: str, workspace_id: str, patch: dict) -> dict | None:
    from core.project_admin import merge_admin, row_to_admin

    existing = await get_project_admin(user_id, workspace_id)
    if existing is None:
        return None
    merged = merge_admin(existing, patch)
    pool = await _pool_conn()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """INSERT INTO project_admin (
                   workspace_id, user_id, student_registration, start_date, end_date,
                   mou_paper_id, grants, outputs,
                   student_registration_paper_ids, data_transfer_paper_ids,
                   co_investigator_paper_ids, funding_paper_ids, updated_at
               ) VALUES (
                   $1::uuid, $2::uuid, $3, $4::date, $5::date, $6::bigint, $7::jsonb, $8::jsonb,
                   $9::jsonb, $10::jsonb, $11::jsonb, $12::jsonb, NOW()
               )
               ON CONFLICT (workspace_id) DO UPDATE SET
                   student_registration = EXCLUDED.student_registration,
                   start_date = EXCLUDED.start_date,
                   end_date = EXCLUDED.end_date,
                   mou_paper_id = EXCLUDED.mou_paper_id,
                   grants = EXCLUDED.grants,
                   outputs = EXCLUDED.outputs,
                   student_registration_paper_ids = EXCLUDED.student_registration_paper_ids,
                   data_transfer_paper_ids = EXCLUDED.data_transfer_paper_ids,
                   co_investigator_paper_ids = EXCLUDED.co_investigator_paper_ids,
                   funding_paper_ids = EXCLUDED.funding_paper_ids,
                   updated_at = NOW()
               WHERE project_admin.user_id = EXCLUDED.user_id
               RETURNING *""",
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
        )
    return row_to_admin(_row_to_dict(row) if row else merged)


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
    pool = await _pool_conn()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """INSERT INTO workflow_runs
               (id, user_id, workspace_id, workflow_type, query, source_types, body, sources, confidence, limitations)
               VALUES ($1::uuid, $2::uuid, $3::uuid, $4, $5, $6::jsonb, $7::jsonb, $8::jsonb, $9, $10::jsonb)
               RETURNING *""",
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
        )
    return _workflow_run_row(row)  # type: ignore[arg-type]


def _workflow_run_row(row: asyncpg.Record) -> dict:
    d = _row_to_dict(row)
    for key in ("source_types", "body", "sources", "limitations"):
        val = d.get(key)
        if isinstance(val, str):
            try:
                d[key] = json.loads(val)
            except json.JSONDecodeError:
                d[key] = [] if key != "body" else {}
    return d


async def list_workflow_runs(user_id: str, workspace_id: str, workflow_type: str = "gap_analysis") -> list[dict]:
    pool = await _pool_conn()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """SELECT id, workspace_id, query, confidence, created_at
               FROM workflow_runs
               WHERE user_id = $1::uuid AND workspace_id = $2::uuid AND workflow_type = $3
               ORDER BY created_at DESC
               LIMIT 50""",
            user_id,
            workspace_id,
            workflow_type,
        )
    return [_row_to_dict(r) for r in rows]


async def get_workflow_run(user_id: str, run_id: str) -> dict | None:
    pool = await _pool_conn()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT * FROM workflow_runs WHERE id = $1::uuid AND user_id = $2::uuid",
            run_id,
            user_id,
        )
    return _workflow_run_row(row) if row else None


async def delete_workflow_run(user_id: str, run_id: str) -> bool:
    pool = await _pool_conn()
    async with pool.acquire() as conn:
        result = await conn.execute(
            "DELETE FROM workflow_runs WHERE id = $1::uuid AND user_id = $2::uuid",
            run_id,
            user_id,
        )
    return result.endswith("1")


async def delete_workflow_runs(user_id: str, workspace_id: str, workflow_type: str) -> int:
    pool = await _pool_conn()
    async with pool.acquire() as conn:
        result = await conn.execute(
            """DELETE FROM workflow_runs
               WHERE user_id = $1::uuid AND workspace_id = $2::uuid AND workflow_type = $3""",
            user_id,
            workspace_id,
            workflow_type,
        )
    try:
        return int(result.split()[-1])
    except (ValueError, IndexError):
        return 0


async def upsert_github_connection(
    user_id: str,
    access_token: str,
    token_scope: str,
    github_username: str,
) -> dict:
    pool = await _pool_conn()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """INSERT INTO github_connections (user_id, access_token, token_scope, github_username)
               VALUES ($1::uuid, $2, $3, $4)
               ON CONFLICT (user_id) DO UPDATE SET
                 access_token = EXCLUDED.access_token,
                 token_scope = EXCLUDED.token_scope,
                 github_username = EXCLUDED.github_username,
                 connected_at = NOW()
               RETURNING user_id, github_username, connected_at""",
            user_id,
            access_token,
            token_scope,
            github_username,
        )
    return _row_to_dict(row)


async def get_github_connection(user_id: str) -> dict | None:
    pool = await _pool_conn()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT user_id, access_token, token_scope, github_username, connected_at FROM github_connections WHERE user_id = $1::uuid",
            user_id,
        )
    return _row_to_dict(row) if row else None


async def delete_github_connection(user_id: str) -> bool:
    pool = await _pool_conn()
    async with pool.acquire() as conn:
        result = await conn.execute(
            "DELETE FROM github_connections WHERE user_id = $1::uuid",
            user_id,
        )
    return result.endswith("1")


async def update_workspace_github(user_id: str, workspace_id: str, fields: dict) -> dict | None:
    existing = await get_workspace(user_id, workspace_id)
    if not existing:
        return None
    owner = fields.get("github_repo_owner", existing.get("github_repo_owner"))
    name = fields.get("github_repo_name", existing.get("github_repo_name"))
    url = fields.get("github_repo_url", existing.get("github_repo_url"))
    branch = fields.get("github_default_branch", existing.get("github_default_branch") or "main")
    last_synced = fields.get("github_last_synced_at", existing.get("github_last_synced_at"))
    pool = await _pool_conn()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """UPDATE workspaces SET
                 github_repo_owner = $3, github_repo_name = $4, github_repo_url = $5,
                 github_default_branch = $6, github_last_synced_at = $7, updated_at = NOW()
               WHERE id = $1::uuid AND user_id = $2::uuid
               RETURNING *""",
            workspace_id,
            user_id,
            owner,
            name,
            url,
            branch,
            last_synced,
        )
    return _workspace_row(row) if row else None


async def get_findings_summary(user_id: str, workspace_id: str) -> dict | None:
    pool = await _pool_conn()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """SELECT summary, points, source_count, updated_at
               FROM findings_summaries_by_workspace
               WHERE user_id = $1::uuid AND workspace_id = $2::uuid""",
            user_id,
            workspace_id,
        )
    if not row:
        return None
    points = row["points"]
    if isinstance(points, str):
        points = json.loads(points or "[]")
    updated = row["updated_at"]
    return {
        "summary": row["summary"] or "",
        "points": points if isinstance(points, list) else [],
        "source_count": int(row["source_count"] or 0),
        "updated_at": updated.isoformat() if hasattr(updated, "isoformat") else updated,
    }


async def save_findings_summary(
    user_id: str,
    workspace_id: str,
    summary: str,
    points: list,
    source_count: int,
) -> dict:
    pool = await _pool_conn()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """INSERT INTO findings_summaries_by_workspace
               (workspace_id, user_id, summary, points, source_count, updated_at)
               VALUES ($2::uuid, $1::uuid, $3, $4::jsonb, $5, NOW())
               ON CONFLICT (workspace_id) DO UPDATE SET
                   summary = EXCLUDED.summary,
                   points = EXCLUDED.points,
                   source_count = EXCLUDED.source_count,
                   updated_at = NOW()
               RETURNING summary, points, source_count, updated_at""",
            user_id,
            workspace_id,
            summary,
            json.dumps(points),
            source_count,
        )
    updated = row["updated_at"]
    stored_points = row["points"]
    if isinstance(stored_points, str):
        stored_points = json.loads(stored_points or "[]")
    return {
        "summary": row["summary"] or "",
        "points": stored_points if isinstance(stored_points, list) else [],
        "source_count": int(row["source_count"] or 0),
        "updated_at": updated.isoformat() if hasattr(updated, "isoformat") else updated,
    }


def _extraction_row(row) -> dict | None:
    from core.extraction_row import row_to_extraction

    return row_to_extraction(dict(row) if row else None)


async def list_extractions(
    user_id: str,
    workspace_id: str,
    *,
    paper_id: int | None = None,
    module: str | None = None,
    status: str | None = None,
) -> list[dict]:
    clauses = ["user_id = $1::uuid", "workspace_id = $2::uuid"]
    args: list = [user_id, workspace_id]
    idx = 3
    if paper_id is not None:
        clauses.append(f"paper_id = ${idx}")
        args.append(paper_id)
        idx += 1
    if module:
        clauses.append(f"module = ${idx}")
        args.append(module)
        idx += 1
    if status:
        clauses.append(f"status = ${idx}")
        args.append(status)
        idx += 1
    sql = f"""SELECT id, paper_id, workspace_id, module, field, value, source_quote,
                     source_page, status, model_version, created_at, updated_at
              FROM extractions WHERE {' AND '.join(clauses)}
              ORDER BY paper_id, module, field"""
    pool = await _pool_conn()
    async with pool.acquire() as conn:
        rows = await conn.fetch(sql, *args)
    return [parsed for row in rows if (parsed := _extraction_row(row))]


async def get_extraction(user_id: str, workspace_id: str, extraction_id: int) -> dict | None:
    pool = await _pool_conn()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """SELECT id, paper_id, workspace_id, module, field, value, source_quote,
                      source_page, status, model_version, created_at, updated_at
               FROM extractions
               WHERE user_id = $1::uuid AND workspace_id = $2::uuid AND id = $3""",
            user_id,
            workspace_id,
            extraction_id,
        )
    return _extraction_row(row)


async def upsert_extraction(row: dict) -> dict:
    pool = await _pool_conn()
    async with pool.acquire() as conn:
        saved = await conn.fetchrow(
            """INSERT INTO extractions
               (paper_id, workspace_id, user_id, module, field, value, source_quote,
                source_page, status, model_version, updated_at)
               VALUES ($1, $2::uuid, $3::uuid, $4, $5, $6, $7, $8, $9, $10, NOW())
               ON CONFLICT (paper_id, module, field) DO UPDATE SET
                   value = EXCLUDED.value,
                   source_quote = EXCLUDED.source_quote,
                   source_page = EXCLUDED.source_page,
                   status = EXCLUDED.status,
                   model_version = EXCLUDED.model_version,
                   updated_at = NOW()
               RETURNING id, paper_id, workspace_id, module, field, value, source_quote,
                         source_page, status, model_version, created_at, updated_at""",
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
        )
    parsed = _extraction_row(saved)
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
    idx = 1
    for key in ("value", "source_quote", "source_page", "status"):
        if key in fields:
            sets.append(f"{key} = ${idx}")
            args.append(fields[key])
            idx += 1
    if not sets:
        return existing
    sets.append("updated_at = NOW()")
    args.extend([user_id, workspace_id, extraction_id])
    sql = f"""UPDATE extractions SET {', '.join(sets)}
              WHERE user_id = ${idx}::uuid AND workspace_id = ${idx + 1}::uuid AND id = ${idx + 2}
              RETURNING id, paper_id, workspace_id, module, field, value, source_quote,
                        source_page, status, model_version, created_at, updated_at"""
    pool = await _pool_conn()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(sql, *args)
    return _extraction_row(row)


async def delete_extractions_for_paper(user_id: str, paper_id: int) -> int:
    pool = await _pool_conn()
    async with pool.acquire() as conn:
        result = await conn.execute(
            "DELETE FROM extractions WHERE user_id = $1::uuid AND paper_id = $2",
            user_id,
            paper_id,
        )
    try:
        return int(str(result).split()[-1])
    except (ValueError, IndexError):
        return 0


async def list_calendar_events(user_id: str, workspace_id: str | None = None) -> list[dict]:
    pool = await _pool_conn()
    async with pool.acquire() as conn:
        if workspace_id:
            rows = await conn.fetch(
                """SELECT * FROM user_calendar_events
                   WHERE user_id = $1::uuid AND workspace_id = $2::uuid
                   ORDER BY starts_at""",
                user_id,
                workspace_id,
            )
        else:
            rows = await conn.fetch(
                """SELECT * FROM user_calendar_events
                   WHERE user_id = $1::uuid ORDER BY starts_at""",
                user_id,
            )
    return [_row_to_dict(r) for r in rows]


async def create_calendar_event(user_id: str, fields: dict) -> dict:
    pool = await _pool_conn()
    args = (
        user_id,
        fields.get("workspace_id"),
        fields["title"],
        fields.get("kind") or "other",
        _as_datetime(fields["starts_at"]),
        _as_datetime(fields.get("ends_at")),
        fields.get("notes") or "",
        fields.get("source_type"),
        fields.get("source_id"),
        fields.get("recurrence") or "none",
        _as_datetime(fields.get("recurrence_until")),
        json.dumps(fields.get("recurrence_exceptions") or []),
    )
    async with pool.acquire() as conn:
        try:
            await conn.execute(
                "ALTER TABLE user_calendar_events ADD COLUMN IF NOT EXISTS recurrence_exceptions JSONB NOT NULL DEFAULT '[]'::jsonb"
            )
        except Exception:
            pass
        try:
            row = await conn.fetchrow(
                """INSERT INTO user_calendar_events
                   (user_id, workspace_id, title, kind, starts_at, ends_at, notes,
                    source_type, source_id, recurrence, recurrence_until, recurrence_exceptions, updated_at)
                   VALUES ($1::uuid, $2::uuid, $3, $4, $5::timestamptz, $6::timestamptz,
                           $7, $8, $9, $10, $11::timestamptz, $12::jsonb, NOW())
                   RETURNING *""",
                *args,
            )
        except asyncpg.UndefinedColumnError:
            row = await conn.fetchrow(
                """INSERT INTO user_calendar_events
                   (user_id, workspace_id, title, kind, starts_at, ends_at, notes,
                    source_type, source_id, updated_at)
                   VALUES ($1::uuid, $2::uuid, $3, $4, $5::timestamptz, $6::timestamptz,
                           $7, $8, $9, NOW())
                   RETURNING *""",
                *args[:9],
            )
        except asyncpg.CheckViolationError:
            row = await conn.fetchrow(
                """INSERT INTO user_calendar_events
                   (user_id, workspace_id, title, kind, starts_at, ends_at, notes,
                    source_type, source_id, updated_at)
                   VALUES ($1::uuid, $2::uuid, $3, $4, $5::timestamptz, $6::timestamptz,
                           $7, $8, $9, NOW())
                   RETURNING *""",
                *args[:9],
            )
    if row is None:
        raise RuntimeError("Calendar insert returned no row")
    return _row_to_dict(row)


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
    if not updates:
        pool = await _pool_conn()
        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT * FROM user_calendar_events WHERE id = $1::uuid AND user_id = $2::uuid",
                event_id,
                user_id,
            )
        return _row_to_dict(row) if row else None
    set_parts = []
    values: list[Any] = []
    i = 1
    for key, val in updates.items():
        if key in ("starts_at", "ends_at", "recurrence_until"):
            set_parts.append(f"{key} = ${i}::timestamptz")
        elif key == "workspace_id":
            set_parts.append(f"{key} = ${i}::uuid")
        elif key == "recurrence_exceptions":
            set_parts.append(f"{key} = ${i}::jsonb")
        else:
            set_parts.append(f"{key} = ${i}")
        if key in ("starts_at", "ends_at", "recurrence_until"):
            values.append(_as_datetime(val))
        elif key == "recurrence_exceptions":
            values.append(json.dumps(val if val is not None else []))
        else:
            values.append(val)
        i += 1
    set_parts.append("updated_at = NOW()")
    values.extend([event_id, user_id])
    sql = (
        f"UPDATE user_calendar_events SET {', '.join(set_parts)} "
        f"WHERE id = ${i}::uuid AND user_id = ${i + 1}::uuid RETURNING *"
    )
    pool = await _pool_conn()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(sql, *values)
    return _row_to_dict(row) if row else None


async def delete_calendar_event(user_id: str, event_id: str) -> bool:
    pool = await _pool_conn()
    async with pool.acquire() as conn:
        result = await conn.execute(
            "DELETE FROM user_calendar_events WHERE id = $1::uuid AND user_id = $2::uuid",
            event_id,
            user_id,
        )
    return result.endswith("1")


async def list_lab_book_entries(user_id: str, workspace_id: str) -> list[dict]:
    pool = await _pool_conn()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """SELECT * FROM lab_book_entries
               WHERE user_id = $1::uuid AND workspace_id = $2::uuid
               ORDER BY created_at DESC""",
            user_id,
            workspace_id,
        )
    return [_row_to_dict(r) for r in rows]


async def create_lab_book_entry(user_id: str, workspace_id: str, fields: dict) -> dict:
    pool = await _pool_conn()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """INSERT INTO lab_book_entries
               (workspace_id, user_id, category, body, image_storage_key, image_filename, image_content_type, updated_at)
               VALUES ($1::uuid, $2::uuid, $3, $4, $5, $6, $7, NOW())
               RETURNING *""",
            workspace_id,
            user_id,
            fields.get("category") or "progress",
            fields.get("body") or "",
            fields.get("image_storage_key"),
            fields.get("image_filename"),
            fields.get("image_content_type"),
        )
    return _row_to_dict(row)


async def update_lab_book_entry(
    user_id: str, workspace_id: str, entry_id: str, fields: dict
) -> dict | None:
    allowed = {"category", "body", "image_storage_key", "image_filename", "image_content_type"}
    updates = {k: v for k, v in fields.items() if k in allowed}
    if not updates:
        pool = await _pool_conn()
        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                """SELECT * FROM lab_book_entries
                   WHERE id = $1::uuid AND user_id = $2::uuid AND workspace_id = $3::uuid""",
                entry_id,
                user_id,
                workspace_id,
            )
        return _row_to_dict(row) if row else None
    set_parts = []
    values: list[Any] = []
    i = 1
    for key, val in updates.items():
        set_parts.append(f"{key} = ${i}")
        values.append(val)
        i += 1
    set_parts.append("updated_at = NOW()")
    values.extend([entry_id, user_id, workspace_id])
    sql = (
        f"UPDATE lab_book_entries SET {', '.join(set_parts)} "
        f"WHERE id = ${i}::uuid AND user_id = ${i + 1}::uuid AND workspace_id = ${i + 2}::uuid "
        f"RETURNING *"
    )
    pool = await _pool_conn()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(sql, *values)
    return _row_to_dict(row) if row else None


async def record_export_audit(
    user_id: str, workspace_id: str | None, kind: str, nbytes: int
) -> None:
    pool = await _pool_conn()
    async with pool.acquire() as conn:
        await conn.execute(
            """INSERT INTO export_audit (user_id, workspace_id, kind, bytes)
               VALUES ($1::uuid, $2::uuid, $3, $4)""",
            user_id,
            workspace_id,
            kind,
            nbytes,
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
    pool = await _pool_conn()
    async with pool.acquire() as conn:
        await conn.execute(
            """INSERT INTO ai_event_log (
                user_id, workspace_id, kind, action, data_class, privacy_mode,
                model, char_count, saved, saved_to
            ) VALUES ($1::uuid, $2::uuid, $3, $4, $5, $6, $7, $8, $9, $10)""",
            user_id,
            workspace_id,
            kind,
            action,
            data_class,
            privacy_mode,
            model,
            char_count,
            saved,
            saved_to,
        )


async def list_ai_events(user_id: str, *, limit: int = 100) -> list[dict]:
    pool = await _pool_conn()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """SELECT id, created_at, workspace_id, kind, action, data_class, privacy_mode,
                      model, char_count, saved, saved_to
               FROM ai_event_log
               WHERE user_id = $1::uuid
               ORDER BY created_at DESC
               LIMIT $2""",
            user_id,
            limit,
        )
    return [_row_to_dict(r) for r in rows]


async def delete_lab_book_entry(user_id: str, workspace_id: str, entry_id: str) -> bool:
    pool = await _pool_conn()
    async with pool.acquire() as conn:
        result = await conn.execute(
            """DELETE FROM lab_book_entries
               WHERE id = $1::uuid AND user_id = $2::uuid AND workspace_id = $3::uuid""",
            entry_id,
            user_id,
            workspace_id,
        )
    return result.endswith("1")


async def insert_notice(user_id: str, workspace_id: str | None, paper_id: int | None, kind: str) -> None:
    pool = await _pool_conn()
    async with pool.acquire() as conn:
        await conn.execute(
            """INSERT INTO project_notices (user_id, workspace_id, paper_id, kind)
               VALUES ($1::uuid, $2::uuid, $3, $4)""",
            user_id,
            workspace_id,
            paper_id,
            kind,
        )


async def list_notices(user_id: str, workspace_id: str) -> list[dict]:
    pool = await _pool_conn()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """SELECT * FROM project_notices WHERE user_id = $1::uuid AND workspace_id = $2::uuid
               ORDER BY created_at DESC""",
            user_id,
            workspace_id,
        )
    return [_row_to_dict(r) for r in rows]


async def insert_agent_proposal(user_id: str, workspace_id: str, kind: str, payload: dict) -> dict:
    pool = await _pool_conn()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """INSERT INTO agent_proposals (user_id, workspace_id, kind, payload, status)
               VALUES ($1::uuid, $2::uuid, $3, $4::jsonb, 'pending') RETURNING *""",
            user_id,
            workspace_id,
            kind,
            json.dumps(payload),
        )
    return _row_to_dict(row)


async def list_agent_proposals(user_id: str, workspace_id: str) -> list[dict]:
    pool = await _pool_conn()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """SELECT * FROM agent_proposals WHERE user_id = $1::uuid AND workspace_id = $2::uuid
               ORDER BY created_at DESC""",
            user_id,
            workspace_id,
        )
    return [_row_to_dict(r) for r in rows]


async def update_agent_proposal(user_id: str, proposal_id: str, status: str) -> dict | None:
    pool = await _pool_conn()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """UPDATE agent_proposals SET status = $1 WHERE id = $2::uuid AND user_id = $3::uuid
               RETURNING *""",
            status,
            proposal_id,
            user_id,
        )
    return _row_to_dict(row) if row else None


async def get_llm_settings(user_id: str) -> dict | None:
    pool = await _pool_conn()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT * FROM user_llm_settings WHERE user_id = $1::uuid", user_id
        )
    return _row_to_dict(row) if row else None


async def upsert_llm_settings(user_id: str, fields: dict) -> dict:
    existing = await get_llm_settings(user_id)
    provider = fields.get("provider") or (existing or {}).get("provider") or "gemini"
    if "api_key_ciphertext" in fields:
        ciphertext = fields.get("api_key_ciphertext")
        last4 = fields.get("key_last4")
    else:
        ciphertext = (existing or {}).get("api_key_ciphertext")
        last4 = (existing or {}).get("key_last4")
    cap = fields["daily_token_cap"] if "daily_token_cap" in fields else (existing or {}).get("daily_token_cap")
    pool = await _pool_conn()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """INSERT INTO user_llm_settings (user_id, provider, api_key_ciphertext, key_last4, daily_token_cap, updated_at)
               VALUES ($1::uuid, $2, $3, $4, $5, NOW())
               ON CONFLICT (user_id) DO UPDATE SET
                 provider = EXCLUDED.provider,
                 api_key_ciphertext = EXCLUDED.api_key_ciphertext,
                 key_last4 = EXCLUDED.key_last4,
                 daily_token_cap = EXCLUDED.daily_token_cap,
                 updated_at = NOW()
               RETURNING *""",
            user_id,
            provider,
            ciphertext,
            last4,
            cap,
        )
    return _row_to_dict(row) if row else {}


async def get_ai_consent(user_id: str) -> dict | None:
    pool = await _pool_conn()
    async with pool.acquire() as conn:
        row = await conn.fetchrow("SELECT * FROM ai_consent WHERE user_id = $1::uuid", user_id)
    return _row_to_dict(row) if row else None


async def upsert_ai_consent(user_id: str, acknowledged: bool) -> dict:
    pool = await _pool_conn()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """INSERT INTO ai_consent (user_id, accepted_at, training_opt_out_acknowledged)
               VALUES ($1::uuid, NOW(), $2)
               ON CONFLICT (user_id) DO UPDATE SET
                 training_opt_out_acknowledged = EXCLUDED.training_opt_out_acknowledged
               RETURNING *""",
            user_id,
            acknowledged,
        )
    return _row_to_dict(row) if row else {"user_id": user_id, "training_opt_out_acknowledged": acknowledged}


def _pg_compute_profile(row: asyncpg.Record | dict) -> dict:
    d = _row_to_dict(row) if not isinstance(row, dict) else dict(row)
    raw = d.get("profile_json") or {}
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
    pool = await _pool_conn()
    async with pool.acquire() as conn:
        if workspace_id:
            row = await conn.fetchrow(
                "SELECT * FROM compute_profiles WHERE user_id = $1::uuid AND workspace_id = $2::uuid",
                user_id,
                workspace_id,
            )
            if row:
                return _pg_compute_profile(row)
        row = await conn.fetchrow(
            "SELECT * FROM compute_profiles WHERE user_id = $1::uuid AND workspace_id IS NULL",
            user_id,
        )
    return _pg_compute_profile(row) if row else None


async def upsert_compute_profile(
    user_id: str, workspace_id: str | None, label: str, profile: dict
) -> dict:
    pool = await _pool_conn()
    payload = json.dumps(profile)
    async with pool.acquire() as conn:
        if workspace_id:
            existing = await conn.fetchrow(
                "SELECT id FROM compute_profiles WHERE user_id = $1::uuid AND workspace_id = $2::uuid",
                user_id,
                workspace_id,
            )
        else:
            existing = await conn.fetchrow(
                "SELECT id FROM compute_profiles WHERE user_id = $1::uuid AND workspace_id IS NULL",
                user_id,
            )
        if existing:
            row = await conn.fetchrow(
                """UPDATE compute_profiles SET label = $1, profile_json = $2::jsonb, updated_at = NOW()
                   WHERE id = $3 RETURNING *""",
                label,
                payload,
                existing["id"],
            )
        else:
            row = await conn.fetchrow(
                """INSERT INTO compute_profiles (user_id, workspace_id, label, profile_json, updated_at)
                   VALUES ($1::uuid, $2::uuid, $3, $4::jsonb, NOW()) RETURNING *""",
                user_id,
                workspace_id,
                label,
                payload,
            )
    return _pg_compute_profile(row) if row else {}


def _pg_json(raw, default):
    if raw is None:
        return default
    if isinstance(raw, (dict, list)):
        return raw
    if isinstance(raw, str):
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return default
    return default


def _pg_route_step(row) -> dict:
    d = _row_to_dict(row)
    d["objective_ids"] = _pg_json(d.get("objective_ids"), [])
    d["alternative_tool_ids"] = _pg_json(d.get("alternative_tool_ids"), [])
    d["feasibility_json"] = _pg_json(d.get("feasibility_json"), {})
    return d


async def list_tool_mentions(user_id: str, workspace_id: str) -> list[dict]:
    pool = await _pool_conn()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT * FROM tool_mentions WHERE user_id = $1::uuid AND workspace_id = $2::uuid ORDER BY created_at DESC",
            user_id,
            workspace_id,
        )
    return [_row_to_dict(r) for r in rows]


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
    pool = await _pool_conn()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """INSERT INTO tool_mentions (workspace_id, user_id, paper_id, tool_id, version, quote, page, confirmed)
               VALUES ($1::uuid, $2::uuid, $3, $4, $5, $6, $7, $8)
               ON CONFLICT (workspace_id, paper_id, tool_id) DO UPDATE SET
                 version = EXCLUDED.version, quote = EXCLUDED.quote, page = EXCLUDED.page, confirmed = EXCLUDED.confirmed
               RETURNING *""",
            workspace_id,
            user_id,
            paper_id,
            tool_id,
            version,
            quote,
            page,
            confirmed,
        )
    return _row_to_dict(row) if row else {}


async def get_analysis_route(user_id: str, workspace_id: str) -> dict | None:
    pool = await _pool_conn()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """SELECT * FROM analysis_routes WHERE user_id = $1::uuid AND workspace_id = $2::uuid
               ORDER BY updated_at DESC LIMIT 1""",
            user_id,
            workspace_id,
        )
        if not row:
            return None
        route = _row_to_dict(row)
        steps = await conn.fetch(
            "SELECT * FROM analysis_route_steps WHERE route_id = $1::uuid",
            route["id"],
        )
    route["steps"] = [_pg_route_step(s) for s in steps]
    return route


async def replace_analysis_route(user_id: str, workspace_id: str, route: dict, steps: list[dict]) -> dict:
    pool = await _pool_conn()
    async with pool.acquire() as conn:
        async with conn.transaction():
            await conn.execute(
                "DELETE FROM analysis_routes WHERE user_id = $1::uuid AND workspace_id = $2::uuid",
                user_id,
                workspace_id,
            )
            row = await conn.fetchrow(
                """INSERT INTO analysis_routes
                   (workspace_id, user_id, status, plan_reviewed_at, plan_fingerprint, function_id, updated_at)
                   VALUES ($1::uuid, $2::uuid, $3, $4, $5, $6, NOW()) RETURNING *""",
                workspace_id,
                user_id,
                route.get("status") or "draft",
                route.get("plan_reviewed_at"),
                route.get("plan_fingerprint") or "",
                route.get("function_id") or "dataset-description",
            )
            rid = row["id"]
            for step in steps:
                await conn.execute(
                    """INSERT INTO analysis_route_steps (
                        route_id, workspace_id, user_id, plan_step_id, objective_ids, function_step_id,
                        run_path, chosen_tool_id, alternative_tool_ids, evidence_peer_count, evidence_preprint_count,
                        evidence_year_min, evidence_year_max, evidence_full_text_count, feasibility_json
                    ) VALUES ($1::uuid, $2::uuid, $3::uuid, $4, $5::jsonb, $6, $7, $8, $9::jsonb, $10, $11, $12, $13, $14, $15::jsonb)""",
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
                )
    return (await get_analysis_route(user_id, workspace_id)) or {}


async def mark_analysis_routes_stale(user_id: str, workspace_id: str) -> None:
    pool = await _pool_conn()
    async with pool.acquire() as conn:
        await conn.execute(
            """UPDATE analysis_routes SET status = 'stale', updated_at = NOW()
               WHERE user_id = $1::uuid AND workspace_id = $2::uuid AND status <> 'stale'""",
            user_id,
            workspace_id,
        )


async def list_analysis_runs(user_id: str, workspace_id: str) -> list[dict]:
    pool = await _pool_conn()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT * FROM analysis_runs WHERE user_id = $1::uuid AND workspace_id = $2::uuid ORDER BY created_at DESC",
            user_id,
            workspace_id,
        )
    out = []
    for r in rows:
        d = _row_to_dict(r)
        d["parameters_json"] = _pg_json(d.get("parameters_json"), {})
        out.append(d)
    return out


async def insert_analysis_run(user_id: str, workspace_id: str, fields: dict) -> dict:
    pool = await _pool_conn()
    params = fields.get("parameters_json") or fields.get("parameters") or {}
    pool_conn = pool
    async with pool_conn.acquire() as conn:
        row = await conn.fetchrow(
            """INSERT INTO analysis_runs (
                workspace_id, user_id, function_id, route_step_id, tool_name, tool_version,
                database_release, container_image, seed, parameters_json, run_location, run_by, run_at, notes
            ) VALUES ($1::uuid, $2::uuid, $3, $4::uuid, $5, $6, $7, $8, $9, $10::jsonb, $11, $12, $13, $14)
            RETURNING *""",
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
            fields.get("run_at"),
            fields.get("notes") or "",
        )
    d = _row_to_dict(row) if row else {}
    d["parameters_json"] = _pg_json(d.get("parameters_json"), {})
    return d
