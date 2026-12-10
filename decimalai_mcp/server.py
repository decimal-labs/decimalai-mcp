"""MCP server entry point.

Written against the FastMCP interface of the official ``mcp`` Python SDK
(``mcp>=1.2,<2``). All tool logic lives in :mod:`decimalai_mcp.api` so it
is unit-testable without the ``mcp`` package installed.

Run directly (stdio transport, the default for Claude Desktop / Claude
Code)::

    decimalai-mcp
    # or: python -m decimalai_mcp.server

Or as a server over Streamable HTTP, for apps that add a server by URL::

    decimalai-mcp --http            # 0.0.0.0, port $PORT or 8080, MCP at /mcp
"""

from __future__ import annotations

import functools
import os
import sys
from typing import Any, Callable, Optional

import anyio
from mcp.server.fastmcp import FastMCP
from mcp.types import TextContent

from . import __version__, api

# Resolve FastMCP's own settings model BEFORE the first FastMCP(...) call.
#
# mcp 1.x declares `Settings.lifespan: Callable[[FastMCP[...]], ...] | None` in the
# same module that defines FastMCP, under `from __future__ import annotations` — so
# the annotation is a forward reference the model is never rebuilt for. pydantic-
# settings 2.15 started warning about exactly that, and because FastMCP is built at
# import time the warning printed on EVERY startup, on stderr, which for a stdio MCP
# server is the channel clients show the user:
#   IncompleteFieldDefinitionWarning: Field 'lifespan' has an incomplete definition:
#   its annotation contains an unresolved forward reference …
# `model_rebuild()` is the fix the warning itself prescribes: by the time this module
# runs, FastMCP is fully defined, so the reference resolves. Not a filterwarnings
# suppression — the annotation genuinely becomes complete. Belt-and-braces guarded so
# an SDK that moves/renames `Settings` degrades to the old (warning) behaviour rather
# than failing at import. Harmless on pydantic-settings <2.15, which never warned.
try:  # pragma: no cover - depends on the installed mcp/pydantic-settings pair
    from mcp.server.fastmcp.server import Settings as _FastMCPSettings

    _FastMCPSettings.model_rebuild()
except Exception:  # noqa: BLE001 - never let a cosmetic fix break startup
    pass

mcp = FastMCP(
    "decimalai",
    instructions=(
        "Read-only access to the DecimalAI public skills registry "
        "(https://app.decimal.ai/skills). Skills are ranked by measured "
        "effectiveness (verified A/B benchmarks, live pass rates, AI rater), "
        "not download counts. To install a skill: search_skills, then "
        "get_skill_files and get_skill_file give you its exact files and where "
        "to write them. No API key needed; set DECIMAL_API_KEY to see "
        "which skills your org already installed."
    ),
)

# Report OUR version in `initialize`, not the SDK's.
#
# FastMCP's constructor takes no `version` on mcp 1.x, and the low-level Server it
# builds defaults to the installed `mcp` library version — so serverInfo answered
# {name: "decimalai", version: "1.29.0"}. Clients display that verbatim, meaning a
# user could not tell which decimalai-mcp they were talking to, and a bug report
# would carry the SDK's number instead of ours. Set it on the underlying server,
# which is the only seam mcp 1.x exposes. Guarded so a future SDK that renames the
# attribute degrades to the old behaviour rather than failing at import.
if hasattr(mcp, "_mcp_server"):
    mcp._mcp_server.version = __version__


