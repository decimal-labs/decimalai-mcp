"""Read-only live smoke of the public directory service via the official MCP SDK."""
import asyncio
import httpx
import jsonschema
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

ORIGIN = "https://registry-mcp.decimal.ai"
TOOLS = {"search_skill_evidence", "inspect_skill_evidence", "rank_skill_evidence"}


async def smoke():
    async with httpx.AsyncClient(timeout=60, follow_redirects=False) as http:
        for route in ("/health", "/support", "/mcp/server-card", "/.well-known/ai-catalog.json"):
            response = await http.get(ORIGIN + route)
            response.raise_for_status()
            print(f"{route}: HTTP {response.status_code}")
        async with streamable_http_client(ORIGIN + "/mcp", http_client=http) as (read, write, _):
            async with ClientSession(read, write) as session:
                info = await session.initialize()
                assert info.serverInfo.name == "ai.decimal/skill-intelligence"
                print(f"MCP: {info.serverInfo.name} {info.serverInfo.version}")
                tools = {tool.name: tool for tool in (await session.list_tools()).tools}
                assert set(tools) == TOOLS
                for tool in tools.values():
                    assert tool.annotations.readOnlyHint is True
                    assert tool.annotations.destructiveHint is False
                    assert tool.annotations.openWorldHint is True

                async def call(name, args):
                    result = await session.call_tool(name, args)
                    assert not result.isError, f"{name}: error"
                    jsonschema.validate(result.structuredContent, tools[name].outputSchema)
                    rows = result.structuredContent["items"]
                    assert all(r["safety_review"] == "passed" for r in rows)
                    print(f"{name}: {len(rows)} schema-valid evidence records")
                    return rows

                rows = await call("search_skill_evidence", {"topic": "documentation writing"})
                if not rows:
                    rows = await call("search_skill_evidence", {"topic": "python testing"})
                assert rows, "No search results; cannot verify exact evidence lookup"
                assert await call("inspect_skill_evidence", {"slug": rows[0]["slug"]})
                assert await call("rank_skill_evidence", {"axis": "lift"})


if __name__ == "__main__":
    asyncio.run(smoke())
