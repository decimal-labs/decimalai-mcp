"""Offline tests for the separate directory-only MCP tool contract."""

from __future__ import annotations

import json

import httpx
import pytest

from decimalai_mcp import directory_api as api


def item(slug="python-testing", **fields):
    value = {
        "url_slug": slug, "skill_safety": "passed", "category": "testing", "rank": 1,
        "effectiveness": {
            "skill_score": 0.75,
            "score_components": {"provisional": True, "legs": 1},
        },
        "benchmark_summary": {
            "completed_at": "2026-10-01T00:00:00Z", "benchmark_model": "example-model",
            "lift_cases": 20, "pass_rate_delta_pts": 10, "lift_pass_rate_pct": 80,
            "regressed_cases": 0, "tokens_delta_pct": -12,
        },
    }
    value.update(fields)
    return value


@pytest.fixture
def mock_catalog(monkeypatch):
    def setup(items=None, *, status=200, content=None, headers=None):
        requests = []

        def handler(request):
            requests.append(request)
            if content is not None:
                return httpx.Response(status, content=content, headers=headers)
            return httpx.Response(status, json={"items": items or []}, headers=headers)

        monkeypatch.setattr(api, "_transport", httpx.MockTransport(handler))
        return requests

    return setup


def test_search_is_fixed_anonymous_read_only_and_metadata_only(mock_catalog, monkeypatch):
    monkeypatch.setenv("DECIMAL_API_KEY", "local-test-value")
    monkeypatch.setenv("DECIMAL_API_URL", "https://unused.example")
    requests = mock_catalog([
        item(description="UNTRUSTED_DESCRIPTION", body_markdown="UNTRUSTED_BODY",
             attachments=["UNTRUSTED_ATTACHMENT"], source_url="https://unused.example"),
        item("blocked-skill", skill_safety="blocked"),
        item("caution-skill", skill_safety="caution"),
        item("unreviewed-skill", skill_safety="unreviewed"),
        item("unknown-skill", skill_safety=None),
        item("invalid slug"),
        item("python-testing"),
    ])
    page = api.search("python testing")
    assert len(requests) == 1
    request = requests[0]
    assert request.method == "GET"
    assert request.url.host == "api.decimal.ai"
    assert request.url.path == "/api/v1/registry/skills"
    assert request.url.params["q"] == "python testing"
    assert request.url.params["include_unsafe"] == "false"
    assert "authorization" not in request.headers
    assert "cookie" not in request.headers
    assert [r.slug for r in page.items] == ["python-testing"]
    row = page.items[0]
    assert row.evidence_url == "https://app.decimal.ai/skills/python-testing"
    assert row.skill_score_out_of_100 == 75
    assert row.provisional is True
    assert row.benchmark.lift_percentage_points == 10
    assert row.benchmark.regressed_cases == 0
    assert "UNTRUSTED_" not in page.model_dump_json()
    assert "unused.example" not in page.model_dump_json()


def test_missing_and_pre_august_evidence_not_invented(mock_catalog):
    mock_catalog([
        item("older", benchmark_summary={"completed_at": "2026-07-31", "pass_rate_delta_pts": 50}),
        item("new", effectiveness={}, benchmark_summary={}),
        item("withheld", benchmark_summary={
            "completed_at": "2026-09-01", "lift_cases": 20,
            "pass_rate_delta_pts": 99, "lift_pass_rate_pct": 99,
            "lift_withheld_reason": "underpowered",
        }),
        item("zero", benchmark_summary={
            "completed_at": "2026-09-01", "lift_cases": 10,
            "pass_rate_delta_pts": 0, "lift_pass_rate_pct": 40, "regressed_cases": 0,
        }),
    ])
    older, new, withheld, zero = api.search("documentation").items
    assert older.benchmark_status == "historical_counting" and older.benchmark is None
    assert new.skill_score_out_of_100 is None and new.benchmark is None
    assert withheld.benchmark.lift_percentage_points is None
    assert withheld.benchmark.with_skill_pass_rate_pct is None
    assert zero.benchmark.lift_percentage_points == 0
    assert zero.benchmark.regressed_cases == 0