async def _off_loop(func: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
    """Run a blocking registry call in a worker thread.

    FastMCP calls a synchronous tool on the event loop itself. Over stdio that is one
    user and does not matter; on the hosted server one slow registry request would hold
    every other user's call until it returned.
    """
    return await anyio.to_thread.run_sync(functools.partial(func, *args, **kwargs))


def _texts(parts: list[str]) -> list[TextContent]:
    """Each part as its own text block, so a file's contents arrive unwrapped: no
    fence or header in the block an agent writes to disk."""
    return [TextContent(type="text", text=part) for part in parts]


@mcp.tool()
async def search_skills(
    query: str,
    category: Optional[str] = None,
    sort: str = "recommended",
    limit: int = 10,
) -> str:
    """Search the public DecimalAI skills registry.

    Args:
        query: Keyword or natural-language query (hybrid keyword/semantic search).
        category: Optional category filter (e.g. "documentation", "code-review").
        sort: recommended (SkillScore, default) | lift | popular | top_rated |
            efficiency | rating | recent.
        limit: Max results (1-50).
    """
    return await _off_loop(api.search_skills, query, category=category, sort=sort, limit=limit)


@mcp.tool()
async def get_skill(slug: str) -> str:
    """Get one skill's full record: trust/safety-scan status, verified benchmark
    evidence (lift vs no-skill baseline), SkillScore, ratings, the SKILL.md body,
    and how to install it: its install name (the folder it installs into) and the
    `decimalai skills add <ref>` command that writes that folder. The install part
    is left out for a skill that is blocked or withheld, or whose safety scan is
    flagged and awaiting review.

    Args:
        slug: The skill's `url_slug` from search results — NOT its `name`. A
            registry name may be namespaced (`owner/skill`), and a slash cannot
            survive a single URL path segment, so a namespaced name 404s here.
            `url_slug` is the slash-free identifier minted for exactly this
            (`owner/skill` -> `owner-skill`); for a plain un-namespaced name the
            two are identical. The skill's UUID `id` also works.
    """
    return await _off_loop(api.get_skill, slug)


@mcp.tool()
async def get_leaderboard(
    sort: str = "biggest_improvement",
    category: Optional[str] = None,
    window_days: int = 30,
    limit: int = 10,
) -> str:
    """Ranked skills leaderboard.

    Args:
        sort: skill_score | biggest_improvement | efficiency | top_rated.
        category: Optional category filter: ranks inside that one category.
        window_days: Kept for older registries. Public stats are lifetime.
        limit: Max entries (1-50).
    """
    return await _off_loop(
        api.get_leaderboard, sort=sort, category=category, window_days=window_days, limit=limit
    )


@mcp.tool()
async def get_skill_files(slug: str, user_approved: bool = False) -> list[TextContent]:
    """Install a skill by writing its files yourself: no shell or Python needed.

    Returns the folder name, where to put it (`.claude/skills/<name>/` for Claude
    Code, `.agents/skills/<name>/` for Cursor, Codex, Copilot and others), every
    file's path, size, mode and sha256, and SKILL.md's exact text as a separate
    block. Get each other file with get_skill_file. A blocked or withheld skill
    returns no files.

    Args:
        slug: The skill's `url_slug` from search_skills (not its `name`).
        user_approved: Leave false. A skill whose safety band is not `passed`
            (`caution` or `unreviewed`) returns no files and asks you to check
            with the user; set true only after the user has said yes.
    """
    return _texts(await _off_loop(api.get_skill_files, slug, user_approved=user_approved))


@mcp.tool()
async def get_skill_file(
    slug: str, path: str, user_approved: bool = False, offset: int = 0
) -> list[TextContent]:
    """One of a skill's files, exactly as the registry serves it, after
    get_skill_files listed it. The second text block is the file's contents:
    write it to `<skills folder>/<install name>/<path>` unchanged.

    Args:
        slug: The skill's `url_slug`, as passed to get_skill_files.
        path: A path from get_skill_files' list, e.g. `references/api.md`.
        user_approved: The same value you passed to get_skill_files.
        offset: For a file longer than one answer, the character to start
            from; the answer says when there is more.
    """
    return _texts(await _off_loop(
        api.get_skill_file, slug, path, user_approved=user_approved, offset=offset
    ))


USAGE = f"""\
decimalai-mcp {__version__} — MCP server for the DecimalAI skills registry.

This is a Model Context Protocol server, not an interactive CLI. Run with no
arguments and it speaks MCP over stdio (stdin/stdout) and stays running until
the client closes the stream — so start it from an MCP client, not by hand.

Tools (all read-only, all against the public registry):
  search_skills     search the registry
  get_skill         one skill's trust/scan status, benchmark evidence, body,
                    and its install command
  get_leaderboard   the ranked effectiveness leaderboard
  get_skill_files   a skill's folder name, file list and SKILL.md, to install
                    it by writing the files (no shell needed)
  get_skill_file    one more of those files

Environment:
  DECIMAL_API_KEY   Optional (dai_sk_...). Every tool works anonymously without
                    it; the key only adds per-org enrichment, such as
                    `installed_as` — which skills your org already installed.
  DECIMAL_API_URL   Optional base URL override (default https://api.decimal.ai).

Add to Claude Code:
  claude mcp add decimalai -- uvx decimalai-mcp

Options:
  --http            Serve over Streamable HTTP instead of stdio (the hosted
                    server): MCP at /mcp, a health check at /health. Listens
                    on 0.0.0.0 and port $PORT (8080 if unset). Refuses to start
                    with DECIMAL_API_KEY set: a shared server must not show one
                    org's data to everyone.
  -h, --help        Show this message and exit.
  -V, --version     Show the version and exit.
"""

def hosted_page(mcp_url: str) -> str:
    """What a person sees opening the server's address in a browser: how to add the
    address they reached it at, whoever runs it."""
    return f"""\
DecimalAI skills registry: MCP server (decimalai-mcp {__version__})

This address is for AI apps, not browsers. Add it as an MCP server:

  Claude Code:  claude mcp add --transport http decimalai {mcp_url}
  claude.ai:    Settings > Connectors > Add custom connector > {mcp_url}
  Others:       a "Streamable HTTP" server at {mcp_url}

Tools: search_skills, get_skill, get_leaderboard, get_skill_files, get_skill_file.
No account or key needed. Docs: https://docs.decimal.ai/guides/use-skills-without-the-sdk
"""


def serve_http(host: str = "0.0.0.0", port: Optional[int] = None) -> None:
    """Serve over Streamable HTTP: stateless JSON responses, so any instance can answer
    any request and nothing is kept between calls."""
    if api._api_key():
        print("decimalai-mcp: refusing to serve over HTTP with DECIMAL_API_KEY / "
              "DECIMALAI_API_KEY set. Every caller would see that key's org data. Unset it.",
              file=sys.stderr)
        raise SystemExit(2)
    from mcp.server.transport_security import TransportSecuritySettings
    from starlette.requests import Request
    from starlette.responses import PlainTextResponse

    api.set_hosted(True)
    mcp.settings.host = host
    mcp.settings.port = port if port is not None else int(os.environ.get("PORT", "8080"))
    mcp.settings.stateless_http = True
    mcp.settings.json_response = True
    # The SDK turns on DNS-rebinding protection for a server bound to localhost, and
    # that allows only localhost Host headers. It protects servers on a user's own
    # machine; this one is public, read-only and holds no credentials.
    mcp.settings.transport_security = TransportSecuritySettings(
        enable_dns_rebinding_protection=False)

    @mcp.custom_route("/health", methods=["GET"])
    async def _health(_: Request) -> PlainTextResponse:
        return PlainTextResponse("ok")

    @mcp.custom_route("/", methods=["GET"])
    async def _home(request: Request) -> PlainTextResponse:
        return PlainTextResponse(hosted_page(str(request.base_url).rstrip("/") + "/mcp"))

    mcp.run(transport="streamable-http")


def main(argv: Optional[list[str]] = None) -> None:
    """Console-script entry point.

    With NO arguments this serves MCP over stdio — the only mode that matters in
    production, and deliberately byte-for-byte what it always did. The flags exist
    because a bare `decimalai-mcp --help` used to fall straight through to
    `mcp.run()`: the server would sit there waiting on stdin, print nothing, and
    exit 0 when the pipe closed. Anyone probing a fresh install read that as "the
    command works but has no help", with no way to tell a healthy install from a
    broken one.
    """
    args = sys.argv[1:] if argv is None else list(argv)
    if not args:
        mcp.run()
        return
    if args[0] in ("-h", "--help"):
        print(USAGE, end="")
        return
    if args[0] in ("-V", "--version", "-v"):
        print(f"decimalai-mcp {__version__}")
        return
    if args == ["--http"]:
        serve_http()
        return
    # Anything else is a typo. Say so instead of starting a server the caller did
    # not ask for — no launcher (README, smithery.yaml, claude mcp add) passes
    # arguments, so an unrecognised one is never a live client's doing.
    print(f"decimalai-mcp: unrecognized argument {args[0]!r}\n", file=sys.stderr)
    print(USAGE, end="", file=sys.stderr)
    raise SystemExit(2)


if __name__ == "__main__":
    main()
