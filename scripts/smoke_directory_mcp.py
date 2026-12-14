"""Read-only live smoke of the public directory server via the official MCP SDK.

The server runs inside the platform backend, so `/health` and `/` belong to the
backend there, not to this server. Pass another origin as the first argument to
smoke a local run, for example `python scripts/smoke_directory_mcp.py http://localhost:8080`.
"""
import asyncio
import json
import sys
from functools import partial

import httpx
import jsonschema
from mcp import ClientSession
from mcp.client import streamable_http

ORIGIN = sys.argv[1].rstrip("/") if len(sys.argv) > 1 else "https://api.decimal.ai"
TOOLS = {
    "search_skill_evidence", "inspect_skill_evidence", "rank_skill_evidence",
    "list_packs", "inspect_pack",
}


async def smoke():
    async with httpx.AsyncClient(timeout=60, follow_redirects=False) as http:
        for route in ("/mcp/support", "/mcp/server-card", "/.well-known/ai-catalog.json"):
            response = await http.get(ORIGIN + route)
            response.raise_for_status()
            print(f"{route}: HTTP {response.status_code}")
        if hasattr(streamable_http, "streamable_http_client"):
            client = streamable_http.streamable_http_client(ORIGIN + "/mcp", http_client=http)
        else:
            # MCP 1.22 takes a factory and manages its own client.
            client = streamable_http.streamablehttp_client(
                ORIGIN + "/mcp", timeout=60,
                httpx_client_factory=partial(httpx.AsyncClient, follow_redirects=False),
            )
        async with client as (read, write, _):
            async with ClientSession(read, write) as session:
                info = await session.initialize()
                assert info.serverInfo.name == "ai.decimal/skill-intelligence"
                assert info.instructions
                print(f"MCP: {info.serverInfo.name} {info.serverInfo.version} ({info.protocolVersion})")
                tools = {tool.name: tool for tool in (await session.list_tools()).tools}
                assert set(tools) == TOOLS
                for tool in tools.values():
                    assert tool.annotations.readOnlyHint is True
                    assert tool.annotations.destructiveHint is False
                    assert tool.annotations.idempotentHint is True
                    assert tool.annotations.openWorldHint is True

                async def call(name, args):
                    jsonschema.validate(args, tools[name].inputSchema)
                    result = await session.call_tool(name, args)
                    assert not result.isError, f"{name}: error"
                    # Connected Apps reads JSON from TextContent, even with an output schema.
                    text, = result.content
                    assert text.type == "text" and json.loads(text.text) == result.structuredContent, name
                    jsonschema.validate(result.structuredContent, tools[name].outputSchema)
                    return result.structuredContent

                async def evidence(name, args):
                    rows = (await call(name, args))["items"]
                    assert all(r["safety_review"] == "passed" for r in rows)
                    print(f"{name}: {len(rows)} schema-valid evidence records")
                    return rows

                rows = await evidence("search_skill_evidence", {"topic": "documentation writing"})
                if not rows:
                    rows = await evidence("search_skill_evidence", {"topic": "python testing"})
                assert rows, "No search results; cannot verify exact evidence lookup"
                slug = rows[0]["slug"]
                exact = await evidence("inspect_skill_evidence", {"slug": slug})
                assert [item["slug"] for item in exact] == [slug]
                ranked = await evidence("rank_skill_evidence", {"axis": "lift"})
                assert ranked and all(r["benchmark"]["lift_percentage_points"] > 0 for r in ranked)
                ranks = [r["registry_rank"] for r in ranked]
                assert ranks == sorted(set(ranks))
                packs = (await call("list_packs", {}))["items"]
                assert packs, "No packs listed"
                print(f"list_packs: {len(packs)} packs")
                detail = await call("inspect_pack", {"slug": packs[0]["slug"]})
                assert detail["slug"] == packs[0]["slug"]
                assert all(s["safety_review"] == "passed" for s in detail["starter_skills"])
                print(f"inspect_pack {detail['slug']}: {len(detail['starter_skills'])} starter skills")


if __name__ == "__main__":
    asyncio.run(smoke())
