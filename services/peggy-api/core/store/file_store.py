"""Original upload bytes: local disk (solo) or private Supabase Storage (hosted)."""

from __future__ import annotations

import logging
import re
from pathlib import Path
from urllib.parse import quote

import httpx

import config

logger = logging.getLogger(__name__)

_SAFE_NAME = re.compile(r"[^A-Za-z0-9._-]+")


def supabase_storage_ready() -> bool:
    return bool(config.SUPABASE_URL and config.SUPABASE_SERVICE_ROLE_KEY)


def uses_supabase_storage() -> bool:
    return bool(config.DATABASE_URL) and supabase_storage_ready()


_ADMIN_TYPES = frozenset({"ethics_documents", "project_documents"})
_CORPUS_TYPES = frozenset({"literature", "own_findings"})
_STUDY_DOC_TYPES = frozenset({"sample_datasets"})
_LEGACY_STUDY_DOC_TYPES = _STUDY_DOC_TYPES | _ADMIN_TYPES


def _folder_for_source_type(source_type: str) -> str:
    if source_type in _ADMIN_TYPES:
        return "admin"
    if source_type in _STUDY_DOC_TYPES:
        return "study_docs"
    return "corpus"


def platform_object_path(slug: str) -> str:
    safe = _SAFE_NAME.sub("_", (slug or "file").strip())[:180] or "file"
    return f"platform/{safe}"


def storage_object_path(
    user_id: str | None,
    workspace_id: str | None,
    paper_id: int,
    filename: str,
    source_type: str = "literature",
) -> str:
    """Object key inside bucket peggy-uploads.

    `{user_id}/{workspace_id}/admin|corpus|study_docs/{filename}`
    Platform library: `platform/{slug}` via platform_object_path().
    """
    safe = _SAFE_NAME.sub("_", (filename or "upload").strip())[:180] or "upload"
    uid = (user_id or "none").strip() or "none"
    project = (workspace_id or "none").strip() or "none"
    folder = _folder_for_source_type(source_type)
    _ = paper_id
    return f"{uid}/{project}/{folder}/{safe}"


def _local_root() -> Path:
    root = Path(config.UPLOAD_DIR)
    root.mkdir(parents=True, exist_ok=True)
    return root


def _write_local(key: str, data: bytes) -> Path:
    path = _local_root() / key
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


async def put_bytes(
    *,
    user_id: str,
    workspace_id: str | None,
    paper_id: int,
    filename: str,
    data: bytes,
    content_type: str | None = None,
    source_type: str = "literature",
) -> str:
    key = storage_object_path(user_id, workspace_id, paper_id, filename, source_type)
    _write_local(key, data)
    if config.DATABASE_URL:
        if not supabase_storage_ready():
            raise RuntimeError(
                "Hosted uploads need SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY "
                "so files survive API restarts. Set both on the API host."
            )
        await _sb_upload(key, data, content_type or "application/octet-stream")
        return f"sb:{key}"
    return f"local:{key}"


async def get_bytes(storage_key: str) -> bytes:
    _kind, key = _split_key(storage_key)
    local_path = _local_root() / key
    if local_path.is_file():
        return local_path.read_bytes()
    if supabase_storage_ready():
        data = await _sb_download(key)
        try:
            _write_local(key, data)
        except Exception:
            pass
        return data
    raise FileNotFoundError(key)


def _legacy_object_keys(user_id: str, paper: dict) -> list[str]:
    name = paper.get("original_filename") or "upload"
    safe = _SAFE_NAME.sub("_", str(name).strip())[:180] or "upload"
    pid = int(paper["id"])
    ws = paper.get("workspace_id") or "none"
    uid = user_id or "none"
    st = paper.get("source_type") or "literature"
    folder = _folder_for_source_type(st)
    prefixed = f"{pid}_{safe}"
    keys = [
        f"{uid}/{ws}/{folder}/{safe}",
        f"{user_id}/{ws}/{pid}/{safe}",
        f"{ws}/{prefixed}",
        f"{ws}/{safe}",
        f"{ws}/{pid}/{safe}",
        f"{ws}/study_docs/{prefixed}",
        f"{ws}/study_docs/{safe}",
        f"{ws}/study_docs/{pid}/{safe}",
    ]
    if st in _LEGACY_STUDY_DOC_TYPES:
        keys.append(f"{ws}/{safe}")
    return keys


