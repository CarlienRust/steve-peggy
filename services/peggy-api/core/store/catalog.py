"""Paper catalog facade — SQLite (local/tests) or Postgres (Supabase)."""

from __future__ import annotations

import config


def _backend():
    if config.DATABASE_URL:
        from core.store import pg_catalog

        return pg_catalog
    from core.store import sqlite_catalog

    return sqlite_catalog


async def init_catalog(db_path: str | None = None) -> None:
    if config.DATABASE_URL:
        from core.store import pg_catalog

        await pg_catalog.init_catalog()
    else:
        from core.store import sqlite_catalog

        await sqlite_catalog.init_catalog(db_path)


async def find_existing_paper(**kwargs) -> dict | None:
    return await _backend().find_existing_paper(**kwargs)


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
    return await _backend().record_paper(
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


async def get_paper(user_id: str, paper_id: int) -> dict | None:
    return await _backend().get_paper(user_id, paper_id)


async def update_paper(user_id: str, paper_id: int, fields: dict) -> dict | None:
    return await _backend().update_paper(user_id, paper_id, fields)


async def delete_paper(user_id: str, paper_id: int) -> bool:
    return await _backend().delete_paper(user_id, paper_id)


async def list_papers(
    user_id: str,
    source_type: str | None = None,
    workspace_id: str | None = None,
) -> list[dict]:
    return await _backend().list_papers(user_id, source_type, workspace_id=workspace_id)


async def list_workspace_papers_summary(user_id: str, workspace_id: str) -> list[dict]:
    """Return workspace papers with a computed UI status based on extraction review completeness."""
    return await _backend().list_workspace_papers_summary(user_id, workspace_id)


async def get_workspace_coverage(
    user_id: str,
    workspace_id: str,
    *,
    dimension: tuple[str, str],
    dimension2: tuple[str, str] | None = None,
) -> dict:
    """Aggregate counts across extractions for dashboard/gap coverage matrices."""
    return await _backend().get_workspace_coverage(
        user_id, workspace_id, dimension=dimension, dimension2=dimension2
    )


async def count_papers(user_id: str) -> int:
    return await _backend().count_papers(user_id)


async def create_job(user_id: str, payload: dict) -> str:
    return await _backend().create_job(user_id, payload)


async def update_job(job_id: str, status: str, result: dict | None = None, error: str | None = None) -> None:
    return await _backend().update_job(job_id, status, result, error)


async def get_job(user_id: str, job_id: str) -> dict | None:
    return await _backend().get_job(user_id, job_id)


async def enqueue_feedback(user_id: str, query: str, response: str, correction: str) -> None:
    return await _backend().enqueue_feedback(user_id, query, response, correction)


async def ensure_agent_session(user_id: str, session_id: str, workspace_id: str | None = None) -> None:
    return await _backend().ensure_agent_session(user_id, session_id, workspace_id)


async def load_agent_messages(user_id: str, session_id: str) -> list[dict]:
    return await _backend().load_agent_messages(user_id, session_id)


async def append_agent_message(user_id: str, session_id: str, role: str, content: str | dict) -> None:
    return await _backend().append_agent_message(user_id, session_id, role, content)


async def get_profile(user_id: str) -> dict | None:
    return await _backend().get_profile(user_id)


async def upsert_profile(user_id: str, fields: dict) -> dict:
    return await _backend().upsert_profile(user_id, fields)


async def list_workspaces(user_id: str) -> list[dict]:
    return await _backend().list_workspaces(user_id)


async def count_workspaces(user_id: str) -> int:
    return await _backend().count_workspaces(user_id)


async def get_workspace(user_id: str, workspace_id: str) -> dict | None:
    return await _backend().get_workspace(user_id, workspace_id)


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
    return await _backend().create_workspace(
        user_id,
        title,
        aim,
        objectives,
        resources=resources,
        settings=settings,
        enabled_modules=enabled_modules,
        privacy_mode=privacy_mode,
        last_opened_at=last_opened_at,
    )


async def update_workspace(user_id: str, workspace_id: str, fields: dict) -> dict | None:
    return await _backend().update_workspace(user_id, workspace_id, fields)


async def append_objective_history(user_id: str, workspace_id: str, entries: list[dict]) -> None:
    """Persist objective edit history entries.

    Expected keys per entry:
      - objective_id (str)
      - old_text (str)
      - new_text (str)
      - old_status (str|None)
      - new_status (str|None)
      - reason (str)
      - actor (str: 'user'|'peggy')
    """
    if not entries:
        return
    return await _backend().append_objective_history(user_id, workspace_id, entries)


async def delete_workspace(user_id: str, workspace_id: str) -> bool:
    return await _backend().delete_workspace(user_id, workspace_id)


async def record_export_audit(
    user_id: str, workspace_id: str | None, kind: str, nbytes: int
) -> None:
    try:
        await _backend().record_export_audit(user_id, workspace_id, kind, nbytes)
        from core.ai_event_log import record_export_event

        await record_export_event(workspace_id=workspace_id, kind=kind, nbytes=nbytes)
    except Exception:
        return None


async def record_ai_event(**kwargs) -> None:
    try:
        return await _backend().record_ai_event(**kwargs)
    except Exception:
        return None


async def list_ai_events(user_id: str, *, limit: int = 100) -> list[dict]:
    return await _backend().list_ai_events(user_id, limit=limit)


async def save_workflow_run(**kwargs) -> dict:
    return await _backend().save_workflow_run(**kwargs)


async def list_workflow_runs(user_id: str, workspace_id: str, workflow_type: str = "gap_analysis") -> list[dict]:
    return await _backend().list_workflow_runs(user_id, workspace_id, workflow_type)


async def get_workflow_run(user_id: str, run_id: str) -> dict | None:
    return await _backend().get_workflow_run(user_id, run_id)


async def delete_workflow_run(user_id: str, run_id: str) -> bool:
    return await _backend().delete_workflow_run(user_id, run_id)


async def delete_workflow_runs(user_id: str, workspace_id: str, workflow_type: str) -> int:
    return await _backend().delete_workflow_runs(user_id, workspace_id, workflow_type)


async def upsert_github_connection(user_id: str, access_token: str, token_scope: str, github_username: str) -> dict:
    return await _backend().upsert_github_connection(user_id, access_token, token_scope, github_username)


async def get_github_connection(user_id: str) -> dict | None:
    return await _backend().get_github_connection(user_id)


async def delete_github_connection(user_id: str) -> bool:
    return await _backend().delete_github_connection(user_id)


async def update_workspace_github(user_id: str, workspace_id: str, fields: dict) -> dict | None:
    return await _backend().update_workspace_github(user_id, workspace_id, fields)


async def get_study_design(user_id: str, workspace_id: str) -> dict | None:
    return await _backend().get_study_design(user_id, workspace_id)


async def patch_study_design(user_id: str, workspace_id: str, patch: dict) -> dict | None:
    merged = await _backend().patch_study_design(user_id, workspace_id, patch)
    if merged is not None and patch:
        from core.ai_event_log import record_save_event

        await record_save_event(workspace_id=workspace_id, sections=list(patch.keys()))
    return merged


async def get_project_admin(user_id: str, workspace_id: str) -> dict | None:
    return await _backend().get_project_admin(user_id, workspace_id)


async def upsert_project_admin(user_id: str, workspace_id: str, patch: dict) -> dict | None:
    return await _backend().upsert_project_admin(user_id, workspace_id, patch)


async def get_findings_summary(user_id: str, workspace_id: str) -> dict | None:
    return await _backend().get_findings_summary(user_id, workspace_id)


async def save_findings_summary(
    user_id: str,
    workspace_id: str,
    summary: str,
    points: list,
    source_count: int,
) -> dict:
    return await _backend().save_findings_summary(user_id, workspace_id, summary, points, source_count)


async def list_extractions(
    user_id: str,
    workspace_id: str,
    *,
    paper_id: int | None = None,
    module: str | None = None,
    status: str | None = None,
) -> list[dict]:
    return await _backend().list_extractions(
        user_id, workspace_id, paper_id=paper_id, module=module, status=status
    )


async def get_extraction(user_id: str, workspace_id: str, extraction_id: int) -> dict | None:
    return await _backend().get_extraction(user_id, workspace_id, extraction_id)


async def upsert_extraction(row: dict) -> dict:
    return await _backend().upsert_extraction(row)


async def patch_extraction(
    user_id: str,
    workspace_id: str,
    extraction_id: int,
    fields: dict,
) -> dict | None:
    return await _backend().patch_extraction(user_id, workspace_id, extraction_id, fields)


async def delete_extractions_for_paper(user_id: str, paper_id: int) -> int:
    return await _backend().delete_extractions_for_paper(user_id, paper_id)


async def list_calendar_events(user_id: str, workspace_id: str | None = None) -> list[dict]:
    return await _backend().list_calendar_events(user_id, workspace_id=workspace_id)


async def create_calendar_event(user_id: str, fields: dict) -> dict:
    return await _backend().create_calendar_event(user_id, fields)


async def update_calendar_event(user_id: str, event_id: str, fields: dict) -> dict | None:
    return await _backend().update_calendar_event(user_id, event_id, fields)


async def delete_calendar_event(user_id: str, event_id: str) -> bool:
    return await _backend().delete_calendar_event(user_id, event_id)


async def list_lab_book_entries(user_id: str, workspace_id: str) -> list[dict]:
    return await _backend().list_lab_book_entries(user_id, workspace_id)


async def create_lab_book_entry(user_id: str, workspace_id: str, fields: dict) -> dict:
    return await _backend().create_lab_book_entry(user_id, workspace_id, fields)


async def update_lab_book_entry(
    user_id: str, workspace_id: str, entry_id: str, fields: dict
) -> dict | None:
    return await _backend().update_lab_book_entry(user_id, workspace_id, entry_id, fields)


async def list_notices(user_id: str, workspace_id: str) -> list[dict]:
    return await _backend().list_notices(user_id, workspace_id)


async def insert_notice(user_id: str, workspace_id: str | None, paper_id: int | None, kind: str) -> None:
    return await _backend().insert_notice(user_id, workspace_id, paper_id, kind)


async def insert_agent_proposal(user_id: str, workspace_id: str, kind: str, payload: dict) -> dict:
    return await _backend().insert_agent_proposal(user_id, workspace_id, kind, payload)


async def list_agent_proposals(user_id: str, workspace_id: str) -> list[dict]:
    return await _backend().list_agent_proposals(user_id, workspace_id)


async def update_agent_proposal(user_id: str, proposal_id: str, status: str) -> dict | None:
    return await _backend().update_agent_proposal(user_id, proposal_id, status)


async def delete_lab_book_entry(user_id: str, workspace_id: str, entry_id: str) -> bool:
    return await _backend().delete_lab_book_entry(user_id, workspace_id, entry_id)


async def get_llm_settings(user_id: str) -> dict | None:
    return await _backend().get_llm_settings(user_id)


async def upsert_llm_settings(user_id: str, fields: dict) -> dict:
    return await _backend().upsert_llm_settings(user_id, fields)


async def get_ai_consent(user_id: str) -> dict | None:
    return await _backend().get_ai_consent(user_id)


async def upsert_ai_consent(user_id: str, acknowledged: bool) -> dict:
    return await _backend().upsert_ai_consent(user_id, acknowledged)


async def get_compute_profile(user_id: str, workspace_id: str | None) -> dict | None:
    return await _backend().get_compute_profile(user_id, workspace_id)


async def upsert_compute_profile(
    user_id: str, workspace_id: str | None, label: str, profile: dict
) -> dict:
    return await _backend().upsert_compute_profile(user_id, workspace_id, label, profile)


async def list_tool_mentions(user_id: str, workspace_id: str) -> list[dict]:
    return await _backend().list_tool_mentions(user_id, workspace_id)


async def upsert_tool_mention(user_id: str, workspace_id: str, paper_id: int, tool_id: str, **kwargs) -> dict:
    return await _backend().upsert_tool_mention(user_id, workspace_id, paper_id, tool_id, **kwargs)


async def get_analysis_route(user_id: str, workspace_id: str) -> dict | None:
    return await _backend().get_analysis_route(user_id, workspace_id)


async def replace_analysis_route(user_id: str, workspace_id: str, route: dict, steps: list[dict]) -> dict:
    return await _backend().replace_analysis_route(user_id, workspace_id, route, steps)


async def mark_analysis_routes_stale(user_id: str, workspace_id: str) -> None:
    return await _backend().mark_analysis_routes_stale(user_id, workspace_id)


async def list_analysis_runs(user_id: str, workspace_id: str) -> list[dict]:
    return await _backend().list_analysis_runs(user_id, workspace_id)


async def insert_analysis_run(user_id: str, workspace_id: str, fields: dict) -> dict:
    return await _backend().insert_analysis_run(user_id, workspace_id, fields)
