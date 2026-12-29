import json

from zuno.memory import MemorySystem


def _seed(memory: MemorySystem):
    memory.save(
        "SHOP-101", "investigations",
        {"summary": "Checkout total off by one cent", "root_cause": "rounding in pricing service"},
        tags=["checkout", "rounding"],
    )
    memory.save(
        "SHOP-202", "investigations",
        {"summary": "Search shows deleted products", "root_cause": "index lag after delete"},
        tags=["search", "indexing"],
    )
    memory.save(
        "webhook-ordering", "patterns",
        {"description": "Payment webhook arrives before order commit"},
        tags=["payments", "webhooks"],
    )


def test_save_writes_json_files(tmp_path):
    memory = MemorySystem(memory_path=str(tmp_path))
    _seed(memory)

    file = tmp_path / "investigations" / "SHOP-101.json"
    assert file.exists()
    data = json.loads(file.read_text())
    assert data["key"] == "SHOP-101"
    assert data["tags"] == ["checkout", "rounding"]
    assert (tmp_path / "patterns" / "webhook-ordering.json").exists()


def test_search_ranks_relevant_entry_first(tmp_path):
    memory = MemorySystem(memory_path=str(tmp_path))
    _seed(memory)

    results = memory.search("checkout rounding")
    assert results
    assert results[0]["key"] == "SHOP-101"

    patterns = memory.search("webhook", type_filter="patterns")
    assert [r["key"] for r in patterns] == ["webhook-ordering"]


def test_load_all_reads_back_from_disk(tmp_path):
    _seed(MemorySystem(memory_path=str(tmp_path)))

    reloaded = MemorySystem(memory_path=str(tmp_path))
    reloaded.load_all()
    assert reloaded.total_entries() == 3
    assert reloaded.search("index lag")[0]["key"] == "SHOP-202"


def test_search_with_no_terms_returns_nothing(tmp_path):
    memory = MemorySystem(memory_path=str(tmp_path))
    _seed(memory)
    assert memory.search("") == []


def test_single_entry_is_searchable(tmp_path):
    mem = MemorySystem(str(tmp_path))
    mem.save("SHOP-1", "investigations", {"summary": "checkout fails with payment gateway timeout"}, tags=["payments"])
    results = mem.search("payment gateway timeout")
    assert results, "a lone memory entry should still be found"
