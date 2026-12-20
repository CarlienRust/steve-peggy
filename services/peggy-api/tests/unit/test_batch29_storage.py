from core.store import file_store


def test_storage_object_paths_batch29():
    key = file_store.storage_object_path("user-1", "ws-1", 3, "paper.pdf", "literature")
    assert key == "user-1/ws-1/corpus/paper.pdf"
    admin = file_store.storage_object_path("user-1", "ws-1", 1, "consent.pdf", "ethics_documents")
    assert admin.endswith("/admin/consent.pdf")
    study = file_store.storage_object_path("user-1", "ws-1", 2, "data.csv", "sample_datasets")
    assert study.endswith("/study_docs/data.csv")
    assert file_store.platform_object_path("ethics-guide.pdf") == "platform/ethics-guide.pdf"