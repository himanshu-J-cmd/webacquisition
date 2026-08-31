import pytest
from orchestrator.cache.l1_cache import L1Cache, DEFAULT_L1_TTL_SECONDS
from orchestrator.cache.cache_policy import CachePolicy
from orchestrator.cache.backends.local_fs import LocalFSBackend
from shared.cache_keys import l1_key, l1_storage_path, resolve_cache_context, current_cache_period
from shared.types import ExtractedDocument, CacheMode
from shared.exceptions import CacheMissError


@pytest.fixture
def tmp_backend(tmp_path):
    return LocalFSBackend(base_dir=str(tmp_path))


@pytest.mark.asyncio
async def test_l1_miss_returns_none(tmp_backend):
    cache = L1Cache(tmp_backend)
    result = await cache.get("https://example.com", {}, [])
    assert result is None


@pytest.mark.asyncio
async def test_l1_set_and_get(tmp_backend):
    cache = L1Cache(tmp_backend)
    doc = ExtractedDocument(
        markdown="# Hello",
        html="<html>Hello</html>",
        source_url="https://example.com",
        fetched_at="",
    )
    await cache.set("https://example.com", {}, [], doc)
    result = await cache.get("https://example.com", {}, [])
    assert result is not None
    assert result.markdown == "# Hello"
    assert result.html == "<html>Hello</html>"
    assert result.cached is True
    assert result.cache_tier == "L1"
    assert result.fetched_at  # stamped on write


@pytest.mark.asyncio
async def test_l1_stores_plaintext_by_default(tmp_backend, tmp_path):
    cache = L1Cache(tmp_backend, encrypt=False)
    doc = ExtractedDocument(
        html="<div id='panel'>leaf</div>",
        source_url="https://example.com",
        fetched_at="2026-01-01T00:00:00Z",
    )
    await cache.set("https://example.com", {"formats": ["html"]}, [], doc)
    raw = next(tmp_path.glob("*.cache")).read_text(encoding="utf-8")
    assert "<div id='panel'>leaf</div>" in raw
    assert "_encrypted_cache" not in raw


@pytest.mark.asyncio
async def test_cache_context_isolates_same_actions(tmp_backend):
    """Same selectors/actions, different path context → separate cache entries."""
    cache = L1Cache(tmp_backend)
    actions = [{"type": "click", "selector": ".toc-item"}]
    params = {"formats": ["html"], "schema": None}
    url = "https://spa.example.com/viewer"

    doc_a = ExtractedDocument(
        html="<html>category-A</html>",
        source_url=url,
        fetched_at="2026-01-01T00:00:00Z",
        action_results=["OK:A"],
    )
    doc_b = ExtractedDocument(
        html="<html>category-B</html>",
        source_url=url,
        fetched_at="2026-01-01T00:00:00Z",
        action_results=["OK:B"],
    )
    ctx_a = {
        "oem": "kia",
        "cache_period": "jun-2026",
        "make": "Kia",
        "year": "2022",
        "path": ["Engine", "A"],
        "node_id": "1",
        "step_id": "visit",
    }
    ctx_b = {
        "oem": "kia",
        "cache_period": "jun-2026",
        "make": "Kia",
        "year": "2022",
        "path": ["Engine", "B"],
        "node_id": "2",
        "step_id": "visit",
    }

    await cache.set(url, params, actions, doc_a, cache_context=ctx_a)
    await cache.set(url, params, actions, doc_b, cache_context=ctx_b)

    hit_a = await cache.get(url, params, actions, cache_context=ctx_a)
    hit_b = await cache.get(url, params, actions, cache_context=ctx_b)
    assert hit_a is not None and hit_a.html == "<html>category-A</html>"
    assert hit_b is not None and hit_b.html == "<html>category-B</html>"
    assert hit_a.action_results == ["OK:A"]


@pytest.mark.asyncio
async def test_cache_context_ignores_action_script_churn(tmp_backend):
    cache = L1Cache(tmp_backend)
    url = "https://spa.example.com/viewer"
    params = {"formats": ["html"], "schema": None}
    ctx = {
        "oem": "kia",
        "cache_period": "jun-2026",
        "path": ["Fuel"],
        "node_id": "S1",
        "step_id": "visit",
    }
    doc = ExtractedDocument(
        html="<html>fuel</html>",
        source_url=url,
        fetched_at="2026-01-01T00:00:00Z",
    )
    actions_v1 = [{"type": "js_eval", "script": "window.__si_cmd__={wait:100}", "timeout_ms": 5000}]
    actions_v2 = [{"type": "js_eval", "script": "window.__si_cmd__={wait:999}", "timeout_ms": 9000}]

    await cache.set(url, params, actions_v1, doc, cache_context=ctx)
    hit = await cache.get(url, params, actions_v2, cache_context=ctx)
    assert hit is not None
    assert hit.html == "<html>fuel</html>"