def canonical_object_path(paper: dict, user_id: str | None = None) -> str:
    name = paper.get("original_filename") or "upload"
    st = paper.get("source_type") or "literature"
    uid = user_id or paper.get("user_id")
    return storage_object_path(uid, paper.get("workspace_id"), int(paper["id"]), str(name), st)


def is_canonical_storage_key(storage_key: str | None, paper: dict, user_id: str | None = None) -> bool:
    if not storage_key:
        return False
    return _split_key(str(storage_key))[1] == canonical_object_path(paper, user_id)


async def get_paper_bytes(user_id: str, paper: dict) -> bytes:
    storage_key = paper.get("storage_key")
    stored_path = ""
    if storage_key:
        try:
            return await get_bytes(str(storage_key))
        except FileNotFoundError:
            stored_path = _normalize_object_path(_split_key(str(storage_key))[1])
    keys = [canonical_object_path(paper, user_id), *_legacy_object_keys(user_id, paper)]
    if stored_path:
        keys.insert(0, stored_path)
    seen: set[str] = set()
    unique_keys: list[str] = []
    for key in keys:
        if key in seen:
            continue
        seen.add(key)
        unique_keys.append(key)
    for key in unique_keys:
        local_path = _local_root() / key
        if local_path.is_file():
            return local_path.read_bytes()
        if supabase_storage_ready():
            try:
                return await _sb_download(key)
            except FileNotFoundError:
                pass
    listed = await _list_candidate_keys(user_id, paper)
    for key in listed:
        if key in seen:
            continue
        local_path = _local_root() / key
        if local_path.is_file():
            return local_path.read_bytes()
        if supabase_storage_ready():
            try:
                return await _sb_download(key)
            except FileNotFoundError:
                pass
    legacy_dir = _local_root() / str(user_id) / str(paper.get("workspace_id") or "none") / str(int(paper["id"]))
    if legacy_dir.is_dir():
        files = [p for p in legacy_dir.iterdir() if p.is_file()]
        if files:
            return files[0].read_bytes()
    raise FileNotFoundError("Original file not stored")


async def migrate_paper_bytes(user_id: str, paper: dict) -> tuple[str | None, bool]:
    """Copy bytes onto the current path. Returns (storage_key, changed)."""
    if is_canonical_storage_key(paper.get("storage_key"), paper, user_id):
        try:
            await get_bytes(str(paper["storage_key"]))
            return str(paper["storage_key"]), False
        except FileNotFoundError:
            pass
    try:
        data = await get_paper_bytes(user_id, paper)
    except FileNotFoundError:
        return None, False
    new_key = await put_bytes(
        user_id=user_id,
        workspace_id=paper.get("workspace_id"),
        paper_id=int(paper["id"]),
        filename=str(paper.get("original_filename") or "upload"),
        data=data,
        content_type=paper.get("content_type"),
        source_type=paper.get("source_type") or "literature",
    )
    old = paper.get("storage_key")
    new_path = _split_key(new_key)[1]
    if old and _split_key(str(old))[1] != new_path:
        await delete_bytes(str(old))
    for key in _legacy_object_keys(user_id, paper):
        if key != new_path:
            await delete_bytes(f"local:{key}")
            if uses_supabase_storage():
                await delete_bytes(f"sb:{key}")
    legacy_dir = _local_root() / str(user_id) / str(paper.get("workspace_id") or "none") / str(int(paper["id"]))
    if legacy_dir.is_dir():
        for p in list(legacy_dir.iterdir()):
            if p.is_file():
                try:
                    p.unlink()
                except OSError:
                    pass
        try:
            legacy_dir.rmdir()
        except OSError:
            pass
    return new_key, True


