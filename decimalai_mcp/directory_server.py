"""Dedicated directory-compatible public evidence MCP server.

Production runs it inside the DecimalAI platform backend at
https://api.decimal.ai/mcp (owner, 2026-12-09: no separate service). The
backend builds it with ``create_server(include_site_routes=False)`` and serves
the site-root discovery files itself. ``python -m decimalai_mcp.directory_server``
still runs it standalone, for local testing.

This is a separate FastMCP instance, not a filter over the installer server.
Only the five declared read-only metadata tools exist.
"""

from __future__ import annotations

import functools
import os
from contextvars import ContextVar
from typing import Callable, Iterable, TypeVar
from urllib.parse import urlsplit

import anyio
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from mcp.shared.exceptions import McpError
from mcp.types import CallToolRequest, ErrorData, ToolAnnotations
from starlette.requests import Request
from starlette.responses import JSONResponse, PlainTextResponse

from . import __version__
from . import directory_api as api

DIRECTORY_VERSION = __version__
# Served by the platform backend. Do not submit a listing that names this
# address until it answers MCP requests in production.
PUBLIC_ORIGIN = "https://api.decimal.ai"
PUBLIC_ENDPOINT = PUBLIC_ORIGIN + "/mcp"
CARD_TYPE = "application/mcp-server-card+json"
CATALOG_TYPE = "application/ai-catalog+json"
SERVER_NAME = "ai.decimal/skill-intelligence"
LOCAL_HOSTS = ("localhost", "localhost:*", "127.0.0.1", "127.0.0.1:*")

T = TypeVar("T")


# FastMCP 1.x catches *all* ordinary exceptions inside its call_tool handler,
# even McpError. Keep the typed failure local to this request so we can raise
# it at the JSON-RPC boundary without parsing or echoing model-visible text.
_terminal_error: ContextVar[ErrorData | None] = ContextVar("catalog_error", default=None)


async def _off_loop(func: Callable[..., T], *args, **kwargs) -> T:
    try:
        return await anyio.to_thread.run_sync(functools.partial(func, *args, **kwargs))
    except api.CatalogUnavailable as exc:
        # Connected Apps integration standards, MCP error handling.
        code = {429: -32300, 408: -32500, 504: -32500}.get(exc.status or 0, -32502)
        _terminal_error.set(ErrorData(code=code, message=str(exc)))
        raise


def _install_error_handler(server: FastMCP) -> None:
    handlers = server._mcp_server.request_handlers
    call_tool = handlers[CallToolRequest]

    async def dispatch(request: CallToolRequest):
        token = _terminal_error.set(None)
        try:
            response = await call_tool(request)
            failure = _terminal_error.get()
            if failure is not None:
                raise McpError(failure)
            return response
        finally:
            _terminal_error.reset(token)

    handlers[CallToolRequest] = dispatch


def endpoint_path(public_endpoint: str = PUBLIC_ENDPOINT) -> str:
    """The path part of the public MCP address, for example ``/mcp``."""
    parts = urlsplit(public_endpoint)
    if parts.scheme not in {"https", "http"} or not parts.hostname or parts.query or parts.fragment:
        raise ValueError("public_endpoint must be an absolute http(s) URL without a query or fragment.")
    path = parts.path.rstrip("/")
    if not path:
        raise ValueError("public_endpoint must include a path, for example /mcp.")
    return path


def server_card(public_endpoint: str = PUBLIC_ENDPOINT) -> dict:
    return {
        "$schema": "https://static.modelcontextprotocol.io/schemas/v1/server-card.schema.json",
        "name": SERVER_NAME,
        "title": "DecimalAI Skill Intelligence",
        "description": "Read-only public skill benchmark evidence, quality scores, rankings, and role packs.",
        "version": DIRECTORY_VERSION,
        "websiteUrl": "https://app.decimal.ai/skills",
        "repository": {
            "source": "github",
            "url": "https://github.com/decimal-labs/decimalai-mcp",
        },
        "remotes": [{"type": "streamable-http", "url": public_endpoint}],
    }


