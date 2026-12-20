"""Metadata-only audit rows (no prompt or response text)."""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)


async def record_llm_event(*, char_count: int, action: str = "complete", model: str | None = None) -> None:
    from core.safety.policy import CLASS_B, policy_privacy_mode

    await _record(
        kind="llm",
        action=action,
        char_count=char_count,
        data_class=CLASS_B,
        privacy_mode=policy_privacy_mode(),
        model=model,
        saved=False,
        saved_to=None,
    )


async def record_blocked_llm(*, action: str, char_count: int = 0) -> None:
    from core.safety.policy import CLASS_B, policy_privacy_mode, policy_user_id

    await _record(
        kind="blocked",
        action=action,
        char_count=char_count,
        data_class=CLASS_B,
        privacy_mode=policy_privacy_mode(),
        model=None,
        saved=False,
        saved_to=None,
    )


async def record_save_event(*, workspace_id: str, sections: list[str]) -> None:
    from core.safety.policy import CLASS_B, policy_privacy_mode

    label = ",".join(sections[:8])[:200]
    await _record(
        kind="save",
        action="study_design_patch",
        char_count=0,
        data_class=CLASS_B,
        privacy_mode=policy_privacy_mode(),
        model=None,
        saved=True,
        saved_to=f"study_design:{label}" if label else "study_design",
        workspace_id=workspace_id,
    )


async def record_export_event(*, workspace_id: str | None, kind: str, nbytes: int) -> None:
    from core.safety.policy import CLASS_D, policy_privacy_mode

    await _record(
        kind="export",
        action=kind,
        char_count=nbytes,
        data_class=CLASS_D,
        privacy_mode=policy_privacy_mode(),
        model=None,
        saved=True,
        saved_to=kind,
        workspace_id=workspace_id,
    )


async def _record(
    *,
    kind: str,
    action: str,
    char_count: int,
    data_class: str | None,
    privacy_mode: str | None,
    model: str | None,
    saved: bool,
    saved_to: str | None,
    workspace_id: str | None = None,
) -> None:
    from core.safety.policy import policy_user_id
    from core.store import catalog

    user_id = policy_user_id() or ""
    if not user_id:
        return
    try:
        await catalog.record_ai_event(
            user_id=user_id,
            workspace_id=workspace_id,
            kind=kind,
            action=action,
            data_class=data_class,
            privacy_mode=privacy_mode,
            model=model,
            char_count=char_count,
            saved=saved,
            saved_to=saved_to,
        )
    except Exception:
        logger.debug("ai_event_log skipped", exc_info=True)