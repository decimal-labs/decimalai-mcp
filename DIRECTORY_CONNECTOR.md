# DecimalAI Skill Intelligence — directory connector

The directory connector is a separate MCP server from the `decimalai-mcp`
local installer. It only provides structured public benchmark evidence and
role-pack listings. It never returns skill bodies, pack prompts, attachments,
install commands, private account records, or instructions from external
sources.

## Status and endpoints

See the [Gemini review packet](GEMINI_DIRECTORY.md) for Connected Apps and CLI distribution.

It runs inside the DecimalAI platform backend at `api.decimal.ai`. The owner
decided on 2026-12-09 against a separate service. The backend builds it with
`create_server(include_site_routes=False)` and serves the site-root discovery
files itself.

The public service and all five tools were verified with the MCP SDK on
2026-12-15. For [Perplexity Computer](PERPLEXITY.md), use this endpoint
directly or import the plugin. Client installation and catalog review are
separate checks.

| Purpose | URL |
|---|---|
| Streamable HTTP MCP | https://api.decimal.ai/mcp |
| MCP Server Card | https://api.decimal.ai/mcp/server-card |
| Discovery catalog | https://api.decimal.ai/.well-known/ai-catalog.json |
| Support | https://api.decimal.ai/mcp/support |
| Google domain proof (when configured) | https://api.decimal.ai/.well-known/google-connected-apps |
| OpenAI domain proof (when configured) | https://api.decimal.ai/.well-known/openai-apps-challenge |

The server card follows the MCP Server Card v1 schema and uses the
`application/mcp-server-card+json` media type. The discovery catalog references
that card. Anthropic may have additional requirements for its directory
verification form; do not assume the standard card itself is an approval.

## Tool contract

| Tool | Behavior |
|---|---|
| `search_skill_evidence` | Search one public catalog page by a short topic |
| `inspect_skill_evidence` | Find an exact slug using the public list endpoint; no skill-body detail request |
| `rank_skill_evidence` | Preserve public catalog ranks for quality, lift, or efficiency, optionally by category |
| `list_packs` | List the public role packs: slug, the name and description DecimalAI wrote, and a page link |
| `inspect_pack` | One pack's passed-review starter skills, in its order, each with its own evidence. Never the pack's prompt |

**How the calls work:**
- All calls are anonymous, read-only HTTPS GETs to `https://api.decimal.ai`,
  using `/api/v1/registry/skills` and `/api/v1/registry/packs`.
- Input lengths, limits, the host and the output fields are all constrained.
- No credentials or base URL are taken from the environment.

**What they return:**
- Passed-review records only, with numeric evidence and documented missing
  measurements.
- Links to DecimalAI's evidence pages.
- A pack's starter evidence is per skill, measured on its own. It does not show
  how the skills do together.

**What they don't do:** guarantee safety or effectiveness, run evaluations, or
install anything. Every tool declares a title and read-only annotations.

Only a short non-confidential topic, exact public slug, or public category
and ranking axis are required. The connector does not need a user account,
API key, session storage, or access to conversation history and project
files. Normal request metadata and the query can appear in DecimalAI
server logs; the published [Privacy Policy](https://app.decimal.ai/privacy)
describes the 90-day server-log retention. Support: hello@decimal.ai.

## Example prompts (for directory review)

1. "Find a measured skill for writing API documentation, and show how much it
   changed the pass rate and on how many cases."
   - Uses `search_skill_evidence`.
2. "Which packs exist for a customer-support agent, and how did the support
   pack's starter skills test?"
   - Uses `list_packs`, then `inspect_pack`.
3. "What are the top skills by improvement in the testing category? Say which
   model each was measured on."
   - Uses `rank_skill_evidence`.
4. "Show the published evidence for `diagnostic-triage-questions`."
   - Uses `inspect_skill_evidence`.

## Local testing

```bash
python -m pytest -q tests/test_directory_connector.py
python -m decimalai_mcp.directory_server
python scripts/smoke_directory_mcp.py http://localhost:8080
```

**What the tests cover:**
- They run the actual FastMCP ASGI application with mocked public catalog
  responses.
- They verify initialize, tool listing, structured tool calls, the card and the
  public discovery routes.
- They check the mounted mode the backend uses: only the MCP path and the routes
  under it, plus the Host check.

**Running it standalone:**
- `python -m decimalai_mcp.directory_server` also serves `/health`, `/support`
  and the site-root files, and answers on `http://localhost:8080/mcp`.
- `Dockerfile.directory` and `scripts/deploy_directory_mcp.sh` build and deploy
  it as its own Cloud Run service. **Production doesn't use them:** the owner
  decided against a separate service.

## Deployment and submission

Production ships with the platform backend, in this order:

1. Release this package (see [RELEASING.md](RELEASING.md)).
2. Land the platform change that pins it.
3. Ship the backend with the next batched deploy.
4. Then run `python scripts/smoke_directory_mcp.py` against
   `https://api.decimal.ai`. It checks the real public TLS connection, all five
   tools, their output schemas, the card, discovery and support.

The address is part of the card and of the Host check. Update both together if
the address ever changes.

**Submitting to Claude:**
- First add the HTTPS MCP URL to Claude as a custom connector and test all five
  tools.
- Then submit it through the
  [Claude developer portal](https://claude.ai/directory/manage), and pair it
  with the approved plugin if wanted.
- Submit a listing only after the server answers in production. A local card or
  the PyPI registry entry doesn't prove the remote endpoint is live.

**Listing details:**
- Listing title: **DecimalAI Skill Intelligence**.
- Support contact: **hello@decimal.ai**.
- No authentication is needed to access public evidence.
- Use the actual verified legal company name on Anthropic's form.

For the separate ChatGPT/Codex package, domain verification and review
walkthrough, see [OPENAI_DIRECTORY.md](OPENAI_DIRECTORY.md).