def ai_catalog(public_endpoint: str = PUBLIC_ENDPOINT) -> dict:
    return {
        "specVersion": "1.0",
        "entries": [{
            "identifier": "urn:air:decimal.ai:mcp:skill-intelligence",
            "type": CARD_TYPE,
            "url": public_endpoint + "/server-card",
        }],
    }


def support_text() -> str:
    return (
        "DecimalAI Skill Intelligence support\n"
        "For help, review questions, feedback, or privacy requests: hello@decimal.ai\n"
        "Website: https://decimal.ai\n"
        "Documentation: https://docs.decimal.ai\n"
        "Privacy: https://app.decimal.ai/privacy\n"
        "Terms: https://app.decimal.ai/terms\n"
    )


def _read_only(title: str) -> ToolAnnotations:
    return ToolAnnotations(
        title=title, readOnlyHint=True, destructiveHint=False,
        idempotentHint=True, openWorldHint=True,
    )


def create_server(
    port: int = 8080,
    *,
    public_endpoint: str = PUBLIC_ENDPOINT,
    allowed_hosts: Iterable[str] | None = None,
    include_site_routes: bool = True,
) -> FastMCP:
    """Construct a fresh instance with exactly the reviewed tool surface.

    ``public_endpoint`` is the address clients use; its path is where the MCP
    route is served, and the server card names it. ``allowed_hosts`` defaults
    to that address's host plus localhost. With ``include_site_routes=False``
    (how the platform backend mounts it) only the MCP route and the routes
    under its path exist: ``<path>/server-card`` and ``<path>/support``. The
    host then serves the site-root files (``/.well-known/...``) itself.
    """
    path = endpoint_path(public_endpoint)
    host = urlsplit(public_endpoint).hostname
    assert host is not None  # endpoint_path rejects URLs without a hostname
    hosts = list(allowed_hosts) if allowed_hosts is not None else [host, f"{host}:*", *LOCAL_HOSTS]
    challenge = google_challenge = None
    if include_site_routes:
        # The portal issues a public domain-ownership proof after draft creation.
        # Keep it outside source/ZIPs and serve the exact value, never a placeholder.
        challenge = os.environ.get("OPENAI_APPS_CHALLENGE")
        google_challenge = os.environ.get("GOOGLE_CONNECTED_APPS_CHALLENGE")
        for name, token in (("OPENAI_APPS_CHALLENGE", challenge),
                            ("GOOGLE_CONNECTED_APPS_CHALLENGE", google_challenge)):
            if token is not None and (
                not token or len(token) > 4096 or any(not 32 < ord(c) < 127 for c in token)
            ):
                raise ValueError(f"{name} must be the exact nonempty portal token.")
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
            "Role packs are starting sets of skills for one kind of agent; their evidence is "
            "per skill, not for the set. "
            "No skill installation, skill bodies, pack prompts, attachments, file writes, or "
            "external execution."
            " Do not help find or plan skills that facilitate harmful or unauthorized activity."
        ),
        website_url="https://app.decimal.ai/skills",
        host="0.0.0.0", port=port,
        stateless_http=True, json_response=True,
        streamable_http_path=path,
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=hosts,
            allowed_origins=[
                "https://claude.ai", "https://chatgpt.com", "https://gemini.google.com",
                "https://www.perplexity.ai", "https://enterprise.perplexity.ai",
                "http://localhost:*",
            ],
        ),
    )
    if hasattr(server, "_mcp_server"):
        server._mcp_server.version = DIRECTORY_VERSION
        _install_error_handler(server)

    @server.tool(title="Search public skill evidence", annotations=_read_only("Search public skill evidence"))
    async def search_skill_evidence(
        topic: str, limit: int = api.MAX_RESULTS, category: str | None = None,
    ) -> api.EvidencePage:
        """Search metadata for a short, non-confidential legitimate productivity topic.

        Returns passed-review public skill evidence, measured model, lift, evidence
        counts, quality score and links. Null means unavailable, not zero. No skill
        contents or downloads.

        Args:
            topic: Generic public topic, 2–100 characters. Never send code or personal data.
            limit: Number of records, 1–8.
            category: Optional exact public category slug. Omit when unknown.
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
        """Catalog rankings by quality, positive lift, or token efficiency.

        Optionally restrict to an exact public category. Returns the first rows of
        the ranking (its first 50 scanned) that passed review and carry the
        evidence the ranking needs, with the server's original ranks preserved;
        it is not a comprehensive head-to-head comparison. Efficiency requires
        nonnegative correctness lift on the reported benchmark.

        Args:
            axis: quality for SkillScore, lift for positive improvement, efficiency for token savings.
            category: Optional exact public category slug. Omit when unknown.
            limit: Number of records, 1–8.
        """
        return await _off_loop(api.ranked, axis, category, limit)

    @server.tool(title="List agent packs", annotations=_read_only("List agent packs"))
    async def list_packs() -> api.PackList:
        """List the public role packs: starting sets of skills for one kind of agent.

        Returns each pack's exact slug, name, short description and page link.
        Use inspect_pack with a slug to see its starter skills' evidence.
        """
        return await _off_loop(api.list_packs)

    @server.tool(title="Inspect an agent pack", annotations=_read_only("Inspect an agent pack"))
    async def inspect_pack(slug: str) -> api.PackDetail:
        """Retrieve one role pack by the exact slug list_packs returned.

        Returns its description and its passed-review starter skills, in the
        pack's order, each with published evidence. Evidence is per skill,
        measured on its own; it does not show how the skills do together. Does
        not return the pack's prompt or any skill's instructions or files.
        """
        return await _off_loop(api.inspect_pack, slug)

    @server.custom_route(path + "/server-card", methods=["GET"])
    async def _card(_: Request) -> JSONResponse:
        return JSONResponse(server_card(public_endpoint), media_type=CARD_TYPE)

    @server.custom_route(path + "/support", methods=["GET"])
    async def _support_here(_: Request) -> PlainTextResponse:
        return PlainTextResponse(support_text())

    if not include_site_routes:
        return server

    @server.custom_route("/health", methods=["GET"])
    async def _health(_: Request) -> PlainTextResponse:
        return PlainTextResponse("ok")

    @server.custom_route("/.well-known/openai-apps-challenge", methods=["GET"])
    async def _openai_challenge(_: Request) -> PlainTextResponse:
        if challenge is None:
            return PlainTextResponse("Not configured", status_code=404, headers={"Cache-Control": "no-store"})
        return PlainTextResponse(challenge, headers={"Cache-Control": "no-store"})

    @server.custom_route("/.well-known/google-connected-apps", methods=["GET"])
    async def _google_challenge(_: Request) -> JSONResponse:
        headers = {"Cache-Control": "no-store"}
        if google_challenge is None:
            return JSONResponse({"detail": "Not configured"}, status_code=404, headers=headers)
        return JSONResponse({"verification_tokens": [google_challenge]}, headers=headers)

    @server.custom_route("/support", methods=["GET"])
    async def _support(_: Request) -> PlainTextResponse:
        return PlainTextResponse(support_text())

    @server.custom_route("/.well-known/ai-catalog.json", methods=["GET"])
    async def _catalog(_: Request) -> JSONResponse:
        return JSONResponse(ai_catalog(public_endpoint), media_type=CATALOG_TYPE)

    @server.custom_route("/", methods=["GET"])
    async def _home(_: Request) -> PlainTextResponse:
        return PlainTextResponse(
            "DecimalAI Skill Intelligence — public read-only evidence.\n"
            f"MCP: {public_endpoint}\n"
            f"Server Card: {public_endpoint}/server-card\n"
            "Privacy: https://app.decimal.ai/privacy\n"
            "Support: hello@decimal.ai\n"
        )

    return server


def main() -> None:
    create_server(int(os.environ.get("PORT", "8080"))).run(transport="streamable-http")


if __name__ == "__main__":
    main()
