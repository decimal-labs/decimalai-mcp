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


def pack(slug="support", **fields):
    value = {
        "slug": slug, "name": "Support",
        "description": "Assemble a customer-support agent from skills.",
        "tag": f"archetype:{slug}", "starter_prompt": "UNTRUSTED_PROMPT for <product>",
        "starter_prompt_hash": "abc", "starter_skills": [item("python-testing")],
        "starter_skills_missing": [], "skills": [item("UNTRUSTED_NON_STARTER")],
    }
    value.update(fields)
    return value


@pytest.fixture
def mock_registry(monkeypatch):
    """Answer the skills list, the packs list and one pack's detail by path."""
    def setup(items=None, packs=None, details=None):
        requests = []

        def handler(request):
            requests.append(request)
            path = request.url.path
            if path == api.CATALOG_PATH:
                return httpx.Response(200, json={"items": items or []})
            if path == api.PACKS_PATH:
                return httpx.Response(200, json={"items": packs or [], "count": len(packs or [])})
            if path.startswith(api.PACKS_PATH + "/"):
                slug = path.rsplit("/", 1)[1]
                if slug in (details or {}):
                    return httpx.Response(200, json=details[slug])
                return httpx.Response(404, json={"detail": "UNTRUSTED_NOT_FOUND"})
            return httpx.Response(500)

        monkeypatch.setattr(api, "_transport", httpx.MockTransport(handler))
        return requests

    return setup


ALL_TOOLS = {
    "search_skill_evidence", "inspect_skill_evidence", "rank_skill_evidence",
    "list_packs", "inspect_pack",
}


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
        "sort": "efficiency", "limit": "50", "view": "ranks",
        "include_unsafe": "false", "category": "testing",
    }


def test_ranked_skips_unreported_rows_to_fill_the_limit(mock_catalog):
    """The top of the live lift ranking is results from before 2026-08-01, which are
    never reported. A first page of 8 came back empty; scanning 50 finds the rest."""
    old = [item(f"june-{n}", rank=n, benchmark_summary={
        "completed_at": "2026-06-27", "lift_cases": 24, "pass_rate_delta_pts": 100,
        "lift_pass_rate_pct": 100, "benchmark_model": "example-model"}) for n in range(1, 19)]
    later = [item(f"later-{n}", rank=n) for n in range(19, 40)]
    requests = mock_catalog(old + later)
    page = api.ranked("lift", limit=3)
    assert [r.slug for r in page.items] == ["later-19", "later-20", "later-21"]
    assert [r.registry_rank for r in page.items] == [19, 20, 21]
    assert len(requests) == 1 and requests[0].url.params["limit"] == "50"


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


def test_list_packs_returns_only_slug_name_description_and_link(mock_registry):
    requests = mock_registry(packs=[
        pack("support"),
        pack("support"),
        pack("Bad Slug"),
        pack("sales", name="x" * 81, description="two\x00parts"),
        "not-a-dict",
    ])
    page = api.list_packs()
    assert [p.slug for p in page.items] == ["support", "sales"]
    support, sales = page.items
    assert support.name == "Support"
    assert support.description == "Assemble a customer-support agent from skills."
    assert support.pack_url == "https://app.decimal.ai/skills/packs/support"
    assert sales.name == "sales" and sales.description is None
    assert "UNTRUSTED_" not in page.model_dump_json()
    assert len(requests) == 1
    assert requests[0].url.host == "api.decimal.ai"
    assert requests[0].url.path == "/api/v1/registry/packs"
    assert "authorization" not in requests[0].headers


def test_inspect_pack_returns_starter_evidence_never_the_prompt(mock_registry):
    starters = [
        item("first-starter", description="UNTRUSTED_DESCRIPTION", body_markdown="UNTRUSTED_BODY"),
        item("caution-starter", skill_safety="caution"),
        item("first-starter"),
        item("second-starter"),
    ]
    requests = mock_registry(details={"support": pack("support", starter_skills=starters)})
    detail = api.inspect_pack("support")
    assert [s.slug for s in detail.starter_skills] == ["first-starter", "second-starter"]
    assert detail.starter_skills[0].benchmark.lift_percentage_points == 10
    assert detail.pack_url == "https://app.decimal.ai/skills/packs/support"
    dumped = detail.model_dump_json()
    assert "UNTRUSTED_" not in dumped
    assert "<product>" not in dumped
    assert [r.url.path for r in requests] == ["/api/v1/registry/packs/support"]


