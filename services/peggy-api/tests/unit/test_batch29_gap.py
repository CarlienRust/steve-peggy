from core.rag.workflows import _merge_source_lists


def test_merge_source_lists_dedupes_pmid():
    a = [{"pmid": "1", "title": "A"}]
    b = [{"pmid": "1", "title": "A dup"}, {"pmid": "2", "title": "B"}]
    merged = _merge_source_lists(a, b)
    assert len(merged) == 2
    assert merged[1]["pmid"] == "2"