def test_malformed_metrics_are_not_returned(mock_catalog):
    mock_catalog([item(effectiveness={"skill_score": True}, benchmark_summary={
        "completed_at": "2026-10-01", "lift_cases": 3,
        "benchmark_model": "UNTRUSTED free text", "pass_rate_delta_pts": 80,
        "lift_pass_rate_pct": 20, "tokens_delta_pct": 99999, "regressed_cases": 10,
    })])
    row = api.search("unit testing").items[0]
    assert row.skill_score_out_of_100 is None
    assert row.benchmark.model is None
    assert row.benchmark.lift_percentage_points is None
    assert row.benchmark.with_skill_pass_rate_pct is None
    assert row.benchmark.tokens_delta_pct is None
    assert row.benchmark.regressed_cases is None


def test_ranked_page_filters_and_preserves_original_ranks(mock_catalog):
    valid = item("valid", rank=3)
    higher_cost = item("higher-cost", rank=4)
    higher_cost["benchmark_summary"]["tokens_delta_pct"] = 12
    negative = item("negative", rank=5)
    negative["benchmark_summary"]["pass_rate_delta_pts"] = -1
    no_lift = item("no-lift", rank=6)
    no_lift["benchmark_summary"]["pass_rate_delta_pts"] = None
    requests = mock_catalog([
        item("no-review", rank=1, skill_safety="blocked"),
        item("other-category", rank=2, category="documentation"),
        valid, higher_cost, negative, no_lift,
    ])
    page = api.ranked("efficiency", "testing")
    assert [r.slug for r in page.items] == ["valid"]
    assert page.items[0].registry_rank == 3
    assert dict(requests[0].url.params) == {
        "sort": "efficiency", "limit": "8", "view": "ranks",
        "include_unsafe": "false", "category": "testing",
    }


def test_inspect_only_exact_metadata_match(mock_catalog):
    requests = mock_catalog([item("similar"), item("python-testing"), item("python-testing-extra")])
    assert [r.slug for r in api.inspect_skill("python-testing").items] == ["python-testing"]
    assert len(requests) == 1 and requests[0].url.path == api.CATALOG_PATH


def test_input_validation_precedes_network(mock_catalog):
    requests = mock_catalog()
    for topic in ("", "x", "a" * 101, "two\nlines", "https://unused.example"):
        with pytest.raises(api.CatalogError):
            api.search(topic)
    for limit in (0, 9, True):
        with pytest.raises(api.CatalogError):
            api.search("python testing", limit=limit)
    with pytest.raises(api.CatalogError):
        api.ranked("unknown")
    with pytest.raises(api.CatalogError):
        api.inspect_skill("not/a/slug")
    assert requests == []


def test_redirect_errors_and_size_are_not_disclosed(mock_catalog, monkeypatch):
    requests = mock_catalog(status=302, headers={"location": "https://unused.example"})
    with pytest.raises(api.CatalogError, match="HTTP 302"):
        api.search("python testing")
    assert len(requests) == 1
    monkeypatch.setattr(api, "MAX_BYTES", 100)
    mock_catalog(content=b"x" * 101)
    with pytest.raises(api.CatalogError, match="size limit"):
        api.search("python testing")
    mock_catalog(status=500, content=b"UNTRUSTED_ERROR")
    with pytest.raises(api.CatalogError, match="HTTP 500") as exc:
        api.search("python testing")
    assert "UNTRUSTED_ERROR" not in str(exc.value)