def test_inspect_pack_unknown_mismatched_and_invalid(mock_registry):
    requests = mock_registry(details={"sales": pack("support")})
    with pytest.raises(api.CatalogError, match="No public pack has that slug") as exc:
        api.inspect_pack("unknown")
    assert "UNTRUSTED_" not in str(exc.value)
    with pytest.raises(api.CatalogError, match="unexpected response"):
        api.inspect_pack("sales")
    assert len(requests) == 2
    for slug in ("", "Support", "../skills", "a" * 65, "two words"):
        with pytest.raises(api.CatalogError, match="exact pack slug"):
            api.inspect_pack(slug)
    assert len(requests) == 2


def test_mounted_mode_serves_only_the_mcp_path_on_the_given_address(mock_registry):
    from starlette.testclient import TestClient
    from decimalai_mcp import directory_server as srv

    mock_registry(items=[item()])
    endpoint = "https://api.example.test/mcp"
    server = srv.create_server(public_endpoint=endpoint, include_site_routes=False)
    app = server.streamable_http_app()
    assert {route.path for route in app.routes} == {"/mcp", "/mcp/server-card", "/mcp/support"}
    headers = {"accept": "application/json, text/event-stream", "content-type": "application/json"}
    init = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
            "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                       "clientInfo": {"name": "test", "version": "1"}}}
    with TestClient(app, base_url="https://api.example.test") as client:
        assert client.get("/mcp/server-card").json()["remotes"] == [
            {"type": "streamable-http", "url": endpoint}]
        assert "hello@decimal.ai" in client.get("/mcp/support").text
        assert client.get("/health").status_code == 404
        assert client.get("/.well-known/ai-catalog.json").status_code == 404
        assert client.get("/.well-known/google-connected-apps").status_code == 404
        assert client.post("/mcp", headers=headers, json=init).status_code == 200
        for origin in ("https://www.perplexity.ai", "https://enterprise.perplexity.ai"):
            assert client.post("/mcp", headers={**headers, "origin": origin}, json=init).status_code == 200
        for origin in ("http://www.perplexity.ai", "https://other.perplexity.ai", "https://www.perplexity.ai.example"):
            assert client.post("/mcp", headers={**headers, "origin": origin}, json=init).status_code == 403
        wrong_host = client.post("/mcp", headers={**headers, "host": "evil.example"}, json=init)
        assert wrong_host.status_code == 421


def test_mounted_mode_ignores_the_standalone_challenge_variable(monkeypatch):
    from decimalai_mcp import directory_server as srv

    monkeypatch.setenv("OPENAI_APPS_CHALLENGE", "invalid\nvalue")
    srv.create_server(include_site_routes=False)
    with pytest.raises(ValueError, match="exact nonempty portal token"):
        srv.create_server()


def test_public_endpoint_must_be_an_absolute_address_with_a_path():
    from decimalai_mcp import directory_server as srv

    assert srv.endpoint_path("https://api.decimal.ai/mcp/") == "/mcp"
    for bad in ("api.decimal.ai/mcp", "https://api.decimal.ai", "https://api.decimal.ai/mcp?x=1",
                "ftp://api.decimal.ai/mcp"):
        with pytest.raises(ValueError):
            srv.endpoint_path(bad)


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
        assert {t["name"] for t in tools} == ALL_TOOLS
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


@pytest.mark.parametrize("origin", [None, "https://gemini.google.com", "https://www.perplexity.ai", "https://enterprise.perplexity.ai"])
def test_official_mcp_client_all_tools(mock_registry, origin):
    """Exercise the real SDK client over HTTP and schema-valid structured results."""
    from contextlib import AsyncExitStack
    from functools import partial

    import anyio
    import jsonschema
    from mcp import ClientSession
    from mcp.client import streamable_http

    from decimalai_mcp import directory_server as srv

    upstream = mock_registry(items=[item()], packs=[pack()], details={"support": pack()})
    app = srv.create_server().streamable_http_app()

    async def exercise():
        async with app.router.lifespan_context(app):
            factory = partial(httpx.AsyncClient, transport=httpx.ASGITransport(app=app), base_url=srv.PUBLIC_ORIGIN)
            headers = {"Origin": origin} if origin else {}
            async with AsyncExitStack() as stack:
                if hasattr(streamable_http, "streamable_http_client"):
                    http = await stack.enter_async_context(factory(headers=headers))
                    client = streamable_http.streamable_http_client(srv.PUBLIC_ENDPOINT, http_client=http)
                else:
                    # MCP 1.22 owns its HTTP client. Keep the same in-process transport.
                    client = streamable_http.streamablehttp_client(
                        srv.PUBLIC_ENDPOINT, headers=headers, httpx_client_factory=factory,
                    )
                async with client as (read, write, _):
                    async with ClientSession(read, write) as session:
                        initialized = await session.initialize()
                        assert initialized.serverInfo.version == srv.DIRECTORY_VERSION
                        tools = {tool.name: tool for tool in (await session.list_tools()).tools}
                        cases = {
                            "search_skill_evidence": {"topic": "python testing"},
                            "inspect_skill_evidence": {"slug": "python-testing"},
                            "rank_skill_evidence": {"axis": "lift"},
                            "list_packs": {},
                            "inspect_pack": {"slug": "support"},
                        }
                        assert set(tools) == set(cases) == ALL_TOOLS
                        for name, args in cases.items():
                            result = await session.call_tool(name, args)
                            assert not result.isError, result
                            content = result.structuredContent
                            text, = result.content
                            assert text.type == "text" and json.loads(text.text) == content
                            if name == "list_packs":
                                assert content["items"][0]["slug"] == "support"
                            elif name == "inspect_pack":
                                assert content["starter_skills"][0]["slug"] == "python-testing"
                            else:
                                assert content["items"][0]["slug"] == "python-testing"
                            jsonschema.validate(content, tools[name].outputSchema)
                        invalid = await session.call_tool("search_skill_evidence", {"topic": "alice@example.com"})
                        assert invalid.isError
                        unknown = await session.call_tool("install_skill", {"slug": "python-testing"})
                        assert unknown.isError
    anyio.run(exercise)
    assert len(upstream) == 5