async def delete_paper_files(user_id: str, paper: dict) -> None:
    keys = []
    if paper.get("storage_key"):
        keys.append(str(paper["storage_key"]))
    canon = canonical_object_path(paper, user_id)
    keys.append(f"local:{canon}")
    if uses_supabase_storage():
        keys.append(f"sb:{canon}")
    for key in _legacy_object_keys(user_id, paper):
        keys.append(f"local:{key}")
        if uses_supabase_storage():
            keys.append(f"sb:{key}")
    seen = set()
    for k in keys:
        if k in seen:
            continue
        seen.add(k)
        await delete_bytes(k)
    legacy_dir = _local_root() / str(user_id) / str(paper.get("workspace_id") or "none") / str(int(paper["id"]))
    if legacy_dir.is_dir():
        for p in list(legacy_dir.iterdir()):
            if p.is_file():
                try:
                    p.unlink()
                except OSError:
                    pass
        try:
            legacy_dir.rmdir()
        except OSError:
            pass


async def delete_bytes(storage_key: str | None) -> None:
    if not storage_key:
        return
    kind, key = _split_key(storage_key)
    try:
        if kind == "sb":
            await _sb_delete(key)
            path = _local_root() / key
            if path.is_file():
                path.unlink()
            return
        path = _local_root() / key
        if path.is_file():
            path.unlink()
        if uses_supabase_storage():
            await _sb_delete(key)
    except Exception:
        logger.warning("file_store delete failed for %s", kind)


def _split_key(storage_key: str) -> tuple[str, str]:
    if storage_key.startswith("sb:"):
        return "sb", storage_key[3:]
    if storage_key.startswith("local:"):
        return "local", storage_key[6:]
    return "local", storage_key


def _sb_headers(extra: dict | None = None) -> dict[str, str]:
    key = config.SUPABASE_SERVICE_ROLE_KEY
    headers = {
        "Authorization": f"Bearer {key}",
        "apikey": key,
    }
    if extra:
        headers.update(extra)
    return headers


def _sb_base() -> str:
    return f"{config.SUPABASE_URL.rstrip('/')}/storage/v1"


def _normalize_object_path(object_path: str) -> str:
    path = (object_path or "").lstrip("/")
    bucket = (config.STORAGE_BUCKET or "").strip().strip("/")
    if bucket and (path == bucket or path.startswith(bucket + "/")):
        path = path[len(bucket) :].lstrip("/")
    return path


def _object_url(object_path: str, *, authenticated: bool = False) -> str:
    encoded = quote(_normalize_object_path(object_path), safe="/")
    kind = "object/authenticated" if authenticated else "object"
    return f"{_sb_base()}/{kind}/{config.STORAGE_BUCKET}/{encoded}"


async def _ensure_bucket(client: httpx.AsyncClient) -> None:
    bucket = config.STORAGE_BUCKET
    r = await client.get(f"{_sb_base()}/bucket/{bucket}", headers=_sb_headers())
    if r.status_code == 200:
        return
    created = await client.post(
        f"{_sb_base()}/bucket",
        headers=_sb_headers({"Content-Type": "application/json"}),
        json={"id": bucket, "name": bucket, "public": False},
    )
    if created.status_code >= 400 and created.status_code != 409:
        logger.warning("Could not create Storage bucket %s (%s)", bucket, created.status_code)