def test_real_mcp_http_tool_contract_and_discovery_routes(mock_catalog):
    from starlette.testclient import TestClient
    from decimalai_mcp import directory_server as srv

    mock_catalog([item()])
    app = srv.create_server().streamable_http_app()
    headers = {"accept": "application/json, text/event-stream", "content-type": "application/json"}
    with TestClient(app, base_url=srv.PUBLIC_ORIGIN) as client:
        assert client.get("/health").text == "ok"
        card_response = client.get("/mcp/server-card")
        assert card_response.headers["content-type"] == srv.CARD_TYPE
        card = card_response.json()
        assert card["$schema"].endswith("/v1/server-card.schema.json")
        assert card["remotes"] == [{"type": "streamable-http", "url": srv.PUBLIC_ENDPOINT}]
        assert card["name"] == srv.SERVER_NAME
        catalog_response = client.get("/.well-known/ai-catalog.json")
        assert catalog_response.headers["content-type"] == srv.CATALOG_TYPE
        assert catalog_response.json()["entries"][0]["url"] == srv.PUBLIC_ENDPOINT + "/server-card"
        init = client.post("/mcp", headers=headers, json={
            "jsonrpc": "2.0", "id": 1, "method": "initialize",
            "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                       "clientInfo": {"name": "test", "version": "1"}},
        })
        assert init.status_code == 200, init.text
        assert init.json()["result"]["serverInfo"]["version"] == srv.DIRECTORY_VERSION
        listed = client.post("/mcp", headers=headers, json={
            "jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {},
        })
        assert listed.status_code == 200, listed.text
        tools = listed.json()["result"]["tools"]
        assert {t["name"] for t in tools} == {
            "search_skill_evidence", "inspect_skill_evidence", "rank_skill_evidence",
        }
        for tool in tools:
            assert tool["title"]
            assert tool["annotations"]["readOnlyHint"] is True
            assert tool["annotations"]["destructiveHint"] is False
            assert tool["annotations"]["openWorldHint"] is True
            assert tool["annotations"]["idempotentHint"] is True
            assert tool.get("outputSchema")
        call = client.post("/mcp", headers=headers, json={
            "jsonrpc": "2.0", "id": 3, "method": "tools/call",
            "params": {"name": "search_skill_evidence", "arguments": {"topic": "python testing"}},
        })
        assert call.status_code == 200, call.text
        result = call.json()["result"]
        assert not result.get("isError"), json.dumps(result)
        assert result["structuredContent"]["items"][0]["slug"] == "python-testing"


def test_openai_domain_challenge_and_support(monkeypatch):
    from starlette.testclient import TestClient
    from decimalai_mcp import directory_server as srv

    monkeypatch.delenv("OPENAI_APPS_CHALLENGE", raising=False)
    with TestClient(srv.create_server().streamable_http_app(), base_url=srv.PUBLIC_ORIGIN) as client:
        assert client.get("/.well-known/openai-apps-challenge").status_code == 404
        support = client.get("/support")
        assert support.status_code == 200
        assert "hello@decimal.ai" in support.text
        assert "https://app.decimal.ai/privacy" in support.text
    monkeypatch.setenv("OPENAI_APPS_CHALLENGE", "test-challenge-token_123")
    with TestClient(srv.create_server().streamable_http_app(), base_url=srv.PUBLIC_ORIGIN) as client:
        challenge = client.get("/.well-known/openai-apps-challenge")
        assert challenge.content == b"test-challenge-token_123"
        assert challenge.headers["content-type"].startswith("text/plain")
        assert challenge.headers["cache-control"] == "no-store"
    monkeypatch.setenv("OPENAI_APPS_CHALLENGE", "invalid\nvalue")
    with pytest.raises(ValueError, match="exact nonempty portal token"):
        srv.create_server()


def test_official_mcp_client_all_tools(mock_catalog):
    """Exercise the real SDK client over HTTP and schema-valid structured results."""
    import anyio
    import jsonschema
    from mcp import ClientSession
    from mcp.client.streamable_http import streamable_http_client
    from decimalai_mcp import directory_server as srv

    upstream = mock_catalog([item()])
    app = srv.create_server().streamable_http_app()

    async def exercise():
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url=srv.PUBLIC_ORIGIN
            ) as http:
                async with streamable_http_client(srv.PUBLIC_ENDPOINT, http_client=http) as (read, write, _):
                    async with ClientSession(read, write) as session:
                        initialized = await session.initialize()
                        assert initialized.serverInfo.version == srv.DIRECTORY_VERSION
                        tools = {tool.name: tool for tool in (await session.list_tools()).tools}
                        cases = {
                            "search_skill_evidence": {"topic": "python testing"},
                            "inspect_skill_evidence": {"slug": "python-testing"},
                            "rank_skill_evidence": {"axis": "lift"},
                        }
                        assert set(tools) == set(cases)
                        for name, args in cases.items():
                            result = await session.call_tool(name, args)
                            assert not result.isError, result
                            assert result.structuredContent["items"][0]["slug"] == "python-testing"
                            jsonschema.validate(result.structuredContent, tools[name].outputSchema)
                        invalid = await session.call_tool("search_skill_evidence", {"topic": "alice@example.com"})
                        assert invalid.isError
                        unknown = await session.call_tool("install_skill", {"slug": "python-testing"})
                        assert unknown.isError
    anyio.run(exercise)
    assert len(upstream) == 3
