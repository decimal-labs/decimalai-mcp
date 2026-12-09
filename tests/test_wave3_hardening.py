"""Regression tests for thread-safe cache, env aliases, topic regex, and inspect scan limit."""

from __future__ import annotations

import threading

from decimalai_mcp import api, directory_api


def test_cache_thread_safe_under_concurrent_eviction():
    api.clear_cache()
    errors: list[Exception] = []

    def worker(tid: int) -> None:
        try:
            for i in range(40):
                val = api._cached("bundle", f"{tid}-{i}", lambda tid=tid, i=i: (tid, i))
                assert val == (tid, i)
        except Exception as exc:  # pragma: no cover - assertion target
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(t,)) for t in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    api.clear_cache()


def test_base_url_and_api_key_aliases(monkeypatch):
    monkeypatch.delenv("DECIMAL_API_URL", raising=False)
    monkeypatch.setenv("DECIMALAI_BASE_URL", "https://alt.example.com/")
    assert api._base_url() == "https://alt.example.com"

    monkeypatch.setenv("DECIMAL_BASE_URL", "https://primary-alias.example.com/")
    assert api._base_url() == "https://primary-alias.example.com"

    monkeypatch.delenv("DECIMAL_API_KEY", raising=False)
    monkeypatch.setenv("DECIMALAI_API_KEY", "dai_sk_alias")
    assert api._headers()["Authorization"] == "Bearer dai_sk_alias"


def test_topic_regex_allows_cpp_csharp_cicd():
    for topic in ("C++", "C#", "CI/CD", "C++ memory safety"):
        assert directory_api._match(topic, directory_api.TOPIC) == topic
    assert directory_api._match("https://evil.example", directory_api.TOPIC) is None


def test_inspect_skill_finds_exact_slug_beyond_top_8_and_accepts_long_slug(monkeypatch):
    import json
    import httpx

    long_slug = "a" * 120
    payload_items = [
        {"url_slug": f"other-{i}", "skill_safety": "passed", "benchmark_status": "not_measured"}
        for i in range(12)
    ] + [{"url_slug": long_slug, "skill_safety": "passed", "benchmark_status": "not_measured"}]

    seen_limits: list[str] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen_limits.append(req.url.params.get("limit", ""))
        return httpx.Response(200, content=json.dumps({"items": payload_items}).encode())

    monkeypatch.setattr(directory_api, "_transport", httpx.MockTransport(handler))
    page = directory_api.inspect_skill(long_slug)
    assert [r.slug for r in page.items] == [long_slug]
    assert seen_limits == ["50"]


def test_user_agents_match_package_version(monkeypatch):
    import json
    import httpx
    from decimalai_mcp import __version__

    assert api._headers()["User-Agent"].startswith(f"decimalai-mcp/{__version__}")

    seen_ua: list[str] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen_ua.append(req.headers.get("user-agent", ""))
        return httpx.Response(200, content=json.dumps({"items": []}).encode())

    monkeypatch.setattr(directory_api, "_transport", httpx.MockTransport(handler))
    directory_api._read({"q": "test", "limit": 1})
    assert seen_ua == [f"decimalai-directory-mcp/{__version__}"]