async def _sb_upload(object_path: str, data: bytes, content_type: str) -> None:
    async with httpx.AsyncClient(timeout=60.0) as client:
        await _ensure_bucket(client)
        url = _object_url(object_path)
        headers = _sb_headers({"Content-Type": content_type, "x-upsert": "true"})
        r = await client.put(url, headers=headers, content=data)
        if r.status_code >= 400:
            r = await client.post(url, headers=headers, content=data)
        if r.status_code >= 400:
            detail = (r.text or "")[:240]
            logger.error("Supabase Storage upload failed %s %s", r.status_code, detail)
            raise RuntimeError(f"Supabase Storage upload failed ({r.status_code}): {detail}")


def _name_matches_paper(object_name: str, paper: dict) -> bool:
    safe = _SAFE_NAME.sub("_", str(paper.get("original_filename") or "upload").strip())[:180] or "upload"
    pid = str(int(paper["id"]))
    name = object_name.replace("\\", "/").split("/")[-1]
    if name == safe or object_name.endswith("/" + safe):
        return True
    if name.startswith(pid + "_") or f"/{pid}_" in object_name or f"/{pid}/" in f"/{object_name}":
        return True
    return False


async def _list_candidate_keys(user_id: str, paper: dict) -> list[str]:
    ws = str(paper.get("workspace_id") or "none")
    uid = user_id or "none"
    prefixes = [
        f"{uid}/{ws}/corpus/",
        f"{uid}/{ws}/admin/",
        f"{uid}/{ws}/study_docs/",
        f"{ws}/",
        f"{user_id}/{ws}/",
    ]
    found: list[str] = []
    root = _local_root()
    for prefix in prefixes:
        folder = root / prefix.rstrip("/")
        if folder.is_dir():
            for path in folder.rglob("*"):
                if not path.is_file():
                    continue
                rel = str(path.relative_to(root)).replace("\\", "/")
                if _name_matches_paper(rel, paper):
                    found.append(rel)
    if supabase_storage_ready():
        for prefix in prefixes:
            for name in await _sb_list(prefix):
                full = f"{prefix}{name}" if not str(name).startswith(prefix) else str(name)
                if _name_matches_paper(full, paper) and full not in found:
                    found.append(full)
    return found


async def _sb_list_page(prefix: str, offset: int) -> list[dict]:
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            r = await client.post(
                f"{_sb_base()}/object/list/{config.STORAGE_BUCKET}",
                headers=_sb_headers({"Content-Type": "application/json"}),
                json={"prefix": prefix, "limit": 100, "offset": offset},
            )
            if r.status_code >= 400:
                return []
            rows = r.json()
            return rows if isinstance(rows, list) else []
    except Exception:
        return []


async def _sb_list(prefix: str) -> list[str]:
    """Full object keys under prefix, including nested folders."""
    found: list[str] = []
    offset = 0
    while True:
        rows = await _sb_list_page(prefix, offset)
        if not rows:
            break
        for row in rows:
            if isinstance(row, str):
                name = row
                is_folder = False
            elif isinstance(row, dict) and row.get("name"):
                name = str(row["name"])
                is_folder = row.get("id") is None
            else:
                continue
            full = name if str(name).startswith(prefix) else f"{prefix}{name}"
            if is_folder:
                nested = full if full.endswith("/") else f"{full}/"
                found.extend(await _sb_list(nested))
            else:
                found.append(full)
        if len(rows) < 100:
            break
        offset += 100
    return found


async def _sb_download(object_path: str) -> bytes:
    path = _normalize_object_path(object_path)
    async with httpx.AsyncClient(timeout=60.0) as client:
        last_status = 0
        for authenticated in (False, True):
            url = _object_url(path, authenticated=authenticated)
            r = await client.get(url, headers=_sb_headers())
            last_status = r.status_code
            if r.status_code < 400:
                return r.content
        logger.warning("Supabase Storage download failed %s for %s", last_status, path)
        raise FileNotFoundError(path)


async def _sb_delete(object_path: str) -> None:
    async with httpx.AsyncClient(timeout=30.0) as client:
        url = _object_url(object_path)
        await client.delete(url, headers=_sb_headers())
