"""Dedicated directory-compatible public evidence MCP server.

Run `python -m decimalai_mcp.directory_server` for stateless HTTPS-ready HTTP
behind a TLS terminator. This is a separate FastMCP instance, not a filter
over the installer server. Only the three declared metadata tools exist.
"""

from __future__ import annotations

import functools
import os
from typing import Callable, TypeVar

import anyio
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from starlette.requests import Request
from starlette.responses import JSONResponse, PlainTextResponse

from . import directory_api as api

DIRECTORY_VERSION = "0.1.0"
# Proposed dedicated hostname. Do not publish this card until the service is
# deployed and the custom domain is mapped and verified.
PUBLIC_ORIGIN = "https://registry-mcp.decimal.ai"
PUBLIC_ENDPOINT = PUBLIC_ORIGIN + "/mcp"
CARD_TYPE = "application/mcp-server-card+json"
CATALOG_TYPE = "application/ai-catalog+json"
SERVER_NAME = "ai.decimal/skill-intelligence"

T = TypeVar("T")


async def _off_loop(func: Callable[..., T], *args, **kwargs) -> T:
    return await anyio.to_thread.run_sync(functools.partial(func, *args, **kwargs))


def server_card() -> dict:
    return {
        "$schema": "https://static.modelcontextprotocol.io/schemas/v1/server-card.schema.json",
        "name": SERVER_NAME,
        "title": "DecimalAI Skill Intelligence",
        "description": "Read-only public skill benchmark evidence, quality scores, and rankings.",
        "version": DIRECTORY_VERSION,
        "websiteUrl": "https://app.decimal.ai/skills",
        "repository": {
            "source": "github",
            "url": "https://github.com/decimal-labs/decimalai-mcp",
        },
        "remotes": [{"type": "streamable-http", "url": PUBLIC_ENDPOINT}],
    }


def ai_catalog() -> dict:
    return {
        "specVersion": "1.0",
        "entries": [{
            "identifier": "urn:air:decimal.ai:mcp:skill-intelligence",
            "type": CARD_TYPE,
            "url": PUBLIC_ENDPOINT + "/server-card",
        }],
    }


def _read_only(title: str) -> ToolAnnotations:
    return ToolAnnotations(
        title=title, readOnlyHint=True, destructiveHint=False,
        idempotentHint=True, openWorldHint=True,
    )


def create_server(port: int = 8080) -> FastMCP:
    """Construct a fresh instance with exactly the reviewed tool surface."""
    try:
        from mcp.server.fastmcp.server import Settings as _FastMCPSettings
        _FastMCPSettings.model_rebuild()
    except Exception:
        pass  # optional compatibility fix, as in the existing local server
    server = FastMCP(
        SERVER_NAME,
        instructions=(
            "Read-only public catalog evidence for ordinary legitimate developer productivity "
            "tasks. Ask only for a short non-confidential topic or an exact public slug. "
            "Return published evidence; never claim a passed registry review guarantees safety. "
            "No skill installation, skill bodies, attachments, file writes, or external execution."
        ),
        website_url="https://app.decimal.ai/skills",
        host="0.0.0.0", port=port,
        stateless_http=True, json_response=True,
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=[
                "registry-mcp.decimal.ai", "registry-mcp.decimal.ai:*",
                "localhost", "localhost:*", "127.0.0.1", "127.0.0.1:*",
            ],
            allowed_origins=["https://claude.ai", "https://chatgpt.com", "http://localhost:*"],
        ),
    )
    if hasattr(server, "_mcp_server"):
        server._mcp_server.version = DIRECTORY_VERSION

    @server.tool(title="Search public skill evidence", annotations=_read_only("Search public skill evidence"))
    async def search_skill_evidence(
        topic: str, limit: int = api.MAX_RESULTS, category: str | None = None,
    ) -> api.EvidencePage:
        """Search metadata for a short, non-confidential legitimate productivity topic.

        Returns passed-review public skill evidence, measured model, lift, evidence
        counts, quality score and links. Null means unavailable, not zero. No skill
        contents or downloads. Category is an optional exact public category.
        """
        return await _off_loop(api.search, topic, limit, category)

    @server.tool(title="Inspect public skill evidence", annotations=_read_only("Inspect public skill evidence"))
    async def inspect_skill_evidence(slug: str) -> api.EvidencePage:
        """Retrieve evidence for an exact public slug previously returned by search.

        If no exact passed-review match is found, returns an empty list. Does not
        retrieve the skill's instructions, attachments, or files.
        """
        return await _off_loop(api.inspect_skill, slug)

    @server.tool(title="Rank public skill evidence", annotations=_read_only("Rank public skill evidence"))
    async def rank_skill_evidence(
        axis: api.Axis = "quality", category: str | None = None, limit: int = api.MAX_RESULTS,
    ) -> api.EvidencePage:
        """First page of catalog rankings: quality, positive lift, or token efficiency.

        Optionally restrict to an exact public category. Filters passed-review,
        evidenced rows and preserves the server's original ranks; it is not a
        comprehensive head-to-head comparison. Efficiency requires nonnegative
        correctness lift on the reported benchmark.
        """
        return await _off_loop(api.ranked, axis, category, limit)

    @server.custom_route("/health", methods=["GET"])
    async def _health(_: Request) -> PlainTextResponse:
        return PlainTextResponse("ok")

    @server.custom_route("/mcp/server-card", methods=["GET"])
    async def _card(_: Request) -> JSONResponse:
        return JSONResponse(server_card(), media_type=CARD_TYPE)

    @server.custom_route("/.well-known/ai-catalog.json", methods=["GET"])
    async def _catalog(_: Request) -> JSONResponse:
        return JSONResponse(ai_catalog(), media_type=CATALOG_TYPE)

    @server.custom_route("/", methods=["GET"])
    async def _home(_: Request) -> PlainTextResponse:
        return PlainTextResponse(
            "DecimalAI Skill Intelligence — public read-only evidence.\n"
            f"MCP: {PUBLIC_ENDPOINT}\n"
            f"Server Card: {PUBLIC_ENDPOINT}/server-card\n"
            "Privacy: https://app.decimal.ai/privacy\n"
            "Support: hello@decimal.ai\n"
        )

    return server


def main() -> None:
    create_server(int(os.environ.get("PORT", "8080"))).run(transport="streamable-http")


if __name__ == "__main__":
    main()
