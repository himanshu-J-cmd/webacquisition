from shared.cache_keys import (
    action_hash,
    l1_key,
    l1_storage_path,
    l2_key,
    normalize_cache_context,
    resolve_cache_context,
    sanitize_path_segment,
)


def test_sanitize_and_normalize():
    assert sanitize_path_segment("a/b:c") == "a_b_c"
    assert sanitize_path_segment("  ") == "_"
    assert normalize_cache_context(None) is None
    assert normalize_cache_context({}) is None
    assert normalize_cache_context({"b": 1, "a": 2}) == {"a": 2, "b": 1}


def test_resolve_cache_context_prefers_parsed():
    assert resolve_cache_context({"cache_context": "nope"}, parsed_context={"oem": "kia"})["oem"] == "kia"
    assert resolve_cache_context({"cache_context": {"oem": "mazda"}})["oem"] == "mazda"
    assert resolve_cache_context({}, parsed_context=None) is None


def test_l1_key_structured_and_legacy():
    ctx = {
        "oem": "kia",
        "cache_period": "aug-2026",
        "make": "Kia",
        "model": "CARNIVAL(KA4)",
        "year": "2022",
        "engine": "G 3.5",
        "group": "tsb",
        "path": ["Kia", "Fuel System", "leaf"],
        "node_id": "ID_1",
        "step_id": "click",
        "page": 2,
    }
    path = l1_key("https://x", {}, cache_context=ctx)
    assert path.startswith("kia/aug-2026/")
    assert path.endswith("ID_1_click_p2.json")
    assert "leaf" in path
    legacy = l1_key("https://x", {"a": 1}, action_hash="ab")
    assert len(legacy) == 64


def test_l2_and_action_hash():
    assert l2_key("openai", "gpt", "1", "p", "c").endswith(".json")
    assert len(action_hash([{"type": "click"}])) == 16
    assert l1_storage_path({"oem": "kia", "step_id": "s"}).startswith("kia/")
