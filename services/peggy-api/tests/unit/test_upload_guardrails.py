from __future__ import annotations

import asyncio
from pathlib import Path

import config
from core.store import file_store, qdrant_store
from core.store.qdrant_store import sanitize_llm_source_types


def test_sanitize_drops_sample_datasets():
    assert sanitize_llm_source_types(["literature", "sample_datasets"]) == ["literature"]
    assert sanitize_llm_source_types(["sample_datasets"]) == ["literature", "own_findings"]
    assert sanitize_llm_source_types(["project_documents", "literature"]) == ["literature"]
    assert sanitize_llm_source_types(None) == ["literature", "own_findings"]


def test_upsert_skips_sample_datasets():
    class Chunk:
        def __init__(self):
            self.chunk_id = "x"
            self.text = "secret table"
            self.metadata = {"source_type": "sample_datasets"}

    n = qdrant_store.upsert_chunks([Chunk()], source_type="sample_datasets", user_id="dev-user")
    assert n == 0


def test_local_file_store_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATABASE_URL", "")
    monkeypatch.setattr(config, "UPLOAD_DIR", str(tmp_path))
    key = asyncio.run(
        file_store.put_bytes(
            user_id="u1",
            workspace_id="w1",
            paper_id=9,
            filename="table.csv",
            data=b"a,b\n1,2\n",
            content_type="text/csv",
            source_type="literature",
        )
    )
    assert key.startswith("local:")
    data = asyncio.run(file_store.get_bytes(key))
    assert data == b"a,b\n1,2\n"
    assert (Path(tmp_path) / "u1" / "w1" / "corpus" / "table.csv").is_file()


def test_study_docs_path(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATABASE_URL", "")
    monkeypatch.setattr(config, "UPLOAD_DIR", str(tmp_path))
    key = asyncio.run(
        file_store.put_bytes(
            user_id="u1",
            workspace_id="w1",
            paper_id=3,
            filename="cohort.sav",
            data=b"sav",
            source_type="sample_datasets",
        )
    )
    assert "study_docs" in key
    assert (Path(tmp_path) / "u1" / "w1" / "study_docs" / "cohort.sav").is_file()


def test_get_bytes_falls_back_to_supabase_when_local_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATABASE_URL", "postgres://x")
    monkeypatch.setattr(config, "SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setattr(config, "SUPABASE_SERVICE_ROLE_KEY", "service-role")
    monkeypatch.setattr(config, "UPLOAD_DIR", str(tmp_path))

    async def fake_download(path: str) -> bytes:
        assert path == "w1/table.csv"
        return b"from-sb"

    monkeypatch.setattr(file_store, "_sb_download", fake_download)
    data = asyncio.run(file_store.get_bytes("local:w1/table.csv"))
    assert data == b"from-sb"


def test_normalize_strips_bucket_prefix(monkeypatch):
    monkeypatch.setattr(config, "STORAGE_BUCKET", "peggy-uploads")
    assert file_store._normalize_object_path("peggy-uploads/w1/brief.pdf") == "w1/brief.pdf"
    assert file_store._normalize_object_path("w1/brief.pdf") == "w1/brief.pdf"


def test_literature_lookup_includes_filename_only_path():
    paper = {
        "id": 9,
        "workspace_id": "w1",
        "original_filename": "brief.pdf",
        "source_type": "literature",
    }
    keys = file_store._legacy_object_keys("u1", paper)
    assert "w1/brief.pdf" in keys
    assert "w1/9_brief.pdf" in keys
    assert file_store._name_matches_paper("w1/brief.pdf", paper)
    assert file_store._name_matches_paper("w1/9_brief.pdf", paper)


def test_hosted_put_requires_storage_credentials(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATABASE_URL", "postgres://x")
    monkeypatch.setattr(config, "SUPABASE_URL", "")
    monkeypatch.setattr(config, "SUPABASE_SERVICE_ROLE_KEY", "")
    monkeypatch.setattr(config, "UPLOAD_DIR", str(tmp_path))
    try:
        asyncio.run(
            file_store.put_bytes(
                user_id="u1",
                workspace_id="w1",
                paper_id=1,
                filename="a.csv",
                data=b"x",
            )
        )
        assert False, "expected raise"
    except RuntimeError as e:
        assert "SUPABASE" in str(e)


def test_hosted_put_raises_when_storage_fails(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATABASE_URL", "postgres://x")
    monkeypatch.setattr(config, "SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setattr(config, "SUPABASE_SERVICE_ROLE_KEY", "service-role")
    monkeypatch.setattr(config, "UPLOAD_DIR", str(tmp_path))

    async def boom(*_a, **_k):
        raise RuntimeError("Supabase Storage upload failed (400)")

    monkeypatch.setattr(file_store, "_sb_upload", boom)
    try:
        asyncio.run(
            file_store.put_bytes(
                user_id="u1",
                workspace_id="w1",
                paper_id=1,
                filename="a.csv",
                data=b"x",
                source_type="sample_datasets",
            )
        )
        assert False, "expected raise"
    except RuntimeError as e:
        assert "Storage" in str(e) or "failed" in str(e).lower()


def test_migrate_legacy_path_and_delete(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATABASE_URL", "")
    monkeypatch.setattr(config, "UPLOAD_DIR", str(tmp_path))
    legacy = Path(tmp_path) / "u1" / "w1" / "4" / "old.pdf"
    legacy.parent.mkdir(parents=True)
    legacy.write_bytes(b"%PDF-legacy")
    paper = {
        "id": 4,
        "workspace_id": "w1",
        "original_filename": "old.pdf",
        "source_type": "literature",
        "content_type": "application/pdf",
        "storage_key": "local:u1/w1/4/old.pdf",
    }
    key, changed = asyncio.run(file_store.migrate_paper_bytes("u1", paper))
    assert changed
    assert key == "local:u1/w1/corpus/old.pdf"
    canonical = Path(tmp_path) / "u1" / "w1" / "corpus" / "old.pdf"
    assert canonical.read_bytes() == b"%PDF-legacy"
    assert not legacy.exists()
    asyncio.run(file_store.delete_paper_files("u1", {**paper, "storage_key": key}))
    assert not canonical.exists()
