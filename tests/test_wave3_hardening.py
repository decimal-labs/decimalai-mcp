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


def test_serve_http_refuses_decimalai_api_key_alias(monkeypatch, capsys):
    import pytest

    pytest.importorskip("mcp")
    from decimalai_mcp import server as srv

    for env_name in ("DECIMAL_API_KEY", "DECIMALAI_API_KEY"):
        monkeypatch.delenv("DECIMAL_API_KEY", raising=False)
        monkeypatch.delenv("DECIMALAI_API_KEY", raising=False)
        monkeypatch.setenv(env_name, "dai_sk_secret_should_not_leak")
        with pytest.raises(SystemExit) as exc:
            srv.serve_http()
        assert exc.value.code == 2
        err = capsys.readouterr().err
        assert "refusing to serve over HTTP" in err
        assert "dai_sk_secret_should_not_leak" not in err


def test_api_tools_format_http_errors_without_raising(monkeypatch):
    import json
    import httpx

    api.clear_cache()
    monkeypatch.setenv("DECIMAL_API_KEY", "dai_sk_never_echo")

    def make_status(code: int, detail: str = ""):
        body = json.dumps({"detail": detail}).encode() if detail else b""
        return httpx.MockTransport(lambda req: httpx.Response(code, content=body, request=req))

    monkeypatch.setattr(api, "_transport", make_status(401, "invalid key"))
    out_401 = api.search_skills("pdf")
    assert "HTTP 401" in out_401 and "dai_sk_never_echo" not in out_401

    monkeypatch.setattr(api, "_transport", make_status(422, "invalid sort value"))
    out_422 = api.search_skills("pdf", sort="bogus")
    assert "HTTP 422" in out_422 and "invalid sort value" in out_422

    def timeout_handler(req: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=req)

    monkeypatch.setattr(api, "_transport", httpx.MockTransport(timeout_handler))
    assert "Timed out" in api.get_skill("demo-skill")
    assert "Timed out" in api.get_leaderboard()
    files_err = api.get_skill_files("demo-skill")
    assert len(files_err) == 1 and "Timed out" in files_err[0]
    api.clear_cache()