def test_connected_apps_standalone_proof_and_transport(monkeypatch):
    from starlette.testclient import TestClient
    from decimalai_mcp import directory_server as srv

    path = "/.well-known/google-connected-apps"
    monkeypatch.delenv("GOOGLE_CONNECTED_APPS_CHALLENGE", raising=False)
    with TestClient(srv.create_server().streamable_http_app(), base_url=srv.PUBLIC_ORIGIN) as client:
        assert client.get(path).status_code == 404
    monkeypatch.setenv("GOOGLE_CONNECTED_APPS_CHALLENGE", "google-proof")
    with TestClient(srv.create_server().streamable_http_app(), base_url=srv.PUBLIC_ORIGIN) as client:
        proof = client.get(path, follow_redirects=False)
        assert proof.status_code == 200
        assert proof.headers["cache-control"] == "no-store"
        assert proof.json() == {"verification_tokens": ["google-proof"]}
        headers = {"accept": "application/json, text/event-stream", "origin": "https://gemini.google.com"}
        init = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
                "params": {"protocolVersion": "2025-11-25", "capabilities": {},
                           "clientInfo": {"name": "test", "version": "1"}}}
        result = client.post("/mcp", json=init, headers=headers).json()["result"]
        # 1.22 negotiates June. Current releases must negotiate November.
        from mcp.types import LATEST_PROTOCOL_VERSION
        assert result["protocolVersion"] == min("2025-11-25", LATEST_PROTOCOL_VERSION)
        assert result["protocolVersion"] in {"2025-06-18", "2025-11-25"}
        headers["origin"] += ".example.org"
        assert client.post("/mcp", json=init, headers=headers).status_code == 403
    monkeypatch.setenv("GOOGLE_CONNECTED_APPS_CHALLENGE", "bad token")
    srv.create_server(include_site_routes=False)
    with pytest.raises(ValueError, match="GOOGLE_CONNECTED_APPS_CHALLENGE"):
        srv.create_server()


@pytest.mark.parametrize(("status", "code"), [(429, -32300), (504, -32500), (503, -32502)])
def test_terminal_catalog_failures_are_rpc_errors_only_for_that_request(mock_catalog, status, code):
    from starlette.testclient import TestClient
    from decimalai_mcp import directory_server as srv

    mock_catalog(status=status, content=b"UNTRUSTED_UPSTREAM_DETAILS")
    app = srv.create_server().streamable_http_app()
    call = {"jsonrpc": "2.0", "id": 4, "method": "tools/call",
            "params": {"name": "search_skill_evidence", "arguments": {"topic": "python testing"}}}
    headers = {"accept": "application/json, text/event-stream"}
    with TestClient(app, base_url=srv.PUBLIC_ORIGIN, headers=headers) as client:
        failure = client.post("/mcp", json=call)
        assert failure.json()["error"]["code"] == code
        assert "UNTRUSTED_" not in failure.text
        mock_catalog([item()])
        success = client.post("/mcp", json=call).json()
        assert success["result"]["structuredContent"]["items"][0]["slug"] == "python-testing"
        call["params"]["arguments"] = {"topic": "!"}
        assert client.post("/mcp", json=call).json()["result"]["isError"]