def test_l1_key_with_and_without_context():
    params = {"formats": ["html"]}
    legacy = l1_key("https://a.com", params, action_hash="abcd")
    ctx = {
        "oem": "kia",
        "cache_period": "jun-2026",
        "make": "Kia",
        "model": "CARNIVAL(KA4)",
        "year": "2022",
        "engine": "G 3.5 GDI",
        "group": "SHOP",
        "path": ["Engine", "Fuel", "Injector"],
        "node_id": "S_1234",
        "step_id": "visit",
    }
    with_ctx = l1_key("https://a.com", params, action_hash="abcd", cache_context=ctx)
    assert legacy != with_ctx
    assert with_ctx == (
        "kia/jun-2026/Kia/CARNIVAL(KA4)/2022/G 3.5 GDI/SHOP/Engine/Fuel/Injector/S_1234_visit.json"
    )
    # Same context, different action_hash → same path when context present
    assert with_ctx == l1_key(
        "https://a.com",
        params,
        action_hash="zzzz",
        cache_context=ctx,
    )


def test_resolve_cache_context_prefers_raw_body_when_model_empty():
    raw = {"cache_context": {"oem": "kia", "step_id": "visit", "make": "Kia"}}
    assert resolve_cache_context(raw, parsed_context=None) == raw["cache_context"]


def test_l1_storage_path_month_year_partition():
    path = l1_storage_path(
        {
            "oem": "kia",
            "cache_period": "jun-2026",
            "path": ["Fuel"],
            "node_id": "S1",
            "step_id": "visit",
        }
    )
    assert path == "kia/jun-2026/Fuel/S1_visit.json"


def test_l1_storage_path_skips_duplicate_vehicle_segments_in_path():
    """path[] must be TOC segments only — not model/year/engine repeated from fields."""
    path = l1_storage_path(
        {
            "oem": "kia",
            "cache_period": "jul-2026",
            "make": "Kia",
            "model": "CARNIVAL(KA4)",
            "year": "2022",
            "engine": "G 3.5 GDI LAMBDA III",
            "group": "SHOP",
            "path": ["CARNIVAL(KA4)", "2022", "G 3.5 GDI LAMBDA III"],
            "node_id": "",
            "step_id": "viewer_nav",
        }
    )
    assert path == (
        "kia/jul-2026/Kia/CARNIVAL(KA4)/2022/G 3.5 GDI LAMBDA III/SHOP/node_viewer_nav.json"
    )


def test_current_cache_period_format():
    period = current_cache_period()
    assert period == period.lower()
    assert "-" in period
    parts = period.split("-")
    assert len(parts) == 2
    assert len(parts[1]) == 4


def test_default_ttl_is_ninety_days():
    assert DEFAULT_L1_TTL_SECONDS == 90 * 24 * 3600


@pytest.mark.asyncio
async def test_cache_only_raises_on_miss(tmp_backend):
    cache = L1Cache(tmp_backend)
    with pytest.raises(CacheMissError):
        await cache.require("https://missing.com", {}, [])


@pytest.mark.asyncio
async def test_l1_path_key_creates_nested_dirs(tmp_backend, tmp_path):
    cache = L1Cache(tmp_backend)
    ctx = {
        "oem": "kia",
        "cache_period": "jul-2026",
        "make": "Kia",
        "model": "CARNIVAL(KA4)",
        "year": "2022",
        "step_id": "visit",
        "node_id": "S1",
    }
    doc = ExtractedDocument(
        html="<html>leaf</html>",
        source_url="https://example.com",
        fetched_at="2026-01-01T00:00:00Z",
    )
    await cache.set("https://example.com", {"formats": ["html"]}, [], doc, cache_context=ctx)
    nested = tmp_path / "kia" / "jul-2026" / "Kia" / "CARNIVAL(KA4)" / "2022" / "S1_visit.json"
    assert nested.is_file()
    assert "<html>leaf</html>" in nested.read_text(encoding="utf-8")


def test_cache_policy_normal():
    p = CachePolicy(CacheMode.normal)
    assert p.use_l1 and p.write_l1
    assert not p.use_l2 and not p.write_l2
    assert not p.cache_only


def test_cache_policy_skip_l1():
    p = CachePolicy(CacheMode.skip_l1)
    assert not p.use_l1
    assert not p.use_l2


def test_cache_policy_cache_only():
    p = CachePolicy(CacheMode.cache_only)
    assert p.cache_only
    assert not p.write_l1 and not p.write_l2


def test_cache_policy_write_only():
    p = CachePolicy(CacheMode.write_only)
    assert not p.use_l1
    assert p.write_l1
    assert not p.cache_only
